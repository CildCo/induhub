"""Validation and normalization for rule JSON documents.

The validator is intentionally strict: unknown keys are rejected so that a
typo cannot silently weaken a rule, and the returned document is a fresh
normalized copy with defaults filled.  The input payload is never mutated.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from induhub.core.errors import AppError

SEVERITIES = frozenset({"info", "warning", "critical"})
TRIGGER_TYPES = frozenset({"telemetry", "event", "shadow", "command"})
LOGIC_MODES = frozenset({"all", "any"})
OPS = frozenset(
    {"eq", "ne", "gt", "gte", "lt", "lte", "exists", "in", "contains"}
)

MAX_NAME = 128
MAX_NOTE = 512
MAX_DEVICE_IDS = 100
MAX_CONDITIONS = 20
MAX_ACTIONS = 10
MAX_CHANNEL_IDS = 20
MAX_LABELS = 20
MAX_LABEL_KEY = 64
MAX_LABEL_VALUE = 128
MAX_MESSAGE = 512
MAX_FIELD_PATH = 128
MAX_VALUE_BYTES = 2048
MAX_VALUE_DEPTH = 16
MAX_VALUE_NODES = 64
MAX_IN_VALUES = 100
MAX_IN_NODES = 128

# List indices are intentionally unsupported: contexts are JSON objects and a
# path segment must be an object key, never an array index.
FIELD_PATTERN = re.compile(r"[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*")

# Placeholders in alarm messages may only start with a documented context root.
PLACEHOLDER_ROOTS = frozenset(
    {
        "value",
        "quality",
        "point_code",
        "event_key",
        "level",
        "params",
        "reported",
        "desired",
        "delta",
        "status",
        "service",
        "device",
    }
)
_PLACEHOLDER_PATTERN = re.compile(r"\{([^{}]*)\}")


_TOP_LEVEL_KEYS = {
    "name",
    "note",
    "severity",
    "enabled",
    "trigger",
    "condition",
    "actions",
    "merge_window_minutes",
    "merge_threshold",
}
_TRIGGER_KEYS = {
    "type",
    "device_ids",
    "group_id",
    "tag_key",
    "tag_value",
    "point_code",
    "event_key",
    "service",
}
_CONDITION_KEYS = {"logic", "conditions", "window_seconds", "min_count", "labels"}
_CONDITION_ITEM_KEYS = {"field", "op", "value"}
_ALARM_ACTION_KEYS = {"type", "severity", "message"}
_NOTIFY_ACTION_KEYS = {"type", "channel_ids"}


def _fail(field: str, reason: str, code: str = "VALID_RULE") -> None:
    raise AppError(
        code,
        "规则校验失败",
        status_code=422,
        details={"field": field, "reason": reason},
    )


def _reject_unknown(mapping: dict, allowed: set[str], prefix: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        _fail(f"{prefix}.{unknown[0]}" if prefix else unknown[0], "未知字段")


def _mapping(value: Any, field: str) -> dict:
    if not isinstance(value, dict):
        _fail(field, "必须是对象")
    return value


def _positive_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        _fail(field, "必须是正整数")
    return value


def _optional_string(value: Any, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        _fail(field, "必须是字符串")
    if not 1 <= len(value) <= max_length:
        _fail(field, f"长度必须在 1-{max_length} 之间")
    return value


def _validate_labels(value: Any, field: str) -> dict[str, str]:
    if value is None:
        return {}
    labels = _mapping(value, field)
    if len(labels) > MAX_LABELS:
        _fail(field, f"标签数量不能超过 {MAX_LABELS}")
    normalized: dict[str, str] = {}
    for key, label_value in labels.items():
        if not isinstance(key, str) or not 1 <= len(key) <= MAX_LABEL_KEY:
            _fail(f"{field}.{key}", f"标签键长度必须在 1-{MAX_LABEL_KEY} 之间")
        if not isinstance(label_value, str) or not 1 <= len(label_value) <= MAX_LABEL_VALUE:
            _fail(
                f"{field}.{key}",
                f"标签值长度必须在 1-{MAX_LABEL_VALUE} 之间",
            )
        normalized[key] = label_value
    return normalized


def _measure_value(value: Any) -> tuple[int, int]:
    """Return ``(max_depth, node_count)`` for a JSON-like value iteratively.

    A scalar counts as depth 1 / one node; a container counts as one node plus
    one node per dict key and one per child.  Lists do not count their indices.
    The cap is checked while enumerating children so a very wide container is
    rejected without materializing its whole frontier.
    """
    max_depth = 1
    nodes = 1
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, dict):
            for child in item.values():
                nodes += 2
                child_depth = depth + 1
                if child_depth > max_depth:
                    max_depth = child_depth
                if nodes > MAX_IN_NODES or max_depth > MAX_VALUE_DEPTH:
                    return max_depth, nodes
                stack.append((child, child_depth))
        elif isinstance(item, list):
            for child in item:
                nodes += 1
                child_depth = depth + 1
                if child_depth > max_depth:
                    max_depth = child_depth
                if nodes > MAX_IN_NODES or max_depth > MAX_VALUE_DEPTH:
                    return max_depth, nodes
                stack.append((child, child_depth))
    return max_depth, nodes


def _validate_condition_value(value: Any, op: str, field: str) -> None:
    if op == "in":
        if not isinstance(value, list):
            _fail(field, "in 运算符需要列表")
            return
        if len(value) > MAX_IN_VALUES:
            _fail(field, f"in 列表最多 {MAX_IN_VALUES} 项")

    depth, nodes = _measure_value(value)
    if depth > MAX_VALUE_DEPTH:
        _fail(field, f"嵌套深度不能超过 {MAX_VALUE_DEPTH}")
    if op == "in":
        if nodes > MAX_IN_NODES:
            _fail(field, "值节点数量过多")
    elif nodes > MAX_VALUE_NODES:
        _fail(field, f"值节点不能超过 {MAX_VALUE_NODES} 个")

    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except (TypeError, ValueError, RecursionError):
        _fail(field, "必须是 JSON 值")
        return
    if len(encoded.encode("utf-8")) > MAX_VALUE_BYTES:
        _fail(field, f"序列化后不能超过 {MAX_VALUE_BYTES} 字节")


def _validate_message_placeholders(message: str, field: str) -> None:
    for match in _PLACEHOLDER_PATTERN.finditer(message):
        token = match.group(1)
        if (
            not token
            or len(token) > MAX_FIELD_PATH
            or not FIELD_PATTERN.fullmatch(token)
        ):
            _fail(field, "占位符格式无效")
        root = token.split(".", 1)[0]
        if root not in PLACEHOLDER_ROOTS:
            _fail(field, f"未知占位符根字段 {root}")


def _validate_trigger(value: Any) -> dict:
    trigger = _mapping(value, "trigger")
    _reject_unknown(trigger, _TRIGGER_KEYS, "trigger")

    trigger_type = trigger.get("type")
    if not isinstance(trigger_type, str) or trigger_type not in TRIGGER_TYPES:
        _fail("trigger.type", "必须是 telemetry、event、shadow 或 command")

    device_ids_value = trigger.get("device_ids", [])
    if not isinstance(device_ids_value, list):
        _fail("trigger.device_ids", "必须是整数列表")
    if len(device_ids_value) > MAX_DEVICE_IDS:
        _fail("trigger.device_ids", f"最多 {MAX_DEVICE_IDS} 个")
    device_ids: list[int] = []
    seen: set[int] = set()
    for index, device_id in enumerate(device_ids_value):
        normalized_id = _positive_int(
            device_id, f"trigger.device_ids[{index}]"
        )
        if normalized_id in seen:
            _fail("trigger.device_ids", "不能包含重复设备")
        seen.add(normalized_id)
        device_ids.append(normalized_id)

    group_id = trigger.get("group_id")
    if group_id is not None:
        group_id = _positive_int(group_id, "trigger.group_id")

    return {
        "type": trigger_type,
        "device_ids": device_ids,
        "group_id": group_id,
        "tag_key": _optional_string(trigger.get("tag_key"), "trigger.tag_key", 64),
        "tag_value": _optional_string(
            trigger.get("tag_value"), "trigger.tag_value", 256
        ),
        "point_code": _optional_string(
            trigger.get("point_code"), "trigger.point_code", 64
        ),
        "event_key": _optional_string(
            trigger.get("event_key"), "trigger.event_key", 64
        ),
        "service": _optional_string(trigger.get("service"), "trigger.service", 64),
    }


def _validate_condition_item(item: Any, index: int) -> dict:
    prefix = f"condition.conditions[{index}]"
    condition = _mapping(item, prefix)
    _reject_unknown(condition, _CONDITION_ITEM_KEYS, prefix)

    field = condition.get("field")
    if (
        not isinstance(field, str)
        or len(field) > MAX_FIELD_PATH
        or not FIELD_PATTERN.fullmatch(field)
    ):
        _fail(f"{prefix}.field", "字段路径格式无效")

    op = condition.get("op")
    if not isinstance(op, str) or op not in OPS:
        _fail(f"{prefix}.op", "运算符无效")

    if "value" not in condition:
        _fail(f"{prefix}.value", "缺少 value")

    expected = condition["value"]
    if op == "in" and not isinstance(expected, list):
        _fail(f"{prefix}.value", "in 运算符需要列表")
    if op == "exists" and not isinstance(expected, bool):
        _fail(f"{prefix}.value", "exists 运算符需要布尔值")
    if op == "contains" and not isinstance(expected, (str, list)):
        _fail(f"{prefix}.value", "contains 运算符需要字符串或列表")
    _validate_condition_value(expected, op, f"{prefix}.value")

    return {"field": field, "op": op, "value": copy.deepcopy(expected)}


def _validate_condition(value: Any) -> dict:
    condition = _mapping(value, "condition")
    _reject_unknown(condition, _CONDITION_KEYS, "condition")

    # Time-window/count conditions are deliberately unsupported in this
    # release rather than silently ignored.  Explicit nulls are accepted so
    # clients can echo the documented schema.
    if condition.get("window_seconds") is not None:
        _fail(
            "condition.window_seconds",
            "本版本不支持 window_seconds",
            code="VALID_RULE_WINDOW_UNSUPPORTED",
        )
    if condition.get("min_count") is not None:
        _fail(
            "condition.min_count",
            "本版本不支持 min_count",
            code="VALID_RULE_WINDOW_UNSUPPORTED",
        )

    logic = condition.get("logic", "all")
    if not isinstance(logic, str) or logic not in LOGIC_MODES:
        _fail("condition.logic", "必须是 all 或 any")

    conditions_value = condition.get("conditions")
    if not isinstance(conditions_value, list):
        _fail("condition.conditions", "必须是列表")
    if not 1 <= len(conditions_value) <= MAX_CONDITIONS:
        _fail("condition.conditions", f"条件数量必须在 1-{MAX_CONDITIONS} 之间")

    conditions = [
        _validate_condition_item(item, index)
        for index, item in enumerate(conditions_value)
    ]

    return {
        "logic": logic,
        "conditions": conditions,
        "window_seconds": None,
        "min_count": None,
        "labels": _validate_labels(condition.get("labels"), "condition.labels"),
    }


def _validate_notify(action: dict, index: int) -> dict:
    prefix = f"actions[{index}]"
    _reject_unknown(action, _NOTIFY_ACTION_KEYS, prefix)

    channel_ids_value = action.get("channel_ids")
    if not isinstance(channel_ids_value, list):
        _fail(f"{prefix}.channel_ids", "必须是正整数列表")
    if not 1 <= len(channel_ids_value) <= MAX_CHANNEL_IDS:
        _fail(
            f"{prefix}.channel_ids",
            f"通知渠道数量必须在 1-{MAX_CHANNEL_IDS} 之间",
        )
    channel_ids: list[int] = []
    seen: set[int] = set()
    for channel_index, channel_id in enumerate(channel_ids_value):
        normalized_id = _positive_int(
            channel_id, f"{prefix}.channel_ids[{channel_index}]"
        )
        if normalized_id in seen:
            _fail(f"{prefix}.channel_ids", "不能包含重复渠道")
        seen.add(normalized_id)
        channel_ids.append(normalized_id)
    return {"type": "notify", "channel_ids": channel_ids}


def _validate_actions(value: Any, rule_severity: str) -> list[dict]:
    if not isinstance(value, list):
        _fail("actions", "必须是列表")
    if not 1 <= len(value) <= MAX_ACTIONS:
        _fail("actions", f"动作数量必须在 1-{MAX_ACTIONS} 之间")

    actions: list[dict] = []
    alarm_count = 0
    notify_count = 0
    for index, raw_action in enumerate(value):
        prefix = f"actions[{index}]"
        action = _mapping(raw_action, prefix)
        action_type = action.get("type")

        if action_type == "alarm":
            alarm_count += 1
            if alarm_count > 1:
                _fail("actions", "alarm 动作最多只能有一个")
            _reject_unknown(action, _ALARM_ACTION_KEYS, prefix)

            message = action.get("message")
            if not isinstance(message, str) or not 1 <= len(message) <= MAX_MESSAGE:
                _fail(
                    f"{prefix}.message",
                    f"消息长度必须在 1-{MAX_MESSAGE} 之间",
                )
            _validate_message_placeholders(message, f"{prefix}.message")

            severity = action.get("severity", rule_severity)
            if not isinstance(severity, str) or severity not in SEVERITIES:
                _fail(f"{prefix}.severity", "必须是 info、warning 或 critical")

            actions.append(
                {"type": "alarm", "severity": severity, "message": message}
            )
        elif action_type == "notify":
            notify_count += 1
            actions.append(_validate_notify(action, index))
        else:
            _fail(f"{prefix}.type", "必须是 alarm 或 notify")

    # Delivery rows require an alarm to point at, and notify-only rules cannot
    # produce one.
    if notify_count and not alarm_count:
        _fail("actions", "notify 动作必须同时配置 alarm 动作")

    return actions


def validate_rule_payload(payload: dict) -> dict:
    """Validate and normalize a rule payload.

    Raises :class:`AppError` with code ``VALID_RULE`` and HTTP status 422 for
    any invalid shape, unknown key, invalid operator or out-of-range value.
    The returned dict is a new normalized document; ``payload`` is untouched.
    """
    if not isinstance(payload, dict):
        _fail("payload", "必须是对象")
    _reject_unknown(payload, _TOP_LEVEL_KEYS, "")

    name = payload.get("name")
    if not isinstance(name, str) or not 1 <= len(name) <= MAX_NAME:
        _fail("name", f"名称长度必须在 1-{MAX_NAME} 之间")

    severity = payload.get("severity")
    if not isinstance(severity, str) or severity not in SEVERITIES:
        _fail("severity", "必须是 info、warning 或 critical")

    enabled = payload.get("enabled", True)
    if not isinstance(enabled, bool):
        _fail("enabled", "必须是布尔值")

    merge_window = payload.get("merge_window_minutes", 0)
    if not isinstance(merge_window, int) or isinstance(merge_window, bool):
        _fail("merge_window_minutes", "必须是整数")
    if not 0 <= merge_window <= 1440:
        _fail("merge_window_minutes", "必须在 0-1440 分钟之间")
    merge_threshold = payload.get("merge_threshold", 5)
    if not isinstance(merge_threshold, int) or isinstance(merge_threshold, bool):
        _fail("merge_threshold", "必须是整数")
    if not 2 <= merge_threshold <= 100:
        _fail("merge_threshold", "必须在 2-100 之间")

    if "trigger" not in payload:
        _fail("trigger", "缺少 trigger")
    if "condition" not in payload:
        _fail("condition", "缺少 condition")
    if "actions" not in payload:
        _fail("actions", "缺少 actions")

    return {
        "name": name,
        "note": _optional_string(payload.get("note"), "note", MAX_NOTE),
        "severity": severity,
        "enabled": enabled,
        "merge_window_minutes": merge_window,
        "merge_threshold": merge_threshold,
        "trigger": _validate_trigger(payload["trigger"]),
        "condition": _validate_condition(payload["condition"]),
        "actions": _validate_actions(payload["actions"], severity),
    }
