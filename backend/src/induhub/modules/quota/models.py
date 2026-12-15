"""Tenant quota limits and daily usage accounting."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def _now() -> datetime:
    return datetime.now(UTC)


class TenantQuota(Base):
    """Per-tenant limits. A null column means unlimited."""

    __tablename__ = "tenant_quota"

    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenant.id"), primary_key=True
    )
    max_devices: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_users: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_dashboards: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_readings_per_day: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class TenantUsageDaily(Base):
    """Committed ingest counts per tenant and UTC day."""

    __tablename__ = "tenant_usage_daily"
    __table_args__ = (
        Index("ix_tenant_usage_daily_tenant_id", "tenant_id"),
    )

    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("tenant.id"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    readings: Mapped[int] = mapped_column(BigIntPK, default=0)
