"""Point-level write requests with safety checks and readback results."""

# ruff: noqa: RUF001 — Chinese messages use fullwidth punctuation.

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.approval import service as approval_service
from induhub.modules.driver import interlocks, service
from induhub.modules.driver.models import Driver, DriverTag, DriverWrite
from induhub.modules.driver.schemas import WriteIn
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.rules import windows

WRITE_TOPIC = "iot.internal.write"
ACTIVE_STATUSES = {"pending", "sent"}
TERMINAL_STATUSES = {"verified", "failed", "unknown", "cancelled"}
WRITE_PROTOCOLS = {
    "modbus-tcp",
    "s7",
    "opcua",
    "ethernet-ip",
    "mitsubishi-modbus",
    "omron-modbus",
    "delta-modbus",
}
NUMERIC_TYPES = {
    "int16",
    "uint16",
    "int32",
    "uint32",
    "float32",
    "real",
    "word",
    "dword",
    "int",
}


def _bad(message: str, **details) -> AppError:
    return AppError("VALID_DRIVER_WRITE", message, status_code=422, details=details)


def _is_number(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _check_value(tag: DriverTag, value) -> None:
    dtype = (tag.data_type or "").strip().lower()
    if dtype == "bool":
        if not isinstance(value, bool):
            raise _bad("布尔点位只能写入 true 或 false", field="value")
    elif dtype in NUMERIC_TYPES:
        if not _is_number(value):
            raise _bad("数值点位必须写入有限数字", field="value")
    elif dtype == "string":
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise _bad("点位值类型不匹配", field="value")
    if tag.write_min is not None and _is_number(value) and value < tag.write_min:
        raise _bad(f"写入值低于下限 {tag.write_min}", field="value")
    if tag.write_max is not None and _is_number(value) and value > tag.write_max:
        raise _bad(f"写入值高于上限 {tag.write_max}", field="value")
    if tag.write_values is not None and value not in tag.write_values:
        raise _bad("写入值不在允许的枚举中", field="value")


def _tag_for_write(
    db: Session, instance_id: int, payload: WriteIn
) -> DriverTag:
    if payload.tag_id is None and not payload.point_code:
        raise _bad("需要 tag_id 或 point_code", field="tag_id")
    query = select(DriverTag).where(DriverTag.driver_instance_id == instance_id)
    if payload.tag_id is not None:
        query = query.where(DriverTag.id == payload.tag_id)
    else:
        query = query.where(DriverTag.point_code == payload.point_code)
    tag = db.scalar(query)
    if tag is None:
        raise AppError("NOT_FOUND_DRIVER_TAG", "标签不存在", status_code=404)
    return tag


def _expire_stale(db: Session, instance_id: int | None = None) -> None:
    now = datetime.now(UTC)
    query = update(DriverWrite).where(
        DriverWrite.status.in_(ACTIVE_STATUSES),
        DriverWrite.expires_at < now,
    )
    if instance_id is not None:
        query = query.where(DriverWrite.driver_instance_id == instance_id)
    db.execute(
        query.values(
            status="unknown",
            error="写入请求已过期",
            completed_at=now,
        )
    )


def create_write(
    db: Session,
    principal: Principal,
    instance_id: int,
    payload: WriteIn,
) -> DriverWrite:
    instance = service.get_instance(db, instance_id, principal)
    if instance.status != "running":
        raise _bad("采集器未运行，不能写入")
    if instance.write_locked:
        raise _bad("采集器已锁定写入")
    driver = db.get(Driver, instance.driver_id)
    protocol = driver.protocol.lower() if driver is not None else ""
    if instance.runtime == "python":
        if protocol not in WRITE_PROTOCOLS:
            raise _bad("当前协议不支持写入")
    elif protocol != "custom":
        raise _bad("写入仅支持 Python Collector 或自定义驱动")
    tag = _tag_for_write(db, instance.id, payload)
    if not tag.enabled:
        raise _bad("标签已停用", tag_id=tag.id)
    if tag.access not in {"readwrite", "write"}:
        raise _bad("标签未开放写入", tag_id=tag.id)
    if tag.write_confirm and not payload.confirm:
        raise _bad("该点位需要二次确认", field="confirm")
    _check_value(tag, payload.value)

    now = datetime.now(UTC)
    device = windows.resolve_device(db, instance.tenant_id, instance.device_code)
    policy, window = windows.write_policy(
        db, instance.tenant_id, device, now
    )
    if policy == "block":
        raise AppError(
            "WRITE_MAINTENANCE_BLOCKED",
            f"维护窗口禁止写入：{window.name if window else ''}".strip(),
            status_code=409,
        )
    blocked, approval_message = interlocks.evaluate(db, instance, tag, now)
    if blocked is not None:
        raise AppError(
            "WRITE_INTERLOCK_BLOCKED", blocked, status_code=409
        )
    requires_approval = (
        tag.requires_approval
        or approval_message is not None
        or policy == "approval"
    )
    if requires_approval and payload.approval_id is None:
        reason = approval_message or (
            f"维护窗口要求审批：{window.name}" if window else "该点位需要审批"
        )
        raise AppError(
            "APPROVAL_REQUIRED",
            "该写入需要审批",
            status_code=409,
            details={"reason": reason},
        )
    if payload.approval_id is not None:
        approval_service.validate_for_write(
            db,
            principal,
            payload.approval_id,
            instance_id=instance.id,
            tag_id=tag.id,
            value=payload.value,
            confirm=payload.confirm,
        )

    window_start = now - timedelta(seconds=60)
    recent = db.scalar(
        select(func.count(DriverWrite.id)).where(
            DriverWrite.driver_instance_id == instance.id,
            DriverWrite.requested_at >= window_start,
        )
    )
    if recent is not None and recent >= settings.driver_write_rate_limit:
        raise AppError(
            "DRIVER_WRITE_RATE_LIMIT",
            "写入频率超过限制，请稍后重试",
            status_code=429,
        )

    _expire_stale(db, instance.id)
    write = DriverWrite(
        write_id="wr_" + uuid4().hex,
        tenant_id=instance.tenant_id,
        driver_instance_id=instance.id,
        tag_id=tag.id,
        point_code=tag.point_code,
        address=tag.address,
        data_type=tag.data_type,
        value=payload.value,
        status="pending",
        confirm=payload.confirm,
        requested_by=principal.user_id,
        approval_id=payload.approval_id,
        requested_at=now,
        expires_at=now + timedelta(seconds=settings.driver_write_ttl_seconds),
    )
    db.add(write)
    db.flush()
    db.add(
        MqttOutbox(
            tenant_id=instance.tenant_id,
            topic=WRITE_TOPIC,
            payload={
                "write_id": write.write_id,
                "tenant_id": instance.tenant_id,
                "driver_instance_id": instance.id,
                "tag_id": tag.id,
                "point_code": tag.point_code,
                "address": tag.address,
                "data_type": tag.data_type,
                "value": payload.value,
                "expires_at": write.expires_at.isoformat(),
            },
            qos=1,
            reference_type="driver_write",
            reference_id=write.id,
        )
    )
    db.commit()
    db.refresh(write)
    return write


def list_writes(
    db: Session, principal: Principal, instance_id: int, limit: int = 50
) -> list[DriverWrite]:
    instance = service.get_instance(db, instance_id, principal)
    _expire_stale(db, instance.id)
    db.commit()
    return list(
        db.scalars(
            select(DriverWrite)
            .where(DriverWrite.driver_instance_id == instance.id)
            .order_by(DriverWrite.id.desc())
            .limit(max(1, min(limit, 200)))
        ).all()
    )


def cancel_write(
    db: Session, principal: Principal, instance_id: int, write_id: str
) -> DriverWrite:
    instance = service.get_instance(db, instance_id, principal)
    write = db.scalar(
        select(DriverWrite).where(
            DriverWrite.driver_instance_id == instance.id,
            DriverWrite.write_id == write_id,
        )
    )
    if write is None:
        raise AppError("NOT_FOUND_DRIVER_WRITE", "写入请求不存在", status_code=404)
    if write.status not in ACTIVE_STATUSES:
        raise _bad("当前写入状态不能取消")
    write.status = "cancelled"
    write.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(write)
    return write


def handle_result(db: Session, payload: dict) -> int:
    write_id = str(payload.get("write_id") or "").strip()
    status = str(payload.get("status") or "").strip()
    instance_id = payload.get("driver_instance_id")
    tenant_id = payload.get("tenant_id")
    if not write_id or status not in {"verified", "failed", "unknown"}:
        raise AppError(
            "INGEST_BAD_PAYLOAD", "写入结果字段不合法", status_code=422
        )
    write = db.scalar(
        select(DriverWrite).where(DriverWrite.write_id == write_id)
    )
    if write is None:
        raise AppError("NOT_FOUND_DRIVER_WRITE", "写入请求不存在", status_code=404)
    if instance_id != write.driver_instance_id or tenant_id != write.tenant_id:
        raise AppError("PERM_DENIED", "写入结果不属于该请求", status_code=403)
    if write.status in TERMINAL_STATUSES:
        return 0
    write.status = status
    write.readback = payload.get("readback")
    raw_error = str(payload.get("error") or "").strip()
    write.error = raw_error[:512] if raw_error else None
    write.completed_at = datetime.now(UTC)
    db.commit()
    return 1
