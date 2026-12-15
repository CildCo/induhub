"""Rule DSL validation, evaluation and schema tests."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

import induhub.models  # noqa: F401
from induhub.core.db import Base
from induhub.core.errors import AppError
from induhub.modules.rules.dsl import validate_rule_payload
from induhub.modules.rules.evaluator import (
    MISSING,
    alarm_fingerprint,
    compare,
    evaluate_rule,
    resolve_field,
)

BACKEND = Path(__file__).resolve().parents[1]
REVISION = "0014_p2c_rules"
PREVIOUS = "0013_p2b_ota"
PERMISSION_REVISION = "0015_p2c_tenant_perms"
RULE_NOTE_REVISION = "0024_p3_rule_note"
RULE_NOTE_PREVIOUS = "0023_p3_audit_trace"
RULE_TABLES = {
    "rule",
    "rule_execution",
    "alarm",
    "alarm_event",
    "notification_channel",
    "notification_delivery",
}


def _payload() -> dict:
    return {
        "name": "高温告警",
        "severity": "critical",
        "trigger": {
            "type": "telemetry",
            "point_code": "T01",
            "device_ids": [1, 2],
        },
        "condition": {
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
            "labels": {"site": "plant-a"},
        },
        "actions": [
            {"type": "alarm", "message": "温度过高 {value}"},
            {"type": "notify", "channel_ids": [1]},
        ],
    }


def _with(mutator) -> dict:
    payload = copy.deepcopy(_payload())
    mutator(payload)
    return payload


def _invalid(
    payload: dict, field: str | None = None, code: str = "VALID_RULE"
) -> AppError:
    with pytest.raises(AppError) as caught:
        validate_rule_payload(payload)
    error = caught.value
    assert error.code == code
    assert error.status_code == 422
    assert "field" in error.details
    if field is not None:
        assert error.details["field"] == field
    return error


# ---------------------------------------------------------------------------
# DSL: valid payloads and normalization
# ---------------------------------------------------------------------------


def test_valid_payload_is_normalized_with_defaults():
    payload = _payload()
    normalized = validate_rule_payload(payload)

    assert normalized == {
        "name": "高温告警",
        "note": None,
        "severity": "critical",
        "enabled": True,
        "trigger": {
            "type": "telemetry",
            "device_ids": [1, 2],
            "group_id": None,
            "tag_key": None,
            "tag_value": None,
            "point_code": "T01",
            "event_key": None,
            "service": None,
        },
        "condition": {
            "logic": "all",
            "conditions": [{"field": "value", "op": "gt", "value": 80}],
            "window_seconds": None,
            "min_count": None,
            "labels": {"site": "plant-a"},
        },
        "actions": [
            {"type": "alarm", "severity": "critical", "message": "温度过高 {value}"},
            {"type": "notify", "channel_ids": [1]},
        ],
    }


def test_alarm_severity_defaults_to_rule_severity():
    payload = _payload()
    payload["severity"] = "warning"
    normalized = validate_rule_payload(payload)
    assert normalized["actions"][0]["severity"] == "warning"


def test_explicit_alarm_severity_is_kept():
    payload = _payload()
    payload["actions"][0]["severity"] = "info"
    assert validate_rule_payload(payload)["actions"][0]["severity"] == "info"


def test_all_trigger_types_and_explicit_nulls_are_accepted():
    for trigger_type in ("telemetry", "event", "shadow", "command"):
        payload = _payload()
        payload["trigger"] = {
            "type": trigger_type,
            "device_ids": [],
            "group_id": None,
            "tag_key": None,
            "tag_value": None,
            "point_code": None,
            "event_key": None,
            "service": None,
        }
        assert validate_rule_payload(payload)["trigger"]["type"] == trigger_type


def test_window_and_count_explicit_nulls_are_accepted():
    payload = _payload()
    payload["condition"]["window_seconds"] = None
    payload["condition"]["min_count"] = None
    normalized = validate_rule_payload(payload)
    assert normalized["condition"]["window_seconds"] is None
    assert normalized["condition"]["min_count"] is None


def test_validation_does_not_mutate_input_on_success():
    payload = _payload()
    snapshot = copy.deepcopy(payload)
    validate_rule_payload(payload)
    assert payload == snapshot


def test_validation_does_not_mutate_input_on_failure():
    payload = _payload()
    payload["name"] = ""
    snapshot = copy.deepcopy(payload)
    _invalid(payload, "name")
    assert payload == snapshot


def test_normalized_copy_is_independent_of_input():
    payload = _payload()
    normalized = validate_rule_payload(payload)
    normalized["trigger"]["device_ids"].append(3)
    normalized["condition"]["conditions"][0]["value"] = 0
    normalized["actions"][1]["channel_ids"].append(2)
    normalized["condition"]["labels"]["site"] = "changed"
    assert payload == _payload()


def test_payload_must_be_object():
    _invalid("not-an-object", "payload")


def test_unknown_top_level_key_is_rejected():
    _invalid(_with(lambda p: p.update(extra=True)), "extra")


# ---------------------------------------------------------------------------
# DSL: name, severity, enabled
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    ["", "x" * 129, 123, None],
    ids=["empty", "too-long", "not-string", "none"],
)
def test_invalid_name(value):
    _invalid(_with(lambda p: p.__setitem__("name", value)), "name")


@pytest.mark.parametrize(
    "value",
    ["", "high", "CRITICAL", 1, None],
    ids=["empty", "unknown", "uppercase", "not-string", "none"],
)
def test_invalid_severity(value):
    _invalid(_with(lambda p: p.__setitem__("severity", value)), "severity")


@pytest.mark.parametrize(
    "value", [0, 1, "true", None, []], ids=["zero", "one", "string", "none", "list"]
)
def test_invalid_enabled(value):
    _invalid(_with(lambda p: p.__setitem__("enabled", value)), "enabled")


def test_note_is_optional_and_normalized():
    payload = _payload()
    payload["note"] = "现场调试备注"
    assert validate_rule_payload(payload)["note"] == "现场调试备注"

    assert validate_rule_payload(_payload())["note"] is None
    payload["note"] = None
    assert validate_rule_payload(payload)["note"] is None


def test_note_length_limit():
    payload = _payload()
    payload["note"] = "x" * 512
    assert validate_rule_payload(payload)["note"] == "x" * 512
    payload["note"] = "x" * 513
    _invalid(payload, "note")


@pytest.mark.parametrize(
    "value", ["", 1, [], {}], ids=["empty", "int", "list", "object"]
)
def test_invalid_note(value):
    _invalid(_with(lambda p: p.__setitem__("note", value)), "note")


# ---------------------------------------------------------------------------
# DSL: trigger
# ---------------------------------------------------------------------------


def test_missing_trigger():
    _invalid(_with(lambda p: p.pop("trigger")), "trigger")


@pytest.mark.parametrize(
    "value",
    [None, [], "telemetry", {"type": "telemetry", "unknown": 1}],
    ids=["none", "list", "string", "unknown-key"],
)
def test_invalid_trigger_shape(value):
    _invalid(_with(lambda p: p.__setitem__("trigger", value)))


@pytest.mark.parametrize(
    "value",
    [None, "", "http", 1],
    ids=["none", "empty", "unknown", "not-string"],
)
def test_invalid_trigger_type(value):
    payload = _with(lambda p: p["trigger"].__setitem__("type", value))
    _invalid(payload, "trigger.type")


def test_unknown_trigger_key_is_rejected():
    payload = _with(lambda p: p["trigger"].__setitem__("topic", "x"))
    _invalid(payload, "trigger.topic")


@pytest.mark.parametrize(
    "value,field",
    [
        ("1", "trigger.device_ids"),
        (None, "trigger.device_ids"),
        ([True], "trigger.device_ids[0]"),
        ([0], "trigger.device_ids[0]"),
        ([-1], "trigger.device_ids[0]"),
        (["1"], "trigger.device_ids[0]"),
        ([1, 1], "trigger.device_ids"),
        (list(range(1, 102)), "trigger.device_ids"),
    ],
    ids=[
        "string",
        "none",
        "bool",
        "zero",
        "negative",
        "numeric-string",
        "duplicate",
        "too-many",
    ],
)
def test_invalid_device_ids(value, field):
    payload = _with(lambda p: p["trigger"].__setitem__("device_ids", value))
    _invalid(payload, field)


@pytest.mark.parametrize(
    "value",
    [True, 0, -1, "1", 1.5],
    ids=["bool", "zero", "negative", "string", "float"],
)
def test_invalid_group_id(value):
    payload = _with(lambda p: p["trigger"].__setitem__("group_id", value))
    _invalid(payload, "trigger.group_id")


@pytest.mark.parametrize(
    "key", ["tag_key", "tag_value", "point_code", "event_key", "service"]
)
@pytest.mark.parametrize("value", ["", 1, "x"], ids=["empty", "not-string", "ok"])
def test_trigger_string_filters(key, value):
    payload = _with(lambda p: p["trigger"].__setitem__(key, value))
    if value == "x":
        normalized = validate_rule_payload(payload)
        assert normalized["trigger"][key] == "x"
    elif value == "":
        _invalid(payload, f"trigger.{key}")
    else:
        _invalid(payload, f"trigger.{key}")


@pytest.mark.parametrize(
    "key,length",
    [("tag_key", 65), ("tag_value", 257), ("point_code", 65), ("event_key", 65), ("service", 65)],
)
def test_trigger_string_filter_length_limit(key, length):
    payload = _with(lambda p: p["trigger"].__setitem__(key, "x" * length))
    _invalid(payload, f"trigger.{key}")


# ---------------------------------------------------------------------------
# DSL: condition
# ---------------------------------------------------------------------------


def test_missing_condition():
    _invalid(_with(lambda p: p.pop("condition")), "condition")


@pytest.mark.parametrize(
    "value", [None, [], "condition"], ids=["none", "list", "string"]
)
def test_invalid_condition_shape(value):
    _invalid(_with(lambda p: p.__setitem__("condition", value)), "condition")


def test_unknown_condition_key_is_rejected():
    payload = _with(lambda p: p["condition"].__setitem__("window", 1))
    _invalid(payload, "condition.window")


@pytest.mark.parametrize(
    "value", [None, "", "ALL", 1], ids=["none", "empty", "uppercase", "int"]
)
def test_invalid_logic(value):
    payload = _with(lambda p: p["condition"].__setitem__("logic", value))
    _invalid(payload, "condition.logic")


@pytest.mark.parametrize(
    "value,field",
    [
        (None, "condition.conditions"),
        ("x", "condition.conditions"),
        ([], "condition.conditions"),
        ([{"field": "value", "op": "eq", "value": 1}] * 21, "condition.conditions"),
        ([None], "condition.conditions[0]"),
        ([{"field": "value", "op": "eq", "value": 1, "x": 1}], "condition.conditions[0].x"),
    ],
    ids=["none", "string", "empty", "too-many", "non-object", "unknown-key"],
)
def test_invalid_conditions(value, field):
    payload = _with(lambda p: p["condition"].__setitem__("conditions", value))
    _invalid(payload, field)


@pytest.mark.parametrize(
    "field",
    [
        "Value",
        "1value",
        "a..b",
        "a.",
        ".a",
        "a-b",
        "a b",
        "params.0",
        "device.0.code",
        "value\n",
        "",
        None,
        1,
    ],
    ids=[
        "uppercase",
        "leading-digit",
        "double-dot",
        "trailing-dot",
        "leading-dot",
        "hyphen",
        "space",
        "numeric-segment",
        "numeric-nested-segment",
        "trailing-newline",
        "empty",
        "none",
        "int",
    ],
)
def test_invalid_condition_field(field):
    payload = _payload()
    payload["condition"]["conditions"] = [{"field": field, "op": "eq", "value": 1}]
    _invalid(payload, "condition.conditions[0].field")


def test_field_path_length_limit():
    path_127 = "a" + ".b" * 63
    assert len(path_127) == 127
    path_128 = path_127 + "c"
    assert len(path_128) == 128

    payload = _payload()
    payload["condition"]["conditions"] = [
        {"field": path_128, "op": "exists", "value": True}
    ]
    assert (
        validate_rule_payload(payload)["condition"]["conditions"][0]["field"]
        == path_128
    )

    payload["condition"]["conditions"] = [
        {"field": path_128 + "d", "op": "exists", "value": True}
    ]
    _invalid(payload, "condition.conditions[0].field")


@pytest.mark.parametrize(
    "field,op",
    [
        ("value", None),
        ("value", ""),
        ("value", "between"),
        ("value", "GT"),
        ("value", 1),
        ("device.code", "eq"),
        ("params.inner.temp", "gte"),
        ("_private", "lt"),
    ],
    ids=[
        "none",
        "empty",
        "unknown",
        "uppercase",
        "int",
        "nested",
        "deep-nested",
        "underscore",
    ],
)
def test_condition_op_validation(field, op):
    payload = _payload()
    payload["condition"]["conditions"] = [{"field": field, "op": op, "value": 1}]
    if op in {"eq", "gte", "lt"}:
        validate_rule_payload(payload)
    else:
        _invalid(payload, "condition.conditions[0].op")


def test_condition_value_is_required():
    payload = _payload()
    payload["condition"]["conditions"] = [{"field": "value", "op": "eq"}]
    _invalid(payload, "condition.conditions[0].value")


@pytest.mark.parametrize(
    "op,value",
    [
        ("in", "1,2"),
        ("in", {"a": 1}),
        ("in", None),
        ("exists", 1),
        ("exists", "true"),
        ("exists", None),
        ("contains", 1),
        ("contains", {"a": 1}),
        ("contains", None),
    ],
    ids=[
        "in-string",
        "in-object",
        "in-none",
        "exists-int",
        "exists-string",
        "exists-none",
        "contains-int",
        "contains-object",
        "contains-none",
    ],
)
def test_invalid_operator_value_types(op, value):
    payload = _payload()
    payload["condition"]["conditions"] = [{"field": "value", "op": op, "value": value}]
    _invalid(payload, "condition.conditions[0].value")


def test_valid_operator_value_types():
    for op, value in (
        ("in", [1, 2]),
        ("exists", True),
        ("contains", "abc"),
        ("contains", ["a", "b"]),
        ("eq", None),
        ("ne", {"a": 1}),
        ("gt", 1.5),
    ):
        payload = _payload()
        payload["condition"]["conditions"] = [
            {"field": "value", "op": op, "value": value}
        ]
        assert validate_rule_payload(payload)["condition"]["conditions"][0] == {
            "field": "value",
            "op": op,
            "value": value,
        }


def _nested_value(layers: int) -> dict:
    value: object = 1
    for _ in range(layers):
        value = {"a": value}
    return value  # type: ignore[return-value]


def _condition_with_value(value, op: str = "eq") -> dict:
    payload = _payload()
    payload["condition"]["conditions"] = [{"field": "value", "op": op, "value": value}]
    return payload


def test_condition_value_depth_limit():
    # 15 container layers put the scalar at depth 16 (the maximum).
    validate_rule_payload(_condition_with_value(_nested_value(15)))
    _invalid(_condition_with_value(_nested_value(16)), "condition.conditions[0].value")


def test_condition_value_node_limit():
    # A list container plus 63 scalars = 64 nodes.
    validate_rule_payload(_condition_with_value(list(range(63))))
    _invalid(
        _condition_with_value(list(range(64))), "condition.conditions[0].value"
    )


def test_condition_value_byte_limit():
    # JSON quotes add two bytes: 2046 + 2 == 2048.
    validate_rule_payload(_condition_with_value("a" * 2046))
    _invalid(
        _condition_with_value("a" * 2047), "condition.conditions[0].value"
    )


def test_in_value_list_limit():
    validate_rule_payload(_condition_with_value(list(range(100)), op="in"))
    _invalid(
        _condition_with_value(list(range(101)), op="in"),
        "condition.conditions[0].value",
    )


def test_deeply_nested_value_is_rejected_without_crashing():
    # The iterative depth guard rejects this before any recursive JSON
    # encoding, so validation cannot raise RecursionError.
    _invalid(
        _condition_with_value(_nested_value(3000)), "condition.conditions[0].value"
    )


@pytest.mark.parametrize(
    "key,value,field",
    [
        ("window_seconds", 60, "condition.window_seconds"),
        ("window_seconds", 0, "condition.window_seconds"),
        ("min_count", 2, "condition.min_count"),
        ("min_count", 1, "condition.min_count"),
    ],
)
def test_window_and_count_are_rejected(key, value, field):
    payload = _with(lambda p: p["condition"].__setitem__(key, value))
    _invalid(
        payload,
        field,
        code="VALID_RULE_WINDOW_UNSUPPORTED",
    )


@pytest.mark.parametrize(
    "labels,field",
    [
        ([], "condition.labels"),
        ({"a": 1}, "condition.labels.a"),
        ({"a": "x" * 129}, "condition.labels.a"),
        ({"x" * 65: "a"}, None),
        ({1: "a"}, None),
        ({f"k{i}": "v" for i in range(21)}, "condition.labels"),
    ],
    ids=[
        "list",
        "non-string-value",
        "value-too-long",
        "key-too-long",
        "non-string-key",
        "too-many",
    ],
)
def test_invalid_labels(labels, field):
    payload = _with(lambda p: p["condition"].__setitem__("labels", labels))
    error = _invalid(payload)
    if field is not None:
        assert error.details["field"] == field


def test_labels_default_to_empty_object():
    payload = _payload()
    payload["condition"].pop("labels")
    assert validate_rule_payload(payload)["condition"]["labels"] == {}


# ---------------------------------------------------------------------------
# DSL: actions
# ---------------------------------------------------------------------------


def test_missing_actions():
    _invalid(_with(lambda p: p.pop("actions")), "actions")


@pytest.mark.parametrize(
    "value,field",
    [
        (None, "actions"),
        ("alarm", "actions"),
        ([], "actions"),
        ([{"type": "notify", "channel_ids": [1]}] * 11, "actions"),
        ([None], "actions[0]"),
        ([{"type": "email"}], "actions[0].type"),
        ([{}], "actions[0].type"),
    ],
    ids=["none", "string", "empty", "too-many", "non-object", "unknown-type", "no-type"],
)
def test_invalid_actions(value, field):
    _invalid(_with(lambda p: p.__setitem__("actions", value)), field)


def test_two_alarm_actions_are_rejected():
    payload = _payload()
    payload["actions"] = [
        {"type": "alarm", "message": "a"},
        {"type": "alarm", "message": "b"},
    ]
    _invalid(payload, "actions")


@pytest.mark.parametrize(
    "action,field",
    [
        ({"type": "alarm"}, "actions[0].message"),
        ({"type": "alarm", "message": ""}, "actions[0].message"),
        ({"type": "alarm", "message": "x" * 513}, "actions[0].message"),
        ({"type": "alarm", "message": "x", "severity": "high"}, "actions[0].severity"),
        ({"type": "alarm", "message": "x", "channel_ids": [1]}, "actions[0].channel_ids"),
    ],
    ids=["missing-message", "empty-message", "long-message", "bad-severity", "unknown-key"],
)
def test_invalid_alarm_action(action, field):
    payload = _payload()
    payload["actions"] = [action]
    _invalid(payload, field)


def test_alarm_message_allows_documented_placeholder_roots():
    roots = [
        "value",
        "quality",
        "point_code",
        "event_key",
        "level",
        "params.temp",
        "reported.temp",
        "desired.temp",
        "delta.temp",
        "status",
        "service",
        "device.code",
    ]
    payload = _payload()
    payload["actions"][0]["message"] = " ".join(f"{{{root}}}" for root in roots)
    assert validate_rule_payload(payload)["actions"][0]["message"]


@pytest.mark.parametrize(
    "message",
    [
        "温度 {nope}",
        "温度 {params.0}",
        "温度 {device.0.code}",
        "温度 {foo bar}",
        "温度 {}",
        "温度 {" + "a" * 129 + "}",
    ],
    ids=[
        "unknown-root",
        "numeric-segment",
        "numeric-nested",
        "space-in-token",
        "empty-token",
        "too-long-token",
    ],
)
def test_invalid_alarm_message_placeholders(message):
    payload = _payload()
    payload["actions"] = [{"type": "alarm", "message": message}]
    _invalid(payload, "actions[0].message")


@pytest.mark.parametrize(
    "channel_ids,field",
    [
        (None, "actions[0].channel_ids"),
        ("1", "actions[0].channel_ids"),
        ([], "actions[0].channel_ids"),
        ([0], "actions[0].channel_ids[0]"),
        ([-1], "actions[0].channel_ids[0]"),
        ([True], "actions[0].channel_ids[0]"),
        (["1"], "actions[0].channel_ids[0]"),
        ([1, 1], "actions[0].channel_ids"),
        (list(range(1, 22)), "actions[0].channel_ids"),
    ],
    ids=[
        "none",
        "string",
        "empty",
        "zero",
        "negative",
        "bool",
        "numeric-string",
        "duplicate",
        "too-many",
    ],
)
def test_invalid_notify_channel_ids(channel_ids, field):
    payload = _payload()
    payload["actions"] = [{"type": "notify", "channel_ids": channel_ids}]
    _invalid(payload, field)


def test_notify_rejects_alarm_only_keys():
    payload = _payload()
    payload["actions"] = [
        {"type": "notify", "channel_ids": [1], "message": "oops"}
    ]
    _invalid(payload, "actions[0].message")


def test_notify_only_rule_is_rejected():
    payload = _payload()
    payload["actions"] = [{"type": "notify", "channel_ids": [1, 2]}]
    _invalid(payload, "actions")


def test_exact_maxima_are_accepted():
    payload = _payload()
    payload["name"] = "x" * 128
    payload["trigger"]["device_ids"] = list(range(1, 101))
    payload["condition"]["conditions"] = [
        {"field": "value", "op": "eq", "value": 1} for _ in range(20)
    ]
    payload["condition"]["labels"] = {f"k{i}": "v" for i in range(20)}
    payload["actions"] = [{"type": "alarm", "message": "x" * 512}]
    for index in range(9):
        channel_ids = list(range(1, 21)) if index == 0 else [1]
        payload["actions"].append(
            {"type": "notify", "channel_ids": channel_ids}
        )

    normalized = validate_rule_payload(payload)
    assert len(normalized["name"]) == 128
    assert len(normalized["trigger"]["device_ids"]) == 100
    assert len(normalized["condition"]["conditions"]) == 20
    assert len(normalized["condition"]["labels"]) == 20
    assert len(normalized["actions"]) == 10
    assert len(normalized["actions"][0]["message"]) == 512
    assert normalized["actions"][1]["channel_ids"] == list(range(1, 21))


# ---------------------------------------------------------------------------
# Evaluator: field resolution and comparisons
# ---------------------------------------------------------------------------


def test_resolve_field_dotted_paths():
    context = {
        "value": 42,
        "device": {"code": "dev-1", "lifecycle_status": "active"},
        "params": {"nested": {"x": 1}},
        "none_value": None,
    }
    assert resolve_field(context, "value") == 42
    assert resolve_field(context, "device.code") == "dev-1"
    assert resolve_field(context, "params.nested.x") == 1
    assert resolve_field(context, "none_value") is None


def test_resolve_field_missing_or_invalid():
    context = {"device": {"code": "dev-1"}, "scalar": 5, "items": [1]}
    assert resolve_field(context, "missing") is MISSING
    assert resolve_field(context, "device.missing") is MISSING
    assert resolve_field(context, "scalar.child") is MISSING
    assert resolve_field(context, "items.0") is MISSING
    assert resolve_field(context, "") is MISSING
    assert resolve_field(context, None) is MISSING
    assert resolve_field(None, "value") is MISSING
    assert resolve_field([("value", 1)], "value") is MISSING


@pytest.mark.parametrize(
    "op,actual,expected,result",
    [
        ("eq", 80, 80, True),
        ("eq", 80, 80.0, True),
        ("eq", "80", 80, False),
        ("eq", True, 1, False),
        ("eq", 1, True, False),
        ("eq", None, None, True),
        ("eq", {"a": 1, "b": {"c": 2}}, {"b": {"c": 2}, "a": 1}, True),
        ("eq", [1, 2], [1, 2], True),
        ("eq", [1, 2], [2, 1], False),
        ("ne", 1, 2, True),
        ("ne", 1, 1, False),
        ("ne", "1", 1, True),
        ("gt", 81, 80, True),
        ("gt", 80, 80, False),
        ("gte", 80, 80, True),
        ("lt", 79, 80, True),
        ("lt", 80, 80, False),
        ("lte", 80, 80, True),
        ("gt", True, 0, False),
        ("gt", "81", 80, False),
        ("gt", 81, "80", False),
        ("gt", None, 1, False),
        ("in", 2, [1, 2, 3], True),
        ("in", 4, [1, 2, 3], False),
        ("in", "2", [1, 2, 3], False),
        ("in", 2, "1,2,3", False),
        ("in", [1], [[1], [2]], True),
        ("contains", "hello world", "world", True),
        ("contains", "hello", "WORLD", False),
        ("contains", ["a", "b"], "a", True),
        ("contains", [1, 2], 2, True),
        ("contains", [1, 2], "2", False),
        ("contains", 5, "5", False),
        ("contains", {"a": 1}, "a", False),
        ("exists", "value", True, True),
        ("exists", "value", False, False),
        ("exists", 1, "true", False),
        ("unknown", 1, 1, False),
    ],
    ids=[
        "eq-equal",
        "eq-int-float",
        "eq-string-number",
        "eq-bool-int",
        "eq-int-bool",
        "eq-none",
        "eq-nested-dict-order",
        "eq-list",
        "eq-list-order",
        "ne-different",
        "ne-equal",
        "ne-type-mismatch",
        "gt",
        "gt-equal",
        "gte",
        "lt",
        "lt-equal",
        "lte",
        "gt-bool",
        "gt-string-actual",
        "gt-string-expected",
        "gt-none",
        "in-match",
        "in-miss",
        "in-type-mismatch",
        "in-not-list",
        "in-nested",
        "contains-string",
        "contains-case",
        "contains-list",
        "contains-list-number",
        "contains-list-mismatch",
        "contains-non-container",
        "contains-dict",
        "exists-present",
        "exists-present-false",
        "exists-bad-expected",
        "unknown-op",
    ],
)
def test_compare_operator_semantics(op, actual, expected, result):
    assert compare(op, actual, expected) is result


def test_compare_missing_value_is_false_except_exists():
    for op in ("eq", "ne", "gt", "gte", "lt", "lte", "in", "contains"):
        assert compare(op, MISSING, 1) is False
    assert compare("exists", MISSING, False) is True
    assert compare("exists", MISSING, True) is False


def test_ne_with_missing_value_is_false():
    assert compare("ne", MISSING, 1) is False


def test_exists_on_present_none():
    assert compare("exists", None, True) is True
    assert compare("exists", None, False) is False


@pytest.mark.parametrize("op", ["gt", "gte", "lt", "lte"])
@pytest.mark.parametrize(
    "actual,expected",
    [
        ("81", 80),
        (81, "80"),
        (True, 0),
        (0, True),
        (None, 1),
        (1, None),
    ],
    ids=[
        "string-actual",
        "string-expected",
        "bool-actual",
        "bool-expected",
        "none-actual",
        "none-expected",
    ],
)
def test_numeric_ops_reject_non_numbers(op, actual, expected):
    assert compare(op, actual, expected) is False


# ---------------------------------------------------------------------------
# Evaluator: rule-level evaluation and rendering
# ---------------------------------------------------------------------------


def _rule(logic: str, conditions: list[dict]) -> dict:
    return {
        "condition": {"logic": logic, "conditions": conditions},
        "actions": [{"type": "alarm", "message": "温度过高 {value}"}],
    }


def test_evaluate_all_requires_every_condition():
    rule = _rule(
        "all",
        [
            {"field": "value", "op": "gt", "value": 80},
            {"field": "quality", "op": "eq", "value": "good"},
        ],
    )
    result = evaluate_rule(rule, {"value": 90, "quality": "good"})
    assert result.matched is True
    assert [item.matched for item in result.condition_results] == [True, True]

    assert evaluate_rule(rule, {"value": 90, "quality": "bad"}).matched is False
    assert evaluate_rule(rule, {"value": 70, "quality": "good"}).matched is False


def test_evaluate_any_requires_one_condition():
    rule = _rule(
        "any",
        [
            {"field": "value", "op": "gt", "value": 80},
            {"field": "quality", "op": "eq", "value": "good"},
        ],
    )
    assert evaluate_rule(rule, {"value": 70, "quality": "good"}).matched is True
    assert evaluate_rule(rule, {"value": 90, "quality": "bad"}).matched is True
    assert evaluate_rule(rule, {"value": 70, "quality": "bad"}).matched is False


def test_evaluate_missing_and_empty_fields_are_false_not_errors():
    empty = evaluate_rule(_rule("all", []), {"value": 1})
    assert empty.matched is False
    assert empty.condition_results == []

    missing = evaluate_rule(
        _rule("all", [{"field": "value", "op": "gt", "value": 80}]), {}
    )
    assert missing.matched is False

    nested_missing = evaluate_rule(
        _rule("all", [{"field": "device.code", "op": "eq", "value": "dev-1"}]),
        {"device": {}},
    )
    assert nested_missing.matched is False


def test_evaluate_condition_results_contain_no_raw_context():
    rule = _rule("all", [{"field": "value", "op": "gt", "value": 80}])
    result = evaluate_rule(rule, {"value": 90, "secret": "customer-data"})
    assert len(result.condition_results) == 1
    outcome = result.condition_results[0]
    assert (outcome.field, outcome.op, outcome.matched) == ("value", "gt", True)
    assert "secret" not in repr(outcome)


def test_message_placeholder_rendering():
    rule = {
        "condition": {"logic": "all", "conditions": []},
        "actions": [
            {
                "type": "alarm",
                "message": "温度 {value} on {device.code}, bool {ok}, missing {nope}",
            }
        ],
    }
    result = evaluate_rule(
        rule,
        {"value": 85.5, "device": {"code": "dev-1"}, "ok": True},
    )
    assert result.message == "温度 85.5 on dev-1, bool true, missing {nope}"


def test_message_without_alarm_action_is_empty():
    rule = {
        "condition": {"logic": "all", "conditions": []},
        "actions": [{"type": "notify", "channel_ids": [1]}],
    }
    assert evaluate_rule(rule, {"value": 1}).message == ""


def test_evaluate_accepts_orm_like_objects():
    rule = SimpleNamespace(
        condition={
            "logic": "all",
            "conditions": [{"field": "value", "op": "gte", "value": 10}],
        },
        actions=[{"type": "alarm", "message": "value={value}"}],
    )
    result = evaluate_rule(rule, {"value": 10})
    assert result.matched is True
    assert result.message == "value=10"


def test_evaluate_does_not_mutate_rule_or_context():
    rule = _rule(
        "any",
        [
            {"field": "value", "op": "in", "value": [1, 2]},
            {"field": "device.code", "op": "contains", "value": "dev"},
        ],
    )
    context = {"value": 2, "device": {"code": "dev-1"}, "labels": {"a": "b"}}
    rule_snapshot = copy.deepcopy(rule)
    context_snapshot = copy.deepcopy(context)

    evaluate_rule(rule, context)

    assert rule == rule_snapshot
    assert context == context_snapshot


def test_evaluate_handles_malformed_rule_without_raising():
    assert evaluate_rule({}, {"value": 1}).matched is False
    assert evaluate_rule({"condition": None}, {"value": 1}).matched is False
    assert (
        evaluate_rule({"condition": {"conditions": "bad"}}, {"value": 1}).matched
        is False
    )
    assert evaluate_rule({"condition": {"conditions": [None]}}, {}).matched is False


def test_invalid_condition_items_force_non_match():
    rule = _rule(
        "any",
        [
            {"field": "value", "op": "eq", "value": 1},
            {"field": "", "op": "eq", "value": 1},
        ],
    )
    result = evaluate_rule(rule, {"value": 1})
    assert result.matched is False
    assert [item.matched for item in result.condition_results] == [True, False]

    rule = _rule("any", [{"field": "value", "op": "eq", "value": 1}, None])
    result = evaluate_rule(rule, {"value": 1})
    assert result.matched is False
    assert [item.matched for item in result.condition_results] == [True, False]

    for invalid in (
        {"field": "Value", "op": "eq", "value": 1},
        {"field": "value", "op": "between", "value": 1},
        {"field": "params.0", "op": "eq", "value": 1},
    ):
        rule = _rule(
            "any",
            [{"field": "value", "op": "eq", "value": 1}, invalid],
        )
        assert evaluate_rule(rule, {"value": 1}).matched is False


def _deep_value(layers: int):
    value: object = 1
    for _ in range(layers):
        value = {"a": value}
    return value


def test_deep_values_evaluate_without_recursion():
    rule = {
        "condition": {
            "logic": "all",
            "conditions": [
                {
                    "field": "value",
                    "op": "eq",
                    "value": _deep_value(2000),
                }
            ],
        },
        "actions": [],
    }
    result = evaluate_rule(rule, {"value": _deep_value(2000)})
    assert result.matched is True


def test_deep_context_rendering_fails_open():
    rule = {
        "condition": {"logic": "all", "conditions": []},
        "actions": [{"type": "alarm", "message": "{value}"}],
    }
    result = evaluate_rule(rule, {"value": _deep_value(3000)})
    assert result.matched is False
    assert result.message == ""


def test_malformed_context_values_do_not_raise():
    rule = {
        "condition": {"logic": "all", "conditions": []},
        "actions": [{"type": "alarm", "message": "value={value}"}],
    }
    mixed_keys = evaluate_rule(rule, {"value": {1: "a", "b": 2}})
    assert isinstance(mixed_keys.message, str)
    assert "1" in mixed_keys.message and "b" in mixed_keys.message

    non_json = evaluate_rule(rule, {"value": {1, 2}})
    assert isinstance(non_json.message, str)

    # A malformed value that cannot be compared is a non-match, not an error.
    comparison = evaluate_rule(
        {
            "condition": {
                "logic": "all",
                "conditions": [{"field": "value", "op": "eq", "value": {1: "a"}}],
            },
            "actions": [],
        },
        {"value": {1: "a", "b": 2}},
    )
    assert comparison.matched is False


def test_rendered_message_is_truncated_to_512():
    rule = {
        "condition": {"logic": "all", "conditions": []},
        "actions": [{"type": "alarm", "message": "{value}"}],
    }
    result = evaluate_rule(rule, {"value": "x" * 1000})
    assert len(result.message) == 512
    assert result.message == "x" * 512


# ---------------------------------------------------------------------------
# Fingerprint
# ---------------------------------------------------------------------------


def test_alarm_fingerprint_is_stable_and_hex():
    first = alarm_fingerprint(1, 2, 3, {"site": "a", "line": "1"})
    second = alarm_fingerprint(1, 2, 3, {"site": "a", "line": "1"})
    assert first == second
    assert len(first) == 64
    int(first, 16)


def test_alarm_fingerprint_golden_value():
    assert (
        alarm_fingerprint(1, 2, 3, {"site": "a"})
        == "820f51e2542fb4f2cf99286a3d9c6f0945f52d9e1c4c1f5b12a691f5de0607e7"
    )


def test_alarm_fingerprint_ignores_label_order():
    first = alarm_fingerprint(1, 2, 3, {"site": "a", "line": "1"})
    second = alarm_fingerprint(1, 2, 3, {"line": "1", "site": "a"})
    assert first == second


def test_alarm_fingerprint_treats_missing_labels_as_empty():
    assert alarm_fingerprint(1, 2, 3, None) == alarm_fingerprint(1, 2, 3, {})


@pytest.mark.parametrize(
    "args",
    [
        (2, 2, 3, {"site": "a"}),
        (1, 3, 3, {"site": "a"}),
        (1, 2, 4, {"site": "a"}),
        (1, 2, 3, {"site": "b"}),
        (1, 2, 3, {"site": "a", "extra": "x"}),
    ],
    ids=["tenant", "rule", "device", "label-value", "extra-label"],
)
def test_alarm_fingerprint_changes_with_identity(args):
    base = alarm_fingerprint(1, 2, 3, {"site": "a"})
    assert alarm_fingerprint(*args) != base


# ---------------------------------------------------------------------------
# Migration and model parity
# ---------------------------------------------------------------------------


def _alembic(db_url: str, revision: str, *, action: str = "upgrade") -> None:
    env = {**os.environ, "INDUHUB_DATABASE_URL": db_url}
    subprocess.run(
        [sys.executable, "-m", "alembic", action, revision],
        cwd=BACKEND,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _engine(db_url: str) -> sa.Engine:
    return sa.create_engine(db_url)


def _tables(db_url: str) -> set[str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT name FROM sqlite_master WHERE type='table'")
                )
            }
    finally:
        engine.dispose()


def _columns(db_url: str, table: str) -> dict[str, str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[1]: (row[2] or "").upper()
                for row in conn.execute(sa.text(f"PRAGMA table_info('{table}')"))
            }
    finally:
        engine.dispose()


def _not_null_columns(db_url: str, table: str) -> set[str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[1]
                for row in conn.execute(sa.text(f"PRAGMA table_info('{table}')"))
                if row[3]
            }
    finally:
        engine.dispose()


def _index_signature(db_url: str, table: str) -> set[tuple[bool, tuple[str, ...]]]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                (
                    bool(row[2]),
                    tuple(
                        col[2]
                        for col in conn.execute(
                            sa.text(f"PRAGMA index_info('{row[1]}')")
                        )
                    ),
                )
                for row in conn.execute(sa.text(f"PRAGMA index_list('{table}')"))
            }
    finally:
        engine.dispose()


def _foreign_keys(db_url: str, table: str) -> set[tuple[str, str, str]]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                (row[3], row[2], row[4])
                for row in conn.execute(
                    sa.text(f"PRAGMA foreign_key_list('{table}')")
                )
            }
    finally:
        engine.dispose()


def test_rules_migration_round_trip_and_schema(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'rules-migrate.db'}"
    _alembic(db_url, REVISION)
    assert RULE_TABLES <= _tables(db_url)

    rule_columns = _columns(db_url, "rule")
    assert rule_columns == {
        "id": "INTEGER",
        "tenant_id": "INTEGER",
        "name": "VARCHAR(128)",
        "enabled": "BOOLEAN",
        "trigger": "JSON",
        "condition": "JSON",
        "actions": "JSON",
        "severity": "VARCHAR(16)",
        "created_at": "DATETIME",
        "created_by": "INTEGER",
        "updated_at": "DATETIME",
    }
    assert _not_null_columns(db_url, "rule") == {
        "id",
        "tenant_id",
        "name",
        "enabled",
        "trigger",
        "condition",
        "actions",
        "severity",
        "created_at",
        "updated_at",
    }

    execution_columns = _columns(db_url, "rule_execution")
    assert execution_columns["device_id"] == "INTEGER"
    assert execution_columns["error"] == "VARCHAR(512)"
    assert execution_columns["summary"] == "JSON"
    assert "device_id" not in _not_null_columns(db_url, "rule_execution")
    assert "error" not in _not_null_columns(db_url, "rule_execution")

    alarm_columns = _columns(db_url, "alarm")
    assert alarm_columns["fingerprint"] == "VARCHAR(64)"
    assert alarm_columns["severity"] == "VARCHAR(16)"
    assert alarm_columns["status"] == "VARCHAR(16)"
    assert alarm_columns["message"] == "VARCHAR(512)"
    assert alarm_columns["labels"] == "JSON"
    assert alarm_columns["count"] == "INTEGER"
    for nullable in (
        "acknowledged_by",
        "acknowledged_at",
        "silenced_until",
        "resolved_at",
    ):
        assert nullable not in _not_null_columns(db_url, "alarm")

    event_columns = _columns(db_url, "alarm_event")
    assert event_columns["type"] == "VARCHAR(16)"
    assert event_columns["message"] == "VARCHAR(512)"
    assert "actor_id" not in _not_null_columns(db_url, "alarm_event")
    assert "message" not in _not_null_columns(db_url, "alarm_event")

    channel_columns = _columns(db_url, "notification_channel")
    assert channel_columns["config_encrypted"] == "VARCHAR(4096)"
    assert channel_columns["enabled"] == "BOOLEAN"
    assert "created_by" not in _not_null_columns(db_url, "notification_channel")

    delivery_columns = _columns(db_url, "notification_delivery")
    assert delivery_columns["status"] == "VARCHAR(16)"
    assert delivery_columns["attempts"] == "INTEGER"
    assert delivery_columns["last_error"] == "VARCHAR(512)"
    assert delivery_columns["next_attempt_at"] == "DATETIME"
    assert "last_error" not in _not_null_columns(db_url, "notification_delivery")
    assert "sent_at" not in _not_null_columns(db_url, "notification_delivery")

    assert (False, ("tenant_id",)) in _index_signature(db_url, "rule")
    assert (False, ("tenant_id", "enabled")) in _index_signature(db_url, "rule")
    assert (False, ("tenant_id", "rule_id", "created_at")) in _index_signature(
        db_url, "rule_execution"
    )
    alarm_indexes = _index_signature(db_url, "alarm")
    assert (False, ("tenant_id", "status")) in alarm_indexes
    assert (False, ("tenant_id", "device_id")) in alarm_indexes
    assert (
        False,
        ("tenant_id", "rule_id", "device_id", "fingerprint"),
    ) in alarm_indexes
    assert (
        True,
        ("tenant_id", "rule_id", "device_id", "fingerprint"),
    ) in alarm_indexes
    assert (False, ("alarm_id",)) in _index_signature(db_url, "alarm_event")
    assert (False, ("tenant_id",)) in _index_signature(
        db_url, "notification_channel"
    )
    delivery_indexes = _index_signature(db_url, "notification_delivery")
    assert (False, ("tenant_id",)) in delivery_indexes
    assert (False, ("tenant_id", "status", "next_attempt_at")) in delivery_indexes
    assert (False, ("status", "next_attempt_at")) in delivery_indexes

    for table in RULE_TABLES:
        assert ("tenant_id", "tenant", "id") in _foreign_keys(db_url, table)
    assert ("rule_id", "rule", "id") in _foreign_keys(db_url, "rule_execution")
    assert ("device_id", "device", "id") in _foreign_keys(
        db_url, "rule_execution"
    )
    assert ("rule_id", "rule", "id") in _foreign_keys(db_url, "alarm")
    assert ("device_id", "device", "id") in _foreign_keys(db_url, "alarm")
    assert ("alarm_id", "alarm", "id") in _foreign_keys(db_url, "alarm_event")
    assert ("alarm_id", "alarm", "id") in _foreign_keys(
        db_url, "notification_delivery"
    )
    assert ("channel_id", "notification_channel", "id") in _foreign_keys(
        db_url, "notification_delivery"
    )

    # The migration creates empty tables and leaves existing rows alone.
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant (id, code, name, status, created_at) "
                    "VALUES (1, 'default', 'Default', 'active', '2026-11-24')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO rule (id, tenant_id, name, enabled, trigger, "
                    "condition, actions, severity, created_at, created_by, "
                    "updated_at) VALUES (1, 1, 'rule', 1, '{}', '{}', '[]', "
                    "'critical', '2026-11-24', NULL, '2026-11-24')"
                )
            )
    finally:
        engine.dispose()

    _alembic(db_url, PREVIOUS, action="downgrade")
    assert not (RULE_TABLES & _tables(db_url))
    assert {"tenant", "device"} <= _tables(db_url)

    _alembic(db_url, REVISION)
    assert RULE_TABLES <= _tables(db_url)
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM rule")).scalar() == 0
            assert (
                conn.execute(sa.text("SELECT COUNT(*) FROM tenant")).scalar() == 1
            )
    finally:
        engine.dispose()


_ALARM_INSERT = sa.text(
    "INSERT INTO alarm (id, tenant_id, rule_id, device_id, fingerprint, "
    "severity, status, message, labels, first_triggered_at, "
    "last_triggered_at, count, created_at) VALUES (:id, 1, 1, 1, "
    ":fingerprint, 'critical', :status, 'msg', '{}', '2026-11-24', "
    "'2026-11-24', 1, '2026-11-24')"
)


def test_active_alarm_fingerprint_is_unique_until_resolved(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'active-fingerprint.db'}"
    _alembic(db_url, REVISION)
    fingerprint = "f" * 64
    engine = _engine(db_url)

    def assert_duplicate_blocked() -> None:
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    _ALARM_INSERT,
                    {"id": 2, "status": "active", "fingerprint": fingerprint},
                )

    def set_status(status: str) -> None:
        with engine.begin() as conn:
            conn.execute(
                sa.text(f"UPDATE alarm SET status = '{status}' WHERE id = 1")
            )

    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant (id, code, name, status, created_at) "
                    "VALUES (1, 'default', 'Default', 'active', '2026-11-24')"
                )
            )
            conn.execute(
                _ALARM_INSERT,
                {"id": 1, "status": "active", "fingerprint": fingerprint},
            )

        # Any non-resolved alarm keeps the fingerprint occupied.
        assert_duplicate_blocked()
        set_status("acknowledged")
        assert_duplicate_blocked()
        set_status("silenced")
        assert_duplicate_blocked()

        # Once the first alarm is resolved, the same fingerprint may trigger a
        # fresh non-resolved alarm (the index only covers non-resolved rows).
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE alarm SET status = 'resolved', "
                    "resolved_at = '2026-11-24' WHERE id = 1"
                )
            )
            conn.execute(
                _ALARM_INSERT,
                {"id": 3, "status": "active", "fingerprint": fingerprint},
            )
            non_resolved = conn.execute(
                sa.text(
                    "SELECT COUNT(*) FROM alarm WHERE status <> 'resolved'"
                )
            ).scalar_one()
        assert non_resolved == 1
    finally:
        engine.dispose()


def test_0015_backfills_existing_tenant_admin_permissions(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'permissions.db'}"
    _alembic(db_url, REVISION)
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant (id, code, name, status, created_at) "
                    "VALUES (1, 'default', 'Default', 'active', '2026-11-24')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO role (id, tenant_id, code, name, permissions) "
                    "VALUES (1, 1, 'tenant_admin', 'Tenant Admin', "
                    "'[\"tenant.admin\", \"rule.*\"]')"
                )
            )
    finally:
        engine.dispose()

    _alembic(db_url, PERMISSION_REVISION)
    assert _role_permissions(db_url, 1) == [
        "tenant.admin",
        "rule.*",
        "alarm.*",
        "notification.*",
    ]

    _alembic(db_url, REVISION, action="downgrade")
    # Downgrade deliberately leaves permission data untouched, so both the
    # pre-existing grant and the backfilled permissions survive.
    assert _role_permissions(db_url, 1) == [
        "tenant.admin",
        "rule.*",
        "alarm.*",
        "notification.*",
    ]


def _role_permissions(db_url: str, role_id: int) -> list[str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            raw = conn.execute(
                sa.text("SELECT permissions FROM role WHERE id = :id"),
                {"id": role_id},
            ).scalar_one()
        return json.loads(raw) if isinstance(raw, str) else list(raw or [])
    finally:
        engine.dispose()


def test_0024_adds_nullable_rule_note_and_round_trips(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'rule-note.db'}"
    _alembic(db_url, RULE_NOTE_REVISION)
    assert _columns(db_url, "rule")["note"] == "VARCHAR(512)"
    assert "note" not in _not_null_columns(db_url, "rule")

    _alembic(db_url, RULE_NOTE_PREVIOUS, action="downgrade")
    assert "note" not in _columns(db_url, "rule")

    _alembic(db_url, RULE_NOTE_REVISION)
    assert "note" in _columns(db_url, "rule")


def test_rules_models_match_migration_schema(tmp_path):
    migrated_url = f"sqlite:///{tmp_path / 'rules-migrated.db'}"
    model_url = f"sqlite:///{tmp_path / 'rules-models.db'}"
    _alembic(migrated_url, "head")

    engine = _engine(model_url)
    Base.metadata.create_all(engine)
    engine.dispose()

    for table in RULE_TABLES:
        assert _columns(migrated_url, table) == _columns(model_url, table), table
        assert _not_null_columns(migrated_url, table) == _not_null_columns(
            model_url, table
        ), table
        assert _index_signature(migrated_url, table) == _index_signature(
            model_url, table
        ), table
        assert _foreign_keys(migrated_url, table) == _foreign_keys(
            model_url, table
        ), table
