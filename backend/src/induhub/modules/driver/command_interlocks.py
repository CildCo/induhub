# ruff: noqa: RUF001 — Chinese messages use fullwidth punctuation.
"""Device command interlocks evaluated against latest telemetry."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.device.models import Device
from induhub.modules.driver.interlocks import OPERATORS, _matches, _number
from induhub.modules.driver.models import DeviceCommandInterlock
from induhub.modules.telemetry import service as telemetry_service

ACTIONS = {"block", "approval"}


def _bad(message: str, **details) -> AppError:
    return AppError("VALID_COMMAND_INTERLOCK", message, status_code=422, details=details)


def list_for_device(db: Session, device: Device) -> list[DeviceCommandInterlock]:
    return list(
        db.scalars(
            select(DeviceCommandInterlock)
            .where(DeviceCommandInterlock.device_id == device.id)
            .order_by(DeviceCommandInterlock.id)
        ).all()
    )


def create(
    db: Session,
    device: Device,
    *,
    service: str,
    source_point_code: str,
    operator: str,
    threshold: float,
    action: str,
    message: str,
    enabled: bool,
) -> DeviceCommandInterlock:
    if not source_point_code.strip():
        raise _bad("联锁源点位不能为空", field="source_point_code")
    if operator not in OPERATORS:
        raise _bad("联锁运算符不合法", field="operator")
    if not math.isfinite(float(threshold)):
        raise _bad("联锁阈值必须是有限数字", field="threshold")
    if action not in ACTIONS:
        raise _bad("联锁动作必须是 block 或 approval", field="action")
    item = DeviceCommandInterlock(
        tenant_id=device.tenant_id,
        device_id=device.id,
        service=(service or "*").strip() or "*",
        source_point_code=source_point_code.strip(),
        operator=operator,
        threshold=float(threshold),
        action=action,
        message=(message or "").strip()[:256],
        enabled=enabled,
        created_at=datetime.now(UTC),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def delete(db: Session, item: DeviceCommandInterlock) -> None:
    db.delete(item)
    db.commit()


def evaluate(
    db: Session, device: Device, service: str, now: datetime
) -> tuple[str | None, str | None]:
    rows = [
        row
        for row in list_for_device(db, device)
        if row.enabled and row.service in {"*", service}
    ]
    if not rows:
        return None, None
    latest = {
        str(item.get("point_code")): item
        for item in telemetry_service.get_latest(
            db, device.id, device.tenant_id
        )
    }
    block: str | None = None
    approval: str | None = None
    for row in rows:
        item = latest.get(row.source_point_code)
        if item is None or item.get("stale"):
            message = row.message or (
                f"联锁源点位 {row.source_point_code} 无可用值"
            )
            if row.action == "block":
                return message, approval
            approval = approval or message
            continue
        value = _number(item.get("value"))
        if value is None:
            message = row.message or (
                f"联锁源点位 {row.source_point_code} 不是数字"
            )
            if row.action == "block":
                return message, approval
            approval = approval or message
            continue
        if not _matches(value, row.operator, row.threshold):
            continue
        message = row.message or (
            f"联锁条件触发：{row.source_point_code} "
            f"{row.operator} {row.threshold:g}"
        )
        if row.action == "block":
            block = block or message
        else:
            approval = approval or message
    return block, approval
