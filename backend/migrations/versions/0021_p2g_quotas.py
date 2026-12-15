"""p2g tenant quotas and daily usage

Revision ID: 0021_p2g_quotas
Revises: 0020_p2e_edge_perms
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0021_p2g_quotas"
down_revision = "0020_p2e_edge_perms"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "tenant_quota",
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            primary_key=True,
        ),
        sa.Column("max_devices", sa.Integer(), nullable=True),
        sa.Column("max_users", sa.Integer(), nullable=True),
        sa.Column("max_dashboards", sa.Integer(), nullable=True),
        sa.Column(
            "max_readings_per_day", sa.Integer(), nullable=True
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "tenant_usage_daily",
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column(
            "readings", BIGINT, nullable=False, server_default="0"
        ),
        sa.PrimaryKeyConstraint("tenant_id", "day"),
    )
    op.create_index(
        "ix_tenant_usage_daily_tenant_id",
        "tenant_usage_daily",
        ["tenant_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tenant_usage_daily_tenant_id",
        table_name="tenant_usage_daily",
    )
    op.drop_table("tenant_usage_daily")
    op.drop_table("tenant_quota")
