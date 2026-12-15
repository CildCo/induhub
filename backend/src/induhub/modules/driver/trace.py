"""Bounded driver data-plane trace (P11).

Events are recorded only while an instance has tracing enabled. The platform
keeps one hour or the newest 200 events per instance, whichever is smaller.
"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from induhub.core.principal import Principal
from induhub.modules.driver.models import DriverTraceEvent
from induhub.modules.driver.service import get_instance

RETENTION_MINUTES = 60
MAX_EVENTS = 200
DIRECTIONS = {"up", "down"}


def set_enabled(db: Session, principal: Principal, instance_id: int, enabled: bool):
    instance = get_instance(db, instance_id, principal)
    instance.trace_enabled = bool(enabled)
    db.commit()
    db.refresh(instance)
    return instance


def record(
    db: Session,
    instance,
    kind: str,
    payload: dict,
    *,
    direction: str = "up",
) -> None:
    if not instance.trace_enabled:
        return
    safe = json.loads(json.dumps(payload, default=str))
    db.add(
        DriverTraceEvent(
            tenant_id=instance.tenant_id,
            driver_instance_id=instance.id,
            direction=direction if direction in DIRECTIONS else "up",
            kind=kind,
            payload=safe,
        )
    )
    if secrets.randbelow(20) == 0:
        _prune(db, instance.id)


def _prune(db: Session, instance_id: int) -> None:
    cutoff = datetime.now(UTC) - timedelta(minutes=RETENTION_MINUTES)
    db.query(DriverTraceEvent).filter(
        DriverTraceEvent.driver_instance_id == instance_id,
        DriverTraceEvent.created_at < cutoff,
    ).delete(synchronize_session=False)
    keep = (
        db.query(DriverTraceEvent.id)
        .filter(DriverTraceEvent.driver_instance_id == instance_id)
        .order_by(DriverTraceEvent.id.desc())
        .limit(MAX_EVENTS)
        .all()
    )
    keep_ids = [row[0] for row in keep]
    if keep_ids:
        db.query(DriverTraceEvent).filter(
            DriverTraceEvent.driver_instance_id == instance_id,
            DriverTraceEvent.id.notin_(keep_ids),
        ).delete(synchronize_session=False)


def list_events(
    db: Session,
    principal: Principal,
    instance_id: int,
    *,
    limit: int = 100,
    direction: str | None = None,
    kind: str | None = None,
) -> dict:
    instance = get_instance(db, instance_id, principal)
    query = db.query(DriverTraceEvent).filter(
        DriverTraceEvent.driver_instance_id == instance.id
    )
    if direction:
        query = query.filter(DriverTraceEvent.direction == direction)
    if kind:
        query = query.filter(DriverTraceEvent.kind == kind)
    events = (
        query.order_by(DriverTraceEvent.id.desc())
        .limit(max(1, min(200, limit)))
        .all()
    )
    return {
        "enabled": bool(instance.trace_enabled),
        "retention_minutes": RETENTION_MINUTES,
        "items": events,
    }


def clear(db: Session, principal: Principal, instance_id: int) -> None:
    instance = get_instance(db, principal=principal, instance_id=instance_id)
    db.query(DriverTraceEvent).filter(
        DriverTraceEvent.driver_instance_id == instance.id
    ).delete(synchronize_session=False)
    db.commit()
