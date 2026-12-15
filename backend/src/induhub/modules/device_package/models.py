"""Tenant-scoped device packages ("commissioning kits")."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class DevicePackage(Base):
    """A named manifest that can be installed into the tenant's ledger.

    The manifest is the single source of truth for package contents; devices,
    points, dashboards and rules remain ordinary rows of their own models.
    """

    __tablename__ = "device_package"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "code", name="uq_device_package_tenant_code"
        ),
        Index("ix_device_package_tenant_id", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(String(512), default="")
    manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
