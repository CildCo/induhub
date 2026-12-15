"""Maintenance window scope resolution shared by alarms and writes."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.modules.device.group_models import DeviceGroupMember
from induhub.modules.device.models import Device
from induhub.modules.rules.models import MaintenanceWindow

SCOPE_TYPES = {"tenant", "device", "group", "site", "product"}
WRITE_POLICIES = {"allow", "block", "approval"}


def _query_dt(db: Session, value: datetime) -> datetime:
    if db.get_bind().dialect.name == "sqlite":
        return value.replace(tzinfo=None)
    return value


def resolve_device(
    db: Session, tenant_id: int, device_code: str | None
) -> Device | None:
    code = (device_code or "").strip()
    if not code:
        return None
    return db.scalar(
        select(Device).where(
            Device.tenant_id == tenant_id, Device.code == code
        )
    )


def _in_group(db: Session, group_id: int, device_id: int) -> bool:
    return (
        db.scalar(
            select(DeviceGroupMember.id).where(
                DeviceGroupMember.group_id == group_id,
                DeviceGroupMember.device_id == device_id,
            )
        )
        is not None
    )


def window_matches(
    db: Session, window: MaintenanceWindow, device: Device | None
) -> bool:
    scope = window.scope_type or "tenant"
    if scope == "tenant":
        return True
    if device is None or window.scope_id is None:
        return False
    if scope == "device":
        return device.id == window.scope_id
    if scope == "site":
        return device.site_id == window.scope_id
    if scope == "product":
        return device.product_id == window.scope_id
    if scope == "group":
        return _in_group(db, window.scope_id, device.id)
    return False


def active_windows(
    db: Session,
    tenant_id: int,
    now: datetime,
    device: Device | None = None,
) -> list[MaintenanceWindow]:
    query_now = _query_dt(db, now)
    rows = db.scalars(
        select(MaintenanceWindow)
        .where(
            MaintenanceWindow.tenant_id == tenant_id,
            MaintenanceWindow.enabled.is_(True),
            MaintenanceWindow.starts_at <= query_now,
            MaintenanceWindow.ends_at >= query_now,
        )
        .order_by(MaintenanceWindow.ends_at.desc())
    ).all()
    return [row for row in rows if window_matches(db, row, device)]


def write_policy(
    db: Session,
    tenant_id: int,
    device: Device | None,
    now: datetime,
) -> tuple[str, MaintenanceWindow | None]:
    """Return the strongest write policy among active windows."""
    policy = "allow"
    chosen: MaintenanceWindow | None = None
    for window in active_windows(db, tenant_id, now, device):
        candidate = window.write_policy or "allow"
        if candidate == "block":
            return "block", window
        if candidate == "approval":
            policy = "approval"
            chosen = chosen or window
    return policy, chosen
