"""Alarm dedupe, lifecycle transitions, notifications and scope."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from induhub.core.security import create_access_token, hash_password
from induhub.modules.device.models import Device
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.product.models import Product
from induhub.modules.rules import alarm_service
from induhub.modules.rules.dsl import validate_rule_payload
from induhub.modules.rules.models import (
    Alarm,
    AlarmEvent,
    MaintenanceWindow,
    NotificationChannel,
    NotificationDelivery,
    Rule,
)
from induhub.modules.tenant.models import Tenant


def _device(db, tenant_id: int, code: str) -> Device:
    product = Product(tenant_id=tenant_id, code=f"P-{code}", name="P")
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant_id,
        product_id=product.id,
        code=code,
        name=code,
        lifecycle_status="active",
    )
    db.add(device)
    db.commit()
    return device


def _rule(
    db,
    tenant_id: int,
    *,
    severity: str = "critical",
    value: float = 80,
    actions: list | None = None,
    labels: dict | None = None,
) -> Rule:
    payload = {
        "name": "高温告警",
        "severity": severity,
        "trigger": {"type": "telemetry", "point_code": "T01"},
        "condition": {
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": value}],
            "labels": labels or {"site": "plant-a"},
        },
        "actions": actions
        or [{"type": "alarm", "message": "温度过高 {value}"}],
    }
    rule = Rule(tenant_id=tenant_id, **validate_rule_payload(payload))
    db.add(rule)
    db.commit()
    return rule


def _trigger(db, rule: Rule, device: Device, message: str = "温度过高 90"):
    labels = (rule.condition or {}).get("labels") or {}
    result = alarm_service.trigger_alarm(
        db, rule, device, {"value": 90}, message, labels
    )
    db.commit()
    return result


def _channel(db, tenant_id: int, name: str = "hook") -> NotificationChannel:
    channel = NotificationChannel(
        tenant_id=tenant_id,
        name=name,
        type="webhook",
        config_encrypted="{}",
        enabled=True,
    )
    db.add(channel)
    db.commit()
    return channel


def _delivery(
    db,
    alarm: Alarm,
    channel: NotificationChannel,
    *,
    status: str = "pending",
    attempts: int = 0,
    last_error: str | None = None,
    sent_at: datetime | None = None,
    created_at: datetime | None = None,
) -> NotificationDelivery:
    now = created_at or datetime.now(UTC)
    row = NotificationDelivery(
        tenant_id=alarm.tenant_id,
        alarm_id=alarm.id,
        channel_id=channel.id,
        status=status,
        attempts=attempts,
        last_error=last_error,
        next_attempt_at=now,
        sent_at=sent_at,
        created_at=now,
    )
    db.add(row)
    db.commit()
    return row


def test_alarm_list_filters_and_pagination(client, db, admin, auth_headers):
    first = _device(db, admin.tenant_id, "DEV-A")
    second = _device(db, admin.tenant_id, "DEV-B")
    critical = _rule(db, admin.tenant_id, severity="critical")
    warning = _rule(db, admin.tenant_id, severity="warning", value=70)

    _trigger(db, critical, first)
    _trigger(db, warning, first)
    _trigger(db, critical, second)

    listed = client.get("/api/v1/alarms", headers=auth_headers).json()
    assert listed["total"] == 3
    assert listed["page"] == 1 and listed["limit"] == 20

    by_status = client.get(
        "/api/v1/alarms", headers=auth_headers, params={"status": "active"}
    ).json()
    assert by_status["total"] == 3

    by_severity = client.get(
        "/api/v1/alarms", headers=auth_headers, params={"severity": "warning"}
    ).json()
    assert by_severity["total"] == 1

    by_device = client.get(
        "/api/v1/alarms",
        headers=auth_headers,
        params={"device_id": second.id},
    ).json()
    assert by_device["total"] == 1
    assert by_device["items"][0]["device_id"] == second.id

    page = client.get(
        "/api/v1/alarms", headers=auth_headers, params={"page": 2, "limit": 2}
    ).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1


def test_alarm_list_open_includes_acknowledged_but_not_resolved(
    client, db, admin, auth_headers
):
    rule = _rule(db, admin.tenant_id)
    active = _trigger(db, rule, _device(db, admin.tenant_id, "DEV-OPEN-A")).alarm
    acked = _trigger(db, rule, _device(db, admin.tenant_id, "DEV-OPEN-B")).alarm
    resolved = _trigger(db, rule, _device(db, admin.tenant_id, "DEV-OPEN-C")).alarm
    assert (
        client.post(
            f"/api/v1/alarms/{acked.id}/ack", headers=auth_headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/alarms/{resolved.id}/resolve", headers=auth_headers
        ).status_code
        == 200
    )

    listed = client.get(
        "/api/v1/alarms", headers=auth_headers, params={"status": "open"}
    ).json()
    assert listed["total"] == 2
    assert {item["id"] for item in listed["items"]} == {active.id, acked.id}


def test_alarm_detail_includes_events(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-D")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm

    detail = client.get(f"/api/v1/alarms/{alarm.id}", headers=auth_headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "active"
    assert [event["type"] for event in body["events"]] == ["trigger"]

    events = client.get(
        f"/api/v1/alarms/{alarm.id}/events", headers=auth_headers
    )
    assert events.status_code == 200
    assert events.json()["total"] == 1
    assert events.json()["items"][0]["type"] == "trigger"


def test_trigger_dedupes_and_retriggers_after_resolve(
    client, db, admin, auth_headers
):
    device = _device(db, admin.tenant_id, "DEV-R")
    rule = _rule(db, admin.tenant_id)

    first = _trigger(db, rule, device, "第一次")
    first_last_triggered = first.alarm.last_triggered_at
    second = _trigger(db, rule, device, "第二次")
    assert first.created is True
    assert second.created is False
    assert second.alarm.id == first.alarm.id
    assert second.alarm.last_triggered_at >= first_last_triggered

    alarms = db.scalars(select(Alarm)).all()
    assert len(alarms) == 1
    assert alarms[0].count == 2
    assert alarms[0].message == "第二次"
    # Repeated triggers update count/timestamps but do not append events.
    assert len(db.scalars(select(AlarmEvent)).all()) == 1

    resolved = client.post(
        f"/api/v1/alarms/{alarms[0].id}/resolve", headers=auth_headers
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    third = _trigger(db, rule, device, "第三次")
    assert third.created is True
    assert third.alarm.id != alarms[0].id
    assert db.scalars(select(Alarm)).all().__len__() == 2


def test_ack_silence_resolve_transitions(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-T")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm

    acked = client.post(
        f"/api/v1/alarms/{alarm.id}/ack", headers=auth_headers
    )
    assert acked.status_code == 200
    assert acked.json()["status"] == "acknowledged"
    assert acked.json()["acknowledged_by"] == admin.id

    again = client.post(
        f"/api/v1/alarms/{alarm.id}/ack", headers=auth_headers
    )
    assert again.status_code == 409
    assert again.json()["code"] == "CONFLICT_ALARM_STATE"

    until = datetime.now(UTC) + timedelta(hours=1)
    silenced = client.post(
        f"/api/v1/alarms/{alarm.id}/silence",
        headers=auth_headers,
        json={"until": until.isoformat()},
    )
    assert silenced.status_code == 200
    assert silenced.json()["status"] == "silenced"
    # Silence supersedes an acknowledgement.
    assert silenced.json()["acknowledged_by"] is None
    assert silenced.json()["acknowledged_at"] is None

    naive = client.post(
        f"/api/v1/alarms/{alarm.id}/silence",
        headers=auth_headers,
        json={"until": "2026-12-01T00:00:00"},
    )
    assert naive.status_code == 422
    assert naive.json()["code"] == "VALID_ALARM_SILENCE"

    past = client.post(
        f"/api/v1/alarms/{alarm.id}/silence",
        headers=auth_headers,
        json={"until": (datetime.now(UTC) - timedelta(minutes=1)).isoformat()},
    )
    assert past.status_code == 422
    assert past.json()["code"] == "VALID_ALARM_SILENCE"

    too_long = client.post(
        f"/api/v1/alarms/{alarm.id}/silence",
        headers=auth_headers,
        json={"until": (datetime.now(UTC) + timedelta(days=31)).isoformat()},
    )
    assert too_long.status_code == 422

    resolved = client.post(
        f"/api/v1/alarms/{alarm.id}/resolve", headers=auth_headers
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_at"] is not None

    # Resolve is idempotent; acknowledge/silence on a resolved alarm are not.
    assert (
        client.post(
            f"/api/v1/alarms/{alarm.id}/resolve", headers=auth_headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/alarms/{alarm.id}/ack", headers=auth_headers
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/alarms/{alarm.id}/silence",
            headers=auth_headers,
            json={"until": until.isoformat()},
        ).status_code
        == 409
    )


def test_silenced_expiry_returns_to_active(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-S")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm

    alarm.status = "silenced"
    alarm.silenced_until = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    result = _trigger(db, rule, device)
    assert result.alarm.id == alarm.id
    assert result.alarm.status == "active"
    assert result.alarm.silenced_until is None
    assert result.alarm.count == 2

    # A future silence survives a repeat trigger.
    alarm.status = "silenced"
    alarm.silenced_until = datetime.now(UTC) + timedelta(hours=1)
    db.commit()
    kept = _trigger(db, rule, device)
    assert kept.alarm.status == "silenced"


def test_silence_expiry_is_applied_on_read(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-SE")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm
    alarm.status = "silenced"
    alarm.silenced_until = datetime.now(UTC) - timedelta(minutes=1)
    alarm.acknowledged_by = admin.id
    alarm.acknowledged_at = datetime.now(UTC)
    db.commit()

    listed = client.get("/api/v1/alarms", headers=auth_headers).json()
    item = listed["items"][0]
    assert item["status"] == "active"
    assert item["silenced_until"] is None

    refreshed = db.get(Alarm, alarm.id)
    db.refresh(refreshed)
    assert refreshed.status == "active"
    assert refreshed.silenced_until is None
    assert refreshed.acknowledged_by is None
    assert refreshed.acknowledged_at is None

    events = client.get(
        f"/api/v1/alarms/{alarm.id}/events", headers=auth_headers
    ).json()
    assert [event["type"] for event in events["items"]] == [
        "trigger",
        "expire",
    ]


def test_ack_from_silenced_clears_silence(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-AS")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm
    alarm.status = "silenced"
    alarm.silenced_until = datetime.now(UTC) + timedelta(hours=1)
    db.commit()

    acked = client.post(
        f"/api/v1/alarms/{alarm.id}/ack", headers=auth_headers
    )
    assert acked.status_code == 200
    assert acked.json()["status"] == "acknowledged"
    assert acked.json()["silenced_until"] is None


def test_alarm_message_control_characters_are_stripped(db, admin):
    device = _device(db, admin.tenant_id, "DEV-CTL")
    rule = _rule(db, admin.tenant_id)
    result = _trigger(db, rule, device, "bad\x00\x07ok\n")
    assert result.alarm.message == "badok"


def test_alarm_events_are_paginated(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-EP")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm
    for index in range(4):
        db.add(
            AlarmEvent(
                tenant_id=admin.tenant_id,
                alarm_id=alarm.id,
                type="notification",
                message=f"event-{index}",
            )
        )
    db.commit()

    page = client.get(
        f"/api/v1/alarms/{alarm.id}/events",
        headers=auth_headers,
        params={"page": 3, "limit": 2},
    ).json()
    assert page["total"] == 5
    assert page["page"] == 3
    assert len(page["items"]) == 1


def test_notifications_are_queued_and_skipped(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-N")
    enabled = NotificationChannel(
        tenant_id=admin.tenant_id,
        name="hook",
        type="webhook",
        config_encrypted="{}",
        enabled=True,
    )
    disabled = NotificationChannel(
        tenant_id=admin.tenant_id,
        name="off",
        type="webhook",
        config_encrypted="{}",
        enabled=False,
    )
    db.add_all([enabled, disabled])
    db.commit()
    rule = _rule(
        db,
        admin.tenant_id,
        actions=[
            {"type": "alarm", "message": "温度过高 {value}"},
            {
                "type": "notify",
                "channel_ids": [enabled.id, disabled.id, 9999],
            },
        ],
    )

    result = _trigger(db, rule, device)
    assert result.created is True
    assert result.queued_channel_ids == (enabled.id,)
    assert result.skipped_channel_ids == (disabled.id, 9999)

    deliveries = db.scalars(select(NotificationDelivery)).all()
    assert len(deliveries) == 1
    assert deliveries[0].status == "pending"
    assert deliveries[0].attempts == 0
    assert deliveries[0].channel_id == enabled.id
    assert deliveries[0].alarm_id == result.alarm.id


def test_concurrent_insert_falls_back_to_update(
    client, db, admin, monkeypatch
):
    device = _device(db, admin.tenant_id, "DEV-C")
    rule = _rule(db, admin.tenant_id)
    existing = _trigger(db, rule, device).alarm

    real = alarm_service._find_non_resolved
    calls = {"count": 0}

    def flaky(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return real(*args, **kwargs)

    monkeypatch.setattr(alarm_service, "_find_non_resolved", flaky)

    result = _trigger(db, rule, device)
    assert calls["count"] >= 2
    assert result.created is False
    assert result.alarm.id == existing.id
    assert db.scalars(select(Alarm)).all().__len__() == 1
    assert result.alarm.count == 2


def test_alarm_scope_filters_list_detail_and_actions(
    client, db, admin, auth_headers
):
    first = _device(db, admin.tenant_id, "DEV-S1")
    second = _device(db, admin.tenant_id, "DEV-S2")
    rule = _rule(db, admin.tenant_id)
    first_alarm = _trigger(db, rule, first).alarm
    second_alarm = _trigger(db, rule, second).alarm

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device"
    relation.scope_id = first.id
    db.commit()
    scoped_headers = {
        "Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"
    }

    listed = client.get("/api/v1/alarms", headers=scoped_headers).json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == first_alarm.id

    denied_detail = client.get(
        f"/api/v1/alarms/{second_alarm.id}", headers=scoped_headers
    )
    assert denied_detail.status_code == 403
    denied_events = client.get(
        f"/api/v1/alarms/{second_alarm.id}/events", headers=scoped_headers
    )
    assert denied_events.status_code == 403
    denied_deliveries = client.get(
        f"/api/v1/alarms/{second_alarm.id}/deliveries",
        headers=scoped_headers,
    )
    assert denied_deliveries.status_code == 403
    denied_ack = client.post(
        f"/api/v1/alarms/{second_alarm.id}/ack", headers=scoped_headers
    )
    assert denied_ack.status_code == 403


def test_alarms_are_tenant_isolated(client, db, admin, auth_headers):
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.flush()
    other_device = _device(db, other.id, "DEV-OTHER")
    other_rule = _rule(db, other.id)
    other_alarm = _trigger(db, other_rule, other_device).alarm

    listed = client.get("/api/v1/alarms", headers=auth_headers).json()
    assert listed["total"] == 0
    denied = client.get(
        f"/api/v1/alarms/{other_alarm.id}", headers=auth_headers
    )
    assert denied.status_code == 403
    denied_deliveries = client.get(
        f"/api/v1/alarms/{other_alarm.id}/deliveries", headers=auth_headers
    )
    assert denied_deliveries.status_code == 403


def test_alarm_deliveries_list_with_channel_name_and_order(
    client, db, admin, auth_headers
):
    device = _device(db, admin.tenant_id, "DEV-DEL")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm
    older_channel = _channel(db, admin.tenant_id, "hook-old")
    newer_channel = _channel(db, admin.tenant_id, "hook-new")
    base = datetime.now(UTC) - timedelta(minutes=5)
    sent = _delivery(
        db,
        alarm,
        older_channel,
        status="sent",
        attempts=1,
        sent_at=base + timedelta(seconds=1),
        created_at=base,
    )
    failed = _delivery(
        db,
        alarm,
        newer_channel,
        status="failed",
        attempts=2,
        last_error="HTTP 500",
        created_at=base + timedelta(minutes=1),
    )

    response = client.get(
        f"/api/v1/alarms/{alarm.id}/deliveries", headers=auth_headers
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [failed.id, sent.id]

    newest = items[0]
    assert newest["channel_id"] == newer_channel.id
    assert newest["channel_name"] == "hook-new"
    assert newest["status"] == "failed"
    assert newest["attempts"] == 2
    assert newest["last_error"] == "HTTP 500"
    assert newest["sent_at"] is None
    assert newest["next_attempt_at"] is not None
    assert newest["created_at"] is not None

    oldest = items[1]
    assert oldest["channel_id"] == older_channel.id
    assert oldest["channel_name"] == "hook-old"
    assert oldest["status"] == "sent"
    assert oldest["attempts"] == 1
    assert oldest["last_error"] is None
    assert oldest["sent_at"] is not None


def test_alarm_deliveries_empty_list(client, db, admin, auth_headers):
    device = _device(db, admin.tenant_id, "DEV-DEL-EMPTY")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm

    response = client.get(
        f"/api/v1/alarms/{alarm.id}/deliveries", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_alarm_deliveries_require_auth_and_permission(
    client, db, admin, auth_headers
):
    device = _device(db, admin.tenant_id, "DEV-DEL-PERM")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm

    unauthenticated = client.get(f"/api/v1/alarms/{alarm.id}/deliveries")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["code"] == "AUTH_MISSING_TOKEN"

    role = Role(
        tenant_id=admin.tenant_id,
        code="device-viewer",
        name="Device Viewer",
        permissions=["device.device.read"],
    )
    user = User(
        tenant_id=admin.tenant_id,
        username="device-viewer",
        password_hash=hash_password("viewer123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
        )
    )
    db.commit()
    headers = {
        "Authorization": f"Bearer {create_access_token(user.id, admin.tenant_id)}"
    }
    forbidden = client.get(
        f"/api/v1/alarms/{alarm.id}/deliveries", headers=headers
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "PERM_DENIED"


def test_alarm_delivery_falls_back_when_channel_row_is_gone(
    client, db, admin, auth_headers
):
    device = _device(db, admin.tenant_id, "DEV-DEL-GONE")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm
    channel = _channel(db, admin.tenant_id, "removed")
    row = _delivery(db, alarm, channel, status="failed", attempts=1)

    db.delete(channel)
    db.commit()

    response = client.get(
        f"/api/v1/alarms/{alarm.id}/deliveries", headers=auth_headers
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == row.id
    assert items[0]["channel_id"] == row.channel_id
    assert items[0]["channel_name"] == f"#{row.channel_id}"


def test_alarm_assignment_notes_and_summary(
    client, db, admin, auth_headers
):
    device = _device(db, admin.tenant_id, "DEV-ASSIGN")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm

    assigned = client.post(
        f"/api/v1/alarms/{alarm.id}/assign",
        json={"user_id": admin.id},
        headers=auth_headers,
    )
    assert assigned.status_code == 200, assigned.text
    body = assigned.json()
    assert body["assigned_to"] == admin.id
    assert body["assignee_name"] == admin.username
    assert body["rule_name"] == rule.name
    assert body["device_code"] == "DEV-ASSIGN"
    assert body["sla_due_at"] is not None

    noted = client.post(
        f"/api/v1/alarms/{alarm.id}/notes",
        json={"message": "已到现场, 检查传感器"},
        headers=auth_headers,
    )
    assert noted.status_code == 200, noted.text
    assert noted.json()["type"] == "comment"

    detail = client.get(
        f"/api/v1/alarms/{alarm.id}", headers=auth_headers
    ).json()
    assert detail["assigned_to"] == admin.id
    assert any(
        event["type"] == "comment"
        and "已到现场" in (event["message"] or "")
        for event in detail["events"]
    )

    summary = client.get(
        "/api/v1/alarms/summary", headers=auth_headers
    )
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert data["active"] >= 1
    assert data["by_assignee"][0]["assigned_to"] == admin.id
    assert data["by_assignee"][0]["total"] >= 1


def test_alarm_bulk_ack_and_resolve(client, db, admin, auth_headers):
    first = _trigger(
        db, _rule(db, admin.tenant_id), _device(db, admin.tenant_id, "BULK-A")
    ).alarm
    second = _trigger(
        db, _rule(db, admin.tenant_id), _device(db, admin.tenant_id, "BULK-B")
    ).alarm

    acked = client.post(
        "/api/v1/alarms/bulk-ack",
        json={"ids": [first.id, second.id]},
        headers=auth_headers,
    )
    assert acked.status_code == 200, acked.text
    assert acked.json()["updated"] == 2

    assigned = client.post(
        "/api/v1/alarms/bulk-assign",
        json={"ids": [first.id, second.id], "user_id": admin.id},
        headers=auth_headers,
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["updated"] == 2
    for alarm_id in (first.id, second.id):
        detail = client.get(
            f"/api/v1/alarms/{alarm_id}", headers=auth_headers
        ).json()
        assert detail["assigned_to"] == admin.id

    resolved = client.post(
        "/api/v1/alarms/bulk-resolve",
        json={"ids": [first.id, second.id]},
        headers=auth_headers,
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["updated"] == 2

    for alarm_id in (first.id, second.id):
        detail = client.get(
            f"/api/v1/alarms/{alarm_id}", headers=auth_headers
        ).json()
        assert detail["status"] == "resolved"


def test_alarm_overdue_filter_and_severity_sort(
    client, db, admin, auth_headers
):
    old = datetime.now(UTC) - timedelta(hours=5)
    info_device = _device(db, admin.tenant_id, "SORT-INFO")
    critical_device = _device(db, admin.tenant_id, "SORT-CRIT")
    info = _trigger(
        db,
        _rule(db, admin.tenant_id, severity="info"),
        info_device,
    ).alarm
    critical = _trigger(
        db,
        _rule(db, admin.tenant_id, severity="critical"),
        critical_device,
    ).alarm
    for alarm in (info, critical):
        alarm.first_triggered_at = old
        alarm.sla_due_at = old
    db.commit()

    overdue = client.get(
        "/api/v1/alarms?overdue=true&limit=10", headers=auth_headers
    )
    assert overdue.status_code == 200, overdue.text
    ids = {item["id"] for item in overdue.json()["items"]}
    assert {info.id, critical.id} <= ids

    sorted_page = client.get(
        "/api/v1/alarms?sort=severity&limit=10", headers=auth_headers
    )
    assert sorted_page.status_code == 200, sorted_page.text
    assert sorted_page.json()["items"][0]["severity"] == "critical"


def test_maintenance_window_silences_without_notification(db, admin):
    from induhub.modules.rules.models import MaintenanceWindow

    device = _device(db, admin.tenant_id, "MAINT-DEV")
    channel = _channel(db, admin.tenant_id, "maint-hook")
    rule = _rule(
        db,
        admin.tenant_id,
        actions=[
            {"type": "alarm", "message": "温度过高"},
            {"type": "notify", "channel_ids": [channel.id]},
        ],
    )
    now = datetime.now(UTC)
    db.add(
        MaintenanceWindow(
            tenant_id=admin.tenant_id,
            name="年度检修",
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=1),
            enabled=True,
        )
    )
    db.commit()
    result = _trigger(db, rule, device)
    db.refresh(result.alarm)
    assert result.alarm.status == "silenced"
    assert result.alarm.labels.get("maintenance") == "年度检修"
    deliveries = db.scalars(
        select(NotificationDelivery).where(
            NotificationDelivery.alarm_id == result.alarm.id
        )
    ).all()
    assert deliveries == []


def test_escalation_policy_notifies_unacknowledged_alarm_once(db, admin):
    from induhub.modules.rules import ops_service
    from induhub.modules.rules.models import AlarmEscalationPolicy

    device = _device(db, admin.tenant_id, "ESC-DEV")
    channel = _channel(db, admin.tenant_id, "esc-hook")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm
    alarm.first_triggered_at = datetime.now(UTC) - timedelta(minutes=30)
    policy = AlarmEscalationPolicy(
        tenant_id=admin.tenant_id,
        name="30m",
        after_minutes=10,
        channel_ids=[channel.id],
        severities=[],
        enabled=True,
    )
    db.add(policy)
    db.commit()
    assert ops_service.run_escalations(db) == 1
    db.refresh(alarm)
    assert alarm.escalated_at is not None
    rows = db.scalars(
        select(NotificationDelivery).where(
            NotificationDelivery.alarm_id == alarm.id
        )
    ).all()
    assert len(rows) == 1
    assert ops_service.run_escalations(db) == 0


def test_alarm_ops_endpoints(client, db, admin, auth_headers):
    now = datetime.now(UTC)
    created = client.post(
        "/api/v1/alarm-ops/maintenance-windows",
        headers=auth_headers,
        json={
            "name": "窗口",
            "starts_at": (now - timedelta(hours=1)).isoformat(),
            "ends_at": (now + timedelta(hours=1)).isoformat(),
            "enabled": True,
        },
    )
    assert created.status_code == 201, created.text
    window_id = created.json()["id"]
    listed = client.get(
        "/api/v1/alarm-ops/maintenance-windows", headers=auth_headers
    )
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == window_id
    channel = _channel(db, admin.tenant_id, "ops-hook")
    policy = client.post(
        "/api/v1/alarm-ops/escalations",
        headers=auth_headers,
        json={
            "name": "15m",
            "after_minutes": 15,
            "channel_ids": [channel.id],
            "severities": ["critical"],
            "enabled": True,
        },
    )
    assert policy.status_code == 201, policy.text
    assert policy.json()["channel_ids"] == [channel.id]
    deleted = client.delete(
        f"/api/v1/alarm-ops/maintenance-windows/{window_id}",
        headers=auth_headers,
    )
    assert deleted.status_code == 204


def test_maintenance_window_scope_only_silences_matching_device(db, admin):
    device_a = _device(db, admin.tenant_id, "MW-A")
    device_b = _device(db, admin.tenant_id, "MW-B")
    rule = _rule(db, admin.tenant_id)
    now = datetime.now(UTC)
    db.add(
        MaintenanceWindow(
            tenant_id=admin.tenant_id,
            name="A 线检修",
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=1),
            scope_type="device",
            scope_id=device_a.id,
            write_policy="allow",
            enabled=True,
        )
    )
    db.commit()

    first = _trigger(db, rule, device_a)
    second = _trigger(db, rule, device_b)
    assert first.alarm.status == "silenced"
    assert second.alarm.status == "active"


def test_storm_merge_collapses_device_alarms(db, admin):
    payload = {
        "name": "批量高温",
        "severity": "warning",
        "trigger": {"type": "telemetry", "point_code": "T01"},
        "condition": {
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
            "labels": {"site": "plant-a"},
        },
        "actions": [{"type": "alarm", "message": "温度过高 {value}"}],
        "merge_window_minutes": 1,
        "merge_threshold": 2,
    }
    rule = Rule(tenant_id=admin.tenant_id, **validate_rule_payload(payload))
    db.add(rule)
    db.commit()
    devices = [_device(db, admin.tenant_id, f"STORM-{index}") for index in range(4)]

    results = [_trigger(db, rule, device) for device in devices]
    assert results[0].created is True
    assert results[1].created is True
    assert results[2].created is True
    assert results[3].created is False
    storm = results[3].alarm
    assert storm.labels["storm"] is True
    assert storm.count == 4
    assert "STORM-0" in storm.labels["devices"]
    assert "STORM-3" in storm.labels["devices"]


def test_escalation_levels_and_on_call(client, auth_headers, db, admin):
    from induhub.modules.rules import ops_service
    from induhub.modules.rules.models import AlarmEscalation

    device = _device(db, admin.tenant_id, "ESC-1")
    rule = _rule(db, admin.tenant_id)
    alarm = _trigger(db, rule, device).alarm
    now = datetime.now(UTC)
    alarm.first_triggered_at = now - timedelta(minutes=20)
    db.commit()

    first_channel = _channel(db, admin.tenant_id, "l1")
    second_channel = _channel(db, admin.tenant_id, "l2")
    on_call_channel = _channel(db, admin.tenant_id, "oncall")

    policy = client.post(
        "/api/v1/alarm-ops/escalations",
        headers=auth_headers,
        json={
            "name": "两级升级",
            "levels": [
                {
                    "after_minutes": 5,
                    "channel_ids": [first_channel.id],
                },
                {
                    "after_minutes": 10,
                    "channel_ids": [second_channel.id],
                    "use_on_call": True,
                },
            ],
        },
    )
    assert policy.status_code == 201, policy.text
    assert len(policy.json()["levels"]) == 2

    on_call = client.post(
        "/api/v1/alarm-ops/on-call",
        headers=auth_headers,
        json={
            "name": "夜班",
            "channel_ids": [on_call_channel.id],
            "starts_at": (now - timedelta(hours=1)).isoformat(),
            "ends_at": (now + timedelta(hours=1)).isoformat(),
        },
    )
    assert on_call.status_code == 201, on_call.text

    assert ops_service.run_escalations(db, now=now) == 2
    claims = db.scalars(select(AlarmEscalation)).all()
    assert {claim.level for claim in claims} == {1, 2}
    events = db.scalars(
        select(AlarmEvent).where(AlarmEvent.alarm_id == alarm.id)
    ).all()
    assert len([event for event in events if event.type == "escalate"]) == 2
    deliveries = db.scalars(
        select(NotificationDelivery).where(
            NotificationDelivery.alarm_id == alarm.id
        )
    ).all()
    assert {row.channel_id for row in deliveries} == {
        first_channel.id,
        second_channel.id,
        on_call_channel.id,
    }
    assert ops_service.run_escalations(db, now=now) == 0
