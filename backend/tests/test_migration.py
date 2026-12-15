import importlib.util
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock

import sqlalchemy as sa


def _load_tenancy_migration():
    path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0003_p1_tenancy.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0003_p1_tenancy", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _RecordingOp:
    """Record raw SQL while stubbing Alembic operations."""

    def __init__(self):
        self.statements: list[str] = []

    def __getattr__(self, name):
        if name == "execute":
            def execute(statement, *args, **kwargs):
                self.statements.append(str(statement))
            return execute
        if name == "get_bind":
            def get_bind():
                bind = MagicMock()
                bind.dialect.name = "postgresql"
                bind.execute.return_value.all.return_value = []
                return bind
            return get_bind
        if name == "batch_alter_table":
            def batch_alter_table(*args, **kwargs):
                return nullcontext(MagicMock())
            return batch_alter_table
        return lambda *args, **kwargs: None


def _alembic(
    db_url: str, revision: str, *, action: str = "upgrade", check: bool = True
) -> subprocess.CompletedProcess:
    env = {**os.environ, "INDUHUB_DATABASE_URL": db_url}
    return subprocess.run(
        [sys.executable, "-m", "alembic", action, revision],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_p0_data_survives_tenancy_migration(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'migrate.db'}"
    _alembic(db_url, "b57e8b36078f")

    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO org (id, code, name) VALUES (1, 'default', 'Default')"))
        conn.execute(sa.text(
            "INSERT INTO user (id, org_id, username, password_hash, status, created_at) "
            "VALUES (1, 1, 'admin', 'hash', 'active', '2026-11-20 00:00:00')"
        ))
        conn.execute(sa.text(
            "INSERT INTO site (id, org_id, code, name, timezone, created_at) "
            "VALUES (1, 1, 'S1', 'Site 1', 'Asia/Shanghai', '2026-11-20 00:00:00')"
        ))
        conn.execute(sa.text(
            "INSERT INTO product (id, org_id, code, name, category, thing_model, created_at) "
            "VALUES (1, 1, 'P1', 'Product 1', 'sensor', '{}', '2026-11-20 00:00:00')"
        ))
        conn.execute(sa.text(
            "INSERT INTO device "
            "(id, org_id, site_id, product_id, asset_id, code, name, status, created_at) "
            "VALUES (1, 1, 1, 1, NULL, 'D1', 'Device 1', 'offline', '2026-11-20 00:00:00')"
        ))
        conn.execute(sa.text(
            "INSERT INTO reading "
            "(device_id, point_id, time, value_double, value_text, quality, received_ts) "
            "VALUES (1, 1, '2026-11-20 08:30:00', 42.5, NULL, 0, '2026-11-20 08:30:01')"
        ))

    _alembic(db_url, "0003_p1_tenancy")

    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT COUNT(*) FROM tenant")).scalar() == 1
        tenant = conn.execute(sa.text("SELECT id, code FROM tenant")).one()
        assert tenant.id == 1
        assert tenant.code == "default"
        assert conn.execute(sa.text("SELECT tenant_id FROM user WHERE id = 1")).scalar() == 1
        assert conn.execute(sa.text("SELECT tenant_id FROM site WHERE id = 1")).scalar() == 1
        assert conn.execute(sa.text("SELECT tenant_id FROM device WHERE id = 1")).scalar() == 1
        assert conn.execute(sa.text("SELECT tenant_id FROM product WHERE id = 1")).scalar() == 1
        assert (
            conn.execute(sa.text("SELECT tenant_id FROM reading WHERE device_id = 1")).scalar()
            == 1
        )
        assert (
            conn.execute(sa.text("SELECT value_double FROM reading WHERE device_id = 1")).scalar()
            == 42.5
        )
        assert conn.execute(sa.text("SELECT username FROM user WHERE id = 1")).scalar() == "admin"
        for table in ("user", "site", "product", "device", "reading"):
            assert conn.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar() == 1


def test_downgrade_restores_org_scope_type(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'rollback.db'}"
    _alembic(db_url, "b57e8b36078f")

    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO org (id, code, name) VALUES (1, 'default', 'Default')"))
        conn.execute(sa.text(
            "INSERT INTO role (id, org_id, code, name, permissions) "
            "VALUES (1, 1, 'admin', 'Admin', '[]')"
        ))
        conn.execute(sa.text(
            "INSERT INTO user_role (id, user_id, role_id, scope_type, scope_id) "
            "VALUES (1, 1, 1, 'org', 1)"
        ))

    _alembic(db_url, "0003_p1_tenancy")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT tenant_id FROM user_role WHERE id = 1")).scalar() == 1
        assert (
            conn.execute(sa.text("SELECT scope_type FROM user_role WHERE id = 1")).scalar()
            == "tenant"
        )

    _alembic(db_url, "b57e8b36078f", action="downgrade")
    with engine.connect() as conn:
        assert (
            conn.execute(sa.text("SELECT scope_type FROM user_role WHERE id = 1")).scalar()
            == "org"
        )


def test_duplicate_role_code_aborts_upgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'duplicates.db'}"
    _alembic(db_url, "b57e8b36078f")

    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO org (id, code, name) VALUES (1, 'default', 'Default')"))
        conn.execute(sa.text(
            "INSERT INTO role (id, org_id, code, name, permissions) VALUES "
            "(1, 1, 'DUP-ROLE', 'First', '[]'), (2, 1, 'DUP-ROLE', 'Second', '[]')"
        ))

    result = _alembic(db_url, "0003_p1_tenancy", check=False)

    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "duplicate role.code" in output
    assert "DUP-ROLE" in output


def test_reserved_user_table_is_quoted_in_migration_sql():
    migration = _load_tenancy_migration()
    recorder = _RecordingOp()
    migration.op = recorder

    migration.upgrade()
    assert 'UPDATE "user" SET tenant_id = org_id' in recorder.statements
    assert not any(s.startswith("UPDATE user ") for s in recorder.statements)

    recorder.statements.clear()
    migration.downgrade()
    assert 'UPDATE "user" SET org_id = tenant_id' in recorder.statements
    assert 'ALTER TABLE "user" DROP CONSTRAINT IF EXISTS fk_user_tenant' in recorder.statements
    assert not any(s.startswith("UPDATE user ") for s in recorder.statements)
    assert not any(s.startswith("ALTER TABLE user ") for s in recorder.statements)
