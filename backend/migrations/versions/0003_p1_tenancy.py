"""p1 tenancy and tenant_id"""
import sqlalchemy as sa
from alembic import op

revision = "0003_p1_tenancy"
down_revision = "b57e8b36078f"
branch_labels = None
depends_on = None

ORG_TABLES = ("site", "user", "role", "user_group", "device", "product", "audit_event")
ORG_INDEX_TABLES = {"site", "user", "role", "user_group", "device", "product"}
PLAIN_TABLES = (
    "asset", "point", "reading", "reading_latest",
    "device_credential", "user_group_member",
)


def _quote_table(table: str) -> str:
    """Quote identifiers that are reserved words in raw SQL (``user``)."""
    return f'"{table}"' if table == "user" else table


def _reject_duplicate_codes(bind, table: str) -> None:
    """P0 allowed duplicate role/asset codes; fail clearly before adding P1 uniques."""
    rows = bind.execute(
        sa.text(
            f"SELECT code, COUNT(*) FROM {table} "
            "WHERE tenant_id = 1 GROUP BY code HAVING COUNT(*) > 1 ORDER BY code"
        )
    ).all()
    if rows:
        codes = ", ".join(str(row[0]) for row in rows)
        raise RuntimeError(
            f"duplicate {table}.code values for tenant 1: {codes}; "
            "deduplicate them before retrying this migration"
        )


def upgrade() -> None:
    op.rename_table("org", "tenant")
    op.create_index("ix_tenant_code", "tenant", ["code"], unique=True)
    with op.batch_alter_table("tenant") as batch:
        batch.add_column(
            sa.Column("status", sa.String(16), nullable=False, server_default="active")
        )
        batch.add_column(sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE tenant SET created_at = CURRENT_TIMESTAMP")
    with op.batch_alter_table("tenant") as batch:
        batch.alter_column("status", server_default=None)
        batch.alter_column("created_at", nullable=False)

    for table in ORG_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("tenant_id", sa.Integer(), nullable=True))
        quoted = _quote_table(table)
        op.execute(f"UPDATE {quoted} SET tenant_id = org_id")
        # Batch recreation reflects existing indexes; drop the P0 org_id index
        # first or SQLite tries to re-create it after the column is gone.
        if table in ORG_INDEX_TABLES:
            op.execute(f"DROP INDEX IF EXISTS ix_{table}_org_id")
        with op.batch_alter_table(table) as batch:
            batch.drop_column("org_id")
            batch.create_foreign_key(f"fk_{table}_tenant", "tenant", ["tenant_id"], ["id"])
            batch.create_index(f"ix_{table}_tenant_id", ["tenant_id"])
            if table not in {"user", "role", "audit_event"}:
                batch.alter_column("tenant_id", nullable=False)

    for table in PLAIN_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(
                sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1")
            )
        op.execute(f"UPDATE {table} SET tenant_id = 1")
        with op.batch_alter_table(table) as batch:
            batch.alter_column("tenant_id", server_default=None)
            batch.create_foreign_key(f"fk_{table}_tenant", "tenant", ["tenant_id"], ["id"])
            batch.create_index(f"ix_{table}_tenant_id", ["tenant_id"])

    # Platform roles need a NULL tenant, so user_role is nullable.
    with op.batch_alter_table("user_role") as batch:
        batch.add_column(sa.Column("tenant_id", sa.Integer(), nullable=True))
    op.execute("UPDATE user_role SET tenant_id = 1")
    with op.batch_alter_table("user_role") as batch:
        batch.create_foreign_key("fk_user_role_tenant", "tenant", ["tenant_id"], ["id"])
        batch.create_index("ix_user_role_tenant_id", ["tenant_id"])

    # SQLite cannot drop the unnamed P0 unique constraints, so rebuild the
    # three tables with the P1 constraints. copy_from + recreate="always"
    # works on SQLite and PostgreSQL and preserves rows.
    bigint = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    meta = sa.MetaData()
    site_new = sa.Table(
        "site", meta,
        sa.Column("id", bigint, primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_site_tenant_code"),
    )
    product_new = sa.Table(
        "product", meta,
        sa.Column("id", bigint, primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("category", sa.String(64), nullable=True),
        sa.Column("thing_model", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_product_tenant_code"),
    )
    device_new = sa.Table(
        "device", meta,
        sa.Column("id", bigint, primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("site_id", bigint, sa.ForeignKey("site.id"), nullable=True),
        sa.Column("product_id", bigint, sa.ForeignKey("product.id"), nullable=False),
        sa.Column("asset_id", bigint, sa.ForeignKey("asset.id"), nullable=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_device_tenant_code"),
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for name in ("site", "product", "device"):
            op.execute(f"ALTER TABLE {name} DROP CONSTRAINT IF EXISTS {name}_code_key")
            op.execute(
                f"ALTER TABLE {name} ADD CONSTRAINT uq_{name}_tenant_code "
                f"UNIQUE (tenant_id, code)"
            )
    else:
        for name, table in (("site", site_new), ("product", product_new), ("device", device_new)):
            with op.batch_alter_table(name, copy_from=table, recreate="always"):
                pass
            op.create_index(f"ix_{name}_tenant_id", name, ["tenant_id"])
            if name == "device":
                # recreate="always" drops the P0 device indexes; restore them.
                op.create_index("ix_device_site_id", "device", ["site_id"])
                op.create_index("ix_device_product_id", "device", ["product_id"])

    _reject_duplicate_codes(bind, "role")
    _reject_duplicate_codes(bind, "asset")
    with op.batch_alter_table("role") as batch:
        batch.create_unique_constraint("uq_role_tenant_code", ["tenant_id", "code"])
    with op.batch_alter_table("asset") as batch:
        batch.create_unique_constraint("uq_asset_tenant_code", ["tenant_id", "code"])

    op.execute("UPDATE user_role SET scope_type = 'tenant' WHERE scope_type = 'org'")

    with op.batch_alter_table("user") as batch:
        batch.add_column(
            sa.Column(
                "failed_login_count", sa.Integer(), nullable=False, server_default="0"
            )
        )
        batch.add_column(sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("user") as batch:
        batch.alter_column("failed_login_count", server_default=None)


def downgrade() -> None:
    op.execute("UPDATE user_role SET scope_type = 'org' WHERE scope_type = 'tenant'")

    with op.batch_alter_table("user") as batch:
        batch.drop_column("locked_until")
        batch.drop_column("failed_login_count")

    for table in ORG_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("org_id", sa.Integer(), nullable=True))
        quoted = _quote_table(table)
        op.execute(f"UPDATE {quoted} SET org_id = tenant_id")

    # Rebuild P1 tables back to the P0 shape; SQLite cannot drop the unnamed
    # unique constraints in place.
    bigint = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    meta = sa.MetaData()
    site_old = sa.Table(
        "site", meta,
        sa.Column("id", bigint, primary_key=True),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="site_code_key"),
    )
    product_old = sa.Table(
        "product", meta,
        sa.Column("id", bigint, primary_key=True),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("category", sa.String(64), nullable=True),
        sa.Column("thing_model", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="product_code_key"),
    )
    device_old = sa.Table(
        "device", meta,
        sa.Column("id", bigint, primary_key=True),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("site_id", bigint, nullable=True),
        sa.Column("product_id", bigint, nullable=False),
        sa.Column("asset_id", bigint, nullable=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("code", name="device_code_key"),
    )
    role_old = sa.Table(
        "role", meta,
        sa.Column("id", bigint, primary_key=True),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("permissions", sa.JSON(), nullable=False),
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for name in ("site", "product", "device"):
            quoted = _quote_table(name)
            op.execute(f"ALTER TABLE {quoted} DROP CONSTRAINT IF EXISTS uq_{name}_tenant_code")
            op.execute(f"ALTER TABLE {quoted} DROP CONSTRAINT IF EXISTS fk_{name}_tenant")
            op.execute(
                f"ALTER TABLE {quoted} ADD CONSTRAINT {name}_code_key UNIQUE (code)"
            )
            with op.batch_alter_table(name) as batch:
                batch.drop_column("tenant_id")
            op.create_index(f"ix_{name}_org_id", name, ["org_id"])
        quoted = _quote_table("role")
        op.execute(f"ALTER TABLE {quoted} DROP CONSTRAINT IF EXISTS uq_role_tenant_code")
        op.execute(f"ALTER TABLE {quoted} DROP CONSTRAINT IF EXISTS fk_role_tenant")
        with op.batch_alter_table("role") as batch:
            batch.drop_column("tenant_id")
        op.create_index("ix_role_org_id", "role", ["org_id"])
    else:
        for name, table in (
            ("site", site_old),
            ("product", product_old),
            ("device", device_old),
            ("role", role_old),
        ):
            with op.batch_alter_table(name, copy_from=table, recreate="always"):
                pass
            if name in {"site", "product", "device", "role"}:
                op.create_index(f"ix_{name}_org_id", name, ["org_id"])
            if name == "device":
                op.create_index("ix_device_site_id", "device", ["site_id"])
                op.create_index("ix_device_product_id", "device", ["product_id"])

    with op.batch_alter_table("asset") as batch:
        batch.drop_constraint("uq_asset_tenant_code", type_="unique")
    for table in PLAIN_TABLES:
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        if bind.dialect.name == "postgresql":
            quoted = _quote_table(table)
            op.execute(f"ALTER TABLE {quoted} DROP CONSTRAINT IF EXISTS fk_{table}_tenant")
        with op.batch_alter_table(table) as batch:
            batch.drop_column("tenant_id")
    if bind.dialect.name == "postgresql":
        quoted = _quote_table("user_role")
        op.execute(f"ALTER TABLE {quoted} DROP CONSTRAINT IF EXISTS fk_user_role_tenant")
    op.drop_index("ix_user_role_tenant_id", table_name="user_role")
    with op.batch_alter_table("user_role") as batch:
        batch.drop_column("tenant_id")

    for table in ("user", "user_group", "audit_event"):
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        if bind.dialect.name == "postgresql":
            quoted = _quote_table(table)
            op.execute(f"ALTER TABLE {quoted} DROP CONSTRAINT IF EXISTS fk_{table}_tenant")
        with op.batch_alter_table(table) as batch:
            batch.drop_column("tenant_id")
            if table != "audit_event":
                batch.alter_column("org_id", nullable=False)
        if table != "audit_event":
            op.create_index(f"ix_{table}_org_id", table, ["org_id"])

    with op.batch_alter_table("tenant") as batch:
        batch.drop_column("status")
        batch.drop_column("created_at")
    op.drop_index("ix_tenant_code", table_name="tenant")
    op.rename_table("tenant", "org")
