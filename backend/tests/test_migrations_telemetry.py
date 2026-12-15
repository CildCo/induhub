"""Telemetry continuous aggregates migration (0016)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parents[1]
PREVIOUS = "0015_p2c_tenant_perms"
REVISION = "0016_p2d_telemetry_aggregates"
POSTGRES_URL = "postgresql+psycopg://u:p@localhost/db"


def _alembic(
    db_url: str,
    revision: str,
    *,
    action: str = "upgrade",
    sql: bool = False,
) -> subprocess.CompletedProcess:
    command = [sys.executable, "-m", "alembic", action, revision]
    if sql:
        command.append("--sql")
    env = {**os.environ, "INDUHUB_DATABASE_URL": db_url}
    return subprocess.run(
        command,
        cwd=BACKEND,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _offline_sql(
    revision: str,
    *,
    action: str = "upgrade",
    db_url: str = POSTGRES_URL,
) -> str:
    result = _alembic(db_url, revision, action=action, sql=True)
    return " ".join(result.stdout.split())


def test_offline_upgrade_creates_continuous_aggregates():
    sql = _offline_sql(f"{PREVIOUS}:{REVISION}")

    for view, window in (
        ("reading_1m", "1 minute"),
        ("reading_1h", "1 hour"),
        ("reading_1d", "1 day"),
    ):
        assert (
            f"CREATE MATERIALIZED VIEW IF NOT EXISTS {view} "
            f"WITH (timescaledb.continuous, "
            f"timescaledb.materialized_only=false) AS "
            f"SELECT time_bucket('{window}', time) AS bucket" in sql
        )
        assert f"add_continuous_aggregate_policy('{view}'" in sql

    assert (
        "tenant_id, device_id, point_id, "
        "avg(value_double) AS avg, "
        "min(value_double) AS min, "
        "max(value_double) AS max, "
        "count(*) AS count "
        "FROM reading "
        "GROUP BY bucket, tenant_id, device_id, point_id "
        "WITH NO DATA" in sql
    )


def test_offline_upgrade_adds_index_and_retention_policies():
    sql = _offline_sql(f"{PREVIOUS}:{REVISION}")

    assert (
        "CREATE INDEX IF NOT EXISTS ix_reading_tenant_received "
        "ON reading (tenant_id, received_ts)" in sql
    )
    assert "add_retention_policy('reading', INTERVAL '30 days')" in sql
    assert "add_retention_policy('reading_1m', INTERVAL '400 days')" in sql


def test_offline_upgrade_guards_every_policy_job():
    sql = _offline_sql(f"{PREVIOUS}:{REVISION}")

    assert sql.count("IF NOT EXISTS (SELECT 1 FROM timescaledb_information.jobs") == 5


def test_offline_downgrade_removes_policies_views_and_index():
    sql = _offline_sql(f"{REVISION}:{PREVIOUS}", action="downgrade")

    for view in ("reading_1m", "reading_1h", "reading_1d"):
        assert f"remove_continuous_aggregate_policy('{view}', if_exists => true)" in sql
        assert f"DROP MATERIALIZED VIEW IF EXISTS {view}" in sql

    assert "remove_retention_policy('reading', if_exists => true)" in sql
    assert "remove_retention_policy('reading_1m', if_exists => true)" in sql
    assert "DROP INDEX IF EXISTS ix_reading_tenant_received" in sql


def test_offline_sql_is_empty_for_non_postgres():
    sql = _offline_sql(f"{PREVIOUS}:{REVISION}", db_url="sqlite:///./offline.db")

    assert "reading_1m" not in sql
    assert "add_retention_policy" not in sql
    assert "ix_reading_tenant_received" not in sql


def test_sqlite_upgrade_and_downgrade_are_noops(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'telemetry.db'}"

    _alembic(db_url, REVISION)
    engine = sa.create_engine(db_url)
    try:
        with engine.connect() as conn:
            names = {
                row[0]
                for row in conn.execute(sa.text("SELECT name FROM sqlite_master"))
            }
    finally:
        engine.dispose()

    assert "reading_1m" not in names
    assert "ix_reading_tenant_received" not in names

    _alembic(db_url, PREVIOUS, action="downgrade")
