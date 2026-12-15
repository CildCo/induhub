"""Worker heartbeat upsert."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.modules.worker.models import WorkerHeartbeat


def beat(
    db: Session,
    worker_id: str,
    started_at: datetime,
    sweeps: dict,
    now: datetime | None = None,
) -> WorkerHeartbeat:
    now = now or datetime.now(UTC)
    row = db.scalar(
        select(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id)
    )
    if row is None:
        row = WorkerHeartbeat(
            worker_id=worker_id,
            started_at=started_at,
            last_seen_at=now,
            sweeps=sweeps,
        )
        db.add(row)
    else:
        row.last_seen_at = now
        row.sweeps = sweeps
    db.commit()
    return row
