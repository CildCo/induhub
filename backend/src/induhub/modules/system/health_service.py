"""Aggregated platform health for the operations console."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from induhub.modules.driver.models import DriverInstance
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.rules.models import Alarm, NotificationDelivery
from induhub.modules.worker.models import WorkerHeartbeat


def _count(db: Session, model, *conditions) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)


def platform_health(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    heartbeats = list(
        db.scalars(select(WorkerHeartbeat).order_by(WorkerHeartbeat.worker_id)).all()
    )
    workers = []
    for row in heartbeats:
        seen = row.last_seen_at
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=UTC)
        workers.append(
            {
                "worker_id": row.worker_id,
                "started_at": row.started_at,
                "last_seen_at": row.last_seen_at,
                "age_seconds": round((now - seen).total_seconds(), 1),
                "stale": (now - seen) > timedelta(seconds=120),
                "sweeps": row.sweeps or {},
            }
        )
    delivery_rows = db.execute(
        select(NotificationDelivery.status, func.count(NotificationDelivery.id))
        .group_by(NotificationDelivery.status)
    ).all()
    instance_rows = db.execute(
        select(DriverInstance.status, func.count(DriverInstance.id))
        .group_by(DriverInstance.status)
    ).all()
    return {
        "time": now,
        "workers": workers,
        "deliveries": {status: count for status, count in delivery_rows},
        "instances": {status: count for status, count in instance_rows},
        "outbox_pending": _count(db, MqttOutbox, MqttOutbox.published_at.is_(None)),
        "active_alarms": _count(
            db, Alarm, Alarm.status.in_({"active", "acknowledged", "silenced"})
        ),
        "sla_overdue": _count(
            db,
            Alarm,
            Alarm.status.in_({"active", "acknowledged", "silenced"}),
            Alarm.sla_due_at.is_not(None),
            Alarm.sla_due_at < now,
        ),
    }
