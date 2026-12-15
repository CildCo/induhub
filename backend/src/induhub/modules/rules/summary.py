"""Deterministic Chinese summaries for rule documents."""

from __future__ import annotations

from typing import Any

_OP_LABELS = {
    "eq": "=",
    "ne": "≠",
    "gt": ">",
    "gte": "≥",
    "lt": "<",
    "lte": "≤",
    "exists": "存在",
    "in": "属于",
    "contains": "包含",
}


def _trigger_text(trigger: dict[str, Any]) -> str:
    parts: list[str] = []
    if trigger.get("point_code"):
        parts.append(f"点位 {trigger['point_code']}")
    if trigger.get("event_key"):
        parts.append(f"事件 {trigger['event_key']}")
    if trigger.get("service"):
        parts.append(f"服务 {trigger['service']}")
    device_ids = trigger.get("device_ids") or []
    if device_ids:
        parts.append(f"指定 {len(device_ids)} 台设备")
    if trigger.get("group_id") is not None:
        parts.append(f"分组 #{trigger['group_id']}")
    if trigger.get("tag_key") is not None or trigger.get("tag_value") is not None:
        tag = trigger.get("tag_key") or "标签"
        if trigger.get("tag_value") is not None:
            tag = f"{tag}={trigger['tag_value']}"
        parts.append(f"标签 {tag}")
    return "、".join(parts) if parts else "任意遥测"


def _condition_text(condition: dict[str, Any]) -> str:
    items = condition.get("conditions") or []
    rendered: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        field = item.get("field") or "?"
        op = _OP_LABELS.get(str(item.get("op")), str(item.get("op") or "?"))
        value = item.get("value")
        if item.get("op") == "exists":
            rendered.append(f"{field} {op}")
        elif isinstance(value, (dict, list)):
            rendered.append(f"{field} {op} {value}")
        else:
            rendered.append(f"{field} {op} {value}")
    joiner = " 且 " if condition.get("logic", "all") == "all" else " 或 "
    text = joiner.join(rendered) if rendered else "无条件"
    labels = condition.get("labels") or {}
    if labels:
        extra = "、".join(f"{key}={value}" for key, value in labels.items())
        text = f"{text} (标签 {extra})"
    return text


def _action_text(actions: list | None) -> str:
    rendered: list[str] = []
    for action in actions or []:
        if not isinstance(action, dict):
            continue
        kind = action.get("type")
        if kind == "alarm":
            severity = {"critical": "严重", "warning": "警告", "info": "提示"}.get(
                str(action.get("severity")), str(action.get("severity") or "")
            )
            message = action.get("message") or "生成告警"
            rendered.append(f"生成{severity}告警「{message}」")
        elif kind == "notify":
            channels = action.get("channel_ids") or []
            rendered.append(f"通知 {len(channels)} 个渠道")
    return "; ".join(rendered) if rendered else "不执行动作"


def describe_rule(rule: Any) -> str:
    """Return one deterministic sentence for a normalized rule document."""
    trigger = getattr(rule, "trigger", None) or {}
    condition = getattr(rule, "condition", None) or {}
    actions = getattr(rule, "actions", None) or []
    if not isinstance(trigger, dict):
        trigger = {}
    if not isinstance(condition, dict):
        condition = {}
    if not isinstance(actions, list):
        actions = []
    return (
        f"当 {_trigger_text(trigger)} 满足 {_condition_text(condition)} 时, "
        f"{_action_text(actions)}。"
    )
