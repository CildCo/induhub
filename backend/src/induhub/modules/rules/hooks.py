"""Ingest hooks that evaluate tenant rules without affecting ingest writes.

Every rule is evaluated inside its own SAVEPOINT and every exception is
captured into a ``rule_execution`` row.  Ingest services call these helpers
after committing the underlying reading/event/shadow/command, so a rule bug can
never roll back or block the data write.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.device.group_models import DeviceGroupMember
from induhub.modules.device.models import Device
from induhub.modules.device.tag_models import DeviceTag
from induhub.modules.rules.alarm_service import trigger_alarm
from induhub.modules.rules.evaluator import EvaluationResult, evaluate_rule
from induhub.modules.rules.models import Rule, RuleExecution


def _device_context(device: Device) -> dict:
    return {
        "code": device.code,
        "lifecycle_status": device.lifecycle_status,
        "site_id": device.site_id,
        "asset_id": device.asset_id,
    }


def _load_rules(db: Session, tenant_id: int, trigger_type: str) -> list[Rule]:
    return list(
        db.scalars(
            select(Rule)
            .where(
                Rule.tenant_id == tenant_id,
                Rule.system_key.is_(None),
                Rule.enabled.is_(True),
                Rule.trigger["type"].as_string() == trigger_type,
            )
            .order_by(Rule.id)
        )
    )


def matches_trigger(
    db: Session, rule: Rule, device: Device, context: dict
) -> bool:
    trigger = rule.trigger or {}
    device_ids = trigger.get("device_ids") or []
    if device_ids and device.id not in device_ids:
        return False

    group_id = trigger.get("group_id")
    if group_id is not None:
        member = db.scalar(
            select(DeviceGroupMember.id)
            .where(
                DeviceGroupMember.tenant_id == device.tenant_id,
                DeviceGroupMember.group_id == group_id,
                DeviceGroupMember.device_id == device.id,
            )
            .limit(1)
        )
        if member is None:
            return False

    tag_key = trigger.get("tag_key")
    tag_value = trigger.get("tag_value")
    if tag_key is not None or tag_value is not None:
        tag_query = select(DeviceTag.id).where(
            DeviceTag.tenant_id == device.tenant_id,
            DeviceTag.device_id == device.id,
        )
        if tag_key is not None:
            tag_query = tag_query.where(DeviceTag.key == tag_key)
        if tag_value is not None:
            tag_query = tag_query.where(DeviceTag.value == tag_value)
        if db.scalar(tag_query.limit(1)) is None:
            return False

    for key in ("point_code", "event_key", "service"):
        expected = trigger.get(key)
        if expected is not None and context.get(key) != expected:
            return False
    return True


def _summary(result: EvaluationResult) -> dict:
    return {
        "conditions": [
            {"field": item.field, "op": item.op, "matched": item.matched}
            for item in result.condition_results
        ]
    }


def _error_details(exc: Exception) -> tuple[str, str]:
    """Return a safe code and fixed message; never persist exception text."""
    code = exc.code if isinstance(exc, AppError) else exc.__class__.__name__
    return code, f"{code}: rule evaluation failed"[:512]


def _record_error(
    db: Session, rule: Rule, device: Device, exc: Exception
) -> None:
    code, message = _error_details(exc)
    db.add(
        RuleExecution(
            tenant_id=rule.tenant_id,
            rule_id=rule.id,
            device_id=device.id,
            matched=False,
            error=message,
            summary={"error": code},
        )
    )
    db.flush()


def _evaluate_one(
    db: Session, rule: Rule, device: Device, context: dict
) -> None:
    try:
        with db.begin_nested():
            if not matches_trigger(db, rule, device, context):
                return
            result = evaluate_rule(rule, context)
            summary = _summary(result)
            if result.matched:
                labels = (rule.condition or {}).get("labels") or {}
                triggered = trigger_alarm(
                    db, rule, device, context, result.message, labels
                )
                summary["queued_channels"] = list(
                    triggered.queued_channel_ids
                )
                summary["skipped_channels"] = list(
                    triggered.skipped_channel_ids
                )
            db.add(
                RuleExecution(
                    tenant_id=rule.tenant_id,
                    rule_id=rule.id,
                    device_id=device.id,
                    matched=result.matched,
                    error=None,
                    summary=summary,
                )
            )
            db.flush()
    except Exception as exc:
        # Only this rule's savepoint was rolled back.  Keep earlier rules in
        # the batch and add a sanitized error row; the hook commits once.
        try:
            _record_error(db, rule, device, exc)
        except Exception:
            db.rollback()


def _run(
    db: Session,
    device: Device,
    trigger_type: str,
    contexts: list[dict],
) -> None:
    try:
        rules = _load_rules(db, device.tenant_id, trigger_type)
    except Exception:
        db.rollback()
        return
    for context in contexts:
        for rule in rules:
            _evaluate_one(db, rule, device, context)
    try:
        db.commit()
    except Exception:
        db.rollback()


def on_telemetry(db: Session, device: Device, readings: list[Any]) -> None:
    contexts = [
        {
            "type": "telemetry",
            "value": reading.value,
            "quality": reading.quality,
            "point_code": reading.point_code,
            "ts": reading.device_ts.isoformat()
            if hasattr(reading.device_ts, "isoformat")
            else reading.device_ts,
            "device": _device_context(device),
        }
        for reading in readings
    ]
    _run(db, device, "telemetry", contexts)


def on_event(db: Session, device: Device, event: Any) -> None:
    _run(
        db,
        device,
        "event",
        [
            {
                "type": "event",
                "event_key": event.event_key,
                "level": event.level,
                "params": event.params or {},
                "device": _device_context(device),
            }
        ],
    )


def on_shadow(
    db: Session,
    device: Device,
    reported: dict,
    desired: dict,
    delta: dict,
) -> None:
    _run(
        db,
        device,
        "shadow",
        [
            {
                "type": "shadow",
                "reported": reported or {},
                "desired": desired or {},
                "delta": delta or {},
                "device": _device_context(device),
            }
        ],
    )


def on_command(
    db: Session, device: Device, command: Any, status: str
) -> None:
    _run(
        db,
        device,
        "command",
        [
            {
                "type": "command",
                "status": status,
                "service": command.service,
                "params": command.params or {},
                "response": command.response or {},
                "device": _device_context(device),
            }
        ],
    )
