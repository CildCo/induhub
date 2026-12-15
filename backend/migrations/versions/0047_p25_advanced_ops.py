"""p25 advanced operations, analytics and delivery

Revision ID: 0047_p25_advanced_ops
Revises: 0046_p24_safety_scale
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0047_p25_advanced_ops"
down_revision = "0046_p24_safety_scale"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_tag_interlock",
        sa.Column("source_device_code", sa.String(64), nullable=True),
    )
    op.add_column(
        "driver_instance",
        sa.Column(
            "requires_deploy_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_table(
        "device_command_interlock",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("device.id"), nullable=False),
        sa.Column("service", sa.String(64), nullable=False, server_default="*"),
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
        "ix_command_interlock_device", "device_command_interlock", ["device_id"]
    )
    op.create_index(
        "ix_command_interlock_tenant", "device_command_interlock", ["tenant_id"]
    )

    op.add_column(
        "notification_channel",
        sa.Column("template", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )
    op.add_column(
        "on_call_schedule",
        sa.Column("user_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "alarm",
        sa.Column("last_escalation_level", sa.Integer(), nullable=True),
    )

    op.add_column(
        "tenant_retention",
        sa.Column("aggregate_days", sa.Integer(), nullable=False, server_default="400"),
    )
    op.add_column(
        "report_definition",
        sa.Column("format", sa.String(8), nullable=False, server_default="csv"),
    )
    op.add_column(
        "report_definition",
        sa.Column("columns", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )

    op.add_column("audit_event", sa.Column("prev_hash", sa.String(64), nullable=True))
    op.add_column("audit_event", sa.Column("hash", sa.String(64), nullable=True))
    op.create_index("ix_audit_event_tenant_hash", "audit_event", ["tenant_id", "hash"])

    op.create_table(
        "worker_heartbeat",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("worker_id", sa.String(128), nullable=False, unique=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sweeps", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )

    op.add_column(
        "asset_attribute", sa.Column("formula", sa.String(512), nullable=True)
    )
    op.add_column(
        "asset_attribute",
        sa.Column("aggregate", sa.String(16), nullable=False, server_default="first"),
    )
    op.create_table(
        "asset_attribute_binding",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column(
            "attribute_id",
            sa.BigInteger(),
            sa.ForeignKey("asset_attribute.id"),
            nullable=False,
        ),
        sa.Column("device_id", sa.BigInteger(), sa.ForeignKey("device.id"), nullable=False),
        sa.Column("point_code", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_asset_attribute_binding_attribute",
        "asset_attribute_binding",
        ["attribute_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_asset_attribute_binding_attribute",
        table_name="asset_attribute_binding",
    )
    op.drop_table("asset_attribute_binding")
    op.drop_column("asset_attribute", "aggregate")
    op.drop_column("asset_attribute", "formula")
    op.drop_table("worker_heartbeat")
    op.drop_index("ix_audit_event_tenant_hash", table_name="audit_event")
    op.drop_column("audit_event", "hash")
    op.drop_column("audit_event", "prev_hash")
    op.drop_column("report_definition", "columns")
    op.drop_column("report_definition", "format")
    op.drop_column("tenant_retention", "aggregate_days")
    op.drop_column("alarm", "last_escalation_level")
    op.drop_column("on_call_schedule", "user_id")
    op.drop_column("notification_channel", "template")
    op.drop_index("ix_command_interlock_tenant", table_name="device_command_interlock")
    op.drop_index("ix_command_interlock_device", table_name="device_command_interlock")
    op.drop_table("device_command_interlock")
    op.drop_column("driver_instance", "requires_deploy_approval")
    op.drop_column("driver_tag_interlock", "source_device_code")
