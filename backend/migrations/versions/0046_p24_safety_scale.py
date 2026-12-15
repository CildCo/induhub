"""p24 write safety, alarm scaling and data lifecycle

Revision ID: 0046_p24_safety_scale
Revises: 0045_p23_operations
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0046_p24_safety_scale"
down_revision = "0045_p23_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_tag",
        sa.Column(
            "requires_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_table(
        "driver_tag_interlock",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column(
            "tag_id", sa.BigInteger(), sa.ForeignKey("driver_tag.id"), nullable=False
        ),
        sa.Column("source_point_code", sa.String(64), nullable=False),
        sa.Column("operator", sa.String(8), nullable=False, server_default="gt"),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False, server_default="block"),
        sa.Column("message", sa.String(256), nullable=False, server_default=""),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_driver_tag_interlock_tenant", "driver_tag_interlock", ["tenant_id"]
    )
    op.create_index("ix_driver_tag_interlock_tag", "driver_tag_interlock", ["tag_id"])

    op.add_column(
        "maintenance_window",
        sa.Column(
            "scope_type", sa.String(16), nullable=False, server_default="tenant"
        ),
    )
    op.add_column(
        "maintenance_window", sa.Column("scope_id", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "maintenance_window",
        sa.Column(
            "write_policy", sa.String(16), nullable=False, server_default="allow"
        ),
    )

    op.create_table(
        "approval_request",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("requested_by", sa.BigInteger(), nullable=True),
        sa.Column("decided_by", sa.BigInteger(), nullable=True),
        sa.Column("reason", sa.String(512), nullable=False, server_default=""),
        sa.Column("decision_note", sa.String(512), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_approval_request_tenant_status", "approval_request", ["tenant_id", "status"]
    )
    op.create_index(
        "ix_approval_request_tenant_kind",
        "approval_request",
        ["tenant_id", "kind", "status"],
    )
    op.add_column(
        "driver_write", sa.Column("approval_id", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "device_command", sa.Column("approval_id", sa.BigInteger(), nullable=True)
    )

    op.create_table(
        "alarm_escalation_level",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "policy_id",
            sa.BigInteger(),
            sa.ForeignKey("alarm_escalation_policy.id"),
            nullable=False,
        ),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("after_minutes", sa.Integer(), nullable=False),
        sa.Column("channel_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("severities", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("use_on_call", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "policy_id", "level", name="uq_alarm_escalation_level_policy_level"
        ),
    )
    op.create_index(
        "ix_alarm_escalation_level_policy", "alarm_escalation_level", ["policy_id"]
    )
    op.create_table(
        "on_call_schedule",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("channel_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_on_call_schedule_tenant_time",
        "on_call_schedule",
        ["tenant_id", "starts_at", "ends_at"],
    )
    op.create_table(
        "alarm_escalation",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("alarm_id", sa.BigInteger(), sa.ForeignKey("alarm.id"), nullable=False),
        sa.Column(
            "policy_id",
            sa.BigInteger(),
            sa.ForeignKey("alarm_escalation_policy.id"),
            nullable=False,
        ),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "alarm_id",
            "policy_id",
            "level",
            name="uq_alarm_escalation_alarm_policy_level",
        ),
    )
    op.create_index(
        "ix_alarm_escalation_tenant_alarm", "alarm_escalation", ["tenant_id", "alarm_id"]
    )

    op.add_column(
        "rule",
        sa.Column(
            "merge_window_minutes", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.add_column(
        "rule",
        sa.Column("merge_threshold", sa.Integer(), nullable=False, server_default="5"),
    )

    op.create_table(
        "tenant_retention",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.BigInteger(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("raw_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("report_days", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("audit_days", sa.Integer(), nullable=False, server_default="365"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.add_column(
        "dashboard",
        sa.Column("entities", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("dashboard", "entities")
    op.drop_table("tenant_retention")
    op.drop_column("rule", "merge_threshold")
    op.drop_column("rule", "merge_window_minutes")
    op.drop_index("ix_alarm_escalation_tenant_alarm", table_name="alarm_escalation")
    op.drop_table("alarm_escalation")
    op.drop_index("ix_on_call_schedule_tenant_time", table_name="on_call_schedule")
    op.drop_table("on_call_schedule")
    op.drop_index("ix_alarm_escalation_level_policy", table_name="alarm_escalation_level")
    op.drop_table("alarm_escalation_level")
    op.drop_column("device_command", "approval_id")
    op.drop_column("driver_write", "approval_id")
    op.drop_index("ix_approval_request_tenant_kind", table_name="approval_request")
    op.drop_index("ix_approval_request_tenant_status", table_name="approval_request")
    op.drop_table("approval_request")
    op.drop_column("maintenance_window", "write_policy")
    op.drop_column("maintenance_window", "scope_id")
    op.drop_column("maintenance_window", "scope_type")
    op.drop_index("ix_driver_tag_interlock_tag", table_name="driver_tag_interlock")
    op.drop_index(
        "ix_driver_tag_interlock_tenant", table_name="driver_tag_interlock"
    )
    op.drop_table("driver_tag_interlock")
    op.drop_column("driver_tag", "requires_approval")
