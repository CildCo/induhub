import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from induhub.core.config import settings
from induhub.ingest.mqtt import publish_outbox
from induhub.modules.audit.models import AuditEvent
from induhub.modules.command.models import DeviceCommand
from induhub.modules.command.service import create_command, handle_reply
from induhub.modules.command.worker import (
    _retry_command,
    _timeout_command,
    expire_commands,
)
from induhub.modules.device.models import (
    Device,
    DeviceCredential,
    hashed_secret,
    new_secret,
)
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.product.models import Product, ThingModelVersion
from induhub.modules.tenant.models import Tenant

MODEL = {
    "properties": [],
    "services": [
        {
            "key": "set_mode",
            "name": "设置模式",
            "input": [
                {
                    "key": "mode",
                    "name": "模式",
                    "type": "enum",
                    "values": ["auto", "manual"],
                }
            ],
            "output": [],
        }
    ],
}

PARAMS = {"mode": "auto"}


def _utc(value):
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _seed_device(db, *, tenant_code="default", device_code="DEV-1"):
    tenant = db.scalar(select(Tenant).where(Tenant.code == tenant_code))
    if tenant is None:
        tenant = Tenant(code=tenant_code, name=tenant_code)
        db.add(tenant)
        db.flush()
    product = Product(tenant_id=tenant.id, code=f"P-{device_code}", name="P")
    db.add(product)
    db.flush()
    version = ThingModelVersion(
        tenant_id=tenant.id,
        product_id=product.id,
        version=1,
        model=MODEL,
        status="published",
    )
    db.add(version)
    db.flush()
    product.current_model_version_id = version.id
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=device_code,
        name=device_code,
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    db.add(
        DeviceCredential(
            tenant_id=tenant.id,
            device_id=device.id,
            secret_hash=hashed_secret(new_secret()),
        )
    )
    db.commit()
    return device


def _make_command(db, *, status="pending", retries=0, expired=True):
    device = _seed_device(db)
    command = create_command(db, device, "set_mode", PARAMS, requested_by=42)
    command.status = status
    command.retries = retries
    if expired:
        command.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    else:
        command.expires_at = datetime.now(UTC) + timedelta(minutes=5)
    db.commit()
    return device, command


def _outbox(db):
    return list(db.scalars(select(MqttOutbox).order_by(MqttOutbox.id)))


def _audits(db, action):
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


@pytest.mark.parametrize("status", ["pending", "sent"])
def test_expired_command_retries_once_and_enqueues_outbox(db, status):
    device, command = _make_command(db, status=status)
    original_expiry = _utc(command.expires_at)

    assert expire_commands(db) == 1

    db.refresh(command)
    assert command.status == "pending"
    assert command.retries == 1
    assert command.error is None
    assert command.responded_at is None
    assert _utc(command.expires_at) > datetime.now(UTC)

    rows = _outbox(db)
    assert len(rows) == 2
    retry = rows[-1]
    assert retry.tenant_id == device.tenant_id
    assert retry.topic == f"iot/v1/{device.code}/command"
    assert retry.qos == 1
    assert retry.retain is False
    assert retry.reference_type == "command"
    assert retry.reference_id == command.id
    assert retry.payload == {
        "command_id": command.command_id,
        "service": "set_mode",
        "params": PARAMS,
        "expires_at": _utc(command.expires_at).isoformat(),
    }
    assert retry.payload["expires_at"] != original_expiry.isoformat()

    audits = _audits(db, "COMMAND_RETRY")
    assert len(audits) == 1
    audit = audits[0]
    assert audit.tenant_id == device.tenant_id
    assert audit.user_id == command.requested_by == 42
    assert audit.object_type == "command"
    assert audit.object_id == command.command_id
    assert audit.before == {"status": status, "retries": 0}
    assert audit.after["status"] == "pending"
    assert audit.after["retries"] == 1


def test_second_expiry_without_retries_left_times_out(db):
    device, command = _make_command(db, retries=settings.command_max_retries)

    assert expire_commands(db) == 1

    db.refresh(command)
    assert command.status == "timeout"
    assert command.error == "timeout"
    assert command.retries == settings.command_max_retries
    assert command.responded_at is not None
    assert _utc(command.responded_at) <= datetime.now(UTC)

    # No retry outbox row for a timed-out command.
    assert len(_outbox(db)) == 1

    audits = _audits(db, "COMMAND_TIMEOUT")
    assert len(audits) == 1
    assert audits[0].tenant_id == device.tenant_id
    assert audits[0].user_id == command.requested_by
    assert audits[0].object_type == "command"
    assert audits[0].object_id == command.command_id
    assert audits[0].before == {
        "status": "pending",
        "retries": settings.command_max_retries,
    }
    assert audits[0].after == {
        "status": "timeout",
        "retries": settings.command_max_retries,
    }


@pytest.mark.parametrize("status", ["success", "failed", "timeout", "cancelled"])
def test_terminal_and_cancelled_commands_are_untouched(db, status):
    _, command = _make_command(db, status=status)

    assert expire_commands(db) == 0

    db.refresh(command)
    assert command.status == status
    assert command.retries == 0
    assert command.error is None
    assert command.responded_at is None
    assert len(_outbox(db)) == 1
    assert _audits(db, "COMMAND_RETRY") == []
    assert _audits(db, "COMMAND_TIMEOUT") == []


def test_command_with_future_expiry_is_untouched(db):
    _, command = _make_command(db, expired=False)

    assert expire_commands(db) == 0

    db.refresh(command)
    assert command.status == "pending"
    assert command.retries == 0
    assert len(_outbox(db)) == 1


def test_duplicate_worker_run_is_safe(db):
    _, command = _make_command(db)

    assert expire_commands(db) == 1
    assert expire_commands(db) == 0

    db.refresh(command)
    assert command.status == "pending"
    assert command.retries == 1
    assert len(_outbox(db)) == 2

    # Force the retried command to expire; the next pass times it out once.
    command.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    db.commit()

    assert expire_commands(db) == 1
    assert expire_commands(db) == 0

    db.refresh(command)
    assert command.status == "timeout"
    assert command.retries == 1
    assert len(_outbox(db)) == 2
    assert len(_audits(db, "COMMAND_RETRY")) == 1
    assert len(_audits(db, "COMMAND_TIMEOUT")) == 1


def test_late_reply_after_timeout_is_ignored(db):
    device, command = _make_command(db, retries=settings.command_max_retries)

    assert expire_commands(db) == 1
    db.refresh(command)
    assert command.status == "timeout"

    accepted = handle_reply(
        db,
        device,
        {
            "command_id": command.command_id,
            "status": "success",
            "result": {"ok": True},
        },
    )

    assert accepted == 0
    db.refresh(command)
    assert command.status == "timeout"
    assert command.response is None
    assert command.error == "timeout"


def test_worker_pass_retries_every_expired_command(db):
    device = _seed_device(db)
    first = create_command(db, device, "set_mode", PARAMS, requested_by=42)
    second = create_command(db, device, "set_mode", PARAMS, requested_by=42)
    for command in (first, second):
        command.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    db.commit()

    assert expire_commands(db) == 2

    db.refresh(first)
    db.refresh(second)
    assert first.status == second.status == "pending"
    assert first.retries == second.retries == 1
    assert len(_outbox(db)) == 4
    audits = _audits(db, "COMMAND_RETRY")
    assert {audit.object_id for audit in audits} == {
        first.command_id,
        second.command_id,
    }
    assert all(
        audit.before == {"status": "pending", "retries": 0} for audit in audits
    )


def test_retry_commits_command_state_with_audit(db):
    _, command = _make_command(db)
    command_pk = command.id

    expire_commands(db)

    # A fresh session must observe the mutation and its audit together.
    fresh = db.get_bind()
    with fresh.connect() as connection:
        row = connection.execute(
            select(DeviceCommand.status, DeviceCommand.retries).where(
                DeviceCommand.id == command_pk
            )
        ).one()
    assert row.status == "pending"
    assert row.retries == 1
    assert len(_audits(db, "COMMAND_RETRY")) == 1


def test_max_retries_two_retries_twice_then_times_out(db, monkeypatch):
    monkeypatch.setattr(settings, "command_max_retries", 2)
    _, command = _make_command(db)

    assert expire_commands(db) == 1
    db.refresh(command)
    assert command.status == "pending"
    assert command.retries == 1

    command.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    db.commit()
    assert expire_commands(db) == 1
    db.refresh(command)
    assert command.status == "pending"
    assert command.retries == 2

    command.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    db.commit()
    assert expire_commands(db) == 1
    db.refresh(command)
    assert command.status == "timeout"
    assert command.retries == 2

    assert len(_outbox(db)) == 3
    assert len(_audits(db, "COMMAND_RETRY")) == 2
    assert len(_audits(db, "COMMAND_TIMEOUT")) == 1


def _seed_expired_for_sessions(session_factory, *, retries, status="sent"):
    setup = session_factory()
    device = _seed_device(setup)
    command = create_command(setup, device, "set_mode", PARAMS, requested_by=42)
    command.status = status
    command.retries = retries
    command.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    setup.commit()
    command_id = command.id
    device_code = device.code
    setup.close()
    return command_id, device_code


def test_retry_is_cas_with_stale_snapshot_for_max_two(session_factory, monkeypatch):
    """A stale worker that observed retries=0 loses to the winner's CAS.

    SQLite does not give two connections a reliable simultaneous snapshot, so
    the stale state is reproduced by loading the row before the winner
    transitions it (the coordinator-approved fallback).
    """
    monkeypatch.setattr(settings, "command_max_retries", 2)
    command_id, device_code = _seed_expired_for_sessions(
        session_factory, retries=0
    )

    stale = session_factory()
    stale_command = stale.get(DeviceCommand, command_id)
    assert stale_command.retries == 0

    winner = session_factory()
    winner_command = winner.get(DeviceCommand, command_id)
    now = datetime.now(UTC)
    assert _retry_command(winner, winner_command, device_code, "default", now)
    winner.close()

    assert _retry_command(stale, stale_command, device_code, "default", now) is False
    stale.rollback()
    stale.close()

    verify = session_factory()
    persisted = verify.get(DeviceCommand, command_id)
    assert persisted.retries == 1
    assert persisted.status == "pending"
    assert len(_outbox(verify)) == 2
    assert len(_audits(verify, "COMMAND_RETRY")) == 1
    verify.close()


def test_timeout_is_cas_with_stale_snapshot(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "command_max_retries", 2)
    command_id, _device_code = _seed_expired_for_sessions(
        session_factory, retries=2
    )

    stale = session_factory()
    stale_command = stale.get(DeviceCommand, command_id)

    winner = session_factory()
    winner_command = winner.get(DeviceCommand, command_id)
    now = datetime.now(UTC)
    assert _timeout_command(winner, winner_command, now)
    winner.close()

    assert _timeout_command(stale, stale_command, now) is False
    stale.rollback()
    stale.close()

    verify = session_factory()
    persisted = verify.get(DeviceCommand, command_id)
    assert persisted.status == "timeout"
    assert persisted.retries == 2
    assert len(_outbox(verify)) == 1
    assert len(_audits(verify, "COMMAND_TIMEOUT")) == 1
    verify.close()


class _FailingPublisher:
    async def publish(self, topic, payload, qos=0, retain=False):
        raise RuntimeError("broker unavailable")


class _RecordingPublisher:
    def __init__(self):
        self.published = []

    async def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))


async def test_retry_supersedes_stale_queued_publish(db, session_factory):
    """A pending publish from the previous attempt must not beat the retry."""
    _device, command = _make_command(db)
    command_pk = command.id

    # First publish attempt fails, leaving the original outbox row pending.
    assert await publish_outbox(_FailingPublisher(), session_factory) == 0
    db.expire_all()
    stale_row = _outbox(db)[0]
    assert stale_row.published_at is None
    stale_expiry = stale_row.payload["expires_at"]

    # The worker retries and enqueues a fresh row with a future deadline.
    assert expire_commands(db) == 1
    db.expire_all()
    persisted = db.get(DeviceCommand, command_pk)
    fresh_expiry = _utc(persisted.expires_at).isoformat()

    rows = _outbox(db)
    assert len(rows) == 2
    assert rows[0].published_at is not None
    assert rows[0].last_error == "superseded"
    assert rows[1].published_at is None

    # The successful pass publishes only the fresh retry payload.
    client = _RecordingPublisher()
    assert await publish_outbox(client, session_factory) == 1
    assert len(client.published) == 1
    _topic, payload, qos, retain = client.published[0]
    body = json.loads(payload)
    assert body["command_id"] == persisted.command_id
    assert body["expires_at"] == fresh_expiry
    assert body["expires_at"] != stale_expiry
    assert qos == 1
    assert retain is False

    db.expire_all()
    assert db.get(DeviceCommand, command_pk).status == "sent"
