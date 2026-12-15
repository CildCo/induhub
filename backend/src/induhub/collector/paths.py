"""JSON path lookup shared by HTTP Pull and MQTT Bridge."""

from __future__ import annotations

import re
from typing import Any

_TOKEN = re.compile(r"([^.[\]]+)|\[(\d+)\]")


def resolve_path(data: Any, path: str) -> Any:
    """Resolve dot/bracket paths such as ``line[0].temperature``."""
    raw = (path or "").strip()
    if not raw:
        return None
    current = data
    for match in _TOKEN.finditer(raw):
        name, index = match.groups()
        if index is not None:
            if not isinstance(current, (list, tuple)):
                return None
            position = int(index)
            if position >= len(current):
                return None
            current = current[position]
        else:
            if not isinstance(current, dict) or name not in current:
                return None
            current = current[name]
    return current
