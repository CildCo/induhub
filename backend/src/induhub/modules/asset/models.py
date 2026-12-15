from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class AssetType(Base):
    __tablename__ = "asset_type"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_asset_type_tenant_code"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))


class AssetTypeAttribute(Base):
    """A property template owned by one asset type."""

    __tablename__ = "asset_type_attribute"
    __table_args__ = (
        UniqueConstraint("type_id", "code", name="uq_asset_type_attribute_code"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    type_id: Mapped[int] = mapped_column(ForeignKey("asset_type.id"), index=True)
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    data_type: Mapped[str] = mapped_column(String(16), default="number")
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="static")
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class AssetAttribute(Base):
    """One asset's value or device-point binding for a template."""

    __tablename__ = "asset_attribute"
    __table_args__ = (
        UniqueConstraint(
            "asset_id", "definition_id", name="uq_asset_attribute_definition"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("asset.id"), index=True)
    definition_id: Mapped[int] = mapped_column(
        ForeignKey("asset_type_attribute.id"), index=True
    )
    value_text: Mapped[str | None] = mapped_column(String(512), nullable=True)
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("device.id"), nullable=True, index=True
    )
    point_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    formula: Mapped[str | None] = mapped_column(String(512), nullable=True)
    aggregate: Mapped[str] = mapped_column(String(16), default="first")


class AssetAttributeBinding(Base):
    """One device-point binding for a computed or aggregated asset attribute."""

    __tablename__ = "asset_attribute_binding"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    attribute_id: Mapped[int] = mapped_column(
        ForeignKey("asset_attribute.id"), index=True
    )
    device_id: Mapped[int] = mapped_column(ForeignKey("device.id"))
    point_code: Mapped[str] = mapped_column(String(64))
