"""Scheduled telemetry report definitions and generated runs."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def _now() -> datetime:
    return datetime.now(UTC)


class ReportDefinition(Base):
    __tablename__ = "report_definition"
    __table_args__ = (Index("ix_report_definition_tenant", "tenant_id"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    device_ids: Mapped[list] = mapped_column(JSON, default=list)
    point_codes: Mapped[list] = mapped_column(JSON, default=list)
    period: Mapped[str] = mapped_column(String(16), default="daily")
    format: Mapped[str] = mapped_column(String(8), default="csv")
    columns: Mapped[list] = mapped_column(JSON, default=list)
    hour: Mapped[int] = mapped_column(Integer, default=8)
    channel_ids: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ReportRun(Base):
    __tablename__ = "report_run"
    __table_args__ = (
        Index("ix_report_run_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    definition_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("report_definition.id"), index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="pending")
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    size: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[bytes | None] = mapped_column(
        LargeBinary, nullable=True, deferred=True
    )
    error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
