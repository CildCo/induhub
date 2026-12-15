"""p1b3 drop asset type string

Revision ID: 0010_p1b3_drop_asset_type_string
Revises: 0009_p1b3_assets_groups_tags
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0010_p1b3_drop_asset_type_string"
down_revision = "0009_p1b3_assets_groups_tags"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _insert_missing_asset_types_from_assets() -> None:
    """Create types for legacy strings written after 0009 ran."""
    op.execute(
        sa.text(
            "INSERT INTO asset_type (tenant_id, code, name) "
            "SELECT DISTINCT a.tenant_id, a.type, a.type FROM asset a "
            "WHERE a.type_id IS NULL AND a.type IS NOT NULL AND a.type <> '' "
            "AND NOT EXISTS ("
            "SELECT 1 FROM asset_type t "
            "WHERE t.tenant_id = a.tenant_id AND t.code = a.type)"
        )
    )


def _insert_missing_group_types() -> None:
    """Guarantee a ``group`` type for tenants with untyped assets."""
    op.execute(
        sa.text(
            "INSERT INTO asset_type (tenant_id, code, name) "
            "SELECT DISTINCT a.tenant_id, 'group', 'Group' FROM asset a "
            "WHERE a.type_id IS NULL "
            "AND NOT EXISTS ("
            "SELECT 1 FROM asset_type t "
            "WHERE t.tenant_id = a.tenant_id AND t.code = 'group')"
        )
    )


def _backfill_type_ids_from_strings() -> None:
    op.execute(
        sa.text(
            "UPDATE asset SET type_id = ("
            "SELECT t.id FROM asset_type t "
            "WHERE t.tenant_id = asset.tenant_id AND t.code = asset.type) "
            "WHERE type_id IS NULL AND type IS NOT NULL AND type <> ''"
        )
    )


def _backfill_remaining_type_ids_to_group() -> None:
    op.execute(
        sa.text(
            "UPDATE asset SET type_id = ("
            "SELECT t.id FROM asset_type t "
            "WHERE t.tenant_id = asset.tenant_id AND t.code = 'group') "
            "WHERE type_id IS NULL"
        )
    )


def upgrade() -> None:
    # Every asset must reference a tenant-local asset type before the
    # transitional P0 string column is dropped.
    _insert_missing_asset_types_from_assets()
    _insert_missing_group_types()
    _backfill_type_ids_from_strings()
    _backfill_remaining_type_ids_to_group()

    with op.batch_alter_table("asset") as batch_op:
        batch_op.alter_column("type_id", existing_type=BIGINT, nullable=False)
        batch_op.drop_column("type")


def downgrade() -> None:
    # 0009's string column was VARCHAR(32), but asset_type.code allows 64
    # characters. Re-create the column wide enough that copying a valid type
    # code back cannot fail a rollback.
    op.add_column("asset", sa.Column("type", sa.String(64), nullable=True))
    op.execute(
        sa.text(
            "UPDATE asset SET type = ("
            "SELECT t.code FROM asset_type t WHERE t.id = asset.type_id)"
        )
    )
    with op.batch_alter_table("asset") as batch_op:
        batch_op.alter_column("type", existing_type=sa.String(64), nullable=False)
        batch_op.alter_column("type_id", existing_type=BIGINT, nullable=True)
