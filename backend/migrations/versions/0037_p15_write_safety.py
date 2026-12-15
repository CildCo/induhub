"""p15 write safety and deploy history

Revision ID: 0037_p15_write_safety
Revises: 0036_p14_instance_credentials
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0037_p15_write_safety"
down_revision = "0036_p14_instance_credentials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "driver_instance",
        sa.Column(
            "write_locked",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "driver_tag", sa.Column("write_min", sa.Float(), nullable=True)
    )
    op.add_column(
        "driver_tag", sa.Column("write_max", sa.Float(), nullable=True)
    )
    op.add_column(
        "driver_tag", sa.Column("write_values", sa.JSON(), nullable=True)
    )
    op.add_column(
        "driver_tag",
        sa.Column(
            "write_confirm",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.create_table(
        "driver_write",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("write_id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id")),
        sa.Column(
            "driver_instance_id",
            sa.BigInteger(),
            sa.ForeignKey("driver_instance.id"),
        ),
        sa.Column("tag_id", sa.BigInteger(), nullable=False),
        sa.Column("point_code", sa.String(length=64), nullable=False),
        sa.Column("address", sa.String(length=128), nullable=False),
        sa.Column("data_type", sa.String(length=16), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "confirm",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("requested_by", sa.BigInteger(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("readback", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(length=512), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("write_id", name="uq_driver_write_write_id"),
    )
    op.create_index("ix_driver_write_tenant_id", "driver_write", ["tenant_id"])
    op.create_index(
        "ix_driver_write_driver_instance_id",
        "driver_write",
        ["driver_instance_id"],
    )
    op.create_index("ix_driver_write_tag_id", "driver_write", ["tag_id"])
    op.create_index("ix_driver_write_status", "driver_write", ["status"])
    op.create_table(
        "driver_deploy",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenant.id")),
        sa.Column(
            "driver_instance_id",
            sa.BigInteger(),
            sa.ForeignKey("driver_instance.id"),
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("deployed_by", sa.BigInteger(), nullable=True),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rolled_back_from", sa.Integer(), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.UniqueConstraint(
            "driver_instance_id",
            "revision",
            name="uq_driver_deploy_instance_revision",
        ),
    )
    op.create_index(
        "ix_driver_deploy_tenant_id", "driver_deploy", ["tenant_id"]
    )
    op.create_index(
        "ix_driver_deploy_driver_instance_id",
        "driver_deploy",
        ["driver_instance_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_driver_deploy_driver_instance_id", table_name="driver_deploy"
    )
    op.drop_index("ix_driver_deploy_tenant_id", table_name="driver_deploy")
    op.drop_table("driver_deploy")
    op.drop_index("ix_driver_write_status", table_name="driver_write")
    op.drop_index("ix_driver_write_tag_id", table_name="driver_write")
    op.drop_index(
        "ix_driver_write_driver_instance_id", table_name="driver_write"
    )
    op.drop_index("ix_driver_write_tenant_id", table_name="driver_write")
    op.drop_table("driver_write")
    op.drop_column("driver_tag", "write_confirm")
    op.drop_column("driver_tag", "write_values")
    op.drop_column("driver_tag", "write_max")
    op.drop_column("driver_tag", "write_min")
    op.drop_column("driver_instance", "write_locked")
