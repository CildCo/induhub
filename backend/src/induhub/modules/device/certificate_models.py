from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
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


class DeviceCertificate(Base):
    """A device X.509 certificate record.

    The private key is never stored: it is returned once by the signing
    service and only public metadata lives in this row.
    """

    __tablename__ = "device_certificate"
    __table_args__ = (
        UniqueConstraint("serial", name="uq_device_certificate_serial"),
        UniqueConstraint("subject_cn", name="uq_device_certificate_subject_cn"),
        UniqueConstraint(
            "fingerprint_sha256", name="uq_device_certificate_fingerprint"
        ),
        Index("ix_device_certificate_tenant_device", "tenant_id", "device_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("device.id"), index=True)
    name: Mapped[str] = mapped_column(String(64), default="default")
    serial: Mapped[str] = mapped_column(String(64))
    subject_cn: Mapped[str] = mapped_column(String(64))
    fingerprint_sha256: Mapped[str] = mapped_column(String(64))
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    not_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="active")
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
