"""Ingest hook evaluation, trigger filters and rule-error isolation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import event, select

from induhub.core.config import settings
from induhub.ingest.mqtt import publish_outbox
from induhub.ingest.normalize import NormalizedReading
from induhub.modules.command.models import DeviceCommand
from induhub.modules.command.service import create_command, handle_reply
from induhub.modules.command.worker import expire_commands
from induhub.modules.device.group_models import DeviceGroup, DeviceGroupMember
from induhub.modules.device.models import Device, DeviceCredential, hashed_secret
from induhub.modules.device.tag_models import DeviceTag
from induhub.modules.event.service import record_event
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product, ThingModelVersion
from induhub.modules.rules import alarm_service, hooks
from induhub.modules.rules.dsl import validate_rule_payload
from induhub.modules.rules.models import Alarm, Rule, RuleExecution
from induhub.modules.shadow.service import update_reported
from induhub.modules.telemetry.models import Reading

TELEMETRY_MODEL = {"properties": []}


def _seed_device(
    db,
    tenant_id: int,
    code: str,
    *,
    model: dict | None = None,
    with_credential: bool = False,
    secret: str = "secret-1",
) -> tuple[Device, str | None]:
    product = Product(tenant_id=tenant_id, code=f"P-{code}", name="P")
    db.add(product)
    db.flush()
    version = None
    if model is not None:
        version = ThingModelVersion(
            tenant_id=tenant_id,
            product_id=product.id,
            version=1,
            model=model,
            status="published",
        )
        db.add(version)
        db.flush()
        product.current_model_version_id = version.id
    device = Device(
        tenant_id=tenant_id,
        product_id=product.id,
        code=code,
        name=code,
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    if with_credential:
        db.add(
            DeviceCredential(
                tenant_id=tenant_id,
                device_id=device.id,
                secret_hash=hashed_secret(secret),
            )
        )
    db.commit()
    return device, secret if with_credential else None


def _rule(
    db,
    tenant_id: int,
    *,
    trigger: dict,
    condition: dict,
    actions: list | None = None,
) -> Rule:
    payload = {
        "name": "hook rule",
        "severity": "critical",
        "trigger": trigger,
        "condition": condition,
        "actions": actions
        or [{"type": "alarm", "message": "matched {value}"}],
    }
    rule = Rule(tenant_id=tenant_id, **validate_rule_payload(payload))
    db.add(rule)
    db.commit()
    return rule


def _point(db, device: Device, code: str = "T01") -> Point:
    point = Point(
        tenant_id=device.tenant_id,
        device_id=device.id,
        code=code,
        name=code,
    )
    db.add(point)
    db.commit()
    return point


def _alarms(db) -> list[Alarm]:
    return list(db.scalars(select(Alarm)))


def _executions(db) -> list[RuleExecution]:
    return list(db.scalars(select(RuleExecution).order_by(RuleExecution.id)))


def test_telemetry_rule_triggers_alarm_and_logs_execution(
    client, db, admin, auth_headers
):
    device, secret = _seed_device(
        db, admin.tenant_id, "DEV-HT", with_credential=True
    )
    _point(db, device)
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "telemetry", "point_code": "T01"},
        condition={
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
        },
    )

    response = client.post(
        "/api/v1/ingest/http/DEV-HT",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-24T08:00:00Z", "points": {"T01": 90}},
    )
    assert response.status_code == 200
    assert response.json()["accepted"] == 1
    alarms = _alarms(db)
    assert len(alarms) == 1
    assert alarms[0].message == "matched 90"
    assert alarms[0].count == 1

    executions = _executions(db)
    assert len(executions) == 1
    assert executions[0].matched is True
    assert executions[0].summary["conditions"][0]["field"] == "value"

    # A duplicate redelivery is stored once and is not re-evaluated.
    duplicate = client.post(
        "/api/v1/ingest/http/DEV-HT",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-24T08:00:00Z", "points": {"T01": 90}},
    )
    assert duplicate.status_code == 200
    assert len(_executions(db)) == 1
    assert _alarms(db)[0].count == 1

    # A non-matching reading is logged but creates no new alarm.
    client.post(
        "/api/v1/ingest/http/DEV-HT",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-24T08:01:00Z", "points": {"T01": 70}},
    )
    assert len(_alarms(db)) == 1
    assert _executions(db)[-1].matched is False


def test_rule_error_does_not_break_ingest(client, db, admin, monkeypatch):
    device, secret = _seed_device(
        db, admin.tenant_id, "DEV-ERR", with_credential=True
    )
    _point(db, device)
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "telemetry", "point_code": "T01"},
        condition={
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
        },
    )

    def boom(*args, **kwargs):
        raise RuntimeError("rule exploded")

    monkeypatch.setattr(hooks, "evaluate_rule", boom)

    response = client.post(
        "/api/v1/ingest/http/DEV-ERR",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-24T08:00:00Z", "points": {"T01": 90}},
    )
    assert response.status_code == 200
    assert response.json()["accepted"] == 1
    assert db.query(Reading).count() == 1

    executions = _executions(db)
    assert len(executions) == 1
    assert executions[0].matched is False
    assert executions[0].error == "RuntimeError: rule evaluation failed"
    assert "rule exploded" not in executions[0].error
    assert executions[0].summary == {"error": "RuntimeError"}
    assert _alarms(db) == []


def test_event_rule_triggers_alarm(db, admin):
    model = {
        "events": [
            {
                "key": "overheat",
                "name": "overheat",
                "level": "warning",
                "params": [
                    {"key": "temperature", "name": "t", "type": "number"}
                ],
            }
        ]
    }
    device, _ = _seed_device(db, admin.tenant_id, "DEV-EV", model=model)
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "event", "event_key": "overheat"},
        condition={
            "logic": "all",
            "conditions": [
                {"field": "params.temperature", "op": "gt", "value": 80}
            ],
        },
    )
    assert (
        record_event(
            db,
            device,
            {
                "ts": "2026-11-24T08:00:00Z",
                "event_key": "overheat",
                "params": {"temperature": 92},
            },
        )
        == 1
    )
    assert len(_alarms(db)) == 1


def test_shadow_rule_triggers_alarm(db, admin):
    device, _ = _seed_device(db, admin.tenant_id, "DEV-SH")
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "shadow"},
        condition={
            "logic": "all",
            "conditions": [
                {"field": "reported.temp", "op": "gt", "value": 80}
            ],
        },
    )
    update_reported(db, device, {"temp": 95})
    assert len(_alarms(db)) == 1


def test_command_rule_triggers_on_reply(db, admin):
    model = {
        "services": [
            {"key": "noop", "name": "noop", "input": [], "output": []}
        ]
    }
    device, _ = _seed_device(
        db, admin.tenant_id, "DEV-CMD", model=model, with_credential=True
    )
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "command", "service": "noop"},
        condition={
            "logic": "all",
            "conditions": [{"field": "status", "op": "eq", "value": "success"}],
        },
        actions=[{"type": "alarm", "message": "command {status}"}],
    )
    command = create_command(db, device, "noop", {}, requested_by=None)
    assert _alarms(db) == []  # pending does not match

    assert (
        handle_reply(
            db,
            device,
            {"command_id": command.command_id, "status": "success"},
        )
        == 1
    )
    alarms = _alarms(db)
    assert len(alarms) == 1
    assert alarms[0].message == "command success"


def test_trigger_filters(db, admin):
    device, _ = _seed_device(db, admin.tenant_id, "DEV-F")
    group = DeviceGroup(
        tenant_id=admin.tenant_id, code="g1", name="Group"
    )
    db.add(group)
    db.flush()
    db.add(
        DeviceGroupMember(
            tenant_id=admin.tenant_id,
            group_id=group.id,
            device_id=device.id,
        )
    )
    db.add(
        DeviceTag(
            tenant_id=admin.tenant_id,
            device_id=device.id,
            key="env",
            value="prod",
        )
    )
    db.commit()

    rule = Rule(
        tenant_id=admin.tenant_id,
        name="filters",
        enabled=True,
        trigger={
            "type": "telemetry",
            "device_ids": [device.id],
            "group_id": group.id,
            "tag_key": "env",
            "tag_value": "prod",
            "point_code": "T01",
        },
        condition={"logic": "all", "conditions": []},
        actions=[{"type": "alarm", "message": "x"}],
        severity="info",
    )
    db.add(rule)
    db.commit()
    context = {"point_code": "T01"}
    assert hooks.matches_trigger(db, rule, device, context) is True

    rule.trigger["point_code"] = "T99"
    assert hooks.matches_trigger(db, rule, device, context) is False
    rule.trigger["point_code"] = "T01"
    rule.trigger["device_ids"] = [device.id + 1]
    assert hooks.matches_trigger(db, rule, device, context) is False
    rule.trigger["device_ids"] = [device.id]
    rule.trigger["group_id"] = group.id + 1
    assert hooks.matches_trigger(db, rule, device, context) is False
    rule.trigger["group_id"] = group.id
    rule.trigger["tag_value"] = "dev"
    assert hooks.matches_trigger(db, rule, device, context) is False
    rule.trigger["tag_value"] = "prod"

    # Event and command filters use the same context keys.
    rule.trigger["point_code"] = None
    rule.trigger["event_key"] = "boot"
    assert (
        hooks.matches_trigger(db, rule, device, {"event_key": "boot"}) is True
    )
    assert (
        hooks.matches_trigger(db, rule, device, {"event_key": "other"})
        is False
    )


def test_missing_notification_channel_is_summarized(client, db, admin):
    device, secret = _seed_device(
        db, admin.tenant_id, "DEV-SK", with_credential=True
    )
    _point(db, device)
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "telemetry", "point_code": "T01"},
        condition={
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
        },
        actions=[
            {"type": "alarm", "message": "matched {value}"},
            {"type": "notify", "channel_ids": [9999]},
        ],
    )
    client.post(
        "/api/v1/ingest/http/DEV-SK",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-24T08:00:00Z", "points": {"T01": 90}},
    )
    execution = _executions(db)[0]
    assert execution.matched is True
    assert execution.summary["skipped_channels"] == [9999]
    assert execution.summary["queued_channels"] == []
    assert db.query(Alarm).count() == 1


def test_hook_batch_commits_once(db, admin):
    device, _ = _seed_device(db, admin.tenant_id, "DEV-BATCH")
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "telemetry"},
        condition={
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
        },
    )
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "telemetry"},
        condition={
            "logic": "all",
            "conditions": [{"field": "value", "op": "gte", "value": 80}],
        },
    )
    readings = [
        NormalizedReading(
            point_code=f"P{index}",
            value=90,
            quality=0,
            device_ts=datetime(2026, 11, 24, 8, index, tzinfo=UTC),
        )
        for index in range(3)
    ]
    commits: list[int] = []

    def count_outer_transaction(session, transaction):
        if transaction.parent is None and not transaction.nested:
            commits.append(1)

    event.listen(db, "after_transaction_end", count_outer_transaction)

    hooks.on_telemetry(db, device, readings)

    assert len(_executions(db)) == 6
    assert len(_alarms(db)) == 2
    assert len(commits) == 1


def test_notification_failure_is_recorded_and_alarm_rolled_back(
    db, admin, monkeypatch
):
    device, _ = _seed_device(db, admin.tenant_id, "DEV-NF")
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "telemetry"},
        condition={
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
        },
        actions=[
            {"type": "alarm", "message": "matched"},
            {"type": "notify", "channel_ids": [1]},
        ],
    )

    def boom(*args, **kwargs):
        raise RuntimeError("delivery boom")

    monkeypatch.setattr(alarm_service, "_queue_notifications", boom)
    reading = NormalizedReading(
        point_code="P1",
        value=90,
        quality=0,
        device_ts=datetime(2026, 11, 24, 8, 0, tzinfo=UTC),
    )
    hooks.on_telemetry(db, device, [reading])

    assert _alarms(db) == []
    executions = _executions(db)
    assert len(executions) == 1
    assert executions[0].error == "RuntimeError: rule evaluation failed"
    assert "delivery boom" not in executions[0].error


class _FakeClient:
    async def publish(self, topic, payload, qos=0, retain=False):
        return None


async def test_pending_to_sent_runs_command_hook(db, admin, session_factory):
    model = {
        "services": [
            {"key": "noop", "name": "noop", "input": [], "output": []}
        ]
    }
    device, _ = _seed_device(
        db, admin.tenant_id, "DEV-SENT", model=model, with_credential=True
    )
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "command", "service": "noop"},
        condition={
            "logic": "all",
            "conditions": [{"field": "status", "op": "eq", "value": "sent"}],
        },
        actions=[{"type": "alarm", "message": "command {status}"}],
    )
    create_command(db, device, "noop", {}, requested_by=None)
    assert _alarms(db) == []

    assert await publish_outbox(_FakeClient(), session_factory) == 1
    db.expire_all()
    alarms = _alarms(db)
    assert len(alarms) == 1
    assert alarms[0].message == "command sent"


def _direct_command(db, device, *, status="sent", retries=0):
    now = datetime.now(UTC)
    command = DeviceCommand(
        command_id=f"cmd_{device.code}_{status}_{retries}",
        tenant_id=device.tenant_id,
        device_id=device.id,
        service="noop",
        params={},
        status=status,
        requested_at=now,
        expires_at=now - timedelta(seconds=5),
        retries=retries,
    )
    db.add(command)
    db.commit()
    return command


def test_worker_retry_does_not_run_command_hook(db, admin):
    model = {
        "services": [
            {"key": "noop", "name": "noop", "input": [], "output": []}
        ]
    }
    device, _ = _seed_device(
        db, admin.tenant_id, "DEV-RETRY", model=model, with_credential=True
    )
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "command", "service": "noop"},
        condition={
            "logic": "all",
            "conditions": [{"field": "status", "op": "eq", "value": "pending"}],
        },
        actions=[{"type": "alarm", "message": "pending"}],
    )
    command = _direct_command(db, device, status="sent", retries=0)
    assert command.retries < settings.command_max_retries

    assert expire_commands(db) == 1
    assert _alarms(db) == []
    assert _executions(db) == []


def test_worker_timeout_runs_command_hook(db, admin):
    model = {
        "services": [
            {"key": "noop", "name": "noop", "input": [], "output": []}
        ]
    }
    device, _ = _seed_device(
        db, admin.tenant_id, "DEV-TIMEOUT", model=model, with_credential=True
    )
    _rule(
        db,
        admin.tenant_id,
        trigger={"type": "command", "service": "noop"},
        condition={
            "logic": "all",
            "conditions": [{"field": "status", "op": "eq", "value": "timeout"}],
        },
        actions=[{"type": "alarm", "message": "timeout"}],
    )
    _direct_command(
        db,
        device,
        status="sent",
        retries=settings.command_max_retries,
    )

    assert expire_commands(db) == 1
    assert len(_alarms(db)) == 1
