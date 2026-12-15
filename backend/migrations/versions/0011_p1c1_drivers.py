"""p1c1 drivers

Revision ID: 0011_p1c1_drivers
Revises: 0010_p1b3_drop_asset_type_string
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_p1c1_drivers"
down_revision = "0010_p1b3_drop_asset_type_string"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "driver",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("protocol", sa.String(32), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("package_uri", sa.String(512), nullable=True),
        sa.Column("checksum", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id",
            "code",
            "version",
            name="uq_driver_tenant_code_version",
        ),
    )
    op.create_index("ix_driver_tenant_id", "driver", ["tenant_id"])

    op.create_table(
        "driver_instance",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("driver_id", BIGINT, sa.ForeignKey("driver.id"), nullable=False),
        sa.Column("site_id", BIGINT, sa.ForeignKey("site.id"), nullable=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "name", name="uq_driver_instance_tenant_name"
        ),
    )
    op.create_index("ix_driver_instance_tenant_id", "driver_instance", ["tenant_id"])
    op.create_index("ix_driver_instance_driver_id", "driver_instance", ["driver_id"])
    op.create_index("ix_driver_instance_site_id", "driver_instance", ["site_id"])

    op.create_table(
        "driver_health",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column(
            "driver_instance_id",
            BIGINT,
            sa.ForeignKey("driver_instance.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("last_error", sa.String(512), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "driver_instance_id", name="uq_driver_health_driver_instance_id"
        ),
    )
    op.create_index("ix_driver_health_tenant_id", "driver_health", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_driver_health_tenant_id", table_name="driver_health")
    op.drop_table("driver_health")

    op.drop_index("ix_driver_instance_site_id", table_name="driver_instance")
    op.drop_index("ix_driver_instance_driver_id", table_name="driver_instance")
    op.drop_index("ix_driver_instance_tenant_id", table_name="driver_instance")
    op.drop_table("driver_instance")

    op.drop_index("ix_driver_tenant_id", table_name="driver")
    op.drop_table("driver")
