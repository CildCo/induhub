"""Rule definitions, executions, alarms and notification queues."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from induhub.core.db import Base

BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def _now() -> datetime:
    return datetime.now(UTC)


class Rule(Base):
    """A tenant rule: trigger filters, a condition tree and actions."""

    __tablename__ = "rule"
    __table_args__ = (
        Index("ix_rule_tenant_id", "tenant_id"),
        Index("ix_rule_tenant_enabled", "tenant_id", "enabled"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    name: Mapped[str] = mapped_column(String(128))
    note: Mapped[str | None] = mapped_column(String(512), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    trigger: Mapped[dict] = mapped_column(JSON)
    condition: Mapped[dict] = mapped_column(JSON)
    actions: Mapped[list] = mapped_column(JSON)
    severity: Mapped[str] = mapped_column(String(16))
    merge_window_minutes: Mapped[int] = mapped_column(Integer, default=0)
    merge_threshold: Mapped[int] = mapped_column(Integer, default=5)
    system_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    @property
    def summary(self) -> str:
        from induhub.modules.rules.summary import describe_rule

        return describe_rule(self)


class RuleExecution(Base):
    """The outcome of evaluating one rule against one ingest event.

    Raw context is deliberately not stored; ``summary`` holds key names and
    per-condition matches only.
    """

    __tablename__ = "rule_execution"
    __table_args__ = (
        Index(
            "ix_rule_execution_tenant_rule_created",
            "tenant_id",
            "rule_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    rule_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("rule.id"))
    device_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("device.id"), nullable=True
    )
    matched: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )


class Alarm(Base):
    """A deduplicated alarm instance for one rule, device and label set."""

    __tablename__ = "alarm"
    __table_args__ = (
        Index("ix_alarm_tenant_status", "tenant_id", "status"),
        Index("ix_alarm_tenant_device", "tenant_id", "device_id"),
        Index(
            "ix_alarm_tenant_rule_device_fingerprint",
            "tenant_id",
            "rule_id",
            "device_id",
            "fingerprint",
        ),
        Index(
            "ix_alarm_tenant_assignee_status",
            "tenant_id",
            "assigned_to",
            "status",
        ),
        Index(
            "ix_alarm_tenant_status_sla",
            "tenant_id",
            "status",
            "sla_due_at",
        ),
        Index(
            "uq_alarm_active_fingerprint",
            "tenant_id",
            "rule_id",
            "device_id",
            "fingerprint",
            unique=True,
            sqlite_where=text("status <> 'resolved'"),
            postgresql_where=text("status <> 'resolved'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    rule_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("rule.id"))
    device_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("device.id"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="active")
    message: Mapped[str] = mapped_column(String(512))
    labels: Mapped[dict] = mapped_column(JSON, default=dict)
    first_triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, default=1)
    acknowledged_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    silenced_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_escalation_level: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    assigned_to: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("user.id"), nullable=True
    )
    assigned_by: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("user.id"), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sla_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )


class AlarmEvent(Base):
    """An append-only lifecycle entry for an alarm."""

    __tablename__ = "alarm_event"
    __table_args__ = (Index("ix_alarm_event_alarm_id", "alarm_id"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    alarm_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("alarm.id"))
    type: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )


class NotificationChannel(Base):
    """A webhook or email destination; secrets are stored encrypted."""

    __tablename__ = "notification_channel"
    __table_args__ = (
        Index("ix_notification_channel_tenant_id", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    name: Mapped[str] = mapped_column(String(128))
    type: Mapped[str] = mapped_column(String(16))
    config_encrypted: Mapped[str] = mapped_column(String(4096))
    template: Mapped[dict] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)


class NotificationDelivery(Base):
    """A queued notification attempt for one alarm and channel."""

    __tablename__ = "notification_delivery"
    __table_args__ = (
        Index("ix_notification_delivery_tenant_id", "tenant_id"),
        Index(
            "ix_notification_delivery_tenant_status_next",
            "tenant_id",
            "status",
            "next_attempt_at",
        ),
        Index(
            "ix_notification_delivery_status_next",
            "status",
            "next_attempt_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"))
    alarm_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("alarm.id"))
    channel_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("notification_channel.id")
    )
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class MaintenanceWindow(Base):
    """A maintenance window scoped to a tenant, device, group, site or product."""

    __tablename__ = "maintenance_window"
    __table_args__ = (
        Index("ix_maintenance_window_tenant_time", "tenant_id", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scope_type: Mapped[str] = mapped_column(String(16), default="tenant")
    scope_id: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    write_policy: Mapped[str] = mapped_column(String(16), default="allow")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )


class AlarmEscalationPolicy(Base):
    """A tenant policy that re-notifies unacknowledged alarms after a delay."""

    __tablename__ = "alarm_escalation_policy"
    __table_args__ = (
        Index("ix_alarm_escalation_tenant_enabled", "tenant_id", "enabled"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    after_minutes: Mapped[int] = mapped_column(Integer, default=15)
    channel_ids: Mapped[list] = mapped_column(JSON, default=list)
    severities: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )


class AlarmEscalationLevel(Base):
    """One step in an escalation chain; levels are ordered by ``level``."""

    __tablename__ = "alarm_escalation_level"
    __table_args__ = (
        UniqueConstraint(
            "policy_id", "level", name="uq_alarm_escalation_level_policy_level"
        ),
        Index("ix_alarm_escalation_level_policy", "policy_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    policy_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("alarm_escalation_policy.id"), index=True
    )
    level: Mapped[int] = mapped_column(Integer)
    after_minutes: Mapped[int] = mapped_column(Integer)
    channel_ids: Mapped[list] = mapped_column(JSON, default=list)
    severities: Mapped[list] = mapped_column(JSON, default=list)
    use_on_call: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )


class OnCallSchedule(Base):
    """A time-bounded set of notification channels for on-call rotation."""

    __tablename__ = "on_call_schedule"
    __table_args__ = (
        Index("ix_on_call_schedule_tenant_time", "tenant_id", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    channel_ids: Mapped[list] = mapped_column(JSON, default=list)
    user_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("user.id"), nullable=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(BigIntPK, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )


class AlarmEscalation(Base):
    """An idempotency claim for one alarm, policy and level."""

    __tablename__ = "alarm_escalation"
    __table_args__ = (
        UniqueConstraint(
            "alarm_id",
            "policy_id",
            "level",
            name="uq_alarm_escalation_alarm_policy_level",
        ),
        Index("ix_alarm_escalation_tenant_alarm", "tenant_id", "alarm_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenant.id"), index=True)
    alarm_id: Mapped[int] = mapped_column(BigIntPK, ForeignKey("alarm.id"), index=True)
    policy_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("alarm_escalation_policy.id"), index=True
    )
    level: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now
    )
