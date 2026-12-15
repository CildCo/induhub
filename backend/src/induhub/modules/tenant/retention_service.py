"""Per-tenant retention configuration and cleanup sweeps."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.audit.models import AuditEvent
from induhub.modules.report.models import ReportRun
from induhub.modules.telemetry.models import Reading
from induhub.modules.tenant.models import TenantRetention

DEFAULT_RAW_DAYS = 30
DEFAULT_AGGREGATE_DAYS = 400
DEFAULT_REPORT_DAYS = 90
DEFAULT_AUDIT_DAYS = 365
MAX_DAYS = 3650
BATCH = 1000
DAY = timedelta(days=1)


def _bad(message: str) -> AppError:
    return AppError("VALID_RETENTION", message, status_code=422)


def _validate(days: int, field: str) -> int:
    if not isinstance(days, int) or isinstance(days, bool):
        raise _bad(f"{field} 必须是整数")
    if days < 1 or days > MAX_DAYS:
        raise _bad(f"{field} 必须在 1 到 {MAX_DAYS} 天之间")
    return days


def get_retention(db: Session, tenant_id: int) -> TenantRetention | None:
    return db.scalar(
        select(TenantRetention).where(TenantRetention.tenant_id == tenant_id)
    )


def retention_settings(db: Session, tenant_id: int) -> dict:
    row = get_retention(db, tenant_id)
    if row is None:
        return {
            "raw_days": DEFAULT_RAW_DAYS,
            "aggregate_days": DEFAULT_AGGREGATE_DAYS,
            "report_days": DEFAULT_REPORT_DAYS,
            "audit_days": DEFAULT_AUDIT_DAYS,
            "enabled": True,
            "configured": False,
        }
    return {
        "raw_days": row.raw_days,
        "aggregate_days": row.aggregate_days,
        "report_days": row.report_days,
        "audit_days": row.audit_days,
        "enabled": row.enabled,
        "configured": True,
    }


def update_retention(
    db: Session,
    tenant_id: int,
    *,
    raw_days: int,
    report_days: int,
    audit_days: int,
    enabled: bool = True,
    aggregate_days: int = DEFAULT_AGGREGATE_DAYS,
) -> TenantRetention:
    raw_days = _validate(raw_days, "raw_days")
    aggregate_days = _validate(aggregate_days, "aggregate_days")
    report_days = _validate(report_days, "report_days")
    audit_days = _validate(audit_days, "audit_days")
    row = get_retention(db, tenant_id)
    if row is None:
        row = TenantRetention(tenant_id=tenant_id)
        db.add(row)
    row.raw_days = raw_days
    row.aggregate_days = aggregate_days
    row.report_days = report_days
    row.audit_days = audit_days
    row.enabled = enabled
    row.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return row


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _query_dt(db: Session, value: datetime) -> datetime:
    if db.get_bind().dialect.name == "sqlite":
        return value.replace(tzinfo=None)
    return value


def _clean_readings(
    db: Session, tenant_id: int, cutoff: datetime, limit_days: int = 400
) -> int:
    oldest = _aware(
        db.scalar(
            select(func.min(Reading.time)).where(Reading.tenant_id == tenant_id)
        )
    )
    if oldest is None or oldest >= cutoff:
        return 0
    removed = 0
    start = oldest
    for _ in range(limit_days):
        end = min(start + DAY, cutoff)
        result = db.execute(
            delete(Reading).where(
                Reading.tenant_id == tenant_id,
                Reading.time >= _query_dt(db, start),
                Reading.time < _query_dt(db, end),
            )
        )
        removed += result.rowcount or 0
        db.commit()
        if end >= cutoff:
            break
        start = end
    return removed


def _clean_aggregates(
    db: Session, tenant_id: int, cutoff: datetime
) -> int:
    # reading_1m is a Timescale continuous aggregate. It may be absent in a
    # SQLite test database or before the aggregate migration runs.
    try:
        result = db.execute(
            text(
                'DELETE FROM reading_1m WHERE tenant_id = :tenant_id '
                'AND bucket < :cutoff'
            ),
            {"tenant_id": tenant_id, "cutoff": _query_dt(db, cutoff)},
        )
        db.commit()
        return result.rowcount or 0
    except SQLAlchemyError:
        db.rollback()
        return 0


def _clean_reports(
    db: Session, tenant_id: int, cutoff: datetime, batches: int = 50
) -> int:
    removed = 0
    for _ in range(batches):
        ids = list(
            db.scalars(
                select(ReportRun.id)
                .where(
                    ReportRun.tenant_id == tenant_id,
                    ReportRun.created_at < _query_dt(db, cutoff),
                )
                .limit(BATCH)
            ).all()
        )
        if not ids:
            break
        result = db.execute(
            delete(ReportRun).where(ReportRun.id.in_(ids))
        )
        removed += result.rowcount or 0
        db.commit()
        if len(ids) < BATCH:
            break
    return removed


def _clean_audit(
    db: Session, tenant_id: int, cutoff: datetime, batches: int = 50
) -> int:
    removed = 0
    for _ in range(batches):
        ids = list(
            db.scalars(
                select(AuditEvent.id)
                .where(
                    AuditEvent.tenant_id == tenant_id,
                    AuditEvent.time < _query_dt(db, cutoff),
                )
                .limit(BATCH)
            ).all()
        )
        if not ids:
            break
        result = db.execute(
            delete(AuditEvent).where(AuditEvent.id.in_(ids))
        )
        removed += result.rowcount or 0
        db.commit()
        if len(ids) < BATCH:
            break
    return removed


def cleanup(
    db: Session, now: datetime | None = None
) -> dict[str, int]:
    now = now or datetime.now(UTC)
    rows = db.scalars(
        select(TenantRetention).where(TenantRetention.enabled.is_(True))
    ).all()
    totals = {"readings": 0, "aggregates": 0, "reports": 0, "audit": 0}
    for row in rows:
        totals["readings"] += _clean_readings(
            db, row.tenant_id, now - timedelta(days=row.raw_days)
        )
        totals["aggregates"] += _clean_aggregates(
            db, row.tenant_id, now - timedelta(days=row.aggregate_days)
        )
        totals["reports"] += _clean_reports(
            db, row.tenant_id, now - timedelta(days=row.report_days)
        )
        totals["audit"] += _clean_audit(
            db, row.tenant_id, now - timedelta(days=row.audit_days)
        )
    return totals
