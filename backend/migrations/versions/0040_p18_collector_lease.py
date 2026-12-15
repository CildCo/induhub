"""p18 single-active collector lease

Revision ID: 0040_p18_collector_lease
Revises: 0039_p17_driver_logs
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0040_p18_collector_lease"
down_revision = "0039_p17_driver_logs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column("lease_owner", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "driver_instance",
        sa.Column(
            "lease_expires_at", sa.DateTime(timezone=True), nullable=True
        ),
    )


def downgrade() -> None:
    op.drop_column("driver_instance", "lease_expires_at")
    op.drop_column("driver_instance", "lease_owner")
