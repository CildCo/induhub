"""p3 device packages

Revision ID: 0025_p3_device_packages
Revises: 0024_p3_rule_note
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0025_p3_device_packages"
down_revision = "0024_p3_rule_note"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "device_package",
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
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_by", BIGINT, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.UniqueConstraint(
            "tenant_id", "code", name="uq_device_package_tenant_code"
        ),
    )
    op.create_index(
        "ix_device_package_tenant_id", "device_package", ["tenant_id"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_device_package_tenant_id", table_name="device_package"
    )
    op.drop_table("device_package")
