"""Device lifecycle state machine.

Lifecycle state is independent of connectivity: a transition never marks a
device online, and leaving ``active`` always returns connectivity to
``offline`` so a disabled or retired device cannot appear reachable.
"""

from induhub.core.errors import AppError
from induhub.modules.device.models import Device

TARGETS: dict[str, str] = {
    "activate": "active",
    "disable": "disabled",
    "retire": "retired",
}

ALLOWED_SOURCES: dict[str, frozenset[str]] = {
    "activate": frozenset({"pre_registered", "disabled", "active"}),
    "disable": frozenset({"active", "disabled"}),
    "retire": frozenset({"pre_registered", "active", "disabled", "retired"}),
}


def transition(device: Device, action: str) -> Device:
    """Apply ``action`` to ``device``, raising ``CONFLICT_DEVICE_STATE`` on
    a disallowed source state. Same-state actions are idempotent."""
    try:
        allowed = ALLOWED_SOURCES[action]
        target = TARGETS[action]
    except KeyError:
        raise ValueError(f"unknown lifecycle action: {action}") from None
    if device.lifecycle_status not in allowed:
        raise AppError(
            "CONFLICT_DEVICE_STATE",
            f"设备当前状态 {device.lifecycle_status} 不允许执行 {action}",
            status_code=409,
            details={"current": device.lifecycle_status, "action": action},
        )
    device.lifecycle_status = target
    if target != "active":
        device.connectivity_status = "offline"
    return device
