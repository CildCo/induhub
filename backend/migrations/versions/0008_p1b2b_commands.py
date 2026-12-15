"""p1b2b commands

Revision ID: 0008_p1b2b_commands
Revises: 0007_p1b2a_shadow_events
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_p1b2b_commands"
down_revision = "0007_p1b2a_shadow_events"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "device_command",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column("command_id", sa.String(64), nullable=False),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("requested_by", sa.BigInteger(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("response", sa.JSON(), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retries", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(512), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.UniqueConstraint("command_id", name="uq_device_command_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "requested_by",
            "idempotency_key",
            name="uq_device_command_idempotency",
        ),
    )
    op.create_index("ix_device_command_tenant_id", "device_command", ["tenant_id"])
    op.create_index("ix_device_command_device_id", "device_command", ["device_id"])
    op.create_index("ix_device_command_status", "device_command", ["status"])

    with op.batch_alter_table("mqtt_outbox") as batch_op:
        batch_op.add_column(sa.Column("reference_type", sa.String(32), nullable=True))
        batch_op.add_column(sa.Column("reference_id", sa.BigInteger(), nullable=True))
        batch_op.create_index(
            "ix_mqtt_outbox_reference_type", ["reference_type"], unique=False
        )
        batch_op.create_index(
            "ix_mqtt_outbox_reference_id", ["reference_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("mqtt_outbox") as batch_op:
        batch_op.drop_index("ix_mqtt_outbox_reference_type")
        batch_op.drop_index("ix_mqtt_outbox_reference_id")
        batch_op.drop_column("reference_type")
        batch_op.drop_column("reference_id")

    op.drop_index("ix_device_command_status", table_name="device_command")
    op.drop_index("ix_device_command_device_id", table_name="device_command")
    op.drop_index("ix_device_command_tenant_id", table_name="device_command")
    op.drop_table("device_command")
