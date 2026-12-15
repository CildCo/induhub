"""p19 per-instance log retention

Revision ID: 0041_p19_log_retention
Revises: 0040_p18_collector_lease
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0041_p19_log_retention"
down_revision = "0040_p18_collector_lease"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column("log_retention_rows", sa.Integer(), nullable=True),
    )
    op.add_column(
        "driver_instance",
        sa.Column("log_retention_days", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("driver_instance", "log_retention_days")
    op.drop_column("driver_instance", "log_retention_rows")
