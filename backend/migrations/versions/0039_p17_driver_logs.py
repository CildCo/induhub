"""p17 connector event logs

Revision ID: 0039_p17_driver_logs
Revises: 0038_p16_batch_idempotency
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0039_p17_driver_logs"
down_revision = "0038_p16_batch_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "driver_log",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id")),
        sa.Column(
            "driver_instance_id",
            sa.BigInteger(),
            sa.ForeignKey("driver_instance.id"),
        ),
        sa.Column(
            "level",
            sa.String(length=16),
            nullable=False,
            server_default="info",
        ),
        sa.Column("message", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_driver_log_tenant_id", "driver_log", ["tenant_id"])
    op.create_index(
        "ix_driver_log_driver_instance_id",
        "driver_log",
        ["driver_instance_id"],
    )
    op.create_index("ix_driver_log_created_at", "driver_log", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_driver_log_created_at", table_name="driver_log")
    op.drop_index(
        "ix_driver_log_driver_instance_id", table_name="driver_log"
    )
    op.drop_index("ix_driver_log_tenant_id", table_name="driver_log")
    op.drop_table("driver_log")
