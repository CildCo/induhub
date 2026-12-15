"""p5 tag scale and offset

Revision ID: 0029_p5_tag_scale
Revises: 0028_p4_acquisition
Create Date: 2026-11-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0029_p5_tag_scale"
down_revision = "0028_p4_acquisition"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_tag",
        sa.Column("scale", sa.Float(), nullable=False, server_default="1"),
    )
    op.add_column(
        "driver_tag",
        sa.Column("offset", sa.Float(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("driver_tag", "offset")
    op.drop_column("driver_tag", "scale")
