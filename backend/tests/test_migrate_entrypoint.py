"""Tests for the serialized migration entrypoint.

These tests never open a real database or a real PostgreSQL connection: the
engine and Alembic command are replaced with fakes so the lock handling can be
asserted in isolation.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

from alembic import command

from induhub import migrate


class FakeConnection:
    def __init__(self) -> None:
        self.executed: list[tuple[str, dict | None]] = []
        self.closed = False

    def execute(self, statement, params=None):
        self.executed.append((str(statement), params))
        return None

    def close(self) -> None:
        self.closed = True

    def statements(self) -> list[str]:
        return [statement.upper() for statement, _ in self.executed]


class FakeEngine:
    def __init__(self, dialect_name: str) -> None:
        self.dialect = SimpleNamespace(name=dialect_name)
        self.connection = FakeConnection()
        self.connect_calls = 0
        self.disposed = False

    def connect(self) -> FakeConnection:
        self.connect_calls += 1
        return self.connection

    def dispose(self) -> None:
        self.disposed = True


def _patch_engine(monkeypatch, dialect_name: str, url: str) -> FakeEngine:
    engine = FakeEngine(dialect_name)
    monkeypatch.setattr(migrate, "create_engine", lambda *args, **kwargs: engine)
    monkeypatch.setattr(migrate.settings, "database_url", url)
    return engine


def test_sqlite_skips_advisory_lock_and_upgrades_once(monkeypatch, caplog):
    engine = _patch_engine(monkeypatch, "sqlite", "sqlite:///./induhub.db")
    upgrades: list[str] = []

    def fake_upgrade(config, revision):
        assert config.get_main_option("sqlalchemy.url") == "sqlite:///./induhub.db"
        upgrades.append(revision)
        # env.py's fileConfig disables loggers created before the upgrade.
        logging.getLogger("induhub.migrate").disabled = True

    monkeypatch.setattr(command, "upgrade", fake_upgrade)

    assert migrate.main() == 0
    assert upgrades == ["head"]
    assert engine.connect_calls == 0
    assert engine.disposed is True
    assert "database migrations are up to date" in caplog.text


def test_postgres_acquires_lock_before_upgrade_and_releases_it(monkeypatch):
    engine = _patch_engine(monkeypatch, "postgresql", "postgresql+psycopg://u:p@db:5432/induhub")
    statements_before_upgrade: list[int] = []

    def fake_upgrade(config, revision):
        statements_before_upgrade.append(len(engine.connection.executed))
        assert revision == "head"

    monkeypatch.setattr(command, "upgrade", fake_upgrade)

    assert migrate.main() == 0
    # The lock is taken before the upgrade runs, and released afterwards.
    assert statements_before_upgrade == [1]
    statements = engine.connection.statements()
    assert statements[0].startswith("SELECT PG_ADVISORY_LOCK(")
    assert statements[-1].startswith("SELECT PG_ADVISORY_UNLOCK(")
    lock_params = [
        params
        for statement, params in engine.connection.executed
        if "pg_advisory_lock(" in statement
    ]
    assert lock_params == [{"lock_id": 72110001}]
    assert engine.connection.closed is True
    assert engine.disposed is True


def test_postgres_releases_lock_and_exits_nonzero_when_upgrade_fails(monkeypatch, caplog):
    engine = _patch_engine(monkeypatch, "postgresql", "postgresql+psycopg://u:p@db:5432/induhub")

    def failing_upgrade(config, revision):
        logging.getLogger("induhub.migrate").disabled = True
        raise RuntimeError("migration exploded")

    monkeypatch.setattr(command, "upgrade", failing_upgrade)

    assert migrate.main() == 1
    statements = engine.connection.statements()
    assert any("PG_ADVISORY_LOCK(" in statement for statement in statements)
    assert any("PG_ADVISORY_UNLOCK(" in statement for statement in statements)
    assert engine.connection.closed is True
    assert engine.disposed is True
    assert "migration exploded" in caplog.text


def test_main_returns_nonzero_when_engine_creation_fails(monkeypatch, caplog):
    def failing_create_engine(*args, **kwargs):
        raise RuntimeError("cannot connect")

    monkeypatch.setattr(migrate, "create_engine", failing_create_engine)

    assert migrate.main() == 1
    assert "cannot connect" in caplog.text


def test_backend_root_honours_override(tmp_path, monkeypatch):
    from induhub import migrate

    (tmp_path / "alembic.ini").write_text("", encoding="utf-8")
    (tmp_path / "migrations").mkdir()
    monkeypatch.setenv("INDUHUB_ALEMBIC_DIR", str(tmp_path))

    assert migrate._backend_root() == tmp_path
