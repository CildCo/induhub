"""Shared guards for JSON-like values before they reach the database.

PostgreSQL's JSON type rejects ``NaN`` and ``Infinity`` while SQLite accepts
them, so payloads must be checked in application code to behave the same on
both backends.
"""

from __future__ import annotations

import math
from typing import Any


class NonFiniteJSONError(ValueError):
    """Raised when a JSON-like value contains NaN, Infinity, or -Infinity."""


def reject_non_finite(value: Any) -> None:
    """Reject non-finite floats anywhere inside a JSON-like structure.

    Walks dicts, lists, and tuples recursively. Integers (however large) and
    booleans are always finite and therefore allowed.
    """
    if isinstance(value, float):
        if not math.isfinite(value):
            raise NonFiniteJSONError("JSON values must not contain NaN or Infinity")
        return
    if isinstance(value, dict):
        for item in value.values():
            reject_non_finite(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            reject_non_finite(item)
