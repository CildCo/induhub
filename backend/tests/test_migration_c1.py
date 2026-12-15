import os
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parents[1]
DRIVER_TABLES = {"driver", "driver_instance", "driver_health"}
REVISION = "0011_p1c1_drivers"
PREVIOUS = "0010_p1b3_drop_asset_type_string"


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
    """Return ``{column: declared type}`` for a SQLite table."""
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
    """Return the columns SQLite reports as ``NOT NULL``."""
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
    """Return ``(name, unique, columns)`` for every SQLite index on a table."""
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
    """Return ``(column, referred_table, referred_column)`` for SQLite FKs."""
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                (row[3], row[2], row[4])
                for row in conn.execute(
                    sa.text(f"PRAGMA foreign_key_list('{table}')")
                )
            }
    finally:
        engine.dispose()


def _seed_tenant(db_url: str) -> None:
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
    finally:
        engine.dispose()


def _insert_driver(db_url: str, *, driver_id=1, code="modbus-tcp", version="1.0.0"):
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO driver "
                    "(id, tenant_id, code, name, version, protocol, manifest, "
                    "package_uri, checksum, status, created_at) "
                    "VALUES (:id, 1, :code, 'Modbus', :version, 'modbus', '{}', "
                    "NULL, 'sha256:abc', 'active', '2026-11-22 00:00:00')"
                ),
                {"id": driver_id, "code": code, "version": version},
            )
    finally:
        engine.dispose()


def _insert_instance(db_url: str, *, instance_id=1, name="plant-a"):
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO driver_instance "
                    "(id, tenant_id, driver_id, site_id, name, config, status, "
                    "created_at) VALUES (:id, 1, 1, NULL, :name, '{}', "
                    "'stopped', '2026-11-22 00:00:00')"
                ),
                {"id": instance_id, "name": name},
            )
    finally:
        engine.dispose()


def _assert_driver_schema(db_url: str) -> None:
    assert DRIVER_TABLES <= _tables(db_url)

    driver_columns = _columns(db_url, "driver")
    assert {
        "id",
        "tenant_id",
        "code",
        "name",
        "version",
        "protocol",
        "manifest",
        "package_uri",
        "checksum",
        "status",
        "created_at",
    } <= set(driver_columns)
    assert driver_columns["code"] == "VARCHAR(64)"
    assert driver_columns["name"] == "VARCHAR(128)"
    assert driver_columns["version"] == "VARCHAR(32)"
    assert driver_columns["protocol"] == "VARCHAR(32)"
    assert driver_columns["manifest"] == "JSON"
    assert driver_columns["package_uri"] == "VARCHAR(512)"
    assert driver_columns["checksum"] == "VARCHAR(128)"
    assert driver_columns["status"] == "VARCHAR(16)"
    assert _not_null_columns(db_url, "driver") == {
        "id",
        "tenant_id",
        "code",
        "name",
        "version",
        "protocol",
        "manifest",
        "checksum",
        "status",
        "created_at",
    }
    assert "package_uri" not in _not_null_columns(db_url, "driver")

    driver_indexes = _indexes(db_url, "driver")
    assert _has_index(driver_indexes, ("tenant_id", "code", "version"), unique=True)
    assert _has_index(driver_indexes, ("tenant_id",), unique=False)
    driver_fks = _foreign_keys(db_url, "driver")
    assert ("tenant_id", "tenant", "id") in driver_fks

    instance_columns = _columns(db_url, "driver_instance")
    assert {
        "id",
        "tenant_id",
        "driver_id",
        "site_id",
        "name",
        "config",
        "status",
        "created_at",
    } <= set(instance_columns)
    assert instance_columns["name"] == "VARCHAR(128)"
    assert instance_columns["config"] == "JSON"
    assert instance_columns["status"] == "VARCHAR(16)"
    assert _not_null_columns(db_url, "driver_instance") == {
        "id",
        "tenant_id",
        "driver_id",
        "name",
        "config",
        "status",
        "created_at",
    }
    assert "site_id" not in _not_null_columns(db_url, "driver_instance")

    instance_indexes = _indexes(db_url, "driver_instance")
    assert _has_index(instance_indexes, ("tenant_id", "name"), unique=True)
    assert _has_index(instance_indexes, ("tenant_id",), unique=False)
    assert _has_index(instance_indexes, ("driver_id",), unique=False)
    assert _has_index(instance_indexes, ("site_id",), unique=False)
    instance_fks = _foreign_keys(db_url, "driver_instance")
    assert ("tenant_id", "tenant", "id") in instance_fks
    assert ("driver_id", "driver", "id") in instance_fks
    assert ("site_id", "site", "id") in instance_fks

    health_columns = _columns(db_url, "driver_health")
    assert {
        "id",
        "tenant_id",
        "driver_instance_id",
        "status",
        "last_error",
        "metrics",
        "updated_at",
    } <= set(health_columns)
    assert health_columns["status"] == "VARCHAR(32)"
    assert health_columns["last_error"] == "VARCHAR(512)"
    assert health_columns["metrics"] == "JSON"
    assert _not_null_columns(db_url, "driver_health") == {
        "id",
        "tenant_id",
        "driver_instance_id",
        "status",
        "metrics",
        "updated_at",
    }
    assert "last_error" not in _not_null_columns(db_url, "driver_health")

    health_indexes = _indexes(db_url, "driver_health")
    assert _has_index(health_indexes, ("driver_instance_id",), unique=True)
    assert _has_index(health_indexes, ("tenant_id",), unique=False)
    health_fks = _foreign_keys(db_url, "driver_health")
    assert ("tenant_id", "tenant", "id") in health_fks
    assert ("driver_instance_id", "driver_instance", "id") in health_fks


def test_driver_tables_and_schema_exist(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'c1.db'}"
    _alembic(db_url, REVISION)
    _assert_driver_schema(db_url)


def test_driver_code_and_version_are_unique_per_tenant(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'driver-unique.db'}"
    _alembic(db_url, REVISION)
    _seed_tenant(db_url)
    _insert_driver(db_url)
    with pytest.raises(sa.exc.IntegrityError):
        _insert_driver(db_url, driver_id=2, code="modbus-tcp", version="1.0.0")
    # Same code with a different version is a distinct driver build.
    _insert_driver(db_url, driver_id=3, code="modbus-tcp", version="1.0.1")
    # Same code and version in another tenant would also be allowed; only one
    # tenant is seeded here.
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            count = conn.execute(sa.text("SELECT COUNT(*) FROM driver")).scalar_one()
        assert count == 2
    finally:
        engine.dispose()


def test_driver_instance_name_is_unique_per_tenant(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'instance-unique.db'}"
    _alembic(db_url, REVISION)
    _seed_tenant(db_url)
    _insert_driver(db_url)
    _insert_instance(db_url)
    with pytest.raises(sa.exc.IntegrityError):
        _insert_instance(db_url, instance_id=2, name="plant-a")
    _insert_instance(db_url, instance_id=3, name="plant-b")
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            count = conn.execute(
                sa.text("SELECT COUNT(*) FROM driver_instance")
            ).scalar_one()
        assert count == 2
    finally:
        engine.dispose()


def test_driver_health_is_unique_per_instance(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'health-unique.db'}"
    _alembic(db_url, REVISION)
    _seed_tenant(db_url)
    _insert_driver(db_url)
    _insert_instance(db_url)
    insert = sa.text(
        "INSERT INTO driver_health "
        "(id, tenant_id, driver_instance_id, status, last_error, metrics, "
        "updated_at) VALUES (:id, 1, 1, :status, NULL, '{}', "
        "'2026-11-22 00:00:00')"
    )
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(insert, {"id": 1, "status": "healthy"})
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(insert, {"id": 2, "status": "unhealthy"})
        with engine.connect() as conn:
            count = conn.execute(
                sa.text("SELECT COUNT(*) FROM driver_health")
            ).scalar_one()
        assert count == 1
    finally:
        engine.dispose()


def _count(db_url: str, table: str) -> int:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return conn.execute(
                sa.text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()
    finally:
        engine.dispose()


def test_0011_does_not_backfill_driver_data(tmp_path):
    """The migration only creates tables; it must not invent rows.

    Tenants that exist at 0010 are left untouched and the three driver tables
    start empty. Instances, health rows and drivers are created later through
    the Driver Manager API.
    """
    db_url = f"sqlite:///{tmp_path / 'no-backfill.db'}"
    _alembic(db_url, PREVIOUS)
    _seed_tenant(db_url)
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant (id, code, name, status, created_at) "
                    "VALUES (2, 'second', 'Second', 'active', "
                    "'2026-11-22 00:00:00')"
                )
            )
    finally:
        engine.dispose()
    assert _count(db_url, "tenant") == 2

    _alembic(db_url, REVISION)

    assert DRIVER_TABLES <= _tables(db_url)
    for table in DRIVER_TABLES:
        assert _count(db_url, table) == 0
    # Existing tenants are neither copied nor removed.
    assert _count(db_url, "tenant") == 2


def test_0011_round_trips_through_downgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'round-trip.db'}"
    # Production starts at 0010, which has none of the driver tables.
    _alembic(db_url, PREVIOUS)
    _seed_tenant(db_url)
    assert not DRIVER_TABLES & _tables(db_url)
    assert {"tenant", "site", "device", "asset"} <= _tables(db_url)

    _alembic(db_url, REVISION)
    _assert_driver_schema(db_url)

    # Populate every driver table so the downgrade's data loss is observable.
    _insert_driver(db_url)
    _insert_instance(db_url)
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO driver_health "
                    "(id, tenant_id, driver_instance_id, status, last_error, "
                    "metrics, updated_at) VALUES (1, 1, 1, 'running', NULL, "
                    "'{}', '2026-11-22 00:00:00')"
                )
            )
    finally:
        engine.dispose()
    for table in DRIVER_TABLES:
        assert _count(db_url, table) == 1

    _alembic(db_url, PREVIOUS, action="downgrade")
    assert not DRIVER_TABLES & _tables(db_url)
    # Existing tables survive the downgrade.
    assert {"tenant", "site", "device", "asset"} <= _tables(db_url)
    assert _count(db_url, "tenant") == 1

    # Re-upgrading recreates empty tables: the rollback cannot restore driver,
    # instance or health rows.
    _alembic(db_url, REVISION)
    _assert_driver_schema(db_url)
    for table in DRIVER_TABLES:
        assert _count(db_url, table) == 0
