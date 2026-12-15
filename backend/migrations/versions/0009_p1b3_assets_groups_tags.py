"""p1b3 assets groups tags

Revision ID: 0009_p1b3_assets_groups_tags
Revises: 0008_p1b2b_commands
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_p1b3_assets_groups_tags"
down_revision = "0008_p1b2b_commands"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

DEFAULT_ASSET_TYPES = (
    ("group", "Group"),
    ("building", "Building"),
    ("workshop", "Workshop"),
    ("line", "Line"),
    ("device", "Device"),
    ("other", "Other"),
)


def _seed_default_asset_types() -> None:
    """Give every existing tenant the six default asset types.

    The NOT EXISTS guard keeps this idempotent: later tenant rows added while
    the migration is being written, or a re-run against a partially seeded
    table, cannot violate ``uq_asset_type_tenant_code``.
    """
    values = ", ".join(
        f"('{code}', '{name}')" for code, name in DEFAULT_ASSET_TYPES
    )
    op.execute(
        sa.text(
            "WITH defaults(code, name) AS (VALUES "
            f"{values}) "
            "INSERT INTO asset_type (tenant_id, code, name) "
            "SELECT t.id, d.code, d.name FROM tenant t CROSS JOIN defaults d "
            "WHERE NOT EXISTS ("
            "SELECT 1 FROM asset_type a "
            "WHERE a.tenant_id = t.id AND a.code = d.code)"
        )
    )


def _insert_missing_asset_types_from_assets() -> None:
    """Preserve custom P0 ``asset.type`` strings as per-tenant asset types."""
    op.execute(
        sa.text(
            "INSERT INTO asset_type (tenant_id, code, name) "
            "SELECT DISTINCT a.tenant_id, a.type, a.type FROM asset a "
            "WHERE a.type IS NOT NULL AND a.type <> '' "
            "AND NOT EXISTS ("
            "SELECT 1 FROM asset_type t "
            "WHERE t.tenant_id = a.tenant_id AND t.code = a.type)"
        )
    )


def _backfill_asset_type_ids() -> None:
    op.execute(
        sa.text(
            "UPDATE asset SET type_id = ("
            "SELECT t.id FROM asset_type t "
            "WHERE t.tenant_id = asset.tenant_id AND t.code = asset.type)"
        )
    )


def upgrade() -> None:
    op.create_table(
        "asset_type",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "code", name="uq_asset_type_tenant_code"
        ),
    )
    op.create_index("ix_asset_type_tenant_id", "asset_type", ["tenant_id"])

    _seed_default_asset_types()

    # asset.type stays in place until 0010; type_id is the transitional link.
    with op.batch_alter_table("asset") as batch_op:
        batch_op.add_column(sa.Column("type_id", BIGINT, nullable=True))

    _insert_missing_asset_types_from_assets()
    _backfill_asset_type_ids()

    with op.batch_alter_table("asset") as batch_op:
        batch_op.create_foreign_key(
            "fk_asset_type_id_asset_type", "asset_type", ["type_id"], ["id"]
        )
        batch_op.create_index("ix_asset_type_id", ["type_id"])

    op.create_table(
        "device_group",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "code", name="uq_device_group_tenant_code"
        ),
    )
    op.create_index("ix_device_group_tenant_id", "device_group", ["tenant_id"])

    op.create_table(
        "device_group_member",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column(
            "group_id", BIGINT, sa.ForeignKey("device_group.id"), nullable=False
        ),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "group_id", "device_id", name="uq_device_group_member_group_device"
        ),
    )
    op.create_index(
        "ix_device_group_member_tenant_id", "device_group_member", ["tenant_id"]
    )
    op.create_index(
        "ix_device_group_member_group_id", "device_group_member", ["group_id"]
    )
    op.create_index(
        "ix_device_group_member_device_id", "device_group_member", ["device_id"]
    )

    op.create_table(
        "device_tag",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False
        ),
        sa.Column("device_id", BIGINT, sa.ForeignKey("device.id"), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("value", sa.String(256), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("device_id", "key", name="uq_device_tag_device_key"),
    )
    op.create_index("ix_device_tag_tenant_id", "device_tag", ["tenant_id"])
    op.create_index("ix_device_tag_device_id", "device_tag", ["device_id"])


def downgrade() -> None:
    op.drop_index("ix_device_tag_device_id", table_name="device_tag")
    op.drop_index("ix_device_tag_tenant_id", table_name="device_tag")
    op.drop_table("device_tag")

    op.drop_index(
        "ix_device_group_member_device_id", table_name="device_group_member"
    )
    op.drop_index(
        "ix_device_group_member_group_id", table_name="device_group_member"
    )
    op.drop_index(
        "ix_device_group_member_tenant_id", table_name="device_group_member"
    )
    op.drop_table("device_group_member")

    op.drop_index("ix_device_group_tenant_id", table_name="device_group")
    op.drop_table("device_group")

    # Drop the index before the batch rebuild so SQLite does not try to
    # recreate it for the removed column. asset.type is intentionally kept.
    op.drop_index("ix_asset_type_id", table_name="asset")
    with op.batch_alter_table("asset") as batch_op:
        batch_op.drop_constraint(
            "fk_asset_type_id_asset_type", type_="foreignkey"
        )
        batch_op.drop_column("type_id")

    op.drop_index("ix_asset_type_tenant_id", table_name="asset_type")
    op.drop_table("asset_type")
