"""Atomic on-disk cache of the last desired state."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


class StateCache:
    """Persist ``{"revision": int, "instances": [...]}`` between restarts.

    The file is rewritten through a temporary sibling and ``os.replace`` so a
    crash or power loss never leaves a half-written cache behind.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any] | None:
        """Return the cached desired state, or ``None`` when unusable."""
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        revision = data.get("revision")
        instances = data.get("instances")
        if not isinstance(revision, int) or not isinstance(instances, list):
            return None
        return {
            "revision": revision,
            "instances": [
                item for item in instances if isinstance(item, dict)
            ],
        }

    def save(self, revision: int, instances: list[dict[str, Any]]) -> None:
        """Atomically replace the cache with the given desired state."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"revision": int(revision), "instances": list(instances)},
            ensure_ascii=False,
        )
        descriptor, temp_path = tempfile.mkstemp(
            prefix=self.path.name + ".",
            suffix=".tmp",
            dir=str(self.path.parent),
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            with contextlib.suppress(OSError):
                os.chmod(temp_path, 0o600)
            os.replace(temp_path, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temp_path)
            raise
