"""p16 buffered batch idempotency

Revision ID: 0038_p16_batch_idempotency
Revises: 0037_p15_write_safety
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0038_p16_batch_idempotency"
down_revision = "0037_p15_write_safety"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "driver_ingest_batch",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("batch_id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id")),
        sa.Column(
            "driver_instance_id",
            sa.BigInteger(),
            sa.ForeignKey("driver_instance.id"),
        ),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("batch_id", name="uq_driver_ingest_batch_id"),
    )
    op.create_index(
        "ix_driver_ingest_batch_tenant_id",
        "driver_ingest_batch",
        ["tenant_id"],
    )
    op.create_index(
        "ix_driver_ingest_batch_driver_instance_id",
        "driver_ingest_batch",
        ["driver_instance_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_driver_ingest_batch_driver_instance_id",
        table_name="driver_ingest_batch",
    )
    op.drop_index(
        "ix_driver_ingest_batch_tenant_id", table_name="driver_ingest_batch"
    )
    op.drop_table("driver_ingest_batch")
