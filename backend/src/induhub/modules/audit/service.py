import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.modules.audit.models import AuditEvent


def _canonical(event: AuditEvent, prev_hash: str | None) -> str:
    event_time = event.time
    if event_time is not None and event_time.tzinfo is None:
        event_time = event_time.replace(tzinfo=UTC)
    payload = {
        "tenant_id": event.tenant_id,
        "user_id": event.user_id,
        "action": event.action,
        "object_type": event.object_type,
        "object_id": event.object_id,
        "before": event.before,
        "after": event.after,
        "ip": event.ip,
        "trace_id": event.trace_id,
        "result": event.result,
        "time": event_time.isoformat() if event_time else None,
        "prev_hash": prev_hash,
    }
    raw = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def record_audit(
    db: Session,
    *,
    tenant_id: int | None,
    user_id: int | None,
    action: str,
    object_type: str | None = None,
    object_id: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
    ip: str | None = None,
    trace_id: str | None = None,
    result: str = "success",
) -> AuditEvent:
    query = select(AuditEvent).where(AuditEvent.tenant_id == tenant_id)
    previous = db.scalar(query.order_by(AuditEvent.id.desc()).limit(1))
    prev_hash = previous.hash if previous is not None else None
    event = AuditEvent(
        tenant_id=tenant_id,
        user_id=user_id,
        action=action,
        object_type=object_type,
        object_id=object_id,
        before=before,
        after=after,
        ip=ip,
        trace_id=trace_id,
        result=result,
        time=datetime.now(UTC),
        prev_hash=prev_hash,
    )
    event.hash = _canonical(event, prev_hash)
    db.add(event)
    db.commit()
    return event


def verify_chain(db: Session, tenant_id: int | None) -> dict:
    rows = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.tenant_id == tenant_id)
            .order_by(AuditEvent.id)
        ).all()
    )
    previous: str | None = None
    checked = 0
    for event in rows:
        if event.hash is None:
            # Rows written before the hash chain was introduced are skipped.
            previous = event.hash
            continue
        expected = _canonical(event, previous)
        if event.prev_hash != previous or event.hash != expected:
            return {
                "ok": False,
                "checked": checked,
                "broken_at": event.id,
            }
        previous = event.hash
        checked += 1
    return {"ok": True, "checked": checked, "broken_at": None}
