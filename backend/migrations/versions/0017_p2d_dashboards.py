"""p2d dashboards

Revision ID: 0017_p2d_dashboards
Revises: 0016_p2d_telemetry_aggregates
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0017_p2d_dashboards"
down_revision = "0016_p2d_telemetry_aggregates"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "dashboard",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column(
            "description", sa.String(512), nullable=False, server_default=""
        ),
        sa.Column("layout", sa.JSON(), nullable=False),
        sa.Column("widgets", sa.JSON(), nullable=False),
        sa.Column("variables", sa.JSON(), nullable=False),
        sa.Column(
            "version", sa.Integer(), nullable=False, server_default="1"
        ),
        sa.Column(
            "is_public",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("public_token", sa.String(64), nullable=True),
        sa.Column("created_by", BIGINT, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "code", name="uq_dashboard_tenant_code"
        ),
        sa.UniqueConstraint(
            "public_token", name="uq_dashboard_public_token"
        ),
    )
    op.create_index("ix_dashboard_tenant_id", "dashboard", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_dashboard_tenant_id", table_name="dashboard")
    op.drop_table("dashboard")
