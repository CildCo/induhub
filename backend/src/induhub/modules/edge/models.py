"""Edge nodes and their metrics, tasks and logs.

An edge node is a deployment target for existing ``driver_instance`` rows; the
cloud keeps desired state for assigned instances and the agent reports back
through the ``edge_task`` and ``edge_log`` tables.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def _now() -> datetime:
    return datetime.now(UTC)


class EdgeNode(Base):
    """A registered edge host that runs assigned driver instances."""

    __tablename__ = "edge_node"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_edge_node_tenant_code"),
        Index("ix_edge_node_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    site_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("site.id"), nullable=True
    )
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="offline")
    version: Mapped[str] = mapped_column(String(32), default="")
    capabilities: Mapped[dict] = mapped_column(JSON, default=dict)
    token_hash: Mapped[str] = mapped_column(String(255))
    desired_revision: Mapped[int] = mapped_column(Integer, default=1)
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class EdgeMetric(Base):
    """A single resource sample reported by a node heartbeat."""

    __tablename__ = "edge_metric"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    node_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("edge_node.id"), index=True
    )
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    cpu: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory: Mapped[float | None] = mapped_column(Float, nullable=True)
    storage: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_free: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class EdgeTask(Base):
    """A requested action for one driver instance on one node."""

    __tablename__ = "edge_task"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    node_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("edge_node.id"), index=True
    )
    instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id")
    )
    action: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class EdgeLog(Base):
    """One buffered log line reported by an agent for an instance."""

    __tablename__ = "edge_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    node_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("edge_node.id"), index=True
    )
    instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id")
    )
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    line: Mapped[str] = mapped_column(String(1024))
