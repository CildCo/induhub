"""Tenant-scoped rule CRUD, execution history and rule testing."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.device.models import Device
from induhub.modules.rules.dsl import validate_rule_payload
from induhub.modules.rules.evaluator import (
    ConditionResult,
    evaluate_rule,
    resolve_field,
)
from induhub.modules.rules.models import (
    Alarm,
    NotificationChannel,
    Rule,
    RuleExecution,
)
from induhub.modules.rules.summary import describe_rule

LIST_DEFAULT = 20
LIST_MAX = 200

MAX_CONTEXT_BYTES = 65536
MAX_CONTEXT_DEPTH = 20
MAX_CONTEXT_NODES = 5000


@dataclass(frozen=True)
class ActionPreview:
    type: str
    summary: str


@dataclass(frozen=True)
class RuleTestResult:
    matched: bool
    condition_results: list[ConditionResult]
    message: str
    trigger_matched: bool
    note: str | None = None
    actions: tuple[ActionPreview, ...] = ()
    would_create_alarm: bool = False
    side_effects: bool = False
    summary: str = ""
    condition_details: tuple[dict, ...] = ()
    affected_devices: tuple[dict, ...] = ()


def _rule_or_error(db: Session, tenant_id: int, rule_id: int) -> Rule:
    rule = db.get(Rule, rule_id)
    if rule is None or rule.system_key:
        raise AppError("NOT_FOUND_RULE", "规则不存在", status_code=404)
    if rule.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return rule


def _measure_context(value: Any) -> tuple[int, int]:
    depth_max = 1
    nodes = 1
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, dict):
            for child in item.values():
                nodes += 2
                child_depth = depth + 1
                if child_depth > depth_max:
                    depth_max = child_depth
                if nodes > MAX_CONTEXT_NODES or depth_max > MAX_CONTEXT_DEPTH:
                    return depth_max, nodes
                stack.append((child, child_depth))
        elif isinstance(item, list):
            for child in item:
                nodes += 1
                child_depth = depth + 1
                if child_depth > depth_max:
                    depth_max = child_depth
                if nodes > MAX_CONTEXT_NODES or depth_max > MAX_CONTEXT_DEPTH:
                    return depth_max, nodes
                stack.append((child, child_depth))
    return depth_max, nodes


def validate_test_context(context: Any) -> None:
    """Bound a rule-test context so an operator cannot submit a huge payload."""
    if not isinstance(context, dict):
        raise AppError(
            "VALID_RULE_CONTEXT", "context 必须是对象", status_code=422
        )
    try:
        encoded = json.dumps(
            context, ensure_ascii=False, separators=(",", ":"), sort_keys=True
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise AppError(
            "VALID_RULE_CONTEXT", "context 必须是 JSON 对象", status_code=422
        ) from exc
    if len(encoded.encode("utf-8")) > MAX_CONTEXT_BYTES:
        raise AppError(
            "VALID_RULE_CONTEXT",
            f"context 不能超过 {MAX_CONTEXT_BYTES} 字节",
            status_code=422,
        )
    depth, nodes = _measure_context(context)
    if depth > MAX_CONTEXT_DEPTH or nodes > MAX_CONTEXT_NODES:
        raise AppError(
            "VALID_RULE_CONTEXT", "context 嵌套或节点数量过多", status_code=422
        )


def list_rules(
    db: Session,
    tenant_id: int,
    *,
    enabled: bool | None = None,
    trigger_type: str | None = None,
    severity: str | None = None,
    page: int = 1,
    limit: int = LIST_DEFAULT,
) -> tuple[list[Rule], int]:
    query = select(Rule).where(
        Rule.tenant_id == tenant_id, Rule.system_key.is_(None)
    )
    if enabled is not None:
        query = query.where(Rule.enabled.is_(enabled))
    if trigger_type is not None:
        query = query.where(Rule.trigger["type"].as_string() == trigger_type)
    if severity is not None:
        query = query.where(Rule.severity == severity)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Rule.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def get_rule(db: Session, tenant_id: int, rule_id: int) -> Rule:
    return _rule_or_error(db, tenant_id, rule_id)


def _notify_channel_ids(normalized: dict) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for action in normalized.get("actions") or []:
        if not isinstance(action, dict) or action.get("type") != "notify":
            continue
        for channel_id in action.get("channel_ids") or []:
            if channel_id not in seen:
                seen.add(channel_id)
                ids.append(channel_id)
    return ids


def _validate_notify_channels(
    db: Session,
    tenant_id: int,
    normalized: dict,
    *,
    is_new: bool,
) -> None:
    requested = _notify_channel_ids(normalized)
    if not requested:
        return
    rows = db.execute(
        select(NotificationChannel.id, NotificationChannel.enabled).where(
            NotificationChannel.tenant_id == tenant_id,
            NotificationChannel.id.in_(requested),
        )
    ).all()
    found = {channel_id: enabled for channel_id, enabled in rows}
    missing = sorted(set(requested) - set(found))
    if missing:
        raise AppError(
            "VALID_RULE_CHANNEL",
            "通知渠道不存在或不属于当前租户",
            status_code=422,
            details={"channel_ids": missing},
        )
    if is_new or normalized.get("enabled", True):
        disabled = sorted(
            channel_id
            for channel_id, enabled in found.items()
            if not enabled
        )
        if disabled:
            raise AppError(
                "VALID_RULE_CHANNEL",
                "启用的规则不能引用已停用的通知渠道",
                status_code=422,
                details={"channel_ids": disabled},
            )


def create_rule(
    db: Session,
    tenant_id: int,
    payload: dict,
    created_by: int | None,
    *,
    commit: bool = True,
) -> Rule:
    normalized = validate_rule_payload(payload)
    _validate_notify_channels(
        db, tenant_id, normalized, is_new=True
    )
    rule = Rule(
        tenant_id=tenant_id,
        created_by=created_by,
        **normalized,
    )
    db.add(rule)
    # Callers that install several entities in one transaction pass
    # ``commit=False`` and commit the whole group themselves.
    if commit:
        db.commit()
    return rule


def update_rule(
    db: Session, tenant_id: int, rule_id: int, payload: dict
) -> Rule:
    rule = _rule_or_error(db, tenant_id, rule_id)
    existing_note = rule.note
    normalized = validate_rule_payload(payload)
    # Updates are full replacements, but an omitted note keeps the stored value
    # so a client that does not edit the note cannot accidentally clear it.
    if "note" not in payload:
        normalized["note"] = existing_note
    if "merge_window_minutes" not in payload:
        normalized["merge_window_minutes"] = rule.merge_window_minutes
    if "merge_threshold" not in payload:
        normalized["merge_threshold"] = rule.merge_threshold
    _validate_notify_channels(
        db, tenant_id, normalized, is_new=False
    )
    for key, value in normalized.items():
        setattr(rule, key, value)
    db.commit()
    return rule


def delete_rule(db: Session, tenant_id: int, rule_id: int) -> None:
    rule = _rule_or_error(db, tenant_id, rule_id)
    if db.scalar(
        select(Alarm.id).where(
            Alarm.tenant_id == tenant_id, Alarm.rule_id == rule_id
        ).limit(1)
    ) is not None or db.scalar(
        select(RuleExecution.id)
        .where(
            RuleExecution.tenant_id == tenant_id,
            RuleExecution.rule_id == rule_id,
        )
        .limit(1)
    ) is not None:
        raise AppError(
            "CONFLICT_RULE_IN_USE",
            "规则已有执行或告警记录; 请停用而不是删除",
            status_code=409,
        )
    db.delete(rule)
    db.commit()


def _trigger_needs_device(rule: Rule) -> bool:
    trigger = rule.trigger or {}
    return bool(
        trigger.get("device_ids")
        or trigger.get("group_id") is not None
        or trigger.get("tag_key") is not None
        or trigger.get("tag_value") is not None
    )


def _trigger_matches_context(rule: Rule, context: dict) -> bool:
    trigger = rule.trigger or {}
    for key in ("point_code", "event_key", "service"):
        expected = trigger.get(key)
        if expected is not None and context.get(key) != expected:
            return False
    return True


def _preview_actions(rule: Rule, matched: bool) -> tuple[list[ActionPreview], bool]:
    """Describe configured actions without executing them.

    The preview is derived from the stored document only; it never queues an
    alarm or a notification delivery.
    """
    previews: list[ActionPreview] = []
    has_alarm = False
    for action in rule.actions or []:
        if not isinstance(action, dict):
            continue
        action_type = action.get("type")
        if action_type == "alarm":
            has_alarm = True
            severity = action.get("severity") or rule.severity
            message = action.get("message") or ""
            previews.append(
                ActionPreview(
                    type="alarm",
                    summary=f"{severity}: {message}",
                )
            )
        elif action_type == "notify":
            channel_ids = action.get("channel_ids") or []
            previews.append(
                ActionPreview(
                    type="notify",
                    summary=", ".join(str(channel_id) for channel_id in channel_ids),
                )
            )
    return previews, bool(matched and has_alarm)


def _condition_details(
    rule: Rule, context: dict, result
) -> tuple[dict, ...]:
    configured = (rule.condition or {}).get("conditions") or []
    details: list[dict] = []
    for index, item in enumerate(result.condition_results):
        source = configured[index] if index < len(configured) else {}
        if not isinstance(source, dict):
            source = {}
        details.append(
            {
                "field": item.field,
                "op": item.op,
                "matched": item.matched,
                "expected": source.get("value"),
                "actual": resolve_field(context, item.field),
            }
        )
    return tuple(details)


def _affected_devices(
    db: Session, tenant_id: int, rule: Rule, limit: int = 10
) -> tuple[dict, ...]:
    from induhub.modules.rules.hooks import matches_trigger

    devices = (
        db.query(Device)
        .filter(Device.tenant_id == tenant_id)
        .order_by(Device.id.asc())
        .all()
    )
    matched = (
        [device for device in devices if matches_trigger(db, rule, device, {})]
        if _trigger_needs_device(rule)
        else devices
    )
    return tuple(
        {"id": device.id, "code": device.code, "name": device.name}
        for device in matched[:limit]
    )


def _test_result(
    db: Session,
    tenant_id: int,
    rule: Rule,
    context: dict,
    *,
    device_id: int | None = None,
) -> RuleTestResult:
    validate_test_context(context)
    trigger_matched = True
    note = None
    if isinstance(device_id, int) and not isinstance(device_id, bool):
        device = db.get(Device, device_id)
        if device is None or device.tenant_id != tenant_id:
            raise AppError("NOT_FOUND_DEVICE", "设备不存在", status_code=404)
        from induhub.modules.rules.hooks import matches_trigger

        trigger_matched = matches_trigger(db, rule, device, context)
    elif _trigger_needs_device(rule):
        note = "context.device_id 缺失; 设备/分组/标签触发过滤未应用"
        trigger_matched = _trigger_matches_context(rule, context)
    else:
        trigger_matched = _trigger_matches_context(rule, context)

    result = evaluate_rule(rule, context)
    matched = result.matched and trigger_matched
    actions, would_create_alarm = _preview_actions(rule, matched)
    return RuleTestResult(
        matched=matched,
        condition_results=result.condition_results,
        message=result.message if trigger_matched else "",
        trigger_matched=trigger_matched,
        note=note,
        actions=tuple(actions),
        would_create_alarm=would_create_alarm,
        side_effects=False,
        summary=describe_rule(rule),
        condition_details=_condition_details(rule, context, result),
        affected_devices=_affected_devices(db, tenant_id, rule),
    )


def test_rule(
    db: Session, tenant_id: int, rule_id: int, context: dict
) -> RuleTestResult:
    rule = _rule_or_error(db, tenant_id, rule_id)
    device_id = context.get("device_id")
    if not isinstance(device_id, int) or isinstance(device_id, bool):
        device_id = None
    return _test_result(db, tenant_id, rule, context, device_id=device_id)


def simulate_rule(
    db: Session,
    tenant_id: int,
    payload: dict,
    context: dict,
    device_id: int | None = None,
) -> RuleTestResult:
    """Evaluate an unsaved rule document without writing anything."""
    normalized = validate_rule_payload(payload)
    transient = Rule(tenant_id=tenant_id, **normalized)
    return _test_result(db, tenant_id, transient, context, device_id=device_id)


def list_executions(
    db: Session,
    tenant_id: int,
    rule_id: int,
    *,
    page: int = 1,
    limit: int = LIST_DEFAULT,
) -> tuple[list[RuleExecution], int]:
    _rule_or_error(db, tenant_id, rule_id)
    query = select(RuleExecution).where(
        RuleExecution.tenant_id == tenant_id,
        RuleExecution.rule_id == rule_id,
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(
            RuleExecution.created_at.desc(), RuleExecution.id.desc()
        )
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def get_execution(
    db: Session,
    tenant_id: int,
    rule_id: int,
    execution_id: int,
) -> RuleExecution:
    """Return one execution scoped to the tenant and rule.

    A foreign execution is indistinguishable from a missing one (404) so the
    endpoint never confirms that another tenant's history exists.
    """
    _rule_or_error(db, tenant_id, rule_id)
    execution = db.get(RuleExecution, execution_id)
    if (
        execution is None
        or execution.tenant_id != tenant_id
        or execution.rule_id != rule_id
    ):
        raise AppError(
            "NOT_FOUND_RULE_EXECUTION", "执行记录不存在", status_code=404
        )
    return execution
