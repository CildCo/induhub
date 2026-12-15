"""p22 offline Node-RED node packages

Revision ID: 0044_p22_node_packages
Revises: 0043_p21_custom_flows
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0044_p22_node_packages"
down_revision = "0043_p21_custom_flows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "node_package",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("signature", sa.String(128), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("uploaded_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("approved_by", sa.BigInteger(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "tenant_id", "name", "version", name="uq_node_package_tenant_name_version"
        ),
    )
    op.create_index("ix_node_package_tenant_id", "node_package", ["tenant_id"])
    op.create_index("ix_node_package_status", "node_package", ["status"])
    op.create_table(
        "node_package_bundle",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "package_id",
            sa.BigInteger(),
            sa.ForeignKey("node_package.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("package_id", name="uq_node_package_bundle_package_id"),
    )
    op.create_index(
        "ix_node_package_bundle_package_id", "node_package_bundle", ["package_id"]
    )
    op.add_column(
        "driver_instance",
        sa.Column(
            "node_package_ids",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("driver_instance", "node_package_ids")
    op.drop_index("ix_node_package_bundle_package_id", table_name="node_package_bundle")
    op.drop_table("node_package_bundle")
    op.drop_index("ix_node_package_status", table_name="node_package")
    op.drop_index("ix_node_package_tenant_id", table_name="node_package")
    op.drop_table("node_package")
