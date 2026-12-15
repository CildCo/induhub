"""p3 rule note

Revision ID: 0024_p3_rule_note
Revises: 0023_p3_audit_trace
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0024_p3_rule_note"
down_revision = "0023_p3_audit_trace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "rule",
        sa.Column("note", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("rule", "note")
