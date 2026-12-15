"""Timestamp parsing shared by protocol drivers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any


def parse_timestamp(value: Any, fallback: datetime) -> datetime:
    """Parse a protocol-provided timestamp, falling back when absent/invalid."""
    if isinstance(value, bool) or value is None:
        return fallback
    if isinstance(value, (int, float)):
        seconds = float(value)
        if abs(seconds) > 1e12:
            seconds /= 1000.0
        try:
            parsed = datetime.fromtimestamp(seconds, UTC)
        except (OverflowError, OSError, ValueError):
            return fallback
        if parsed > fallback + timedelta(minutes=5):
            return fallback
        return parsed
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return fallback
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return fallback
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        parsed = parsed.astimezone(UTC)
        if parsed > fallback + timedelta(minutes=5):
            return fallback
        return parsed
    return fallback


def payload_timestamp(payload: Any, fallback: datetime) -> datetime:
    """Read root-level ``ts``/``timestamp``/``time`` from a JSON payload."""
    if not isinstance(payload, dict):
        return fallback
    for key in ("ts", "timestamp", "time"):
        if key in payload:
            parsed = parse_timestamp(payload[key], fallback)
            if parsed is not fallback:
                return parsed
    return fallback
