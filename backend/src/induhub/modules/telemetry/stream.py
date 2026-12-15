"""Server-sent events helpers for live telemetry readings.

The generator owns its database sessions: one short-lived ``SessionLocal()``
per poll, never the request-scoped session, so a client that stays connected
does not pin a connection while the generator sleeps between polls.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy.orm import sessionmaker

from induhub.core.db import SessionLocal
from induhub.modules.telemetry.service import (
    STREAM_LIMIT,
    StreamCursor,
    read_new_readings,
)

PING_INTERVAL_SECONDS = 15.0
POLL_INTERVAL_SECONDS = 1.0


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def format_event(event: str, data: dict | None = None) -> str:
    """Render one SSE frame; a ping has no data line."""
    lines = [f"event: {event}"]
    if data is not None:
        payload = json.dumps(
            data,
            ensure_ascii=False,
            default=_json_default,
            separators=(",", ":"),
        )
        lines.append(f"data: {payload}")
    return "\n".join(lines) + "\n\n"


async def iter_reading_events(
    request: Request,
    tenant_id: int,
    device_ids: Sequence[int] | None,
    *,
    session_factory: sessionmaker | None = None,
    poll_seconds: float = POLL_INTERVAL_SECONDS,
    ping_seconds: float = PING_INTERVAL_SECONDS,
) -> AsyncIterator[str]:
    """Yield reading frames until the client disconnects.

    Each poll opens and closes its own session. When a full page was read the
    next poll runs immediately; otherwise the generator sleeps and lets the
    event loop serve other clients.
    """
    factory = session_factory or SessionLocal
    cursor: StreamCursor | None = None
    next_ping = time.monotonic() + ping_seconds

    while True:
        if await request.is_disconnected():
            return

        with factory() as db:
            items, cursor, has_more = read_new_readings(
                db, tenant_id, device_ids, cursor, STREAM_LIMIT
            )

        for item in items:
            yield format_event("reading", item)

        now = time.monotonic()
        if now >= next_ping:
            yield format_event("ping")
            next_ping = now + ping_seconds

        if await request.is_disconnected():
            return
        if not has_more:
            await asyncio.sleep(poll_seconds)
