"""p21 custom Node-RED driver flows

Revision ID: 0043_p21_custom_flows
Revises: 0042_p20_buffer_alarms
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0043_p21_custom_flows"
down_revision = "0042_p20_buffer_alarms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column("custom_flow", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("driver_instance", "custom_flow")
