"""p1b1 thing model lifecycle"""
import json

import sqlalchemy as sa
from alembic import op

revision = "0005_p1b1_thing_model_lifecycle"
down_revision = "0004_p1_api_keys"
branch_labels = None
depends_on = None

BIGINT = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
DEFAULT_MODEL = {
    "schemaVersion": 2,
    "properties": [],
    "events": [],
    "services": [],
}


def _normalize_model(model) -> dict:
    """Leniently upgrade a P0 snapshot to the v2 shape.

    P0 stored an arbitrary JSON value. Anything that is not a JSON object is
    replaced by the default model; objects keep every legacy field but get the
    v2 version marker, list-shaped collections and a default access mode on
    properties. Unknown keys are preserved rather than rejected.
    """
    if isinstance(model, str):
        try:
            model = json.loads(model)
        except ValueError:
            return {
                "schemaVersion": 2,
                "properties": [],
                "events": [],
                "services": [],
            }
    if not isinstance(model, dict):
        return {
            "schemaVersion": 2,
            "properties": [],
            "events": [],
            "services": [],
        }
    normalized = dict(model)
    normalized["schemaVersion"] = 2
    for collection in ("properties", "events", "services"):
        if not isinstance(normalized.get(collection), list):
            normalized[collection] = []
    normalized["properties"] = [
        {**item, "access": "r"}
        if isinstance(item, dict) and "access" not in item
        else item
        for item in normalized["properties"]
    ]
    return normalized


def _seed_published_versions(bind) -> None:
    """Give every existing product a published version 1 from its snapshot."""
    product = sa.table(
        "product",
        sa.column("id", BIGINT),
        sa.column("tenant_id", sa.Integer()),
        sa.column("thing_model", sa.JSON()),
    )
    version = sa.table(
        "thing_model_version",
        sa.column("tenant_id", sa.Integer()),
        sa.column("product_id", BIGINT),
        sa.column("version", sa.Integer()),
        sa.column("model", sa.JSON()),
        sa.column("status", sa.String(16)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    rows = bind.execute(
        sa.select(product.c.id, product.c.tenant_id, product.c.thing_model)
    ).all()
    for row in rows:
        model = _normalize_model(row.thing_model)
        # Keep the current snapshot consistent with the seeded version.
        bind.execute(
            product.update()
            .where(product.c.id == row.id)
            .values(thing_model=model)
        )
        bind.execute(
            version.insert().values(
                tenant_id=row.tenant_id,
                product_id=row.id,
                version=1,
                model=model,
                status="published",
                created_at=sa.func.now(),
            )
        )
    bind.execute(
        sa.text(
            "UPDATE product SET current_model_version_id = ("
            "SELECT id FROM thing_model_version "
            "WHERE thing_model_version.product_id = product.id "
            "AND thing_model_version.version = 1)"
        )
    )


def upgrade() -> None:
    op.create_table(
        "thing_model_version",
        sa.Column("id", BIGINT, primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("product_id", BIGINT, sa.ForeignKey("product.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("model", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "product_id", "version", name="uq_model_version_product_version"
        ),
    )
    op.create_index(
        "ix_thing_model_version_tenant_id", "thing_model_version", ["tenant_id"]
    )
    op.create_index(
        "ix_thing_model_version_product_id", "thing_model_version", ["product_id"]
    )

    with op.batch_alter_table("product") as batch:
        batch.add_column(
            sa.Column(
                "profile",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
            )
        )
        batch.add_column(
            sa.Column(
                "auto_activate",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )
        batch.add_column(
            sa.Column("current_model_version_id", BIGINT, nullable=True)
        )

    _seed_published_versions(op.get_bind())

    with op.batch_alter_table("device") as batch:
        batch.add_column(
            sa.Column(
                "lifecycle_status",
                sa.String(16),
                nullable=False,
                server_default="active",
            )
        )
        batch.add_column(
            sa.Column("connectivity_status", sa.String(16), nullable=True)
        )
        batch.add_column(sa.Column("model_version_id", BIGINT, nullable=True))
    # ``status`` stays in place for P1-A code; 0006 removes it after the switch.
    # Terminal P0 states (disabled/retired) must not become live/active, and the
    # connectivity enum only knows online/offline.
    op.execute(
        "UPDATE device SET "
        "lifecycle_status = CASE "
        "WHEN status IN ('disabled', 'retired') THEN status "
        "ELSE 'active' END, "
        "connectivity_status = CASE "
        "WHEN status IN ('online', 'offline') THEN status "
        "ELSE 'offline' END"
    )
    with op.batch_alter_table("device") as batch:
        batch.create_foreign_key(
            "fk_device_model_version",
            "thing_model_version",
            ["model_version_id"],
            ["id"],
        )

    with op.batch_alter_table("device_credential") as batch:
        batch.add_column(
            sa.Column(
                "type", sa.String(16), nullable=False, server_default="secret"
            )
        )
        batch.add_column(
            sa.Column(
                "name", sa.String(64), nullable=False, server_default="default"
            )
        )
        batch.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("device_credential") as batch:
        batch.drop_column("last_used_at")
        batch.drop_column("expires_at")
        batch.drop_column("name")
        batch.drop_column("type")

    with op.batch_alter_table("device") as batch:
        batch.drop_column("model_version_id")
        batch.drop_column("connectivity_status")
        batch.drop_column("lifecycle_status")

    with op.batch_alter_table("product") as batch:
        batch.drop_column("current_model_version_id")
        batch.drop_column("auto_activate")
        batch.drop_column("profile")

    op.drop_index(
        "ix_thing_model_version_product_id", table_name="thing_model_version"
    )
    op.drop_index(
        "ix_thing_model_version_tenant_id", table_name="thing_model_version"
    )
    op.drop_table("thing_model_version")
