"""Point-level write interlocks."""

# ruff: noqa: RUF001 — Chinese messages use fullwidth punctuation.

from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.device.models import Device
from induhub.modules.driver.models import DriverInstance, DriverTag, DriverTagInterlock
from induhub.modules.rules.windows import resolve_device
from induhub.modules.telemetry import service as telemetry_service

OPERATORS = {"gt", "gte", "lt", "lte", "eq", "ne"}
ACTIONS = {"block", "approval"}


def _bad(message: str, **details) -> AppError:
    return AppError("VALID_INTERLOCK", message, status_code=422, details=details)


def _validate(
    instance: DriverInstance,
    source_point_code: str,
    operator: str,
    threshold: float,
    action: str,
) -> None:
    if not source_point_code.strip():
        raise _bad("联锁源点位不能为空", field="source_point_code")
    if operator not in OPERATORS:
        raise _bad("联锁运算符不合法", field="operator")
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
        raise _bad("联锁阈值必须是数字", field="threshold")
    if not math.isfinite(float(threshold)):
        raise _bad("联锁阈值必须是有限数字", field="threshold")
    if action not in ACTIONS:
        raise _bad("联锁动作必须是 block 或 approval", field="action")


def list_for_tag(db: Session, tag: DriverTag) -> list[DriverTagInterlock]:
    return list(
        db.scalars(
            select(DriverTagInterlock)
            .where(DriverTagInterlock.tag_id == tag.id)
            .order_by(DriverTagInterlock.id)
        ).all()
    )


def create(
    db: Session,
    instance: DriverInstance,
    tag: DriverTag,
    *,
    source_point_code: str,
    operator: str,
    threshold: float,
    action: str,
    message: str,
    enabled: bool,
    source_device_code: str | None = None,
) -> DriverTagInterlock:
    _validate(instance, source_point_code, operator, threshold, action)
    source_code = (source_device_code or "").strip() or None
    if source_code and resolve_device(
        db, instance.tenant_id, source_code
    ) is None:
        raise _bad("联锁源设备不存在", field="source_device_code")
    item = DriverTagInterlock(
        tenant_id=tag.tenant_id,
        tag_id=tag.id,
        source_device_code=source_code,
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


def update(
    db: Session,
    interlock: DriverTagInterlock,
    **changes,
) -> DriverTagInterlock:
    for key, value in changes.items():
        if value is not None:
            setattr(interlock, key, value)
    if interlock.action not in ACTIONS:
        raise _bad("联锁动作必须是 block 或 approval", field="action")
    if interlock.operator not in OPERATORS:
        raise _bad("联锁运算符不合法", field="operator")
    if not math.isfinite(float(interlock.threshold)):
        raise _bad("联锁阈值必须是有限数字", field="threshold")
    db.commit()
    db.refresh(interlock)
    return interlock


def delete(db: Session, interlock: DriverTagInterlock) -> None:
    db.delete(interlock)
    db.commit()


def _number(value) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def _matches(value: float, operator: str, threshold: float) -> bool:
    if operator == "gt":
        return value > threshold
    if operator == "gte":
        return value >= threshold
    if operator == "lt":
        return value < threshold
    if operator == "lte":
        return value <= threshold
    if operator == "eq":
        return value == threshold
    return value != threshold


def evaluate(
    db: Session, instance: DriverInstance, tag: DriverTag, now: datetime
) -> tuple[str | None, str | None]:
    """Return ``(block_message, approval_message)`` for the current readings."""
    rows = [
        row
        for row in list_for_tag(db, tag)
        if row.enabled
    ]
    if not rows:
        return None, None
    device = resolve_device(db, instance.tenant_id, instance.device_code)
    if device is None:
        return "无法解析联锁设备，写入已阻断", None
    cache: dict[int, dict] = {}

    def latest_for(source: Device | None):
        if source is None:
            return {}
        if source.id not in cache:
            cache[source.id] = {
                str(item.get("point_code")): item
                for item in telemetry_service.get_latest(
                    db, source.id, instance.tenant_id
                )
            }
        return cache[source.id]

    block: str | None = None
    approval: str | None = None
    for row in rows:
        source_device = device
        if row.source_device_code:
            source_device = resolve_device(
                db, instance.tenant_id, row.source_device_code
            )
        item = latest_for(source_device).get(row.source_point_code)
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
