"""Tenant-scoped OIDC identity providers."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def utcnow() -> datetime:
    return datetime.now(UTC)


class SsoProvider(Base):
    """An OIDC provider bound to one tenant.

    The client secret is stored Fernet-encrypted (see ``rules.crypto``) and is
    never serialized to API clients.
    """

    __tablename__ = "sso_provider"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "code", name="uq_sso_provider_tenant_code"
        ),
        Index("ix_sso_provider_tenant_id", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    issuer: Mapped[str] = mapped_column(String(512))
    client_id: Mapped[str] = mapped_column(String(255))
    client_secret_encrypted: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(
        String(255), default="openid email profile"
    )
    default_role_code: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    auto_create_users: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
