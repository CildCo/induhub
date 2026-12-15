"""Pure rule evaluation helpers.

Evaluation never mutates the rule or the context and performs no I/O.  Type
mismatches are false results, not exceptions, so a malformed context can never
break ingest when called from an ingest hook.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from induhub.modules.rules.dsl import FIELD_PATTERN, MAX_FIELD_PATH, OPS

NUMERIC_OPS = frozenset({"gt", "gte", "lt", "lte"})
NUMERIC_COMPARISONS = {
    "gt": lambda actual, expected: actual > expected,
    "gte": lambda actual, expected: actual >= expected,
    "lt": lambda actual, expected: actual < expected,
    "lte": lambda actual, expected: actual <= expected,
}

MAX_ALARM_MESSAGE = 512
MAX_EQUALITY_NODES = 4096

_PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*)\}")


class _MissingType:
    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "MISSING"


MISSING = _MissingType()


@dataclass(frozen=True)
class ConditionResult:
    """The outcome of one condition, with no raw context values."""

    field: str
    op: str
    matched: bool


@dataclass(frozen=True)
class EvaluationResult:
    """The aggregate outcome of one rule evaluation."""

    matched: bool
    condition_results: list[ConditionResult]
    message: str


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _deep_equal(actual: Any, expected: Any) -> bool:
    """Iteratively compare JSON-like values; bounded to avoid pathological input."""
    nodes = 0
    stack: list[tuple[Any, Any]] = [(actual, expected)]
    while stack:
        left, right = stack.pop()
        nodes += 1
        if nodes > MAX_EQUALITY_NODES:
            return False
        if left is MISSING or right is MISSING:
            return False
        if isinstance(left, bool) or isinstance(right, bool):
            if not (
                isinstance(left, bool)
                and isinstance(right, bool)
                and left == right
            ):
                return False
            continue
        if _is_number(left) and _is_number(right):
            if left != right:
                return False
            continue
        if isinstance(left, dict) and isinstance(right, dict):
            if len(left) != len(right) or set(left) != set(right):
                return False
            for key in left:
                stack.append((left[key], right[key]))
            continue
        if isinstance(left, list) and isinstance(right, list):
            if len(left) != len(right):
                return False
            stack.extend(zip(left, right, strict=True))
            continue
        if type(left) is not type(right) or left != right:
            return False
    return True


def resolve_field(context: Mapping, path: str) -> Any:
    """Resolve a dotted path in ``context``; return :data:`MISSING` when absent."""
    if not isinstance(context, Mapping) or not isinstance(path, str) or not path:
        return MISSING

    current: Any = context
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return MISSING
        current = current[part]
    return current


def compare(op: str, actual: Any, expected: Any) -> bool:
    """Compare one resolved value against a rule's expected value.

    Numeric operators require both sides to be real numbers (booleans are not
    numbers).  ``eq``/``ne`` compare deeply with type awareness.  Any invalid
    combination returns ``False`` rather than raising.
    """
    if op == "exists":
        if not isinstance(expected, bool):
            return False
        return (actual is not MISSING) == expected

    if actual is MISSING:
        return False

    if op == "eq":
        return _deep_equal(actual, expected)
    if op == "ne":
        return not _deep_equal(actual, expected)
    if op in NUMERIC_OPS:
        if not (_is_number(actual) and _is_number(expected)):
            return False
        return NUMERIC_COMPARISONS[op](actual, expected)
    if op == "in":
        if not isinstance(expected, list):
            return False
        return any(_deep_equal(actual, item) for item in expected)
    if op == "contains":
        if isinstance(actual, str) and isinstance(expected, str):
            return expected in actual
        if isinstance(actual, list):
            return any(_deep_equal(item, expected) for item in actual)
        return False
    return False


def _get(rule: Any, key: str, default: Any = None) -> Any:
    if isinstance(rule, Mapping):
        return rule.get(key, default)
    return getattr(rule, key, default)


def _stringify(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        # Mixed or non-string keys (invalid JSON) cannot be sorted; use a safe
        # repr instead of letting a malformed context break evaluation.
        return str(value)


def _render_message(rule: Any, context: Mapping) -> str:
    actions = _get(rule, "actions", []) or []
    for action in actions:
        if not isinstance(action, Mapping) or action.get("type") != "alarm":
            continue
        template = action.get("message", "")
        if not isinstance(template, str):
            return ""

        def replace(match: re.Match[str]) -> str:
            value = resolve_field(context, match.group(1))
            if value is MISSING:
                return match.group(0)
            return _stringify(value)

        return _PLACEHOLDER.sub(replace, template)
    return ""


def _evaluate_rule(rule: Any, context: Mapping) -> EvaluationResult:
    condition = _get(rule, "condition", {}) or {}
    if not isinstance(condition, Mapping):
        condition = {}

    logic = condition.get("logic", "all")
    conditions = condition.get("conditions", []) or []
    if not isinstance(conditions, list):
        conditions = []

    results: list[ConditionResult] = []
    invalid_item = False
    for item in conditions:
        if not isinstance(item, Mapping):
            invalid_item = True
            results.append(ConditionResult(field="", op="", matched=False))
            continue
        field = item.get("field", "")
        op = item.get("op", "")
        if not isinstance(field, str):
            field = ""
        if not isinstance(op, str):
            op = ""
        if (
            not field
            or not op
            or len(field) > MAX_FIELD_PATH
            or op not in OPS
            or not FIELD_PATTERN.fullmatch(field)
        ):
            invalid_item = True
        actual = resolve_field(context, field)
        results.append(
            ConditionResult(
                field=field,
                op=op,
                matched=compare(op, actual, item.get("value", MISSING)),
            )
        )

    if invalid_item or not results:
        matched = False
    elif logic == "any":
        matched = any(result.matched for result in results)
    else:
        matched = all(result.matched for result in results)

    message = _render_message(rule, context)[:MAX_ALARM_MESSAGE]
    return EvaluationResult(
        matched=matched,
        condition_results=results,
        message=message,
    )


def evaluate_rule(rule: Any, context: Mapping) -> EvaluationResult:
    """Evaluate ``rule`` against ``context`` without side effects.

    ``rule`` may be a normalized payload dict or an ORM ``Rule`` instance.
    A malformed or excessively deep rule/context yields a non-match instead of
    raising, so an ingest hook can never be broken by rule evaluation.

    ``EvaluationResult.message`` is the rendered alarm message only; it is
    never persisted in execution summaries.
    """
    try:
        return _evaluate_rule(rule, context)
    except (RecursionError, TypeError, ValueError):
        return EvaluationResult(
            matched=False,
            condition_results=[],
            message="",
        )


def alarm_fingerprint(
    tenant_id: Any,
    rule_id: Any,
    device_id: Any,
    labels: Mapping | None,
) -> str:
    """Return a stable SHA-256 fingerprint for alarm deduplication.

    The digest covers a canonical JSON document of tenant, rule, device and
    labels, so label key order never changes the fingerprint.
    """
    canonical = json.dumps(
        {
            "tenant_id": tenant_id,
            "rule_id": rule_id,
            "device_id": device_id,
            "labels": dict(labels) if labels else {},
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
