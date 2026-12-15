import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from induhub.ingest import mqtt as mqtt_module
from induhub.ingest.mqtt import publish_outbox
from induhub.modules.command.models import DeviceCommand
from induhub.modules.device.models import Device
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.product.models import Product
from induhub.modules.tenant.models import Tenant


def _seed_outbox(db, *, payload, topic="iot/v1/D1/shadow/desired", qos=1, retain=True):
    tenant = db.scalar(select(Tenant).where(Tenant.code == "default"))
    if tenant is None:
        tenant = Tenant(code="default", name="Default")
        db.add(tenant)
        db.flush()
    row = MqttOutbox(
        tenant_id=tenant.id,
        topic=topic,
        payload=payload,
        qos=qos,
        retain=retain,
    )
    db.add(row)
    db.commit()
    return row.id


class FakeClient:
    def __init__(self):
        self.published = []

    async def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))


class FailingClient:
    async def publish(self, topic, payload, qos=0, retain=False):
        raise RuntimeError("broker unavailable")


class FlakyClient:
    """Fail the first publish call, succeed afterwards."""

    def __init__(self):
        self.calls = 0
        self.published = []

    async def publish(self, topic, payload, qos=0, retain=False):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("broker unavailable")
        self.published.append((topic, payload, qos, retain))


async def test_publish_outbox_publishes_and_marks_row(db, session_factory):
    row_id = _seed_outbox(db, payload={"desired": {"target": "冷"}, "version": 2})
    client = FakeClient()

    assert await publish_outbox(client, session_factory) == 1

    assert client.published == [
        (
            "iot/v1/D1/shadow/desired",
            json.dumps({"desired": {"target": "冷"}, "version": 2}, ensure_ascii=False),
            1,
            True,
        )
    ]
    db.expire_all()
    row = db.get(MqttOutbox, row_id)
    assert row.published_at is not None
    assert row.attempts == 0
    assert row.last_error is None


async def test_publish_outbox_failure_increments_attempts_and_stays_pending(
    db, session_factory
):
    row_id = _seed_outbox(
        db, payload={"delta": {"target": "hot"}}, topic="iot/v1/D1/shadow/delta"
    )

    assert await publish_outbox(FailingClient(), session_factory) == 0

    db.expire_all()
    row = db.get(MqttOutbox, row_id)
    assert row.published_at is None
    assert row.attempts == 1
    assert "broker unavailable" in row.last_error


async def test_publish_outbox_success_clears_previous_last_error(db, session_factory):
    row_id = _seed_outbox(db, payload={"n": 1}, topic="iot/v1/D1/telemetry")
    row = db.get(MqttOutbox, row_id)
    row.last_error = "broker unavailable"
    db.commit()

    assert await publish_outbox(FakeClient(), session_factory) == 1

    db.expire_all()
    row = db.get(MqttOutbox, row_id)
    assert row.published_at is not None
    assert row.last_error is None


async def test_publish_outbox_retry_after_failure_keeps_attempts(
    db, session_factory
):
    row_id = _seed_outbox(db, payload={"n": 1}, topic="iot/v1/D1/telemetry")
    client = FlakyClient()

    assert await publish_outbox(client, session_factory) == 0
    db.expire_all()
    row = db.get(MqttOutbox, row_id)
    assert row.attempts == 1
    assert row.published_at is None

    assert await publish_outbox(client, session_factory) == 1
    db.expire_all()
    row = db.get(MqttOutbox, row_id)
    assert row.attempts == 1
    assert row.published_at is not None
    assert len(client.published) == 1


async def test_publish_loop_runs_until_cancelled(monkeypatch):
    calls = []

    async def fake_publish(client, db_factory, limit=50):
        calls.append(client)
        return 0

    monkeypatch.setattr(mqtt_module, "publish_outbox", fake_publish)
    monkeypatch.setattr(mqtt_module, "PUBLISH_INTERVAL_SECONDS", 0.01)

    task = asyncio.create_task(mqtt_module._publish_loop(FakeClient()))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert calls


async def test_publish_outbox_skips_already_published_and_respects_limit(
    db, session_factory
):
    first = _seed_outbox(db, payload={"n": 1}, topic="iot/v1/D1/telemetry")
    second = _seed_outbox(db, payload={"n": 2}, topic="iot/v1/D1/telemetry")
    third = _seed_outbox(db, payload={"n": 3}, topic="iot/v1/D1/telemetry")
    done = db.get(MqttOutbox, first)
    done.published_at = done.created_at
    db.commit()

    client = FakeClient()
    assert await publish_outbox(client, session_factory, limit=1) == 1
    assert [item[1] for item in client.published] == [json.dumps({"n": 2})]

    db.expire_all()
    assert db.get(MqttOutbox, second).published_at is not None
    assert db.get(MqttOutbox, third).published_at is None


# --- command references ---


def _seed_command_outbox(db, *, status="pending", reference_id="auto"):
    tenant = db.scalar(select(Tenant).where(Tenant.code == "default"))
    if tenant is None:
        tenant = Tenant(code="default", name="Default")
        db.add(tenant)
        db.flush()
    suffix = uuid4().hex[:8]
    product = Product(tenant_id=tenant.id, code=f"P-{suffix}", name="P")
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=f"DEV-{suffix}",
        name="D",
    )
    db.add(device)
    db.flush()
    command = DeviceCommand(
        command_id=f"cmd_{suffix}",
        tenant_id=tenant.id,
        device_id=device.id,
        service="noop",
        params={},
        status=status,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    db.add(command)
    db.flush()
    row = MqttOutbox(
        tenant_id=tenant.id,
        topic=f"iot/v1/{device.code}/command",
        payload={"command_id": command.command_id, "service": "noop", "params": {}},
        qos=1,
        retain=False,
        reference_type="command",
        reference_id=command.id if reference_id == "auto" else reference_id,
    )
    db.add(row)
    db.commit()
    return command.id, row.id


async def test_publish_outbox_marks_command_sent_and_row_published(db, session_factory):
    command_pk, row_id = _seed_command_outbox(db)
    client = FakeClient()

    assert await publish_outbox(client, session_factory) == 1

    assert len(client.published) == 1
    db.expire_all()
    command = db.get(DeviceCommand, command_pk)
    assert command.status == "sent"
    row = db.get(MqttOutbox, row_id)
    assert row.published_at is not None
    assert row.last_error is None
    assert row.reference_type == "command"
    assert row.reference_id == command_pk


async def test_publish_outbox_failure_leaves_command_pending(db, session_factory):
    command_pk, row_id = _seed_command_outbox(db)

    assert await publish_outbox(FailingClient(), session_factory) == 0

    db.expire_all()
    assert db.get(DeviceCommand, command_pk).status == "pending"
    row = db.get(MqttOutbox, row_id)
    assert row.published_at is None
    assert row.attempts == 1
    assert "broker unavailable" in row.last_error


@pytest.mark.parametrize("status", ["cancelled", "timeout", "sent", "success", "failed"])
async def test_publish_outbox_skips_non_pending_command_without_publish(
    db, session_factory, status
):
    command_pk, row_id = _seed_command_outbox(db, status=status)
    client = FakeClient()

    assert await publish_outbox(client, session_factory) == 0

    assert client.published == []
    db.expire_all()
    assert db.get(DeviceCommand, command_pk).status == status
    row = db.get(MqttOutbox, row_id)
    assert row.published_at is not None
    assert row.last_error is None


async def test_publish_outbox_skips_missing_command_without_publish(db, session_factory):
    _command_pk, row_id = _seed_command_outbox(db, reference_id=10_000_000)
    client = FakeClient()

    assert await publish_outbox(client, session_factory) == 0

    assert client.published == []
    db.expire_all()
    row = db.get(MqttOutbox, row_id)
    assert row.published_at is not None
    assert row.last_error is None
