import os
import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parents[1]
B3_REVISION = "0009_p1b3_assets_groups_tags"
FINAL_REVISION = "0010_p1b3_drop_asset_type_string"
PREV_REVISION = "0008_p1b2b_commands"
DEFAULT_TYPE_CODES = {"group", "building", "workshop", "line", "device", "other"}


def _alembic(db_url: str, revision: str, *, action: str = "upgrade") -> None:
    env = {**os.environ, "INDUHUB_DATABASE_URL": db_url}
    subprocess.run(
        [sys.executable, "-m", "alembic", action, revision],
        cwd=BACKEND,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _engine(db_url: str) -> sa.Engine:
    return sa.create_engine(db_url)


def _tables(db_url: str) -> set[str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT name FROM sqlite_master WHERE type='table'")
                )
            }
    finally:
        engine.dispose()


def _columns(db_url: str, table: str) -> dict[str, str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[1]: (row[2] or "").upper()
                for row in conn.execute(sa.text(f"PRAGMA table_info('{table}')"))
            }
    finally:
        engine.dispose()


def _not_null_columns(db_url: str, table: str) -> set[str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[1]
                for row in conn.execute(sa.text(f"PRAGMA table_info('{table}')"))
                if row[3]
            }
    finally:
        engine.dispose()


def _indexes(db_url: str, table: str) -> list[tuple[str, bool, tuple[str, ...]]]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            indexes = []
            for row in conn.execute(sa.text(f"PRAGMA index_list('{table}')")):
                columns = tuple(
                    col[2]
                    for col in conn.execute(sa.text(f"PRAGMA index_info('{row[1]}')"))
                )
                indexes.append((row[1], bool(row[2]), columns))
            return indexes
    finally:
        engine.dispose()


def _has_index(
    indexes: list[tuple[str, bool, tuple[str, ...]]],
    columns: tuple[str, ...],
    *,
    unique: bool,
) -> bool:
    return any(
        is_unique == unique and cols == columns for _, is_unique, cols in indexes
    )


def _foreign_keys(db_url: str, table: str) -> set[tuple[str, str, str]]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                (row[3], row[2], row[4])
                for row in conn.execute(sa.text(f"PRAGMA foreign_key_list('{table}')"))
            }
    finally:
        engine.dispose()


def _asset_ddl(db_url: str) -> str:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return conn.execute(
                sa.text(
                    "SELECT sql FROM sqlite_master "
                    "WHERE type='table' AND name='asset'"
                )
            ).scalar_one()
    finally:
        engine.dispose()


def _asset_rows(
    db_url: str,
) -> list[tuple[int, int, int, int | None, str, str]]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return [
                tuple(row)
                for row in conn.execute(
                    sa.text(
                        "SELECT id, tenant_id, site_id, parent_id, code, name "
                        "FROM asset ORDER BY id"
                    )
                )
            ]
    finally:
        engine.dispose()


def _assert_p0_asset_constraints(db_url: str) -> None:
    """The P0/P1 constraints on ``asset`` must survive B3 batch rebuilds."""
    ddl = _asset_ddl(db_url)
    assert "CONSTRAINT uq_asset_tenant_code UNIQUE (tenant_id, code)" in ddl
    assert "CONSTRAINT fk_asset_tenant FOREIGN KEY(tenant_id)" in ddl

    # fk_asset_site (site_id -> site.id) and the self-FK fk_asset_parent
    # (parent_id -> asset.id) were declared unnamed by the P0 migration, so
    # SQLite exposes them only through PRAGMA foreign_key_list; assert the
    # relationship rather than an absent constraint name.
    asset_fks = _foreign_keys(db_url, "asset")
    assert ("site_id", "site", "id") in asset_fks  # fk_asset_site
    assert ("parent_id", "asset", "id") in asset_fks  # fk_asset_parent

    not_null = _not_null_columns(db_url, "asset")
    assert {"site_id", "code", "name"} <= not_null

    index_names = {name for name, _, _ in _indexes(db_url, "asset")}
    assert {
        "ix_asset_tenant_id",
        "ix_asset_site_id",
        "ix_asset_parent_id",
    } <= index_names


def _seed_p0(db_url: str) -> None:
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant (id, code, name, status, created_at) "
                    "VALUES (1, 'default', 'Default', 'active', "
                    "'2026-11-22 00:00:00')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO tenant (id, code, name, status, created_at) "
                    "VALUES (2, 'second', 'Second', 'active', "
                    "'2026-11-22 00:00:00')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO site (id, tenant_id, code, name, timezone, created_at) "
                    "VALUES (1, 1, 'S1', 'S1', 'Asia/Shanghai', "
                    "'2026-11-22 00:00:00')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO site (id, tenant_id, code, name, timezone, created_at) "
                    "VALUES (2, 2, 'S2', 'S2', 'Asia/Shanghai', "
                    "'2026-11-22 00:00:00')"
                )
            )
            assets = [
                (1, 1, 1, None, "A1", "workshop"),
                (2, 1, 1, 1, "A2", "pump"),
                (3, 2, 2, None, "B1", "line"),
                (4, 2, 2, 3, "B2", "pump"),
            ]
            for asset_id, tenant_id, site_id, parent_id, code, asset_type in assets:
                conn.execute(
                    sa.text(
                        "INSERT INTO asset "
                        "(id, tenant_id, site_id, parent_id, code, name, type) "
                        "VALUES (:id, :tenant_id, :site_id, :parent_id, :code, "
                        ":name, :type)"
                    ),
                    {
                        "id": asset_id,
                        "tenant_id": tenant_id,
                        "site_id": site_id,
                        "parent_id": parent_id,
                        "code": code,
                        "name": code,
                        "type": asset_type,
                    },
                )
    finally:
        engine.dispose()


def _asset_types(db_url: str) -> list[tuple[int, str, str]]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return [
                tuple(row)
                for row in conn.execute(
                    sa.text(
                        "SELECT tenant_id, code, name FROM asset_type "
                        "ORDER BY tenant_id, code"
                    )
                )
            ]
    finally:
        engine.dispose()


def test_p0_asset_type_is_backfilled_to_asset_type(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'b3.db'}"
    _alembic(db_url, PREV_REVISION)
    _seed_p0(db_url)

    _alembic(db_url, B3_REVISION)

    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            rows = [
                tuple(row)
                for row in conn.execute(
                    sa.text(
                        "SELECT a.id, a.tenant_id, a.type, t.code, t.name "
                        "FROM asset a JOIN asset_type t ON t.id = a.type_id "
                        "ORDER BY a.id"
                    )
                )
            ]
    finally:
        engine.dispose()

    # The P0 string column is left in place for the later code/API switch,
    # while type_id points at the matching per-tenant asset type row.
    assert rows == [
        (1, 1, "workshop", "workshop", "Workshop"),
        (2, 1, "pump", "pump", "pump"),
        (3, 2, "line", "line", "Line"),
        (4, 2, "pump", "pump", "pump"),
    ]

    asset_types = _asset_types(db_url)
    tenant_one = {code for tenant_id, code, _ in asset_types if tenant_id == 1}
    tenant_two = {code for tenant_id, code, _ in asset_types if tenant_id == 2}
    # Six defaults for every tenant plus each tenant's custom P0 values.
    assert tenant_one == DEFAULT_TYPE_CODES | {"pump"}
    assert tenant_two == DEFAULT_TYPE_CODES | {"pump"}
    assert len(asset_types) == 14  # no duplicate default rows for existing types


def test_b3_tables_and_constraints_exist(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'schema.db'}"
    _alembic(db_url, PREV_REVISION)
    _alembic(db_url, B3_REVISION)

    tables = _tables(db_url)
    assert {"asset_type", "device_group", "device_group_member", "device_tag"} <= tables

    asset_columns = _columns(db_url, "asset")
    assert {"type", "type_id"} <= set(asset_columns)
    assert asset_columns["type"] == "VARCHAR(32)"
    assert "type_id" not in _not_null_columns(db_url, "asset")
    assert ("type_id", "asset_type", "id") in _foreign_keys(db_url, "asset")
    assert _has_index(
        _indexes(db_url, "asset"), ("type_id",), unique=False
    )

    type_columns = _columns(db_url, "asset_type")
    assert set(type_columns) == {"id", "tenant_id", "code", "name"}
    assert type_columns["code"] == "VARCHAR(64)"
    assert type_columns["name"] == "VARCHAR(128)"
    assert _has_index(
        _indexes(db_url, "asset_type"), ("tenant_id", "code"), unique=True
    )
    assert _has_index(
        _indexes(db_url, "asset_type"), ("tenant_id",), unique=False
    )
    assert ("tenant_id", "tenant", "id") in _foreign_keys(db_url, "asset_type")

    group_columns = _columns(db_url, "device_group")
    assert set(group_columns) == {
        "id",
        "tenant_id",
        "code",
        "name",
        "description",
        "created_at",
    }
    assert group_columns["code"] == "VARCHAR(64)"
    assert group_columns["name"] == "VARCHAR(128)"
    assert group_columns["description"] == "VARCHAR(255)"
    assert "description" not in _not_null_columns(db_url, "device_group")
    group_indexes = _indexes(db_url, "device_group")
    assert _has_index(group_indexes, ("tenant_id", "code"), unique=True)
    assert _has_index(group_indexes, ("tenant_id",), unique=False)
    assert ("tenant_id", "tenant", "id") in _foreign_keys(db_url, "device_group")

    member_columns = _columns(db_url, "device_group_member")
    assert set(member_columns) == {
        "id",
        "tenant_id",
        "group_id",
        "device_id",
        "created_at",
    }
    member_indexes = _indexes(db_url, "device_group_member")
    assert _has_index(member_indexes, ("group_id", "device_id"), unique=True)
    assert _has_index(member_indexes, ("tenant_id",), unique=False)
    assert _has_index(member_indexes, ("group_id",), unique=False)
    assert _has_index(member_indexes, ("device_id",), unique=False)
    member_fks = _foreign_keys(db_url, "device_group_member")
    assert ("tenant_id", "tenant", "id") in member_fks
    assert ("group_id", "device_group", "id") in member_fks
    assert ("device_id", "device", "id") in member_fks

    tag_columns = _columns(db_url, "device_tag")
    assert set(tag_columns) == {
        "id",
        "tenant_id",
        "device_id",
        "key",
        "value",
        "created_at",
    }
    assert tag_columns["key"] == "VARCHAR(64)"
    assert tag_columns["value"] == "VARCHAR(256)"
    tag_indexes = _indexes(db_url, "device_tag")
    assert _has_index(tag_indexes, ("device_id", "key"), unique=True)
    assert _has_index(tag_indexes, ("tenant_id",), unique=False)
    assert _has_index(tag_indexes, ("device_id",), unique=False)
    tag_fks = _foreign_keys(db_url, "device_tag")
    assert ("tenant_id", "tenant", "id") in tag_fks
    assert ("device_id", "device", "id") in tag_fks


def test_0009_round_trips_through_downgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'round-trip.db'}"
    _alembic(db_url, PREV_REVISION)
    _seed_p0(db_url)
    _alembic(db_url, B3_REVISION)
    assert {"asset_type", "device_group", "device_group_member", "device_tag"} <= _tables(
        db_url
    )

    _alembic(db_url, PREV_REVISION, action="downgrade")

    tables = _tables(db_url)
    assert not {"asset_type", "device_group", "device_group_member", "device_tag"} & tables
    asset_columns = _columns(db_url, "asset")
    assert "type" in asset_columns
    assert "type_id" not in asset_columns
    assert not _has_index(_indexes(db_url, "asset"), ("type_id",), unique=False)

    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            # Downgrade keeps the P0 rows and their type strings untouched.
            rows = [
                tuple(row)
                for row in conn.execute(
                    sa.text("SELECT id, type FROM asset ORDER BY id")
                )
            ]
    finally:
        engine.dispose()
    assert rows == [(1, "workshop"), (2, "pump"), (3, "line"), (4, "pump")]

    _alembic(db_url, B3_REVISION)

    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            mapped = [
                tuple(row)
                for row in conn.execute(
                    sa.text(
                        "SELECT a.id, t.code FROM asset a "
                        "JOIN asset_type t ON t.id = a.type_id ORDER BY a.id"
                    )
                )
            ]
    finally:
        engine.dispose()
    assert mapped == [
        (1, "workshop"),
        (2, "pump"),
        (3, "line"),
        (4, "pump"),
    ]


def _insert_untyped_assets(db_url: str) -> None:
    """Add legacy-string rows after 0009 so 0010 must backfill them."""
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            rows = [
                (5, 1, 1, "A3", "compressor"),
                (6, 1, 1, "A4", ""),
                (7, 2, 2, "B3", ""),
            ]
            for asset_id, tenant_id, site_id, code, asset_type in rows:
                conn.execute(
                    sa.text(
                        "INSERT INTO asset "
                        "(id, tenant_id, site_id, parent_id, code, name, type, type_id) "
                        "VALUES (:id, :tenant_id, :site_id, NULL, :code, :name, "
                        ":type, NULL)"
                    ),
                    {
                        "id": asset_id,
                        "tenant_id": tenant_id,
                        "site_id": site_id,
                        "code": code,
                        "name": code,
                        "type": asset_type,
                    },
                )
    finally:
        engine.dispose()


def _asset_type_codes_by_id(db_url: str) -> dict[int, str]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                row[0]: row[1]
                for row in conn.execute(
                    sa.text(
                        "SELECT a.id, t.code FROM asset a "
                        "JOIN asset_type t ON t.id = a.type_id"
                    )
                )
            }
    finally:
        engine.dispose()


def test_0010_drops_asset_type_string_and_backfills(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'final.db'}"
    _alembic(db_url, PREV_REVISION)
    _seed_p0(db_url)
    _alembic(db_url, B3_REVISION)
    _insert_untyped_assets(db_url)

    _alembic(db_url, FINAL_REVISION)

    assert {"asset_type", "device_group", "device_group_member", "device_tag"} <= _tables(
        db_url
    )

    asset_columns = _columns(db_url, "asset")
    assert "type" not in asset_columns
    assert "type_id" in asset_columns
    assert "type_id" in _not_null_columns(db_url, "asset")
    assert ("type_id", "asset_type", "id") in _foreign_keys(db_url, "asset")
    assert _has_index(_indexes(db_url, "asset"), ("type_id",), unique=False)
    assert ("ix_asset_type_id", False, ("type_id",)) in _indexes(db_url, "asset")
    assert _has_index(
        _indexes(db_url, "device_group"), ("tenant_id", "code"), unique=True
    )
    assert _has_index(
        _indexes(db_url, "device_group_member"),
        ("group_id", "device_id"),
        unique=True,
    )
    assert _has_index(
        _indexes(db_url, "device_tag"), ("device_id", "key"), unique=True
    )

    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            null_count = conn.execute(
                sa.text("SELECT COUNT(*) FROM asset WHERE type_id IS NULL")
            ).scalar()
    finally:
        engine.dispose()
    assert null_count == 0

    codes = _asset_type_codes_by_id(db_url)
    assert codes == {
        1: "workshop",
        2: "pump",
        3: "line",
        4: "pump",
        5: "compressor",
        6: "group",
        7: "group",
    }
    # Empty legacy strings must not become an empty-code asset type.
    assert "" not in {code for _, code, _ in _asset_types(db_url)}
    _assert_p0_asset_constraints(db_url)
    assert _asset_rows(db_url) == [
        (1, 1, 1, None, "A1", "A1"),
        (2, 1, 1, 1, "A2", "A2"),
        (3, 2, 2, None, "B1", "B1"),
        (4, 2, 2, 3, "B2", "B2"),
        (5, 1, 1, None, "A3", "A3"),
        (6, 1, 1, None, "A4", "A4"),
        (7, 2, 2, None, "B3", "B3"),
    ]


def test_0010_round_trips_through_downgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'final-round-trip.db'}"
    _alembic(db_url, PREV_REVISION)
    _seed_p0(db_url)
    _alembic(db_url, B3_REVISION)
    _insert_untyped_assets(db_url)
    _alembic(db_url, FINAL_REVISION)

    _alembic(db_url, B3_REVISION, action="downgrade")

    asset_columns = _columns(db_url, "asset")
    assert "type" in asset_columns
    assert "type_id" in asset_columns
    assert "type_id" not in _not_null_columns(db_url, "asset")
    assert ("type_id", "asset_type", "id") in _foreign_keys(db_url, "asset")
    assert ("ix_asset_type_id", False, ("type_id",)) in _indexes(db_url, "asset")
    assert asset_columns["type"] == "VARCHAR(64)"

    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            rows = [
                tuple(row)
                for row in conn.execute(
                    sa.text(
                        "SELECT a.id, a.type, t.code FROM asset a "
                        "JOIN asset_type t ON t.id = a.type_id ORDER BY a.id"
                    )
                )
            ]
    finally:
        engine.dispose()
    assert rows == [
        (1, "workshop", "workshop"),
        (2, "pump", "pump"),
        (3, "line", "line"),
        (4, "pump", "pump"),
        (5, "compressor", "compressor"),
        (6, "group", "group"),
        (7, "group", "group"),
    ]


LONG_TYPE_CODE = "type-" + "x" * 35  # 40 characters, valid for asset_type.code


def test_0010_downgrade_handles_long_asset_type_codes(tmp_path):
    # 0010 downgrade intentionally recreates asset.type as VARCHAR(64) even
    # though P0 declared VARCHAR(32), so every valid asset_type.code (up to 64
    # characters) round-trips instead of failing the rollback.
    db_url = f"sqlite:///{tmp_path / 'long-code.db'}"
    _alembic(db_url, PREV_REVISION)
    _seed_p0(db_url)
    _alembic(db_url, B3_REVISION)

    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO asset_type (id, tenant_id, code, name) "
                    "VALUES (100, 1, :code, :code)"
                ),
                {"code": LONG_TYPE_CODE},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO asset "
                    "(id, tenant_id, site_id, parent_id, code, name, type, type_id) "
                    "VALUES (8, 1, 1, NULL, 'A5', 'A5', 'group', 100)"
                )
            )
    finally:
        engine.dispose()

    _alembic(db_url, FINAL_REVISION)
    _alembic(db_url, B3_REVISION, action="downgrade")

    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            copied = conn.execute(
                sa.text("SELECT type FROM asset WHERE id = 8")
            ).scalar()
    finally:
        engine.dispose()
    assert copied == LONG_TYPE_CODE
    assert _columns(db_url, "asset")["type"] == "VARCHAR(64)"


P0_ASSET_ROWS = [
    (1, 1, 1, None, "A1", "A1"),
    (2, 1, 1, 1, "A2", "A2"),
    (3, 2, 2, None, "B1", "B1"),
    (4, 2, 2, 3, "B2", "B2"),
]


def test_p0_asset_constraints_survive_all_migrations(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'constraints.db'}"
    _alembic(db_url, PREV_REVISION)
    _seed_p0(db_url)
    _assert_p0_asset_constraints(db_url)
    assert _asset_rows(db_url) == P0_ASSET_ROWS

    _alembic(db_url, B3_REVISION)

    _assert_p0_asset_constraints(db_url)
    assert _asset_rows(db_url) == P0_ASSET_ROWS

    _alembic(db_url, FINAL_REVISION)

    _assert_p0_asset_constraints(db_url)
    assert _asset_rows(db_url) == P0_ASSET_ROWS

    _alembic(db_url, PREV_REVISION, action="downgrade")

    _assert_p0_asset_constraints(db_url)
    assert _asset_rows(db_url) == P0_ASSET_ROWS
    assert _columns(db_url, "asset")["type"] == "VARCHAR(64)"


def test_full_migration_chain_rehearsal(tmp_path):
    """0008 -> 0009 -> 0010 -> downgrade 0008 -> 0010 on a temp SQLite DB."""
    db_url = f"sqlite:///{tmp_path / 'rehearsal.db'}"
    _alembic(db_url, PREV_REVISION)
    _seed_p0(db_url)

    _alembic(db_url, B3_REVISION)
    assert {"asset_type", "device_group", "device_group_member", "device_tag"} <= _tables(
        db_url
    )
    assert _asset_rows(db_url) == P0_ASSET_ROWS
    assert _asset_type_codes_by_id(db_url) == {
        1: "workshop",
        2: "pump",
        3: "line",
        4: "pump",
    }

    _alembic(db_url, FINAL_REVISION)
    assert "type" not in _columns(db_url, "asset")
    assert "type_id" in _not_null_columns(db_url, "asset")
    assert _asset_rows(db_url) == P0_ASSET_ROWS

    # Full rollback removes the B3 tables and the transitional type_id while
    # restoring the P0 type string from the asset type code.
    _alembic(db_url, PREV_REVISION, action="downgrade")
    tables = _tables(db_url)
    assert not {"asset_type", "device_group", "device_group_member", "device_tag"} & tables
    assert "type_id" not in _columns(db_url, "asset")
    assert _asset_rows(db_url) == P0_ASSET_ROWS
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            restored = [
                tuple(row)
                for row in conn.execute(
                    sa.text("SELECT id, type FROM asset ORDER BY id")
                )
            ]
    finally:
        engine.dispose()
    assert restored == [
        (1, "workshop"),
        (2, "pump"),
        (3, "line"),
        (4, "pump"),
    ]
    _assert_p0_asset_constraints(db_url)

    _alembic(db_url, FINAL_REVISION)
    assert {"asset_type", "device_group", "device_group_member", "device_tag"} <= _tables(
        db_url
    )
    assert "type" not in _columns(db_url, "asset")
    assert "type_id" in _not_null_columns(db_url, "asset")
    assert _asset_rows(db_url) == P0_ASSET_ROWS
    assert _asset_type_codes_by_id(db_url) == {
        1: "workshop",
        2: "pump",
        3: "line",
        4: "pump",
    }
    _assert_p0_asset_constraints(db_url)
