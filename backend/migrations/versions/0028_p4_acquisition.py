"""p4 acquisition tags and deployment state

Revision ID: 0028_p4_acquisition
Revises: 0027_p3_dashboard_templates
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0028_p4_acquisition"
down_revision = "0027_p3_dashboard_templates"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.add_column(
        "driver_instance", sa.Column("device_code", sa.String(64), nullable=True)
    )
    op.add_column(
        "driver_instance",
        sa.Column(
            "deploy_revision",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "driver_instance",
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "driver_instance",
        sa.Column("last_test_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "driver_instance", sa.Column("last_test_ok", sa.Boolean(), nullable=True)
    )
    op.add_column(
        "driver_instance",
        sa.Column("last_test_error", sa.String(512), nullable=True),
    )

    op.create_table(
        "driver_tag",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "driver_instance_id",
            BIGINT,
            sa.ForeignKey("driver_instance.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("comment", sa.String(255), nullable=True),
        sa.Column("address", sa.String(128), nullable=False),
        sa.Column("data_type", sa.String(16), nullable=False),
        sa.Column(
            "cycle_ms", sa.Integer(), nullable=False, server_default="1000"
        ),
        sa.Column(
            "acquisition_mode",
            sa.String(32),
            nullable=False,
            server_default="cyclic",
        ),
        sa.Column(
            "access", sa.String(16), nullable=False, server_default="read"
        ),
        sa.Column("point_code", sa.String(64), nullable=False),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "driver_instance_id",
            "name",
            name="uq_driver_tag_instance_name",
        ),
    )
    op.create_index(
        "ix_driver_tag_tenant_instance",
        "driver_tag",
        ["tenant_id", "driver_instance_id"],
    )

    op.create_table(
        "collector",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("secret_hash", sa.String(255), nullable=False),
        sa.Column(
            "status", sa.String(16), nullable=False, server_default="active"
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "code", name="uq_collector_tenant_code"
        ),
    )


def downgrade() -> None:
    op.drop_table("collector")
    op.drop_index("ix_driver_tag_tenant_instance", table_name="driver_tag")
    op.drop_table("driver_tag")
    op.drop_column("driver_instance", "last_test_error")
    op.drop_column("driver_instance", "last_test_ok")
    op.drop_column("driver_instance", "last_test_at")
    op.drop_column("driver_instance", "deployed_at")
    op.drop_column("driver_instance", "deploy_revision")
    op.drop_column("driver_instance", "device_code")
