from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.mqtt_topics import device_topic
from induhub.modules.audit.service import record_audit
from induhub.modules.command.models import DeviceCommand
from induhub.modules.device.models import Device
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.tenant.models import Tenant

ACTIVE_STATUSES = ("pending", "sent")


def _as_db_datetime(db: Session, value: datetime) -> datetime:
    """SQLite stores and compares naive timestamps; treat them as UTC."""
    if db.get_bind().dialect.name == "sqlite":
        return value.replace(tzinfo=None)
    return value


def _retry_command(
    db: Session,
    command: DeviceCommand,
    device_code: str,
    tenant_code: str,
    now: datetime,
) -> bool:
    """Reset one expired command and enqueue a fresh command outbox row.

    The transition is a compare-and-swap on the observed ``retries`` value, so
    exactly one worker can retry a command for any ``command_max_retries``.
    State, outbox row and audit event are committed together by ``record_audit``.

    A retry row left behind by a late success is harmless: ``publish_outbox``
    skips command rows whose command is no longer ``pending`` and marks them
    published without contacting the broker. Unpublished rows from the
    previous attempt are explicitly marked published with
    ``last_error="superseded"`` so only the fresh retry row is eligible.
    """
    # Capture state before the core UPDATE: it runs with
    # synchronize_session=False and leaves the in-session object unchanged.
    # Sessions use expire_on_commit=False, so these are the observed values.
    before = {"status": command.status, "retries": command.retries}
    new_expiry = now + timedelta(seconds=settings.command_timeout_seconds)
    result = db.execute(
        update(DeviceCommand)
        .where(
            DeviceCommand.id == command.id,
            DeviceCommand.status.in_(ACTIVE_STATUSES),
            DeviceCommand.retries == before["retries"],
            DeviceCommand.retries < settings.command_max_retries,
        )
        .values(
            retries=DeviceCommand.retries + 1,
            status="pending",
            expires_at=_as_db_datetime(db, new_expiry),
            responded_at=None,
            error=None,
        )
        .execution_options(synchronize_session=False)
    )
    if not result.rowcount:
        return False

    # Any earlier, unpublished publish for this command is now stale: the
    # retry carries a fresh deadline and must be the one the broker sees.
    # Marking the old rows published makes ``publish_outbox`` skip them.
    db.execute(
        update(MqttOutbox)
        .where(
            MqttOutbox.reference_type == "command",
            MqttOutbox.reference_id == command.id,
            MqttOutbox.published_at.is_(None),
        )
        .values(
            published_at=_as_db_datetime(db, now),
            last_error="superseded",
        )
        .execution_options(synchronize_session=False)
    )

    db.add(
        MqttOutbox(
            tenant_id=command.tenant_id,
            topic=device_topic(tenant_code, device_code, "command"),
            payload={
                "command_id": command.command_id,
                "service": command.service,
                "params": command.params,
                "expires_at": new_expiry.isoformat(),
            },
            qos=1,
            retain=False,
            reference_type="command",
            reference_id=command.id,
        )
    )
    record_audit(
        db,
        tenant_id=command.tenant_id,
        user_id=command.requested_by,
        action="COMMAND_RETRY",
        object_type="command",
        object_id=command.command_id,
        before=before,
        after={
            "status": "pending",
            "retries": before["retries"] + 1,
            "expires_at": new_expiry.isoformat(),
        },
    )
    return True


def _timeout_command(db: Session, command: DeviceCommand, now: datetime) -> bool:
    """Mark one expired command terminal as timed out (win-once CAS)."""
    # Capture state before the core UPDATE: it runs with
    # synchronize_session=False and leaves the in-session object unchanged.
    before = {"status": command.status, "retries": command.retries}
    result = db.execute(
        update(DeviceCommand)
        .where(
            DeviceCommand.id == command.id,
            DeviceCommand.status.in_(ACTIVE_STATUSES),
            DeviceCommand.retries == before["retries"],
            DeviceCommand.retries >= settings.command_max_retries,
        )
        .values(
            status="timeout",
            responded_at=_as_db_datetime(db, now),
            error="timeout",
        )
        .execution_options(synchronize_session=False)
    )
    if not result.rowcount:
        return False

    record_audit(
        db,
        tenant_id=command.tenant_id,
        user_id=command.requested_by,
        action="COMMAND_TIMEOUT",
        object_type="command",
        object_id=command.command_id,
        before=before,
        after={"status": "timeout", "retries": before["retries"]},
    )
    return True


def expire_commands(db: Session) -> int:
    """Retry or time out pending/sent commands whose expiry has passed.

    Returns the number of commands transitioned. Repeated calls are safe:
    a retried command gets a future expiry, and a timed-out command is
    terminal, so neither is selected again.
    """
    now = datetime.now(UTC)
    cutoff = _as_db_datetime(db, now)

    query = (
        select(DeviceCommand, Device.code, Tenant.code)
        .join(Device, Device.id == DeviceCommand.device_id)
        .join(Tenant, Tenant.id == DeviceCommand.tenant_id)
        .where(
            DeviceCommand.status.in_(ACTIVE_STATUSES),
            DeviceCommand.expires_at <= cutoff,
        )
        .order_by(DeviceCommand.id)
    )
    if db.get_bind().dialect.name != "sqlite":
        # Let concurrent workers skip rows another worker already locked.
        query = query.with_for_update(skip_locked=True, of=DeviceCommand)

    rows = db.execute(query).all()

    affected = 0
    for command, device_code, tenant_code in rows:
        if command.retries < settings.command_max_retries:
            changed = _retry_command(db, command, device_code, tenant_code, now)
        else:
            changed = _timeout_command(db, command, now)
        if changed:
            affected += 1
            db.refresh(command)
            # pending->pending retries are internal noise; only terminal
            # timeout transitions are surfaced to command rules.
            if command.status != "pending":
                device = db.get(Device, command.device_id)
                if device is not None:
                    from induhub.modules.command.service import run_command_hook

                    run_command_hook(db, device, command, command.status)

    # Release any row locks held by the initial scan.
    db.commit()
    return affected
