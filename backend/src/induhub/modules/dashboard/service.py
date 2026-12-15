"""Tenant-scoped dashboard documents, validation and public share reads."""

from __future__ import annotations

import json
import re
import secrets
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.asset import attribute_service
from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.group_models import DeviceGroupMember
from induhub.modules.device.models import Device
from induhub.modules.device.tag_models import DeviceTag
from induhub.modules.quota import service as quota_service
from induhub.modules.rules.models import Alarm
from induhub.modules.site.models import Asset
from induhub.modules.telemetry import service as telemetry_service

LIST_DEFAULT = 20
LIST_MAX = 200

GRID_COLUMNS = 12
MAX_WIDGETS = 100
MAX_VARIABLES = 20
MAX_TITLE_CHARS = 128
MAX_TEXT_CHARS = 4000
MAX_DOCUMENT_BYTES = 256 * 1024
MAX_CODE_CHARS = 64
MAX_NAME_CHARS = 128
MAX_DESCRIPTION_CHARS = 512

WIDGET_TYPES = frozenset(
    {
        "timeseries",
        "gauge",
        "stat",
        "table",
        "text",
        "tank",
        "pump",
        "valve",
        "status",
        "alarm-list",
        "pipe",
        "connector",
        "command-button",
        "alarm-banner",
        "asset-attributes",
    }
)

WIDGET_BREAKPOINT_KEYS = ("sm", "md")

_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_DOCUMENT_FIELDS = ("layout", "widgets", "variables", "entities")


def _invalid(code: str, message: str, field: str) -> AppError:
    return AppError(code, message, status_code=422, details={"field": field})


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_code(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > MAX_CODE_CHARS
        or _CODE_RE.match(value) is None
    ):
        raise _invalid(
            "VALID_DASHBOARD_CODE",
            "code 必须为 1-64 位字母、数字、下划线、点或短横线",
            "code",
        )
    return value


def _validate_name(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > MAX_NAME_CHARS:
        raise _invalid(
            "VALID_DASHBOARD_NAME",
            f"name 必须为 1-{MAX_NAME_CHARS} 个字符",
            "name",
        )
    return value


def _validate_description(value: Any) -> str:
    if not isinstance(value, str) or len(value) > MAX_DESCRIPTION_CHARS:
        raise _invalid(
            "VALID_DASHBOARD_DESCRIPTION",
            f"description 不能超过 {MAX_DESCRIPTION_CHARS} 个字符",
            "description",
        )
    return value


def _validate_is_template(value: Any) -> bool:
    if not isinstance(value, bool):
        raise _invalid(
            "VALID_DASHBOARD_IS_TEMPLATE",
            "is_template 必须是布尔值",
            "is_template",
        )
    return value


def _validate_layout(value: Any) -> dict:
    if not isinstance(value, dict):
        raise _invalid("VALID_DASHBOARD_LAYOUT", "layout 必须是对象", "layout")
    return value


def _validate_grid_rect(value: Any, field: str) -> dict:
    """Validate one 12-column rect (a widget body or a breakpoint override)."""
    if not isinstance(value, dict):
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_GRID",
            "坐标和尺寸必须是对象",
            field,
        )
    for key in ("x", "y", "w", "h"):
        if not _is_int(value.get(key)):
            raise _invalid(
                "VALID_DASHBOARD_WIDGET_GRID",
                "widget 坐标和尺寸必须是整数",
                f"{field}.{key}",
            )
    x = value["x"]
    y = value["y"]
    w = value["w"]
    h = value["h"]
    if (
        not 0 <= x < GRID_COLUMNS
        or y < 0
        or w < 1
        or h < 1
        or h > GRID_COLUMNS
        or x + w > GRID_COLUMNS
    ):
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_GRID",
            "widget 必须位于 12 列网格内",
            f"{field}.grid",
        )
    return {"x": x, "y": y, "w": w, "h": h}


def _validate_breakpoints(value: Any, field: str) -> dict:
    """Validate optional per-widget ``sm``/``md`` rect overrides."""
    if not isinstance(value, dict):
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_BREAKPOINTS",
            "breakpoints 必须是对象",
            field,
        )
    normalized: dict[str, dict] = {}
    for key, rect in value.items():
        if key not in WIDGET_BREAKPOINT_KEYS:
            raise _invalid(
                "VALID_DASHBOARD_WIDGET_BREAKPOINTS",
                "breakpoints 只支持 sm 和 md",
                f"{field}.{key}",
            )
        normalized[key] = _validate_grid_rect(rect, f"{field}.{key}")
    return normalized


def _validate_widget(widget: Any, index: int, seen_ids: set[str]) -> dict:
    field = f"widgets[{index}]"
    if not isinstance(widget, dict):
        raise _invalid("VALID_DASHBOARD_WIDGETS", "widget 必须是对象", field)

    widget_id = widget.get("id")
    if (
        not isinstance(widget_id, str)
        or not widget_id
        or len(widget_id) > 64
    ):
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_ID",
            "widget id 必须为 1-64 位字符串",
            f"{field}.id",
        )
    if widget_id in seen_ids:
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_ID",
            "widget id 不能重复",
            f"{field}.id",
        )
    seen_ids.add(widget_id)

    widget_type = widget.get("type")
    if widget_type not in WIDGET_TYPES:
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_TYPE",
            "不支持的 widget 类型",
            f"{field}.type",
        )

    title = widget.get("title", "")
    if not isinstance(title, str) or len(title) > MAX_TITLE_CHARS:
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_TITLE",
            f"widget 标题不能超过 {MAX_TITLE_CHARS} 个字符",
            f"{field}.title",
        )

    for key in ("x", "y", "w", "h"):
        if not _is_int(widget.get(key)):
            raise _invalid(
                "VALID_DASHBOARD_WIDGET_GRID",
                "widget 坐标和尺寸必须是整数",
                f"{field}.{key}",
            )
    _validate_grid_rect(
        {key: widget[key] for key in ("x", "y", "w", "h")},
        field,
    )

    config = widget.get("config", {})
    if not isinstance(config, dict):
        raise _invalid(
            "VALID_DASHBOARD_WIDGET_CONFIG",
            "widget config 必须是对象",
            f"{field}.config",
        )

    if widget_type == "text":
        content = config.get("content", widget.get("content", ""))
        if not isinstance(content, str) or len(content) > MAX_TEXT_CHARS:
            raise _invalid(
                "VALID_DASHBOARD_WIDGET_TEXT",
                f"文本内容不能超过 {MAX_TEXT_CHARS} 个字符",
                f"{field}.config.content",
            )

    normalized = dict(widget)
    normalized.setdefault("title", "")
    normalized["config"] = config
    if "breakpoints" in widget:
        normalized["breakpoints"] = _validate_breakpoints(
            widget["breakpoints"], f"{field}.breakpoints"
        )
    return normalized


def _validate_widgets(value: Any) -> list[dict]:
    if not isinstance(value, list):
        raise _invalid(
            "VALID_DASHBOARD_WIDGETS", "widgets 必须是数组", "widgets"
        )
    if len(value) > MAX_WIDGETS:
        raise _invalid(
            "VALID_DASHBOARD_WIDGETS",
            f"widget 数量不能超过 {MAX_WIDGETS}",
            "widgets",
        )
    seen_ids: set[str] = set()
    return [
        _validate_widget(widget, index, seen_ids)
        for index, widget in enumerate(value)
    ]


def _validate_variables(value: Any) -> list[dict]:
    if not isinstance(value, list):
        raise _invalid(
            "VALID_DASHBOARD_VARIABLES", "variables 必须是数组", "variables"
        )
    if len(value) > MAX_VARIABLES:
        raise _invalid(
            "VALID_DASHBOARD_VARIABLES",
            f"变量数量不能超过 {MAX_VARIABLES}",
            "variables",
        )
    for index, variable in enumerate(value):
        if not isinstance(variable, dict):
            raise _invalid(
                "VALID_DASHBOARD_VARIABLES",
                "变量必须是对象",
                f"variables[{index}]",
            )
    return value


ENTITY_TYPES = {"device", "site", "product", "group", "tag"}
MAX_ENTITIES = 50
_ENTITY_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


def _validate_entities(value: Any) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise _invalid(
            "VALID_DASHBOARD_ENTITIES", "entities 必须是数组", "entities"
        )
    if len(value) > MAX_ENTITIES:
        raise _invalid(
            "VALID_DASHBOARD_ENTITIES",
            f"实体数量不能超过 {MAX_ENTITIES}",
            "entities",
        )
    seen: set[str] = set()
    normalized: list[dict] = []
    for index, entity in enumerate(value):
        if not isinstance(entity, dict):
            raise _invalid(
                "VALID_DASHBOARD_ENTITIES",
                "实体必须是对象",
                f"entities[{index}]",
            )
        key = entity.get("key")
        if not isinstance(key, str) or not _ENTITY_KEY_RE.match(key):
            raise _invalid(
                "VALID_DASHBOARD_ENTITIES",
                "实体 key 必须是小写字母开头的标识符",
                f"entities[{index}].key",
            )
        if key in seen:
            raise _invalid(
                "VALID_DASHBOARD_ENTITIES",
                "实体 key 不能重复",
                f"entities[{index}].key",
            )
        seen.add(key)
        selector = entity.get("selector")
        if not isinstance(selector, dict):
            raise _invalid(
                "VALID_DASHBOARD_ENTITIES",
                "实体 selector 必须是对象",
                f"entities[{index}].selector",
            )
        kind = selector.get("type")
        if kind not in ENTITY_TYPES:
            raise _invalid(
                "VALID_DASHBOARD_ENTITIES",
                "实体类型必须是 device、site、product、group 或 tag",
                f"entities[{index}].selector.type",
            )
        if kind == "tag":
            tag_key = selector.get("key")
            if not isinstance(tag_key, str) or not tag_key.strip():
                raise _invalid(
                    "VALID_DASHBOARD_ENTITIES",
                    "tag 实体需要 key",
                    f"entities[{index}].selector.key",
                )
        elif not _is_int(selector.get("id")):
            raise _invalid(
                "VALID_DASHBOARD_ENTITIES",
                "该实体类型需要整数 id",
                f"entities[{index}].selector.id",
            )
        name = entity.get("name")
        if name is not None and (
            not isinstance(name, str) or len(name) > 128
        ):
            raise _invalid(
                "VALID_DASHBOARD_ENTITIES",
                "实体名称不能超过 128 字",
                f"entities[{index}].name",
            )
        normalized.append(
            {
                "key": key,
                "name": (name or key)[:128],
                "selector": selector,
            }
        )
    return normalized


def _check_document_size(document: dict) -> None:
    try:
        encoded = json.dumps(
            document,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise _invalid(
            "VALID_DASHBOARD", "看板文档必须是 JSON", "document"
        ) from exc
    if len(encoded.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise _invalid(
            "VALID_DASHBOARD_SIZE",
            f"看板文档不能超过 {MAX_DOCUMENT_BYTES} 字节",
            "document",
        )


def validate_dashboard_payload(
    payload: Any, *, partial: bool = False
) -> dict:
    """Validate a create/update body and return normalized field updates.

    ``partial=True`` matches PUT semantics: only supplied fields are checked
    and replaced, so an editor can save a name without resending widgets.
    """
    if not isinstance(payload, dict):
        raise _invalid("VALID_DASHBOARD", "请求体必须是对象", "body")

    updates: dict[str, Any] = {}
    if not partial or "code" in payload:
        updates["code"] = _validate_code(payload.get("code"))
    if not partial or "name" in payload:
        updates["name"] = _validate_name(payload.get("name"))
    if not partial or "description" in payload:
        updates["description"] = _validate_description(
            payload.get("description", "")
        )
    if not partial or "layout" in payload:
        updates["layout"] = _validate_layout(payload.get("layout", {}))
    if not partial or "widgets" in payload:
        updates["widgets"] = _validate_widgets(payload.get("widgets", []))
    if not partial or "variables" in payload:
        updates["variables"] = _validate_variables(payload.get("variables", []))
    if not partial or "entities" in payload:
        updates["entities"] = _validate_entities(payload.get("entities", []))
    if not partial or "is_template" in payload:
        updates["is_template"] = _validate_is_template(
            payload.get("is_template", False)
        )

    if not partial:
        _check_document_size(
            {key: updates[key] for key in _DOCUMENT_FIELDS}
        )
    return updates


def _dashboard_or_error(
    db: Session, tenant_id: int, dashboard_id: int
) -> Dashboard:
    dashboard = db.get(Dashboard, dashboard_id)
    if dashboard is None:
        raise AppError(
            "NOT_FOUND_DASHBOARD", "看板不存在", status_code=404
        )
    if dashboard.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return dashboard


def _code_exists(
    db: Session, tenant_id: int, code: str, *, exclude_id: int | None = None
) -> bool:
    query = select(Dashboard.id).where(
        Dashboard.tenant_id == tenant_id, Dashboard.code == code
    )
    if exclude_id is not None:
        query = query.where(Dashboard.id != exclude_id)
    return db.scalar(query.limit(1)) is not None


def list_dashboards(
    db: Session,
    tenant_id: int,
    *,
    q: str | None = None,
    template: bool | None = None,
    page: int = 1,
    limit: int = LIST_DEFAULT,
) -> tuple[list[Dashboard], int]:
    query = select(Dashboard).where(Dashboard.tenant_id == tenant_id)
    if template is not None:
        query = query.where(Dashboard.is_template.is_(template))
    if q:
        pattern = f"%{q}%"
        query = query.where(
            or_(
                Dashboard.name.ilike(pattern),
                Dashboard.code.ilike(pattern),
            )
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Dashboard.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def get_dashboard(
    db: Session, tenant_id: int, dashboard_id: int
) -> Dashboard:
    return _dashboard_or_error(db, tenant_id, dashboard_id)


def create_dashboard(
    db: Session,
    tenant_id: int,
    payload: dict,
    created_by: int | None,
    *,
    commit: bool = True,
) -> Dashboard:
    normalized = validate_dashboard_payload(payload)
    if _code_exists(db, tenant_id, normalized["code"]):
        raise AppError(
            "CONFLICT_DASHBOARD_CODE", "看板编码已存在", status_code=409
        )
    quota_service.lock_tenant(db, tenant_id)
    quota_service.ensure_limit(db, tenant_id, "max_dashboards")
    dashboard = Dashboard(
        tenant_id=tenant_id,
        created_by=created_by,
        version=1,
        is_public=False,
        **normalized,
    )
    db.add(dashboard)
    # Callers that install several entities in one transaction pass
    # ``commit=False`` and commit the whole group themselves.
    if commit:
        db.commit()
    return dashboard


def update_dashboard(
    db: Session, tenant_id: int, dashboard_id: int, payload: dict
) -> Dashboard:
    dashboard = _dashboard_or_error(db, tenant_id, dashboard_id)
    if not isinstance(payload, dict):
        raise _invalid("VALID_DASHBOARD", "请求体必须是对象", "body")

    version = payload.get("version")
    if not _is_int(version):
        raise _invalid(
            "VALID_DASHBOARD_VERSION", "更新必须携带 version", "version"
        )
    if version != dashboard.version:
        raise AppError(
            "DASHBOARD_VERSION_CONFLICT",
            "看板已被其他人修改; 请刷新后重试",
            status_code=409,
            details={"version": dashboard.version},
        )

    updates = validate_dashboard_payload(payload, partial=True)
    updates.pop("version", None)
    if "code" in updates and updates["code"] != dashboard.code:
        if _code_exists(
            db,
            tenant_id,
            updates["code"],
            exclude_id=dashboard.id,
        ):
            raise AppError(
                "CONFLICT_DASHBOARD_CODE",
                "看板编码已存在",
                status_code=409,
            )

    if any(key in updates for key in _DOCUMENT_FIELDS):
        _check_document_size(
            {
                "layout": updates.get("layout", dashboard.layout),
                "widgets": updates.get("widgets", dashboard.widgets),
                "variables": updates.get(
                    "variables", dashboard.variables
                ),
                "entities": updates.get("entities", dashboard.entities),
            }
        )

    for key, value in updates.items():
        setattr(dashboard, key, value)
    dashboard.version += 1
    db.commit()
    return dashboard


def delete_dashboard(
    db: Session, tenant_id: int, dashboard_id: int
) -> None:
    dashboard = _dashboard_or_error(db, tenant_id, dashboard_id)
    db.delete(dashboard)
    db.commit()


def _unique_copy_code(db: Session, tenant_id: int, code: str) -> str:
    candidate = f"{code}-copy"
    if not _code_exists(db, tenant_id, candidate):
        return candidate
    counter = 2
    while _code_exists(db, tenant_id, f"{code}-copy-{counter}"):
        counter += 1
    return f"{code}-copy-{counter}"


def duplicate_dashboard(
    db: Session, tenant_id: int, dashboard_id: int, created_by: int | None
) -> Dashboard:
    source = _dashboard_or_error(db, tenant_id, dashboard_id)
    quota_service.lock_tenant(db, tenant_id)
    quota_service.ensure_limit(db, tenant_id, "max_dashboards")
    copy = Dashboard(
        tenant_id=tenant_id,
        code=_unique_copy_code(db, tenant_id, source.code),
        name=f"{source.name} 副本",
        description=source.description,
        layout=source.layout,
        widgets=source.widgets,
        variables=source.variables,
        entities=source.entities,
        version=1,
        is_public=False,
        is_template=False,
        public_token=None,
        created_by=created_by,
    )
    db.add(copy)
    db.commit()
    return copy


def share_dashboard(
    db: Session, tenant_id: int, dashboard_id: int
) -> tuple[str, str]:
    dashboard = _dashboard_or_error(db, tenant_id, dashboard_id)
    token = secrets.token_urlsafe(32)
    dashboard.public_token = token
    dashboard.is_public = True
    db.commit()
    return token, f"/share/dashboards/{token}"


def revoke_share(
    db: Session, tenant_id: int, dashboard_id: int
) -> Dashboard:
    dashboard = _dashboard_or_error(db, tenant_id, dashboard_id)
    dashboard.is_public = False
    dashboard.public_token = None
    db.commit()
    return dashboard


def export_document(dashboard: Dashboard) -> dict:
    return {
        "format_version": 1,
        "code": dashboard.code,
        "name": dashboard.name,
        "description": dashboard.description,
        "layout": dashboard.layout,
        "widgets": dashboard.widgets,
        "variables": dashboard.variables,
        "version": dashboard.version,
    }


def import_dashboard(
    db: Session, tenant_id: int, payload: Any, created_by: int | None
) -> Dashboard:
    if (
        not isinstance(payload, dict)
        or payload.get("format_version") != 1
    ):
        raise _invalid(
            "VALID_DASHBOARD_FORMAT",
            "不支持的导入文件格式",
            "format_version",
        )
    normalized = validate_dashboard_payload(payload)
    if _code_exists(db, tenant_id, normalized["code"]):
        raise AppError(
            "CONFLICT_DASHBOARD_CODE", "看板编码已存在", status_code=409
        )
    quota_service.lock_tenant(db, tenant_id)
    quota_service.ensure_limit(db, tenant_id, "max_dashboards")
    dashboard = Dashboard(
        tenant_id=tenant_id,
        created_by=created_by,
        version=1,
        is_public=False,
        **normalized,
    )
    db.add(dashboard)
    db.commit()
    return dashboard


# ---------------------------------------------------------------------------
# Public share reads
# ---------------------------------------------------------------------------


def public_dashboard(db: Session, token: str) -> Dashboard:
    dashboard = db.scalar(
        select(Dashboard).where(
            Dashboard.public_token == token,
            Dashboard.is_public.is_(True),
        )
    )
    if dashboard is None:
        raise AppError(
            "NOT_FOUND_DASHBOARD", "分享不存在或已失效", status_code=404
        )
    return dashboard


def _selector_device_ids(
    db: Session, tenant_id: int, selector: dict
) -> list[int]:
    kind = selector.get("type")
    query = select(Device.id).where(Device.tenant_id == tenant_id)
    if kind == "device":
        query = query.where(Device.id == int(selector["id"]))
    elif kind == "site":
        query = query.where(Device.site_id == int(selector["id"]))
    elif kind == "product":
        query = query.where(Device.product_id == int(selector["id"]))
    elif kind == "group":
        query = query.where(
            Device.id.in_(
                select(DeviceGroupMember.device_id).where(
                    DeviceGroupMember.group_id == int(selector["id"])
                )
            )
        )
    elif kind == "tag":
        tag_query = select(DeviceTag.device_id).where(
            DeviceTag.tenant_id == tenant_id,
            DeviceTag.key == str(selector["key"]),
        )
        value = selector.get("value")
        if value is not None:
            tag_query = tag_query.where(DeviceTag.value == str(value))
        query = query.where(Device.id.in_(tag_query))
    else:
        return []
    return list(db.scalars(query.order_by(Device.id).limit(500)).all())


def resolve_entities(db: Session, dashboard: Dashboard) -> list[dict]:
    resolved: list[dict] = []
    for entity in dashboard.entities or []:
        if not isinstance(entity, dict):
            continue
        selector = entity.get("selector")
        if not isinstance(selector, dict):
            continue
        resolved.append(
            {
                "key": entity.get("key"),
                "name": entity.get("name") or entity.get("key"),
                "selector": selector,
                "device_ids": _selector_device_ids(
                    db, dashboard.tenant_id, selector
                ),
            }
        )
    return resolved


def allowed_device_ids(
    dashboard: Dashboard, db: Session | None = None
) -> set[int]:
    """Collect device ids that the shared document may read.

    Only integer ``device_id`` values and integer ``device_ids`` entries
    inside widgets, plus ``default`` of ``type == "device"`` variables, are
    trusted. Entity aliases resolve against the tenant's devices when ``db``
    is supplied.
    """
    ids: set[int] = set()

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "device_id" and _is_int(value):
                    ids.add(value)
                elif key == "device_ids" and isinstance(value, list):
                    for item in value:
                        if _is_int(item):
                            ids.add(item)
                elif isinstance(value, (dict, list)):
                    visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(dashboard.widgets or [])
    for variable in dashboard.variables or []:
        if isinstance(variable, dict) and variable.get("type") == "device":
            default = variable.get("default")
            if _is_int(default):
                ids.add(default)
    if db is not None:
        for entity in resolve_entities(db, dashboard):
            ids.update(entity["device_ids"])
    return ids


def ensure_allowed_device(
    db: Session, dashboard: Dashboard, device_id: int
) -> Device:
    if device_id not in allowed_device_ids(dashboard, db):
        raise AppError(
            "PERM_DENIED", "设备不在看板授权范围内", status_code=403
        )
    device = db.get(Device, device_id)
    if device is None or device.tenant_id != dashboard.tenant_id:
        raise AppError(
            "PERM_DENIED", "设备不在看板授权范围内", status_code=403
        )
    return device


def allowed_asset_ids(dashboard: Dashboard) -> set[int]:
    """Collect asset ids that the shared document may read.

    The scan uses the same trust rule as ``allowed_device_ids``: only integer
    ``asset_id`` values inside widgets are considered.
    """
    ids: set[int] = set()

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "asset_id" and _is_int(value):
                    ids.add(value)
                elif isinstance(value, (dict, list)):
                    visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(dashboard.widgets or [])
    return ids


def public_asset_attributes(
    db: Session, dashboard: Dashboard, asset_id: int
) -> list[dict]:
    if asset_id not in allowed_asset_ids(dashboard):
        raise AppError(
            "PERM_DENIED", "资产不在看板授权范围内", status_code=403
        )
    asset = db.get(Asset, asset_id)
    if asset is None or asset.tenant_id != dashboard.tenant_id:
        raise AppError(
            "PERM_DENIED", "资产不在看板授权范围内", status_code=403
        )
    allowed_devices = allowed_device_ids(dashboard, db)
    items = attribute_service.list_for_asset(db, dashboard.tenant_id, asset)
    return [
        item
        for item in items
        if item["device_id"] is None or item["device_id"] in allowed_devices
    ]


def public_series(
    db: Session,
    dashboard: Dashboard,
    device_id: int,
    point_code: str,
    start: Any,
    end: Any,
    *,
    limit: int = 2000,
    resolution: str = "auto",
    agg: str = "avg",
) -> tuple[list[dict], str]:
    ensure_allowed_device(db, dashboard, device_id)
    return telemetry_service.get_series(
        db,
        device_id,
        dashboard.tenant_id,
        point_code,
        start,
        end,
        limit,
        resolution=resolution,
        agg=agg,
    )


def public_latest(
    db: Session, dashboard: Dashboard, device_id: int
) -> list[dict]:
    ensure_allowed_device(db, dashboard, device_id)
    return telemetry_service.get_latest(
        db, device_id, dashboard.tenant_id
    )


def public_alarms(
    db: Session,
    dashboard: Dashboard,
    *,
    status: str | None = "active",
    limit: int = 5,
) -> list[Alarm]:
    allowed = allowed_device_ids(dashboard, db)
    if not allowed:
        return []
    query = select(Alarm).where(
        Alarm.tenant_id == dashboard.tenant_id,
        Alarm.device_id.in_(allowed),
    )
    if status:
        query = query.where(Alarm.status == status)
    return list(
        db.scalars(
            query.order_by(
                Alarm.last_triggered_at.desc(), Alarm.id.desc()
            ).limit(limit)
        ).all()
    )
