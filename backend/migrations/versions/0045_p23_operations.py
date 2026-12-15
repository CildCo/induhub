"""p23 tag engineering and operations closure

Revision ID: 0045_p23_operations
Revises: 0044_p22_node_packages
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0045_p23_operations"
down_revision = "0044_p22_node_packages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_tag",
        sa.Column("byte_order", sa.String(8), nullable=False, server_default="big"),
    )
    op.add_column(
        "driver_tag",
        sa.Column("word_order", sa.String(8), nullable=False, server_default="big"),
    )
    op.add_column("driver_tag", sa.Column("bit", sa.Integer(), nullable=True))
    op.add_column("driver_tag", sa.Column("deadband", sa.Float(), nullable=True))
    op.add_column(
        "driver_tag",
        sa.Column(
            "timestamp_source",
            sa.String(16),
            nullable=False,
            server_default="collector",
        ),
    )
    op.add_column(
        "driver_instance",
        sa.Column("resources", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )
    op.add_column(
        "alarm", sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "maintenance_window",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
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
    op.create_index("ix_maintenance_window_tenant_id", "maintenance_window", ["tenant_id"])
    op.create_index(
        "ix_maintenance_window_tenant_time",
        "maintenance_window",
        ["tenant_id", "starts_at", "ends_at"],
    )
    op.create_table(
        "alarm_escalation_policy",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("after_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("channel_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("severities", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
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
        "ix_alarm_escalation_tenant_id", "alarm_escalation_policy", ["tenant_id"]
    )
    op.create_index(
        "ix_alarm_escalation_tenant_enabled",
        "alarm_escalation_policy",
        ["tenant_id", "enabled"],
    )
    op.create_table(
        "report_definition",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("device_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("point_codes", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("period", sa.String(16), nullable=False, server_default="daily"),
        sa.Column("hour", sa.Integer(), nullable=False, server_default="8"),
        sa.Column("channel_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_report_definition_tenant", "report_definition", ["tenant_id"])
    op.create_index("ix_report_definition_tenant_id", "report_definition", ["tenant_id"])
    op.create_table(
        "report_run",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column(
            "definition_id",
            sa.BigInteger(),
            sa.ForeignKey("report_definition.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("data", sa.LargeBinary(), nullable=True),
        sa.Column("error", sa.String(512), nullable=True),
        sa.Column("delivered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_report_run_tenant_id", "report_run", ["tenant_id"])
    op.create_index("ix_report_run_definition_id", "report_run", ["definition_id"])
    op.create_index("ix_report_run_tenant_created", "report_run", ["tenant_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_report_run_tenant_created", table_name="report_run")
    op.drop_index("ix_report_run_definition_id", table_name="report_run")
    op.drop_index("ix_report_run_tenant_id", table_name="report_run")
    op.drop_table("report_run")
    op.drop_index("ix_report_definition_tenant_id", table_name="report_definition")
    op.drop_index("ix_report_definition_tenant", table_name="report_definition")
    op.drop_table("report_definition")
    op.drop_index(
        "ix_alarm_escalation_tenant_enabled", table_name="alarm_escalation_policy"
    )
    op.drop_index(
        "ix_alarm_escalation_tenant_id", table_name="alarm_escalation_policy"
    )
    op.drop_table("alarm_escalation_policy")
    op.drop_index("ix_maintenance_window_tenant_time", table_name="maintenance_window")
    op.drop_index("ix_maintenance_window_tenant_id", table_name="maintenance_window")
    op.drop_table("maintenance_window")
    op.drop_column("alarm", "escalated_at")
    op.drop_column("driver_instance", "resources")
    op.drop_column("driver_tag", "timestamp_source")
    op.drop_column("driver_tag", "deadband")
    op.drop_column("driver_tag", "bit")
    op.drop_column("driver_tag", "word_order")
    op.drop_column("driver_tag", "byte_order")
