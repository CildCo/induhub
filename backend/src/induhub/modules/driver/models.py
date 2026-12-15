from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from induhub.core.crypto import EncryptedJSON
from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class Driver(Base):
    __tablename__ = "driver"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "code",
            "version",
            name="uq_driver_tenant_code_version",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    version: Mapped[str] = mapped_column(String(32))
    protocol: Mapped[str] = mapped_column(String(32))
    manifest: Mapped[dict] = mapped_column(JSON)
    package_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    checksum: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DriverChannel(Base):
    __tablename__ = "driver_channel"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_driver_channel_tenant_name"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    protocol: Mapped[str] = mapped_column(String(32))
    config: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DriverInstance(Base):
    __tablename__ = "driver_instance"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "name", name="uq_driver_instance_tenant_name"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver.id"), index=True
    )
    driver: Mapped[Driver] = relationship()
    site_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("site.id"), nullable=True, index=True
    )
    edge_node_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("edge_node.id"), nullable=True, index=True
    )
    channel_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("driver_channel.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    config: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)
    custom_flow: Mapped[list | None] = mapped_column(
        EncryptedJSON, nullable=True
    )
    node_package_ids: Mapped[list] = mapped_column(JSON, default=list)
    resources: Mapped[dict] = mapped_column(JSON, default=dict)
    runtime: Mapped[str] = mapped_column(String(16), default="node-red")
    status: Mapped[str] = mapped_column(String(16), default="stopped")
    device_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deploy_revision: Mapped[int] = mapped_column(Integer, default=0)
    deployed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deployed_snapshot: Mapped[dict | None] = mapped_column(
        EncryptedJSON, nullable=True
    )
    collector_token_cipher: Mapped[str | None] = mapped_column(
        String(512), nullable=True
    )
    collector_token_prefix: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
    collector_token_rotated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    trace_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    write_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_deploy_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    log_retention_rows: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    log_retention_days: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    buffer_dropped_seen: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    last_test_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_test_ok: Mapped[bool | None] = mapped_column(nullable=True)
    last_test_error: Mapped[str | None] = mapped_column(
        String(512), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DriverTraceEvent(Base):
    __tablename__ = "driver_trace_event"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id"), index=True
    )
    direction: Mapped[str] = mapped_column(String(8), default="up")
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class DriverHealth(Base):
    __tablename__ = "driver_health"
    __table_args__ = (
        UniqueConstraint(
            "driver_instance_id", name="uq_driver_health_driver_instance_id"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id")
    )
    status: Mapped[str] = mapped_column(String(32))
    last_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class DriverTag(Base):
    __tablename__ = "driver_tag"
    __table_args__ = (
        UniqueConstraint(
            "driver_instance_id", "name", name="uq_driver_tag_instance_name"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    comment: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str] = mapped_column(String(128))
    data_type: Mapped[str] = mapped_column(String(16))
    cycle_ms: Mapped[int] = mapped_column(Integer, default=1000)
    acquisition_mode: Mapped[str] = mapped_column(String(32), default="cyclic")
    access: Mapped[str] = mapped_column(String(16), default="read")
    point_code: Mapped[str] = mapped_column(String(64))
    scale: Mapped[float] = mapped_column(Float, default=1.0)
    offset: Mapped[float] = mapped_column(Float, default=0.0)
    byte_order: Mapped[str] = mapped_column(String(8), default="big")
    word_order: Mapped[str] = mapped_column(String(8), default="big")
    bit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deadband: Mapped[float | None] = mapped_column(Float, nullable=True)
    timestamp_source: Mapped[str] = mapped_column(
        String(16), default="collector"
    )
    write_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    write_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    write_values: Mapped[list | None] = mapped_column(JSON, nullable=True)
    write_confirm: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DriverTagInterlock(Base):
    """A write guard that reads another point before allowing a write."""

    __tablename__ = "driver_tag_interlock"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    tag_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_tag.id"), index=True
    )
    source_device_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_point_code: Mapped[str] = mapped_column(String(64))
    operator: Mapped[str] = mapped_column(String(8), default="gt")
    threshold: Mapped[float] = mapped_column(Float)
    action: Mapped[str] = mapped_column(String(16), default="block")
    message: Mapped[str] = mapped_column(String(256), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DriverWrite(Base):
    __tablename__ = "driver_write"
    __table_args__ = (
        UniqueConstraint("write_id", name="uq_driver_write_write_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    write_id: Mapped[str] = mapped_column(String(64))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id"), index=True
    )
    tag_id: Mapped[int] = mapped_column(BigIntPK, index=True)
    point_code: Mapped[str] = mapped_column(String(64))
    address: Mapped[str] = mapped_column(String(128))
    data_type: Mapped[str] = mapped_column(String(16))
    value: Mapped[Any] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    confirm: Mapped[bool] = mapped_column(Boolean, default=False)
    requested_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    approval_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    readback: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DriverLog(Base):
    __tablename__ = "driver_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id"), index=True
    )
    level: Mapped[str] = mapped_column(String(16), default="info")
    message: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True
    )


class DriverIngestBatch(Base):
    __tablename__ = "driver_ingest_batch"
    __table_args__ = (
        UniqueConstraint("batch_id", name="uq_driver_ingest_batch_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(64))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id"), index=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DriverDeploy(Base):
    __tablename__ = "driver_deploy"
    __table_args__ = (
        UniqueConstraint(
            "driver_instance_id",
            "revision",
            name="uq_driver_deploy_instance_revision",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    driver_instance_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("driver_instance.id"), index=True
    )
    revision: Mapped[int] = mapped_column(Integer)
    deployed_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    deployed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    rolled_back_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot: Mapped[dict] = mapped_column(EncryptedJSON, default=dict)


class Collector(Base):
    __tablename__ = "collector"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_collector_tenant_code"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(128))
    secret_hash: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), default="active")
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class DeviceCommandInterlock(Base):
    """A telemetry condition that gates one device command service."""

    __tablename__ = "device_command_interlock"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    device_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("device.id"), index=True
    )
    service: Mapped[str] = mapped_column(String(64), default="*")
    source_point_code: Mapped[str] = mapped_column(String(64))
    operator: Mapped[str] = mapped_column(String(8), default="gt")
    threshold: Mapped[float] = mapped_column(Float)
    action: Mapped[str] = mapped_column(String(16), default="block")
    message: Mapped[str] = mapped_column(String(256), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
