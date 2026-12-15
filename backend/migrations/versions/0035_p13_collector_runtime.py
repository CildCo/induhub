"""p13 collector runtime selection

Revision ID: 0035_p13_collector_runtime
Revises: 0034_p12_alarm_handling
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0035_p13_collector_runtime"
down_revision = "0034_p12_alarm_handling"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column(
            "runtime",
            sa.String(length=16),
            nullable=False,
            server_default="node-red",
        ),
    )


def downgrade() -> None:
    op.drop_column("driver_instance", "runtime")
