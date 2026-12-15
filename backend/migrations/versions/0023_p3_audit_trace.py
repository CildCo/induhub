"""p3 audit trace id

Revision ID: 0023_p3_audit_trace
Revises: 0022_p2g_quota_perms
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0023_p3_audit_trace"
down_revision = "0022_p2g_quota_perms"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "audit_event",
        sa.Column("trace_id", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("audit_event", "trace_id")
