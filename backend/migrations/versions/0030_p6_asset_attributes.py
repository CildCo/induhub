"""p6 asset attributes

Revision ID: 0030_p6_asset_attributes
Revises: 0029_p5_tag_scale
Create Date: 2026-11-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0030_p6_asset_attributes"
down_revision = "0029_p5_tag_scale"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "asset_type_attribute",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.BigInteger(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "type_id",
            sa.BigInteger(),
            sa.ForeignKey("asset_type.id"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "data_type", sa.String(length=16), nullable=False, server_default="number"
        ),
        sa.Column("unit", sa.String(length=32), nullable=True),
        sa.Column(
            "source", sa.String(length=16), nullable=False, server_default="static"
        ),
        sa.Column(
            "required", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint(
            "type_id", "code", name="uq_asset_type_attribute_code"
        ),
    )
    op.create_index(
        "ix_asset_type_attribute_tenant_id",
        "asset_type_attribute",
        ["tenant_id"],
    )
    op.create_index(
        "ix_asset_type_attribute_type_id",
        "asset_type_attribute",
        ["type_id"],
    )

    op.create_table(
        "asset_attribute",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.BigInteger(),
            sa.ForeignKey("tenant.id"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            sa.BigInteger(),
            sa.ForeignKey("asset.id"),
            nullable=False,
        ),
        sa.Column(
            "definition_id",
            sa.BigInteger(),
            sa.ForeignKey("asset_type_attribute.id"),
            nullable=False,
        ),
        sa.Column("value_text", sa.String(length=512), nullable=True),
        sa.Column(
            "device_id",
            sa.BigInteger(),
            sa.ForeignKey("device.id"),
            nullable=True,
        ),
        sa.Column("point_code", sa.String(length=64), nullable=True),
        sa.UniqueConstraint(
            "asset_id", "definition_id", name="uq_asset_attribute_definition"
        ),
    )
    op.create_index(
        "ix_asset_attribute_tenant_id", "asset_attribute", ["tenant_id"]
    )
    op.create_index(
        "ix_asset_attribute_asset_id", "asset_attribute", ["asset_id"]
    )
    op.create_index(
        "ix_asset_attribute_device_id", "asset_attribute", ["device_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_asset_attribute_device_id", table_name="asset_attribute")
    op.drop_index("ix_asset_attribute_asset_id", table_name="asset_attribute")
    op.drop_index("ix_asset_attribute_tenant_id", table_name="asset_attribute")
    op.drop_table("asset_attribute")
    op.drop_index(
        "ix_asset_type_attribute_type_id", table_name="asset_type_attribute"
    )
    op.drop_index(
        "ix_asset_type_attribute_tenant_id", table_name="asset_type_attribute"
    )
    op.drop_table("asset_type_attribute")
