from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class DeviceShadow(Base):
    __tablename__ = "device_shadow"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    device_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("device.id"), unique=True, index=True
    )
    reported: Mapped[dict] = mapped_column(JSON, default=dict)
    desired: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
