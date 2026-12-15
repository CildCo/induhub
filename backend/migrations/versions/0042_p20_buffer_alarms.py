"""p20 collector buffer alarms

Revision ID: 0042_p20_buffer_alarms
Revises: 0041_p19_log_retention
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0042_p20_buffer_alarms"
down_revision = "0041_p19_log_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "rule",
        sa.Column("system_key", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "driver_instance",
        sa.Column(
            "buffer_dropped_seen",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("driver_instance", "buffer_dropped_seen")
    op.drop_column("rule", "system_key")
