from __future__ import annotations

import secrets
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base
from induhub.core.security import hash_password

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class Device(Base):
    __tablename__ = "device"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_device_tenant_code"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    site_id: Mapped[int | None] = mapped_column(
        ForeignKey("site.id"), nullable=True, index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"), index=True)
    asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("asset.id"), nullable=True
    )
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    lifecycle_status: Mapped[str] = mapped_column(
        String(16), default="pre_registered"
    )
    connectivity_status: Mapped[str] = mapped_column(String(16), default="offline")
    model_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("thing_model_version.id"), nullable=True
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DeviceCredential(Base):
    __tablename__ = "device_credential"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("device.id"), index=True)
    type: Mapped[str] = mapped_column(String(16), default="secret")
    name: Mapped[str] = mapped_column(String(64), default="default")
    secret_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


def new_secret() -> str:
    return secrets.token_urlsafe(24)


def hashed_secret(secret: str) -> str:
    return hash_password(secret)
