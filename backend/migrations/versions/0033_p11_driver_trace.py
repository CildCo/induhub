"""p11 driver trace

Revision ID: 0033_p11_driver_trace
Revises: 0032_p11_driver_channels
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0033_p11_driver_trace"
down_revision = "0032_p11_driver_channels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column(
            "trace_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_table(
        "driver_trace_event",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.BigInteger(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "driver_instance_id",
            sa.BigInteger(),
            sa.ForeignKey("driver_instance.id"),
            nullable=False,
        ),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_driver_trace_event_tenant_id", "driver_trace_event", ["tenant_id"])
    op.create_index(
        "ix_driver_trace_event_driver_instance_id",
        "driver_trace_event",
        ["driver_instance_id"],
    )
    op.create_index("ix_driver_trace_event_created_at", "driver_trace_event", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_driver_trace_event_created_at", table_name="driver_trace_event")
    op.drop_index(
        "ix_driver_trace_event_driver_instance_id", table_name="driver_trace_event"
    )
    op.drop_index("ix_driver_trace_event_tenant_id", table_name="driver_trace_event")
    op.drop_table("driver_trace_event")
    op.drop_column("driver_instance", "trace_enabled")
