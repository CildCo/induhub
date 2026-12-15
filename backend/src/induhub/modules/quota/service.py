"""Quota limits, usage counts and enforcement helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.models import Device
from induhub.modules.iam.models import User
from induhub.modules.quota.models import TenantQuota, TenantUsageDaily

QUOTA_FIELDS = (
    "max_devices",
    "max_users",
    "max_dashboards",
    "max_readings_per_day",
)


@dataclass(frozen=True)
class Limits:
    """All-unlimited limits used when a tenant has no quota row."""

    max_devices: int | None = None
    max_users: int | None = None
    max_dashboards: int | None = None
    max_readings_per_day: int | None = None


def get_limits(db: Session, tenant_id: int) -> TenantQuota | Limits:
    row = db.get(TenantQuota, tenant_id)
    return row if row is not None else Limits()


def readings_today(db: Session, tenant_id: int) -> int:
    row = db.get(
        TenantUsageDaily, (tenant_id, datetime.now(UTC).date())
    )
    return int(row.readings or 0) if row is not None else 0


def _count(db: Session, model, tenant_id: int) -> int:
    total = db.scalar(
        select(func.count())
        .select_from(model)
        .where(model.tenant_id == tenant_id)
    )
    return int(total or 0)


def usage(db: Session, tenant_id: int) -> dict[str, int]:
    return {
        "devices": _count(db, Device, tenant_id),
        "users": _count(db, User, tenant_id),
        "dashboards": _count(db, Dashboard, tenant_id),
        "readings_today": readings_today(db, tenant_id),
    }


def _used(db: Session, tenant_id: int, name: str) -> int:
    if name == "max_devices":
        return _count(db, Device, tenant_id)
    if name == "max_users":
        return _count(db, User, tenant_id)
    if name == "max_dashboards":
        return _count(db, Dashboard, tenant_id)
    if name == "max_readings_per_day":
        return readings_today(db, tenant_id)
    raise ValueError(f"unknown quota field: {name}")


def _exceeded(name: str, limit: int, used: int) -> AppError:
    return AppError(
        "QUOTA_EXCEEDED",
        "超出配额限制",
        status_code=409,
        details={"quota": name, "limit": limit, "used": used},
    )


def ensure_limit(db: Session, tenant_id: int, name: str) -> None:
    """Raise ``409 QUOTA_EXCEEDED`` when one more row would exceed ``name``.

    A null limit means unlimited, so tenants without a quota row are never
    rejected.
    """
    if name not in QUOTA_FIELDS:
        raise ValueError(f"unknown quota field: {name}")
    limit = getattr(get_limits(db, tenant_id), name)
    if limit is None:
        return
    used = _used(db, tenant_id, name)
    if used >= limit:
        raise _exceeded(name, int(limit), used)


def readings_limit(db: Session, tenant_id: int) -> int | None:
    """Return the daily readings limit, or ``None`` when ingestion is unlimited."""
    return get_limits(db, tenant_id).max_readings_per_day


def ensure_readings_limit(
    db: Session, tenant_id: int, incoming: int
) -> None:
    """Reject an ingest batch as a whole when it would exceed the day limit."""
    limit = readings_limit(db, tenant_id)
    if limit is None:
        return
    used = readings_today(db, tenant_id)
    if used + incoming > limit:
        raise _exceeded("max_readings_per_day", int(limit), used)


def ensure_capacity(
    db: Session, tenant_id: int, name: str, incoming: int
) -> None:
    """Reject a bulk insert as a whole when its new rows exceed ``name``.

    Callers creating several rows in one transaction pass the number of rows
    they intend to create; the check is all-or-nothing, so a batch that would
    cross the limit creates nothing.
    """
    if name not in QUOTA_FIELDS:
        raise ValueError(f"unknown quota field: {name}")
    if incoming <= 0:
        return
    limit = getattr(get_limits(db, tenant_id), name)
    if limit is None:
        return
    used = _used(db, tenant_id, name)
    if used + incoming > limit:
        raise _exceeded(name, int(limit), used)


def lock_tenant(db: Session, tenant_id: int) -> None:
    """Serialize quota checks per tenant on PostgreSQL.

    PostgreSQL takes a transaction-scoped advisory lock released on commit.
    SQLite tests run single-threaded, so the lock is a no-op there.
    """
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(:tenant_id)"),
            {"tenant_id": tenant_id},
        )


def record_readings(db: Session, tenant_id: int, count: int) -> None:
    """Add newly inserted readings to the tenant's UTC day row atomically.

    The upsert keeps concurrent ingest batches from losing increments when the
    tenant has no daily limit (and therefore no advisory lock).
    """
    if count <= 0:
        return
    day = datetime.now(UTC).date()
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(TenantUsageDaily).values(
            tenant_id=tenant_id, day=day, readings=count
        )
        statement = statement.on_conflict_do_update(
            index_elements=[TenantUsageDaily.tenant_id, TenantUsageDaily.day],
            set_={"readings": TenantUsageDaily.readings + count},
        )
    elif dialect == "sqlite":
        statement = sqlite_insert(TenantUsageDaily).values(
            tenant_id=tenant_id, day=day, readings=count
        )
        statement = statement.on_conflict_do_update(
            index_elements=[TenantUsageDaily.tenant_id, TenantUsageDaily.day],
            set_={"readings": TenantUsageDaily.readings + count},
        )
    else:
        row = db.get(TenantUsageDaily, (tenant_id, day))
        if row is None:
            db.add(
                TenantUsageDaily(tenant_id=tenant_id, day=day, readings=count)
            )
        else:
            row.readings = int(row.readings or 0) + count
        db.flush()
        return
    db.execute(statement)
    db.flush()


def set_limits(
    db: Session, tenant_id: int, payload
) -> TenantQuota:
    """Replace the tenant's limits; null payload values clear a limit."""
    row = db.get(TenantQuota, tenant_id)
    if row is None:
        row = TenantQuota(tenant_id=tenant_id)
        db.add(row)
    for name in QUOTA_FIELDS:
        setattr(row, name, getattr(payload, name))
    row.updated_at = datetime.now(UTC)
    db.commit()
    return row
