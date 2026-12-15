"""Entry point for the reference edge agent.

Run as ``python -m edge.agent.main`` (or through the installed console
script). All logging is one JSON object per line on stdout.
"""

from __future__ import annotations

import json
import signal
import sys
import threading
from datetime import UTC, datetime
from typing import Any

from .agent import Agent
from .client import EdgeClient
from .config import Config, ConfigError
from .runner import build_runner
from .state import StateCache


def _json_log(
    level: str, event: str, **fields: Any
) -> None:
    record: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }
    record.update(fields)
    print(
        json.dumps(record, ensure_ascii=False, default=str),
        flush=True,
    )


def _emit(event: str, level: str = "info", **fields: Any) -> None:
    _json_log(level, event, **fields)


def main() -> int:
    try:
        config = Config.from_env()
    except ConfigError as exc:
        _json_log("error", "config.invalid", error=str(exc))
        return 2

    client = EdgeClient(
        config.api_url, config.edge_code, config.edge_token
    )
    runner = build_runner(config)
    cache = StateCache(config.state_dir / "state.json")
    agent = Agent(
        config,
        client,
        runner,
        cache,
        log=_emit,
    )

    stop = threading.Event()

    def _handle_signal(signum: int, frame: Any) -> None:
        _emit("agent.signal", level="info", signal=signum)
        stop.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    _emit(
        "agent.started",
        runner=config.runner,
        interval=config.interval,
        state_dir=str(config.state_dir),
    )
    try:
        while not stop.is_set():
            try:
                agent.tick()
            except Exception as exc:  # noqa: BLE001 - stay alive
                _emit("tick.failed", level="error", error=str(exc))
            stop.wait(config.interval)
    finally:
        client.close()
        _emit("agent.stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
