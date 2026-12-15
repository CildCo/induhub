"""p3 dashboard templates

Revision ID: 0027_p3_dashboard_templates
Revises: 0026_p3_sso
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0027_p3_dashboard_templates"
down_revision = "0026_p3_sso"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dashboard",
        sa.Column(
            "is_template",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_index(
        "ix_dashboard_tenant_is_template",
        "dashboard",
        ["tenant_id", "is_template"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_dashboard_tenant_is_template", table_name="dashboard"
    )
    op.drop_column("dashboard", "is_template")
