import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import (
    apply_device_scope,
    scoped_asset,
    scoped_device_or_error,
    scoped_site,
    tenant_object_or_error,
)
from induhub.modules.asset import attribute_service
from induhub.modules.command.models import DeviceCommand
from induhub.modules.device import lifecycle, service
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.group_models import DeviceGroup, DeviceGroupMember
from induhub.modules.device.models import Device, DeviceCredential
from induhub.modules.device.schemas import (
    CommissioningOut,
    CredentialIn,
    CredentialOut,
    DeviceImportIn,
    DeviceIn,
    DeviceOut,
    DeviceTimelineOut,
    DeviceUpdate,
    ImportBatchOut,
    TimelineItem,
)
from induhub.modules.device.tag_models import DeviceTag
from induhub.modules.event.models import DeviceEvent
from induhub.modules.ota.models import OtaJob, OtaTarget
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.quota import service as quota_service
from induhub.modules.rules.models import (
    Alarm,
    AlarmEvent,
    NotificationChannel,
    NotificationDelivery,
    RuleExecution,
)
from induhub.modules.shadow.models import DeviceShadow
from induhub.modules.site.models import Asset, Site
from induhub.modules.telemetry.models import Reading

router = APIRouter(prefix="/devices", tags=["device"])

# Each data-flow source contributes at most this many newest rows before the
# merged timeline is sorted and capped at the caller's ``limit``.
TIMELINE_SOURCE_LIMIT = 20
TIMELINE_DETAIL_LIMIT = 300


def _tenant_level(permission: str):
    """Require a tenant-wide principal for operations spanning many devices."""
    dependency = require_tenant_permission(permission)

    def require(
        principal: Principal = Depends(dependency),
    ) -> Principal:
        scope = principal.scope
        if scope is not None and any(
            value is not None
            for value in (
                scope.site_ids,
                scope.asset_ids,
                scope.device_ids,
                scope.group_ids,
            )
        ):
            raise AppError(
                "PERM_DENIED", "设备导入需要租户级权限", status_code=403
            )
        return principal

    return require


_REQUIRE_IMPORT = _tenant_level("device.device.write")


def _device_or_error(db: Session, device_id: int, principal: Principal) -> Device:
    return scoped_device_or_error(db, device_id, principal.tenant_id, principal.scope)


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; the timeline is always UTC-aware."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _truncate(text: str, limit: int = TIMELINE_DETAIL_LIMIT) -> str:
    return text if len(text) <= limit else text[:limit]


def _reading_value(row: Reading) -> str:
    if row.value_double is not None:
        return f"{row.value_double:g}"
    if row.value_text is not None:
        return row.value_text
    return "—"


def _timeline_entry(
    at: datetime | None,
    kind: str,
    title: str,
    detail: str,
    status: str,
) -> dict | None:
    at = _as_utc(at)
    if at is None:
        return None
    return {
        "time": at,
        "kind": kind,
        "title": title,
        "detail": detail,
        "status": status,
    }


def _collect_timeline(db: Session, device: Device) -> list[dict]:
    """Read the newest rows of every data-flow source for one device.

    Each source is capped independently so one chatty feed cannot crowd out
    the others before the merged list is sorted and trimmed to ``limit``.
    """
    entries: list[dict] = []
    tenant_id = device.tenant_id

    readings = db.execute(
        select(Reading, Point.code)
        .outerjoin(Point, Point.id == Reading.point_id)
        .where(
            Reading.tenant_id == tenant_id,
            Reading.device_id == device.id,
        )
        .order_by(Reading.time.desc())
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for row, point_code in readings:
        code = point_code or f"#{row.point_id}"
        status = "ok" if row.quality == 0 else f"quality:{row.quality}"
        at = _as_utc(row.time)
        entry = _timeline_entry(
            row.time,
            "telemetry",
            f"{code} = {_reading_value(row)}",
            at.isoformat() if at else "",
            status,
        )
        if entry is not None:
            entries.append(entry)

    events = db.scalars(
        select(DeviceEvent)
        .where(
            DeviceEvent.tenant_id == tenant_id,
            DeviceEvent.device_id == device.id,
        )
        .order_by(DeviceEvent.device_ts.desc(), DeviceEvent.id.desc())
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for event in events:
        params = json.dumps(event.params or {}, ensure_ascii=False)
        entry = _timeline_entry(
            event.device_ts,
            "event",
            f"{event.event_key} ({event.level})",
            _truncate(params),
            event.level,
        )
        if entry is not None:
            entries.append(entry)

    shadow = db.scalars(
        select(DeviceShadow).where(
            DeviceShadow.tenant_id == tenant_id,
            DeviceShadow.device_id == device.id,
        )
    ).first()
    if shadow is not None:
        entry = _timeline_entry(
            shadow.updated_at,
            "shadow",
            "影子更新",
            f"版本 v{shadow.version}",
            "ok",
        )
        if entry is not None:
            entries.append(entry)

    commands = db.scalars(
        select(DeviceCommand)
        .where(
            DeviceCommand.tenant_id == tenant_id,
            DeviceCommand.device_id == device.id,
        )
        .order_by(DeviceCommand.requested_at.desc(), DeviceCommand.id.desc())
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for command in commands:
        detail = command.status if not command.error else f"{command.status}: {command.error}"
        entry = _timeline_entry(
            command.requested_at,
            "command",
            f"命令 {command.service}",
            detail,
            command.status,
        )
        if entry is not None:
            entries.append(entry)

    alarms = db.scalars(
        select(Alarm)
        .where(
            Alarm.tenant_id == tenant_id,
            Alarm.device_id == device.id,
        )
        .order_by(Alarm.last_triggered_at.desc(), Alarm.id.desc())
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for alarm in alarms:
        entry = _timeline_entry(
            alarm.last_triggered_at,
            "alarm",
            alarm.message,
            f"{alarm.severity}/{alarm.status}",
            alarm.status,
        )
        if entry is not None:
            entries.append(entry)

    executions = db.scalars(
        select(RuleExecution)
        .where(
            RuleExecution.tenant_id == tenant_id,
            RuleExecution.device_id == device.id,
        )
        .order_by(RuleExecution.created_at.desc(), RuleExecution.id.desc())
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for execution in executions:
        status = "error" if execution.error else ("matched" if execution.matched else "no_match")
        entry = _timeline_entry(
            execution.created_at,
            "rule",
            "规则求值",
            execution.error or status,
            status,
        )
        if entry is not None:
            entries.append(entry)

    deliveries = db.execute(
        select(NotificationDelivery, NotificationChannel.name)
        .join(Alarm, Alarm.id == NotificationDelivery.alarm_id)
        .outerjoin(
            NotificationChannel,
            NotificationChannel.id == NotificationDelivery.channel_id,
        )
        .where(
            NotificationDelivery.tenant_id == tenant_id,
            Alarm.tenant_id == tenant_id,
            Alarm.device_id == device.id,
        )
        .order_by(
            NotificationDelivery.created_at.desc(),
            NotificationDelivery.id.desc(),
        )
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for delivery, channel_name in deliveries:
        channel = channel_name or f"#{delivery.channel_id}"
        detail = f"{delivery.status}, attempts {delivery.attempts}"
        if delivery.last_error:
            detail = f"{detail}: {delivery.last_error}"
        entry = _timeline_entry(
            delivery.created_at,
            "delivery",
            f"通知 {channel}",
            detail,
            delivery.status,
        )
        if entry is not None:
            entries.append(entry)

    targets = db.scalars(
        select(OtaTarget)
        .outerjoin(OtaJob, OtaJob.id == OtaTarget.job_id)
        .where(
            OtaTarget.tenant_id == tenant_id,
            OtaTarget.device_id == device.id,
        )
        .order_by(OtaTarget.updated_at.desc())
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for target in targets:
        detail = f"{target.status} {target.progress}%"
        if target.error:
            detail = f"{detail}: {target.error}"
        entry = _timeline_entry(
            target.updated_at or target.reported_at,
            "ota",
            f"OTA 任务 #{target.job_id}",
            detail,
            target.status,
        )
        if entry is not None:
            entries.append(entry)

    certificates = db.scalars(
        select(DeviceCertificate)
        .where(
            DeviceCertificate.tenant_id == tenant_id,
            DeviceCertificate.device_id == device.id,
        )
        .order_by(DeviceCertificate.created_at.desc(), DeviceCertificate.id.desc())
        .limit(TIMELINE_SOURCE_LIMIT)
    ).all()
    for certificate in certificates:
        not_after = _as_utc(certificate.not_after)
        detail = certificate.status
        if not_after is not None:
            detail = f"{detail}, 有效期至 {not_after.isoformat()}"
        entry = _timeline_entry(
            certificate.created_at,
            "certificate",
            f"证书 {certificate.serial}",
            detail,
            certificate.status,
        )
        if entry is not None:
            entries.append(entry)

    return entries


@router.get("/{device_id}/timeline", response_model=DeviceTimelineOut)
def device_timeline(
    device_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    principal: Principal = Depends(require_tenant_permission("device.device.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    entries = _collect_timeline(db, device)
    entries.sort(key=lambda item: item["time"], reverse=True)
    return DeviceTimelineOut(items=[TimelineItem(**entry) for entry in entries[:limit]])


@router.get("")
def list_devices(
    group_id: int | None = Query(default=None),
    tag_key: str | None = Query(default=None),
    tag_value: str | None = Query(default=None),
    asset_id: int | None = Query(default=None),
    q: str | None = Query(default=None, max_length=128),
    product_id: int | None = Query(default=None),
    site_id: int | None = Query(default=None),
    lifecycle_status: str | None = Query(default=None),
    connectivity_status: str | None = Query(default=None),
    sort: str | None = Query(default=None),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=200),
    principal: Principal = Depends(require_tenant_permission("device.device.read")),
    db: Session = Depends(get_db),
):
    query = apply_device_scope(db.query(Device), principal.scope)
    if asset_id is not None:
        query = query.filter(Device.asset_id == asset_id)
    if product_id is not None:
        query = query.filter(Device.product_id == product_id)
    if site_id is not None:
        query = query.filter(Device.site_id == site_id)
    if lifecycle_status:
        query = query.filter(Device.lifecycle_status == lifecycle_status)
    if connectivity_status:
        query = query.filter(Device.connectivity_status == connectivity_status)
    if q and q.strip():
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(Device.code.ilike(term), Device.name.ilike(term))
        )
    if group_id is not None:
        group = tenant_object_or_error(
            db,
            DeviceGroup,
            group_id,
            principal.tenant_id,
            "NOT_FOUND_DEVICE_GROUP",
            "设备分组不存在",
        )
        query = query.filter(
            Device.id.in_(
                db.query(DeviceGroupMember.device_id).filter(DeviceGroupMember.group_id == group.id)
            )
        )
    if tag_key is not None or tag_value is not None:
        tag_query = db.query(DeviceTag.device_id)
        if tag_key is not None:
            tag_query = tag_query.filter(DeviceTag.key == tag_key)
        if tag_value is not None:
            tag_query = tag_query.filter(DeviceTag.value == tag_value)
        query = query.filter(Device.id.in_(tag_query))
    total = query.count()
    if sort in {"id", "-id", "code", "-code", "last_seen_at", "-last_seen_at"}:
        column = {
            "id": Device.id,
            "code": Device.code,
            "last_seen_at": Device.last_seen_at,
        }[sort.lstrip("-")]
        query = query.order_by(column.desc() if sort.startswith("-") else column)
    if page is not None or page_size is not None:
        current = page or 1
        size = page_size or 50
        query = query.offset((current - 1) * size).limit(size)
        meta = {"page": current, "page_size": size}
    else:
        meta = {"page": 1, "page_size": 0}
    items = [DeviceOut.model_validate(d).model_dump() for d in query.all()]
    return {"items": items, "total": total, **meta}


@router.post("", status_code=201)
def create_device(
    payload: DeviceIn,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    if (
        payload.code in service.RESERVED_DEVICE_CODES
        or payload.code == settings.mqtt_platform_username
    ):
        raise AppError("VALID_DEVICE_CODE_RESERVED", "设备编码为保留名称", status_code=422)
    product = tenant_object_or_error(
        db,
        Product,
        payload.product_id,
        principal.tenant_id,
        "NOT_FOUND_PRODUCT",
        "产品不存在",
    )
    if payload.site_id is not None:
        tenant_object_or_error(
            db, Site, payload.site_id, principal.tenant_id, "NOT_FOUND_SITE", "站点不存在"
        )
        if scoped_site(db, payload.site_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
    if payload.asset_id is not None:
        asset = tenant_object_or_error(
            db, Asset, payload.asset_id, principal.tenant_id, "NOT_FOUND_ASSET", "资产不存在"
        )
        if payload.site_id is not None and asset.site_id != payload.site_id:
            raise AppError("VALID_DEVICE_ASSET_SITE", "设备资产必须属于所选站点", status_code=422)
        if scoped_asset(db, payload.asset_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
    scope = principal.scope
    restricted = (
        scope.site_ids is not None or scope.asset_ids is not None or scope.device_ids is not None
    )
    if restricted and payload.site_id is None and payload.asset_id is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    if (
        db.query(Device)
        .filter(Device.tenant_id == principal.tenant_id, Device.code == payload.code)
        .first()
    ):
        raise AppError("CONFLICT_DEVICE_CODE", "设备编码已存在", status_code=409)
    quota_service.lock_tenant(db, principal.tenant_id)
    quota_service.ensure_limit(db, principal.tenant_id, "max_devices")
    device = Device(
        tenant_id=principal.tenant_id,
        **payload.model_dump(),
        lifecycle_status="active" if product.auto_activate else "pre_registered",
        connectivity_status="offline",
    )
    db.add(device)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError("CONFLICT_DEVICE_CODE", "设备编码已存在", status_code=409) from None
    return DeviceOut.model_validate(device)


@router.post("/import", response_model=ImportBatchOut)
def import_devices(
    payload: DeviceImportIn,
    principal: Principal = Depends(_REQUIRE_IMPORT),
    db: Session = Depends(get_db),
):
    return service.import_devices(db, principal.tenant_id, payload)


@router.get("/{device_id}")
def get_device(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.device.read")),
    db: Session = Depends(get_db),
):
    return DeviceOut.model_validate(_device_or_error(db, device_id, principal))


@router.get("/{device_id}/commissioning", response_model=CommissioningOut)
def device_commissioning(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.device.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    return service.commissioning_summary(db, device)


@router.put("/{device_id}")
def update_device(
    device_id: int,
    payload: DeviceUpdate,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    if device.lifecycle_status not in {"pre_registered", "active"}:
        raise AppError(
            "CONFLICT_DEVICE_STATE",
            "已禁用或已退役设备不可编辑",
            status_code=409,
            details={"current": device.lifecycle_status},
        )
    provided = payload.model_fields_set
    site_id = payload.site_id if "site_id" in provided else device.site_id
    asset_id = payload.asset_id if "asset_id" in provided else device.asset_id

    if "site_id" in provided and site_id is not None:
        tenant_object_or_error(
            db, Site, site_id, principal.tenant_id, "NOT_FOUND_SITE", "站点不存在"
        )
        if scoped_site(db, site_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
    if asset_id is not None:
        asset = tenant_object_or_error(
            db, Asset, asset_id, principal.tenant_id, "NOT_FOUND_ASSET", "资产不存在"
        )
        if site_id is not None and asset.site_id != site_id:
            raise AppError("VALID_DEVICE_ASSET_SITE", "设备资产必须属于所选站点", status_code=422)
        if "asset_id" in provided and scoped_asset(db, asset_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
    scope = principal.scope
    restricted = (
        scope.site_ids is not None or scope.asset_ids is not None or scope.device_ids is not None
    )
    placement_changed = "site_id" in provided or "asset_id" in provided
    if restricted and placement_changed and site_id is None and asset_id is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)

    if "name" in provided:
        if payload.name is None or not payload.name.strip():
            raise AppError("VALID_BAD_INPUT", "名称不能为空", status_code=422)
        device.name = payload.name
    if "site_id" in provided:
        device.site_id = payload.site_id
    if "asset_id" in provided:
        device.asset_id = payload.asset_id
    db.commit()
    db.refresh(device)
    return DeviceOut.model_validate(device)


@router.delete("/{device_id}")
def delete_device(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    if device.lifecycle_status != "pre_registered":
        raise AppError(
            "CONFLICT_DEVICE_STATE",
            "仅预注册设备可以删除",
            status_code=409,
            details={"current": device.lifecycle_status},
        )
    # Children first, then the device, in one transaction. Shadow and event
    # rows have non-cascading ``device_id`` foreign keys, so PostgreSQL would
    # reject the device delete unless they are removed here.
    db.query(DeviceShadow).filter(DeviceShadow.device_id == device.id).delete(
        synchronize_session=False
    )
    db.query(DeviceEvent).filter(DeviceEvent.device_id == device.id).delete(
        synchronize_session=False
    )
    db.query(DeviceCredential).filter(DeviceCredential.device_id == device.id).delete(
        synchronize_session=False
    )
    db.query(DeviceCertificate).filter(DeviceCertificate.device_id == device.id).delete(
        synchronize_session=False
    )
    db.query(Point).filter(Point.device_id == device.id).delete(synchronize_session=False)
    db.query(DeviceGroupMember).filter(DeviceGroupMember.device_id == device.id).delete(
        synchronize_session=False
    )
    db.query(DeviceTag).filter(DeviceTag.device_id == device.id).delete(synchronize_session=False)
    attribute_service.clear_for_device(db, device.tenant_id, device.id)
    # Rules/alarms store non-cascading device FKs. Remove alarm children first
    # so PostgreSQL can delete the alarm rows, then the executions.
    alarm_ids = [
        row[0]
        for row in db.query(Alarm.id)
        .filter(
            Alarm.tenant_id == device.tenant_id,
            Alarm.device_id == device.id,
        )
        .all()
    ]
    if alarm_ids:
        db.query(AlarmEvent).filter(
            AlarmEvent.tenant_id == device.tenant_id,
            AlarmEvent.alarm_id.in_(alarm_ids),
        ).delete(synchronize_session=False)
        db.query(NotificationDelivery).filter(
            NotificationDelivery.tenant_id == device.tenant_id,
            NotificationDelivery.alarm_id.in_(alarm_ids),
        ).delete(synchronize_session=False)
        db.query(Alarm).filter(
            Alarm.tenant_id == device.tenant_id,
            Alarm.device_id == device.id,
        ).delete(synchronize_session=False)
    db.query(RuleExecution).filter(
        RuleExecution.tenant_id == device.tenant_id,
        RuleExecution.device_id == device.id,
    ).delete(synchronize_session=False)
    # Defensive: active devices cannot be deleted today, and only active
    # devices are OTA targets, but stale rows must never block the delete.
    db.query(OtaTarget).filter(OtaTarget.device_id == device.id).delete(synchronize_session=False)
    db.delete(device)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError("CONFLICT_DEVICE_IN_USE", "设备仍被引用无法删除", status_code=409) from None
    return {"deleted": True}


@router.post("/{device_id}/activate")
def activate_device(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    lifecycle.transition(device, "activate")
    db.commit()
    db.refresh(device)
    return DeviceOut.model_validate(device)


@router.post("/{device_id}/disable")
def disable_device(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    lifecycle.transition(device, "disable")
    db.commit()
    db.refresh(device)
    return DeviceOut.model_validate(device)


@router.post("/{device_id}/retire")
def retire_device(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    lifecycle.transition(device, "retire")
    db.commit()
    db.refresh(device)
    return DeviceOut.model_validate(device)


@router.post("/{device_id}/credentials", status_code=201)
def create_credential(
    device_id: int,
    payload: CredentialIn | None = None,
    principal: Principal = Depends(require_tenant_permission("device.credential.write")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    body = payload or CredentialIn()
    credential, secret = service.issue_credential(
        db, device_id, name=body.name, expires_at=body.expires_at
    )
    return {"credential_id": credential.id, "secret": secret}


@router.get("/{device_id}/credentials")
def list_credentials(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.credential.write")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    credentials = (
        db.query(DeviceCredential)
        .filter(DeviceCredential.device_id == device_id)
        .order_by(DeviceCredential.id)
        .all()
    )
    return {
        "items": [
            CredentialOut.model_validate(credential).model_dump() for credential in credentials
        ]
    }


@router.post("/{device_id}/credentials/{credential_id}/revoke")
def revoke_credential(
    device_id: int,
    credential_id: int,
    principal: Principal = Depends(require_tenant_permission("device.credential.write")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    service.revoke_credential(db, device_id, credential_id)
    return {"revoked": True}
