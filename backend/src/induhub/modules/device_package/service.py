"""Tenant-scoped device-package manifests and installation."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.scope import tenant_object_or_error
from induhub.core.thing_model import validate_thing_model
from induhub.modules.dashboard import service as dashboard_service
from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.models import Device
from induhub.modules.device_package.models import DevicePackage
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product, ThingModelVersion
from induhub.modules.quota import service as quota_service
from induhub.modules.rules import service as rules_service
from induhub.modules.rules.models import Rule
from induhub.modules.site.models import Site

LIST_DEFAULT = 20
LIST_MAX = 200

MAX_DEVICES = 50
MAX_POINTS = 100
MAX_RULES = 20
MAX_CODE_CHARS = 64
MAX_NAME_CHARS = 128
MAX_DESCRIPTION_CHARS = 512
MAX_SITE_CODE_CHARS = 64
MAX_POINT_DATA_TYPE_CHARS = 16
MAX_UNIT_CHARS = 32

_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

_MANIFEST_KEYS = {"product", "devices", "points", "dashboard", "rules"}
_PRODUCT_KEYS = {"code", "name", "thing_model"}
_DEVICE_KEYS = {"code", "name", "site_code"}
_POINT_KEYS = {"code", "name", "data_type", "unit"}
_DASHBOARD_KEYS = {
    "code",
    "name",
    "description",
    "layout",
    "widgets",
    "variables",
    "entities",
    "is_template",
}


def _invalid(code: str, message: str, field: str, **extra: Any) -> AppError:
    return AppError(
        code,
        message,
        status_code=422,
        details={"field": field, **extra},
    )


def _manifest_fail(field: str, reason: str) -> None:
    raise _invalid(
        "VALID_DEVICE_PACKAGE_MANIFEST",
        f"设备包清单校验失败: {reason}",
        field,
    )


def _mapping(value: Any, field: str) -> dict:
    if not isinstance(value, dict):
        _manifest_fail(field, "必须是对象")
    return value


def _reject_unknown(mapping: dict, allowed: set[str], prefix: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        field = f"{prefix}.{unknown[0]}" if prefix else unknown[0]
        _manifest_fail(field, "未知字段")


def _code(value: Any, field: str) -> str:
    if (
        not isinstance(value, str)
        or _CODE_RE.match(value) is None
    ):
        _manifest_fail(
            field, "编码必须为 1-64 位字母、数字、下划线、点或短横线"
        )
    return value


def _text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= max_length:
        _manifest_fail(field, f"长度必须在 1-{max_length} 之间")
    return value


def _validate_product(value: Any) -> dict:
    product = _mapping(value, "product")
    _reject_unknown(product, _PRODUCT_KEYS, "product")
    code = _code(product.get("code"), "product.code")
    name = _text(product.get("name"), "product.name", MAX_NAME_CHARS)

    thing_model = product.get("thing_model")
    if thing_model is None or thing_model == {"properties": []}:
        # The documented default stays literal even when an already-normalized
        # package is re-validated during installation.
        normalized_model: dict = {"properties": []}
    else:
        if not isinstance(thing_model, dict):
            _manifest_fail("product.thing_model", "必须是对象")
        try:
            normalized_model = validate_thing_model(thing_model)
        except AppError as exc:
            _manifest_fail(
                "product.thing_model", exc.message
            )
    return {"code": code, "name": name, "thing_model": normalized_model}


def _validate_devices(value: Any) -> list[dict]:
    if not isinstance(value, list):
        _manifest_fail("devices", "必须是数组")
    if len(value) > MAX_DEVICES:
        _manifest_fail(
            "devices", f"设备数量不能超过 {MAX_DEVICES}"
        )
    devices: list[dict] = []
    seen: set[str] = set()
    for index, raw in enumerate(value):
        prefix = f"devices[{index}]"
        device = _mapping(raw, prefix)
        _reject_unknown(device, _DEVICE_KEYS, prefix)
        code = _code(device.get("code"), f"{prefix}.code")
        if code in seen:
            _manifest_fail(f"{prefix}.code", "设备编码不能重复")
        seen.add(code)
        name = _text(device.get("name"), f"{prefix}.name", MAX_NAME_CHARS)
        site_code = device.get("site_code")
        if site_code is not None:
            site_code = _text(
                site_code, f"{prefix}.site_code", MAX_SITE_CODE_CHARS
            )
        devices.append({"code": code, "name": name, "site_code": site_code})
    return devices


def _validate_points(value: Any) -> list[dict]:
    if not isinstance(value, list):
        _manifest_fail("points", "必须是数组")
    if len(value) > MAX_POINTS:
        _manifest_fail(
            "points", f"测点数量不能超过 {MAX_POINTS}"
        )
    points: list[dict] = []
    seen: set[str] = set()
    for index, raw in enumerate(value):
        prefix = f"points[{index}]"
        point = _mapping(raw, prefix)
        _reject_unknown(point, _POINT_KEYS, prefix)
        code = point.get("code")
        if not isinstance(code, str) or not 1 <= len(code) <= MAX_CODE_CHARS:
            _manifest_fail(
                f"{prefix}.code",
                f"测点编码长度必须在 1-{MAX_CODE_CHARS} 之间",
            )
        if code in seen:
            _manifest_fail(f"{prefix}.code", "测点编码不能重复")
        seen.add(code)
        name = _text(point.get("name"), f"{prefix}.name", MAX_NAME_CHARS)
        data_type = point.get("data_type", "number")
        if (
            not isinstance(data_type, str)
            or not 1 <= len(data_type) <= MAX_POINT_DATA_TYPE_CHARS
        ):
            _manifest_fail(
                f"{prefix}.data_type",
                f"数据类型长度必须在 1-{MAX_POINT_DATA_TYPE_CHARS} 之间",
            )
        unit = point.get("unit")
        if unit is not None:
            if not isinstance(unit, str) or len(unit) > MAX_UNIT_CHARS:
                _manifest_fail(
                    f"{prefix}.unit",
                    f"单位不能超过 {MAX_UNIT_CHARS} 个字符",
                )
            unit = unit or None
        points.append(
            {
                "code": code,
                "name": name,
                "data_type": data_type,
                "unit": unit,
            }
        )
    return points


def _validate_dashboard(value: Any) -> dict | None:
    if value is None:
        return None
    dashboard = _mapping(value, "dashboard")
    _reject_unknown(dashboard, _DASHBOARD_KEYS, "dashboard")
    payload = dict(dashboard)
    payload.setdefault("layout", {})
    payload.setdefault("widgets", [])
    payload.setdefault("variables", [])
    try:
        return dashboard_service.validate_dashboard_payload(payload)
    except AppError as exc:
        field = exc.details.get("field", "dashboard")
        raise AppError(
            exc.code,
            exc.message,
            status_code=422,
            details={**exc.details, "field": f"dashboard.{field}"},
        ) from None


def _validate_rules(value: Any) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        _manifest_fail("rules", "必须是数组")
    if len(value) > MAX_RULES:
        _manifest_fail("rules", f"规则数量不能超过 {MAX_RULES}")
    rules: list[dict] = []
    seen: set[str] = set()
    for index, raw in enumerate(value):
        prefix = f"rules[{index}]"
        rule = _mapping(raw, prefix)
        name = rule.get("name")
        if isinstance(name, str):
            if name in seen:
                _manifest_fail(f"{prefix}.name", "规则名称不能重复")
            seen.add(name)
        try:
            normalized = rules_service.validate_rule_payload(rule)
        except AppError as exc:
            field = exc.details.get("field", prefix)
            raise AppError(
                exc.code,
                exc.message,
                status_code=422,
                details={**exc.details, "field": f"{prefix}.{field}"},
            ) from None
        rules.append(normalized)
    return rules


def validate_manifest(manifest: Any) -> dict:
    """Validate a package manifest and return a normalized copy.

    Unknown keys are rejected at every level so a typo cannot silently drop
    part of the intended installation. All errors are 422 with a ``field``.
    """
    payload = _mapping(manifest, "manifest")
    _reject_unknown(payload, _MANIFEST_KEYS, "")
    if "product" not in payload:
        _manifest_fail("product", "缺少 product")
    product = _validate_product(payload["product"])
    devices = _validate_devices(payload.get("devices", []))
    points = _validate_points(payload.get("points", []))
    dashboard = _validate_dashboard(payload.get("dashboard"))
    rules = _validate_rules(payload.get("rules", []))
    return {
        "product": product,
        "devices": devices,
        "points": points,
        "dashboard": dashboard,
        "rules": rules,
    }


def _package_summary(package: DevicePackage) -> dict:
    manifest = package.manifest or {}
    devices = manifest.get("devices") or []
    points = manifest.get("points") or []
    rules = manifest.get("rules") or []
    return {
        "id": package.id,
        "code": package.code,
        "name": package.name,
        "description": package.description,
        "device_count": len(devices),
        "point_count": len(points),
        "has_dashboard": manifest.get("dashboard") is not None,
        "rule_count": len(rules),
        "created_at": package.created_at,
    }


def serialize_package(package: DevicePackage) -> dict:
    return {
        **_package_summary(package),
        "manifest": package.manifest or {},
        "created_by": package.created_by,
    }


def _package_or_error(
    db: Session, tenant_id: int, package_id: int
) -> DevicePackage:
    return tenant_object_or_error(
        db,
        DevicePackage,
        package_id,
        tenant_id,
        "NOT_FOUND_DEVICE_PACKAGE",
        "设备包不存在",
    )


def list_packages(
    db: Session, tenant_id: int, *, page: int = 1, limit: int = LIST_DEFAULT
) -> tuple[list[dict], int]:
    query = select(DevicePackage).where(
        DevicePackage.tenant_id == tenant_id
    )
    total = (
        db.scalar(select(func.count()).select_from(query.subquery())) or 0
    )
    rows = db.scalars(
        query.order_by(DevicePackage.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return [_package_summary(row) for row in rows], int(total)


def get_package(
    db: Session, tenant_id: int, package_id: int
) -> DevicePackage:
    return _package_or_error(db, tenant_id, package_id)


def _validate_package_code(value: Any) -> str:
    if not isinstance(value, str) or _CODE_RE.match(value) is None:
        raise _invalid(
            "VALID_DEVICE_PACKAGE_CODE",
            "编码必须为 1-64 位字母、数字、下划线、点或短横线",
            "code",
        )
    return value


def _validate_package_name(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= MAX_NAME_CHARS
    ):
        raise _invalid(
            "VALID_DEVICE_PACKAGE_NAME",
            f"名称长度必须在 1-{MAX_NAME_CHARS} 之间",
            "name",
        )
    return value


def _validate_package_description(value: Any) -> str:
    if value is None:
        return ""
    if (
        not isinstance(value, str)
        or len(value) > MAX_DESCRIPTION_CHARS
    ):
        raise _invalid(
            "VALID_DEVICE_PACKAGE_DESCRIPTION",
            f"描述不能超过 {MAX_DESCRIPTION_CHARS} 个字符",
            "description",
        )
    return value


def create_package(
    db: Session,
    tenant_id: int,
    payload: dict,
    created_by: int | None,
) -> DevicePackage:
    if not isinstance(payload, dict):
        raise _invalid(
            "VALID_DEVICE_PACKAGE_MANIFEST", "请求体必须是对象", "body"
        )
    code = _validate_package_code(payload.get("code"))
    name = _validate_package_name(payload.get("name"))
    description = _validate_package_description(
        payload.get("description", "")
    )
    manifest = validate_manifest(payload.get("manifest"))

    if (
        db.scalar(
            select(DevicePackage.id).where(
                DevicePackage.tenant_id == tenant_id,
                DevicePackage.code == code,
            )
        )
        is not None
    ):
        raise AppError(
            "CONFLICT_DEVICE_PACKAGE_CODE",
            "设备包编码已存在",
            status_code=409,
        )

    package = DevicePackage(
        tenant_id=tenant_id,
        code=code,
        name=name,
        description=description,
        manifest=manifest,
        created_by=created_by,
    )
    db.add(package)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DEVICE_PACKAGE_CODE",
            "设备包编码已存在",
            status_code=409,
        ) from None
    return package


def delete_package(db: Session, tenant_id: int, package_id: int) -> None:
    package = _package_or_error(db, tenant_id, package_id)
    # Deleting a package never touches the entities it installed.
    db.delete(package)
    db.commit()


def _coded_error(
    error_type: str, identifier: dict, exc: AppError
) -> dict:
    return {
        "type": error_type,
        **identifier,
        "error": exc.message,
        "error_code": exc.code,
    }


def install_package(
    db: Session,
    package: DevicePackage,
    *,
    site_id: int | None,
    actor_id: int | None,
) -> dict:
    """Install a package into the tenant's existing device ledger.

    One transaction and one tenant advisory lock cover the quota decision and
    every write. Each product/device/point/dashboard/rule creation runs in its
    own SAVEPOINT so a single item failure is reported without discarding the
    items that already succeeded.
    """
    tenant_id = package.tenant_id
    manifest = validate_manifest(package.manifest or {})
    author_id = (
        package.created_by
        if package.created_by is not None
        else actor_id
    )

    if site_id is not None:
        tenant_object_or_error(
            db,
            Site,
            site_id,
            tenant_id,
            "NOT_FOUND_SITE",
            "站点不存在",
        )

    product_spec = manifest["product"]
    device_specs = manifest["devices"]
    point_specs = manifest["points"]
    dashboard_spec = manifest.get("dashboard")
    rule_specs = manifest.get("rules") or []

    product = db.scalar(
        select(Product).where(
            Product.tenant_id == tenant_id,
            Product.code == product_spec["code"],
        )
    )
    device_codes = [spec["code"] for spec in device_specs]
    existing_devices = {
        device.code: device
        for device in db.scalars(
            select(Device).where(
                Device.tenant_id == tenant_id,
                Device.code.in_(device_codes),
            )
        ).all()
    }

    site_codes = {
        spec["site_code"]
        for spec in device_specs
        if site_id is None and spec.get("site_code")
    }
    sites = {
        site.code: site
        for site in db.scalars(
            select(Site).where(
                Site.tenant_id == tenant_id,
                Site.code.in_(site_codes),
            )
        ).all()
    }

    new_device_specs = [
        spec
        for spec in device_specs
        if spec["code"] not in existing_devices
    ]

    dashboard_exists = False
    if dashboard_spec is not None:
        dashboard_exists = (
            db.scalar(
                select(Dashboard.id).where(
                    Dashboard.tenant_id == tenant_id,
                    Dashboard.code == dashboard_spec["code"],
                )
            )
            is not None
        )

    existing_rule_names = set(
        db.scalars(
            select(Rule.name).where(
                Rule.tenant_id == tenant_id,
                Rule.name.in_([spec["name"] for spec in rule_specs]),
            )
        ).all()
    )

    # Reject the whole install before the first write when a quota cannot fit
    # the new rows. The lock stays held until the final commit.
    quota_service.lock_tenant(db, tenant_id)
    quota_service.ensure_capacity(
        db, tenant_id, "max_devices", len(new_device_specs)
    )
    quota_service.ensure_capacity(
        db,
        tenant_id,
        "max_dashboards",
        1 if dashboard_spec is not None and not dashboard_exists else 0,
    )

    skipped: list[dict] = []
    errors: list[dict] = []
    device_ids: list[int] = []
    point_count = 0
    dashboard_id: int | None = None
    rule_ids: list[int] = []

    product_id: int | None = None
    if product is not None:
        product_id = product.id
        skipped.append(
            {
                "type": "product",
                "code": product_spec["code"],
                "reason": "exists",
            }
        )
    else:
        try:
            with db.begin_nested():
                product = Product(
                    tenant_id=tenant_id,
                    code=product_spec["code"],
                    name=product_spec["name"],
                    thing_model=product_spec["thing_model"],
                )
                db.add(product)
                db.flush()
                version = ThingModelVersion(
                    tenant_id=tenant_id,
                    product_id=product.id,
                    version=1,
                    model=product_spec["thing_model"],
                    status="published",
                    created_by=author_id,
                )
                db.add(version)
                db.flush()
                product.current_model_version_id = version.id
        except AppError as exc:
            errors.append(
                _coded_error(
                    "product", {"code": product_spec["code"]}, exc
                )
            )
            product = None
        except IntegrityError:
            product = db.scalar(
                select(Product).where(
                    Product.tenant_id == tenant_id,
                    Product.code == product_spec["code"],
                )
            )
            if product is None:
                errors.append(
                    {
                        "type": "product",
                        "code": product_spec["code"],
                        "error": "产品创建失败",
                    }
                )
            else:
                skipped.append(
                    {
                        "type": "product",
                        "code": product_spec["code"],
                        "reason": "exists",
                    }
                )
        else:
            product_id = product.id

    for spec in device_specs:
        code = spec["code"]
        if code in existing_devices:
            skipped.append(
                {"type": "device", "code": code, "reason": "exists"}
            )
            continue
        if product is None:
            errors.append(
                {"type": "device", "code": code, "error": "产品不存在"}
            )
            continue

        target_site_id = site_id
        if target_site_id is None and spec.get("site_code"):
            site = sites.get(spec["site_code"])
            if site is None:
                errors.append(
                    {
                        "type": "device",
                        "code": code,
                        "error": "站点不存在",
                    }
                )
                continue
            target_site_id = site.id

        device = Device(
            tenant_id=tenant_id,
            product_id=product.id,
            site_id=target_site_id,
            code=code,
            name=spec["name"],
            lifecycle_status=(
                "active" if product.auto_activate else "pre_registered"
            ),
            connectivity_status="offline",
        )
        try:
            with db.begin_nested():
                db.add(device)
                db.flush()
        except IntegrityError:
            errors.append(
                {"type": "device", "code": code, "error": "设备编码已存在"}
            )
            continue
        device_ids.append(device.id)

        existing_point_codes = set(
            db.scalars(
                select(Point.code).where(
                    Point.device_id == device.id
                )
            ).all()
        )
        for point_spec in point_specs:
            point_code = point_spec["code"]
            if point_code in existing_point_codes:
                skipped.append(
                    {
                        "type": "point",
                        "device_code": code,
                        "code": point_code,
                        "reason": "exists",
                    }
                )
                continue
            point = Point(
                tenant_id=tenant_id,
                device_id=device.id,
                code=point_code,
                name=point_spec["name"],
                data_type=point_spec["data_type"],
                unit=point_spec["unit"],
            )
            try:
                with db.begin_nested():
                    db.add(point)
                    db.flush()
            except IntegrityError:
                errors.append(
                    {
                        "type": "point",
                        "device_code": code,
                        "code": point_code,
                        "error": "测点编码已存在",
                    }
                )
            else:
                point_count += 1

    if dashboard_spec is not None:
        dashboard_code = dashboard_spec["code"]
        if dashboard_exists:
            skipped.append(
                {
                    "type": "dashboard",
                    "code": dashboard_code,
                    "reason": "exists",
                }
            )
        else:
            try:
                with db.begin_nested():
                    dashboard = dashboard_service.create_dashboard(
                        db,
                        tenant_id,
                        dashboard_spec,
                        author_id,
                        commit=False,
                    )
                    db.flush()
            except AppError as exc:
                errors.append(
                    _coded_error(
                        "dashboard", {"code": dashboard_code}, exc
                    )
                )
            except IntegrityError:
                errors.append(
                    {
                        "type": "dashboard",
                        "code": dashboard_code,
                        "error": "看板编码已存在",
                        "error_code": "CONFLICT_DASHBOARD_CODE",
                    }
                )
            else:
                dashboard_id = dashboard.id

    for rule_spec in rule_specs:
        rule_name = rule_spec["name"]
        if rule_name in existing_rule_names:
            skipped.append(
                {"type": "rule", "name": rule_name, "reason": "exists"}
            )
            continue
        try:
            with db.begin_nested():
                rule = rules_service.create_rule(
                    db,
                    tenant_id,
                    rule_spec,
                    author_id,
                    commit=False,
                )
                db.flush()
        except AppError as exc:
            errors.append(
                _coded_error("rule", {"name": rule_name}, exc)
            )
        except IntegrityError:
            errors.append(
                {
                    "type": "rule",
                    "name": rule_name,
                    "error": "规则创建失败",
                }
            )
        else:
            rule_ids.append(rule.id)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DEVICE_PACKAGE_INSTALL",
            "设备包安装冲突",
            status_code=409,
        ) from None

    return {
        "created": {
            "product_id": product_id,
            "device_ids": device_ids,
            "point_count": point_count,
            "dashboard_id": dashboard_id,
            "rule_ids": rule_ids,
        },
        "skipped": skipped,
        "errors": errors,
    }
