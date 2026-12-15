from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Float, Integer, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base


class Reading(Base):
    __tablename__ = "reading"

    tenant_id: Mapped[int] = mapped_column(Integer, index=True)
    device_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    point_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    value_double: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality: Mapped[int] = mapped_column(SmallInteger, default=0)
    received_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReadingLatest(Base):
    __tablename__ = "reading_latest"

    tenant_id: Mapped[int] = mapped_column(Integer, index=True)
    device_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    point_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    value_double: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality: Mapped[int] = mapped_column(SmallInteger, default=0)
    device_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
