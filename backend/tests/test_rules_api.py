"""Rule CRUD, validation, test endpoint and execution history."""

from __future__ import annotations

import copy

from induhub.core.security import create_access_token
from induhub.modules.iam.models import UserRole
from induhub.modules.rules.models import (
    Alarm,
    NotificationChannel,
    NotificationDelivery,
    Rule,
    RuleExecution,
)
from induhub.modules.tenant.models import Tenant


def _payload(**overrides) -> dict:
    payload = {
        "name": "高温告警",
        "severity": "critical",
        "enabled": True,
        "trigger": {
            "type": "telemetry",
            "point_code": "T01",
            "device_ids": [],
        },
        "condition": {
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
            "labels": {"site": "plant-a"},
        },
        "actions": [{"type": "alarm", "message": "温度过高 {value}"}],
    }
    payload.update(overrides)
    return payload


def _create(client, headers, payload=None) -> dict:
    response = client.post(
        "/api/v1/rules", headers=headers, json=payload or _payload()
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_rule_crud_round_trip(client, auth_headers):
    created = _create(client, auth_headers)
    rule_id = created["id"]
    assert created["enabled"] is True
    assert created["condition"]["labels"] == {"site": "plant-a"}

    listed = client.get("/api/v1/rules", headers=auth_headers).json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == rule_id
    assert listed["page"] == 1 and listed["limit"] == 20

    filtered = client.get(
        "/api/v1/rules",
        headers=auth_headers,
        params={"trigger_type": "telemetry", "enabled": True},
    ).json()
    assert filtered["total"] == 1
    no_match = client.get(
        "/api/v1/rules", headers=auth_headers, params={"enabled": False}
    ).json()
    assert no_match["total"] == 0
    wrong_type = client.get(
        "/api/v1/rules", headers=auth_headers, params={"trigger_type": "event"}
    ).json()
    assert wrong_type["total"] == 0

    updated = client.put(
        f"/api/v1/rules/{rule_id}",
        headers=auth_headers,
        json=_payload(
            name="更新后的规则",
            severity="warning",
            condition={
                "logic": "any",
                "conditions": [{"field": "value", "op": "lt", "value": 10}],
            },
        ),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "更新后的规则"
    assert updated.json()["condition"]["logic"] == "any"

    got = client.get(f"/api/v1/rules/{rule_id}", headers=auth_headers)
    assert got.status_code == 200
    assert got.json()["severity"] == "warning"

    deleted = client.delete(f"/api/v1/rules/{rule_id}", headers=auth_headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/rules/{rule_id}", headers=auth_headers).status_code == 404


def test_rule_note_crud_round_trip(client, auth_headers):
    created = _create(client, auth_headers, _payload(note="首版备注"))
    rule_id = created["id"]
    assert created["note"] == "首版备注"
    assert client.get(f"/api/v1/rules/{rule_id}", headers=auth_headers).json()[
        "note"
    ] == "首版备注"

    updated = client.put(
        f"/api/v1/rules/{rule_id}",
        headers=auth_headers,
        json=_payload(name="rename", note="更新备注"),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["note"] == "更新备注"

    # An update that omits the note keeps the stored value.
    preserved = client.put(
        f"/api/v1/rules/{rule_id}",
        headers=auth_headers,
        json=_payload(name="rename-again"),
    )
    assert preserved.status_code == 200, preserved.text
    assert preserved.json()["note"] == "更新备注"

    # An explicit null clears it.
    cleared = client.put(
        f"/api/v1/rules/{rule_id}",
        headers=auth_headers,
        json=_payload(note=None),
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["note"] is None


def test_rule_note_length_limit(client, auth_headers):
    at_limit = _create(
        client, auth_headers, _payload(name="note-512", note="x" * 512)
    )
    assert len(at_limit["note"]) == 512

    rejected = client.post(
        "/api/v1/rules",
        headers=auth_headers,
        json=_payload(name="note-513", note="x" * 513),
    )
    assert rejected.status_code == 422
    assert rejected.json()["details"]["field"] == "note"


def test_rule_pagination(client, auth_headers):
    for index in range(3):
        _create(client, auth_headers, _payload(name=f"rule-{index}"))
    page = client.get(
        "/api/v1/rules", headers=auth_headers, params={"page": 2, "limit": 2}
    ).json()
    assert page["total"] == 3
    assert page["page"] == 2
    assert len(page["items"]) == 1


def test_rule_severity_filter(client, auth_headers):
    _create(client, auth_headers, _payload(name="critical", severity="critical"))
    _create(client, auth_headers, _payload(name="info", severity="info"))
    filtered = client.get(
        "/api/v1/rules", headers=auth_headers, params={"severity": "critical"}
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["severity"] == "critical"


def test_invalid_rule_payload_is_rejected(client, auth_headers):
    bad = _payload(severity="high")
    response = client.post("/api/v1/rules", headers=auth_headers, json=bad)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALID_RULE"
    assert body["details"]["field"] == "severity"


def test_update_validates_payload(client, auth_headers):
    created = _create(client, auth_headers)
    response = client.put(
        f"/api/v1/rules/{created['id']}",
        headers=auth_headers,
        json=_payload(secrets={"nope": 1}),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_RULE"


def test_delete_conflicts_when_execution_exists(client, db, admin, auth_headers):
    created = _create(client, auth_headers)
    db.add(
        RuleExecution(
            tenant_id=admin.tenant_id,
            rule_id=created["id"],
            matched=False,
            summary={"conditions": []},
        )
    )
    db.commit()
    response = client.delete(
        f"/api/v1/rules/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_RULE_IN_USE"
    assert "停用" in response.json()["message"]


def test_rule_test_endpoint_has_no_side_effects(client, db, admin, auth_headers):
    created = _create(client, auth_headers)
    response = client.post(
        f"/api/v1/rules/{created['id']}/test",
        headers=auth_headers,
        json={
            "context": {
                "value": 90,
                "point_code": "T01",
                "device": {"code": "DEV-1"},
            }
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["trigger_matched"] is True
    assert body["note"] is None
    assert body["conditions"] == [
        {
            "field": "value",
            "op": "gt",
            "matched": True,
            "expected": 80,
            "actual": 90,
        }
    ]
    assert body["message"] == "温度过高 90"
    assert db.query(RuleExecution).count() == 0

    below = client.post(
        f"/api/v1/rules/{created['id']}/test",
        headers=auth_headers,
        json={"context": {"value": 70, "point_code": "T01"}},
    ).json()
    assert below["matched"] is False


def test_rule_test_previews_actions_without_side_effects(
    client, db, admin, auth_headers
):
    channel = NotificationChannel(
        tenant_id=admin.tenant_id,
        name="hook",
        type="webhook",
        config_encrypted="{}",
        enabled=True,
    )
    db.add(channel)
    db.commit()
    actions = [
        {
            "type": "alarm",
            "severity": "warning",
            "message": "温度过高 {value}",
        },
        {"type": "notify", "channel_ids": [channel.id]},
    ]
    created = _create(client, auth_headers, _payload(actions=actions))

    response = client.post(
        f"/api/v1/rules/{created['id']}/test",
        headers=auth_headers,
        json={"context": {"value": 90, "point_code": "T01"}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["side_effects"] is False
    assert body["would_create_alarm"] is True
    assert body["actions"] == [
        {"type": "alarm", "summary": "warning: 温度过高 {value}"},
        {"type": "notify", "summary": str(channel.id)},
    ]

    # The test endpoint must not persist executions, alarms or deliveries.
    assert db.query(RuleExecution).count() == 0
    assert db.query(Alarm).count() == 0
    assert db.query(NotificationDelivery).count() == 0

    below = client.post(
        f"/api/v1/rules/{created['id']}/test",
        headers=auth_headers,
        json={"context": {"value": 70, "point_code": "T01"}},
    ).json()
    assert below["matched"] is False
    assert below["would_create_alarm"] is False
    assert [item["type"] for item in below["actions"]] == ["alarm", "notify"]


def test_execution_detail_is_scoped_to_tenant_and_rule(
    client, db, admin, auth_headers
):
    created = _create(client, auth_headers)
    summary = {
        "conditions": [{"field": "value", "op": "gt", "matched": True}]
    }
    execution = RuleExecution(
        tenant_id=admin.tenant_id,
        rule_id=created["id"],
        matched=True,
        summary=summary,
    )
    db.add(execution)
    db.commit()

    response = client.get(
        f"/api/v1/rules/{created['id']}/executions/{execution.id}",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == execution.id
    assert body["rule_id"] == created["id"]
    assert body["matched"] is True
    assert body["summary"] == summary

    # An execution from another tenant is reported as missing, never as a
    # permission error that would confirm it exists.
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.flush()
    foreign = RuleExecution(
        tenant_id=other.id,
        rule_id=created["id"],
        matched=False,
        summary={},
    )
    db.add(foreign)
    db.commit()
    denied = client.get(
        f"/api/v1/rules/{created['id']}/executions/{foreign.id}",
        headers=auth_headers,
    )
    assert denied.status_code == 404
    assert denied.json()["code"] == "NOT_FOUND_RULE_EXECUTION"

    # An execution that belongs to a different rule of the same tenant is
    # also out of scope for this rule's detail route.
    sibling = _create(client, auth_headers, _payload(name="sibling"))
    sibling_execution = RuleExecution(
        tenant_id=admin.tenant_id,
        rule_id=sibling["id"],
        matched=True,
        summary={},
    )
    db.add(sibling_execution)
    db.commit()
    mismatched = client.get(
        f"/api/v1/rules/{created['id']}/executions/{sibling_execution.id}",
        headers=auth_headers,
    )
    assert mismatched.status_code == 404


def test_rule_test_applies_trigger_filters(client, auth_headers):
    created = _create(client, auth_headers)
    missing_point = client.post(
        f"/api/v1/rules/{created['id']}/test",
        headers=auth_headers,
        json={"context": {"value": 90}},
    ).json()
    assert missing_point["matched"] is False
    assert missing_point["trigger_matched"] is False
    assert missing_point["message"] == ""

    device_filtered = _create(
        client,
        auth_headers,
        _payload(
            name="device-scoped",
            trigger={"type": "telemetry", "device_ids": [42]},
        ),
    )
    noted = client.post(
        f"/api/v1/rules/{device_filtered['id']}/test",
        headers=auth_headers,
        json={"context": {"value": 90}},
    ).json()
    assert noted["matched"] is True
    assert noted["trigger_matched"] is True
    assert noted["note"] is not None


def test_rule_write_validates_notification_channels(
    client, db, admin, auth_headers
):
    actions = [
        {"type": "alarm", "message": "温度过高 {value}"},
        {"type": "notify", "channel_ids": [9999]},
    ]
    rejected = client.post(
        "/api/v1/rules",
        headers=auth_headers,
        json=_payload(actions=actions),
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "VALID_RULE_CHANNEL"
    assert rejected.json()["details"]["channel_ids"] == [9999]

    channel = NotificationChannel(
        tenant_id=admin.tenant_id,
        name="hook",
        type="webhook",
        config_encrypted="{}",
        enabled=True,
    )
    db.add(channel)
    db.commit()
    actions[1]["channel_ids"] = [channel.id]
    accepted = client.post(
        "/api/v1/rules",
        headers=auth_headers,
        json=_payload(actions=actions),
    )
    assert accepted.status_code == 201
    rule_id = accepted.json()["id"]

    # A disabled channel blocks new/enabled rules but not an update that only
    # disables an existing rule.
    channel.enabled = False
    db.commit()
    new_with_disabled = client.post(
        "/api/v1/rules",
        headers=auth_headers,
        json=_payload(actions=actions),
    )
    assert new_with_disabled.status_code == 422
    assert new_with_disabled.json()["code"] == "VALID_RULE_CHANNEL"

    disabled_rule = client.put(
        f"/api/v1/rules/{rule_id}",
        headers=auth_headers,
        json=_payload(actions=actions, enabled=False),
    )
    assert disabled_rule.status_code == 200
    assert disabled_rule.json()["enabled"] is False

    reenabled = client.put(
        f"/api/v1/rules/{rule_id}",
        headers=auth_headers,
        json=_payload(actions=actions, enabled=True),
    )
    assert reenabled.status_code == 422
    assert reenabled.json()["code"] == "VALID_RULE_CHANNEL"


def test_rule_writes_require_tenant_scope(client, db, admin, auth_headers):
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device"
    relation.scope_id = 7
    db.commit()
    scoped_headers = {
        "Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"
    }

    denied = client.post(
        "/api/v1/rules", headers=scoped_headers, json=_payload()
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"

    # Reads remain tenant-wide.
    assert client.get("/api/v1/rules", headers=scoped_headers).status_code == 200


def test_rule_test_rejects_oversized_context(client, auth_headers):
    created = _create(client, auth_headers)
    response = client.post(
        f"/api/v1/rules/{created['id']}/test",
        headers=auth_headers,
        json={"context": {"value": "x" * 70000}},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_RULE_CONTEXT"


def test_execution_history_exposes_only_summary_fields(client, db, admin, auth_headers):
    created = _create(client, auth_headers)
    db.add_all(
        [
            RuleExecution(
                tenant_id=admin.tenant_id,
                rule_id=created["id"],
                matched=True,
                summary={
                    "conditions": [
                        {"field": "value", "op": "gt", "matched": True}
                    ]
                },
            ),
            RuleExecution(
                tenant_id=admin.tenant_id,
                rule_id=created["id"],
                matched=False,
                error="boom",
                summary={"error": "boom"},
            ),
        ]
    )
    db.commit()

    listed = client.get(
        f"/api/v1/rules/{created['id']}/executions", headers=auth_headers
    )
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 2
    for item in body["items"]:
        assert set(item) == {
            "device_id",
            "matched",
            "error",
            "created_at",
            "summary",
        }
    assert body["items"][0]["error"] == "boom"
    assert "message" not in body["items"][0]["summary"]


def test_rules_are_tenant_isolated(client, db, admin, auth_headers):
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.flush()
    foreign = Rule(
        tenant_id=other.id,
        name="foreign",
        enabled=True,
        trigger={"type": "telemetry"},
        condition={"logic": "all", "conditions": []},
        actions=[{"type": "alarm", "severity": "info", "message": "x"}],
        severity="info",
    )
    db.add(foreign)
    db.commit()

    listed = client.get("/api/v1/rules", headers=auth_headers).json()
    assert listed["total"] == 0
    denied = client.get(f"/api/v1/rules/{foreign.id}", headers=auth_headers)
    assert denied.status_code == 403


def test_update_is_full_replace(client, auth_headers):
    created = _create(client, auth_headers)
    replacement = _payload(
        name="replacement",
        enabled=False,
        trigger={"type": "shadow"},
        condition={
            "logic": "any",
            "conditions": [{"field": "reported.temp", "op": "gte", "value": 1}],
        },
        actions=[{"type": "alarm", "message": "new"}],
    )
    response = client.put(
        f"/api/v1/rules/{created['id']}",
        headers=auth_headers,
        json=copy.deepcopy(replacement),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["trigger"]["type"] == "shadow"
    assert body["enabled"] is False
    assert body["condition"]["conditions"][0]["field"] == "reported.temp"


def test_rule_simulate_unsaved_has_no_side_effects(client, db, auth_headers):
    payload = {
        "rule": {
            "name": "未保存高温规则",
            "severity": "warning",
            "trigger": {"type": "telemetry", "point_code": "T01"},
            "condition": {
                "logic": "all",
                "conditions": [{"field": "value", "op": "gt", "value": 80}],
            },
            "actions": [
                {"type": "alarm", "message": "温度过高 {value}"},
            ],
        },
        "context": {"value": 90, "point_code": "T01"},
    }
    response = client.post(
        "/api/v1/rules/simulate", headers=auth_headers, json=payload
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["side_effects"] is False
    assert body["would_create_alarm"] is True
    assert body["summary"].startswith("当 ")
    assert body["conditions"][0]["expected"] == 80
    assert body["conditions"][0]["actual"] == 90
    assert db.query(RuleExecution).count() == 0
    assert db.query(Alarm).count() == 0


def test_rule_list_includes_deterministic_summary(client, auth_headers):
    created = client.post(
        "/api/v1/rules", headers=auth_headers, json=_payload()
    )
    assert created.status_code == 201, created.text
    listed = client.get("/api/v1/rules", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    summary = listed.json()["items"][0]["summary"]
    assert "当 " in summary
    assert "生成严重告警" in summary
