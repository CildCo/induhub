"""p11 deployment snapshot

Revision ID: 0031_p11_deploy_snapshot
Revises: 0030_p6_asset_attributes
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0031_p11_deploy_snapshot"
down_revision = "0030_p6_asset_attributes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column("deployed_snapshot", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("driver_instance", "deployed_snapshot")
