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


class DeviceEvent(Base):
    __tablename__ = "device_event"
    __table_args__ = (
        UniqueConstraint(
            "device_id", "event_key", "device_ts", name="uq_device_event"
        ),
        Index(
            "ix_device_event_tenant_device_ts", "tenant_id", "device_id", "device_ts"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    device_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("device.id"), index=True
    )
    event_key: Mapped[str] = mapped_column(String(64))
    level: Mapped[str] = mapped_column(String(16))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    device_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    received_ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
