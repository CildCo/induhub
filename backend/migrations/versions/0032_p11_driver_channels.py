"""p11 driver channels

Revision ID: 0032_p11_driver_channels
Revises: 0031_p11_deploy_snapshot
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0032_p11_driver_channels"
down_revision = "0031_p11_deploy_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "driver_channel",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.BigInteger(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("protocol", sa.String(length=32), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.UniqueConstraint("tenant_id", "name", name="uq_driver_channel_tenant_name"),
    )
    op.create_index("ix_driver_channel_tenant_id", "driver_channel", ["tenant_id"])
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("driver_instance") as batch:
            batch.add_column(
                sa.Column("channel_id", sa.BigInteger(), nullable=True)
            )
            batch.create_foreign_key(
                "fk_driver_instance_channel_id",
                "driver_channel",
                ["channel_id"],
                ["id"],
            )
    else:
        op.add_column(
            "driver_instance",
            sa.Column("channel_id", sa.BigInteger(), nullable=True),
        )
        op.create_foreign_key(
            "fk_driver_instance_channel_id",
            "driver_instance",
            "driver_channel",
            ["channel_id"],
            ["id"],
        )
    op.create_index(
        "ix_driver_instance_channel_id", "driver_instance", ["channel_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_driver_instance_channel_id", table_name="driver_instance")
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("driver_instance") as batch:
            batch.drop_constraint(
                "fk_driver_instance_channel_id", type_="foreignkey"
            )
            batch.drop_column("channel_id")
    else:
        op.drop_constraint(
            "fk_driver_instance_channel_id", "driver_instance", type_="foreignkey"
        )
        op.drop_column("driver_instance", "channel_id")
    op.drop_index("ix_driver_channel_tenant_id", table_name="driver_channel")
    op.drop_table("driver_channel")
