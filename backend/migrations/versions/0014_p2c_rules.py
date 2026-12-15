"""p2c rules, executions, alarms and notification queues

Revision ID: 0014_p2c_rules
Revises: 0013_p2b_ota
Create Date: 2026-11-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0014_p2c_rules"
down_revision = "0013_p2b_ota"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "rule",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("trigger", sa.JSON(), nullable=False),
        sa.Column("condition", sa.JSON(), nullable=False),
        sa.Column("actions", sa.JSON(), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", BIGINT, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_rule_tenant_id", "rule", ["tenant_id"])
    op.create_index("ix_rule_tenant_enabled", "rule", ["tenant_id", "enabled"])

    op.create_table(
        "rule_execution",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("rule_id", BIGINT, sa.ForeignKey("rule.id"), nullable=False),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=True),
        sa.Column("matched", sa.Boolean(), nullable=False),
        sa.Column("error", sa.String(512), nullable=True),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_rule_execution_tenant_rule_created",
        "rule_execution",
        ["tenant_id", "rule_id", "created_at"],
    )

    op.create_table(
        "alarm",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("rule_id", BIGINT, sa.ForeignKey("rule.id"), nullable=False),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("message", sa.String(512), nullable=False),
        sa.Column("labels", sa.JSON(), nullable=False),
        sa.Column(
            "first_triggered_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("acknowledged_by", BIGINT, nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("silenced_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_alarm_tenant_status", "alarm", ["tenant_id", "status"])
    op.create_index("ix_alarm_tenant_device", "alarm", ["tenant_id", "device_id"])
    op.create_index(
        "ix_alarm_tenant_rule_device_fingerprint",
        "alarm",
        ["tenant_id", "rule_id", "device_id", "fingerprint"],
    )
    op.create_index(
        "uq_alarm_active_fingerprint",
        "alarm",
        ["tenant_id", "rule_id", "device_id", "fingerprint"],
        unique=True,
        sqlite_where=sa.text("status <> 'resolved'"),
        postgresql_where=sa.text("status <> 'resolved'"),
    )

    op.create_table(
        "alarm_event",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("alarm_id", BIGINT, sa.ForeignKey("alarm.id"), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("actor_id", BIGINT, nullable=True),
        sa.Column("message", sa.String(512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_alarm_event_alarm_id", "alarm_event", ["alarm_id"])

    op.create_table(
        "notification_channel",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("config_encrypted", sa.String(4096), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", BIGINT, nullable=True),
    )
    op.create_index(
        "ix_notification_channel_tenant_id", "notification_channel", ["tenant_id"]
    )

    op.create_table(
        "notification_delivery",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("alarm_id", BIGINT, sa.ForeignKey("alarm.id"), nullable=False),
        sa.Column(
            "channel_id",
            BIGINT,
            sa.ForeignKey("notification_channel.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(512), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_notification_delivery_tenant_id",
        "notification_delivery",
        ["tenant_id"],
    )
    op.create_index(
        "ix_notification_delivery_tenant_status_next",
        "notification_delivery",
        ["tenant_id", "status", "next_attempt_at"],
    )
    op.create_index(
        "ix_notification_delivery_status_next",
        "notification_delivery",
        ["status", "next_attempt_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_delivery_status_next",
        table_name="notification_delivery",
    )
    op.drop_index(
        "ix_notification_delivery_tenant_status_next",
        table_name="notification_delivery",
    )
    op.drop_index(
        "ix_notification_delivery_tenant_id", table_name="notification_delivery"
    )
    op.drop_table("notification_delivery")

    op.drop_index(
        "ix_notification_channel_tenant_id", table_name="notification_channel"
    )
    op.drop_table("notification_channel")

    op.drop_index("ix_alarm_event_alarm_id", table_name="alarm_event")
    op.drop_table("alarm_event")

    op.drop_index("uq_alarm_active_fingerprint", table_name="alarm")
    op.drop_index(
        "ix_alarm_tenant_rule_device_fingerprint", table_name="alarm"
    )
    op.drop_index("ix_alarm_tenant_device", table_name="alarm")
    op.drop_index("ix_alarm_tenant_status", table_name="alarm")
    op.drop_table("alarm")

    op.drop_index(
        "ix_rule_execution_tenant_rule_created", table_name="rule_execution"
    )
    op.drop_table("rule_execution")

    op.drop_index("ix_rule_tenant_enabled", table_name="rule")
    op.drop_index("ix_rule_tenant_id", table_name="rule")
    op.drop_table("rule")
