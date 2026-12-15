from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.json_safety import NonFiniteJSONError, reject_non_finite
from induhub.core.mqtt_topics import device_topic
from induhub.modules.device.models import Device
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.shadow.models import DeviceShadow
from induhub.modules.tenant.models import Tenant


@dataclass
class ShadowState:
    reported: dict
    desired: dict
    delta: dict
    version: int
    updated_at: datetime


def _validate_patch(patch: dict) -> None:
    if not isinstance(patch, dict):
        raise AppError("VALID_SHADOW_PATCH", "影子补丁必须是对象", status_code=422)
    try:
        reject_non_finite(patch)
    except NonFiniteJSONError:
        raise AppError(
            "VALID_SHADOW_PATCH",
            "影子补丁不能包含 NaN 或 Infinity",
            status_code=422,
        ) from None


def merge_patch(target: dict, patch: dict) -> dict:
    """Apply a JSON Merge Patch (RFC 7396) to ``target``.

    ``None`` removes a key, nested objects merge recursively, every other
    value (arrays included) replaces the current value.
    """
    _validate_patch(patch)
    result = dict(target or {})
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, dict):
            current = result.get(key)
            result[key] = merge_patch(
                current if isinstance(current, dict) else {}, value
            )
        else:
            result[key] = value
    return result


def compute_delta(desired: dict, reported: dict) -> dict:
    """Return desired keys the device has not reported (or reported differently)."""
    desired = desired or {}
    reported = reported or {}
    return {
        key: value
        for key, value in desired.items()
        if key not in reported or reported[key] != value
    }


def _lock_device(db: Session, device: Device) -> Device:
    """Serialize shadow writes on the device row (no-op on SQLite)."""
    return db.execute(
        select(Device)
        .where(Device.id == device.id, Device.tenant_id == device.tenant_id)
        .with_for_update()
    ).scalar_one()


def _tenant_code(db: Session, tenant_id: int) -> str:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise AppError("NOT_FOUND_TENANT", "租户不存在", status_code=404)
    return tenant.code


def _ensure_shadow(db: Session, device: Device) -> DeviceShadow:
    shadow = db.scalar(
        select(DeviceShadow).where(
            DeviceShadow.device_id == device.id,
            DeviceShadow.tenant_id == device.tenant_id,
        )
    )
    if shadow is None:
        shadow = DeviceShadow(
            tenant_id=device.tenant_id,
            device_id=device.id,
            reported={},
            desired={},
            version=0,
            updated_at=datetime.now(UTC),
        )
        db.add(shadow)
        db.flush()
    return shadow


def _state(shadow: DeviceShadow) -> ShadowState:
    reported = dict(shadow.reported or {})
    desired = dict(shadow.desired or {})
    return ShadowState(
        reported=reported,
        desired=desired,
        delta=compute_delta(desired, reported),
        version=shadow.version,
        updated_at=shadow.updated_at,
    )


def _enqueue(
    db: Session,
    device: Device,
    tenant_code: str,
    suffix: str,
    payload: dict[str, Any],
    *,
    retain: bool,
) -> None:
    db.add(
        MqttOutbox(
            tenant_id=device.tenant_id,
            topic=device_topic(tenant_code, device.code, suffix),
            payload=payload,
            qos=1,
            retain=retain,
        )
    )


def get_shadow(db: Session, device: Device) -> ShadowState:
    """Return the device shadow, creating a version 0 row when absent.

    The device row lock serializes first-read creation with writes.
    """
    device = _lock_device(db, device)
    shadow = _ensure_shadow(db, device)
    db.commit()
    return _state(shadow)


def patch_desired(db: Session, device: Device, patch: dict) -> ShadowState:
    """Merge ``patch`` into desired, bump the version and enqueue MQTT rows."""
    _validate_patch(patch)
    device = _lock_device(db, device)
    shadow = _ensure_shadow(db, device)
    shadow.desired = merge_patch(shadow.desired or {}, patch)
    shadow.version = (shadow.version or 0) + 1
    shadow.updated_at = datetime.now(UTC)

    delta = compute_delta(shadow.desired, shadow.reported)
    tenant_code = _tenant_code(db, device.tenant_id)
    _enqueue(
        db,
        device,
        tenant_code,
        "shadow/desired",
        {"desired": shadow.desired, "version": shadow.version},
        retain=True,
    )
    if delta:
        _enqueue(
            db,
            device,
            tenant_code,
            "shadow/delta",
            {"delta": delta, "version": shadow.version},
            retain=False,
        )
    db.commit()
    return _state(shadow)


def update_reported(db: Session, device: Device, patch: dict) -> ShadowState:
    """Merge ``patch`` into reported and enqueue the remaining delta, if any."""
    _validate_patch(patch)
    device = _lock_device(db, device)
    shadow = _ensure_shadow(db, device)
    shadow.reported = merge_patch(shadow.reported or {}, patch)
    shadow.version = (shadow.version or 0) + 1
    shadow.updated_at = datetime.now(UTC)

    delta = compute_delta(shadow.desired, shadow.reported)
    if delta:
        _enqueue(
            db,
            device,
            _tenant_code(db, device.tenant_id),
            "shadow/delta",
            {"delta": delta, "version": shadow.version},
            retain=False,
        )
    db.commit()
    state = _state(shadow)
    try:
        from induhub.modules.rules.hooks import on_shadow

        on_shadow(db, device, state.reported, state.desired, state.delta)
    except Exception:
        db.rollback()
    return state
