import os
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parents[1]
B2B_TABLE = "device_command"
REFERENCE_COLUMNS = {"reference_type", "reference_id"}
COMMAND_COLUMNS = {
    "id",
    "command_id",
    "tenant_id",
    "device_id",
    "service",
    "params",
    "status",
    "requested_by",
    "requested_at",
    "expires_at",
    "response",
    "responded_at",
    "retries",
    "error",
    "idempotency_key",
}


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


def _assert_b2b_schema(db_url: str) -> None:
    assert B2B_TABLE in _tables(db_url)

    command_columns = _columns(db_url, B2B_TABLE)
    assert COMMAND_COLUMNS <= set(command_columns)
    assert command_columns["command_id"] == "VARCHAR(64)"
    assert command_columns["params"] == "JSON"
    assert command_columns["response"] == "JSON"
    assert command_columns["error"] == "VARCHAR(512)"
    assert command_columns["idempotency_key"] == "VARCHAR(128)"

    command_indexes = _indexes(db_url, B2B_TABLE)
    # A command id is globally unique; the unique constraint is the only
    # index needed (no redundant non-unique index on the same column).
    command_id_indexes = [
        index for index in command_indexes if index[2] == ("command_id",)
    ]
    assert len(command_id_indexes) == 1
    assert command_id_indexes[0][1] is True
    # Idempotency keys are unique per tenant and requester; NULL keys still
    # allow the non-idempotent calls.
    assert _has_index(
        command_indexes,
        ("tenant_id", "requested_by", "idempotency_key"),
        unique=True,
    )
    # Dispatchers scan pending commands by status.
    assert _has_index(command_indexes, ("status",), unique=False)
    assert _has_index(command_indexes, ("tenant_id",), unique=False)
    assert _has_index(command_indexes, ("device_id",), unique=False)

    # Commands belong to an existing tenant and device row.
    command_fks = _foreign_keys(db_url, B2B_TABLE)
    assert ("tenant_id", "tenant", "id") in command_fks
    assert ("device_id", "device", "id") in command_fks

    outbox_columns = _columns(db_url, "mqtt_outbox")
    assert REFERENCE_COLUMNS <= set(outbox_columns)
    outbox_indexes = _indexes(db_url, "mqtt_outbox")
    assert _has_index(outbox_indexes, ("reference_type",), unique=False)
    assert _has_index(outbox_indexes, ("reference_id",), unique=False)


def _seed_minimal(db_url: str) -> None:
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
                    "INSERT INTO product "
                    "(id, tenant_id, code, name, thing_model, created_at) "
                    "VALUES (1, 1, 'P', 'P', '{}', '2026-11-22 00:00:00')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO device "
                    "(id, tenant_id, product_id, code, name, lifecycle_status, "
                    "connectivity_status, created_at) "
                    "VALUES (1, 1, 1, 'D', 'D', 'active', 'offline', "
                    "'2026-11-22 00:00:00')"
                )
            )
    finally:
        engine.dispose()


def test_command_table_and_outbox_reference_exist(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'b2b.db'}"
    _alembic(db_url, "0008_p1b2b_commands")
    _assert_b2b_schema(db_url)


def test_command_id_is_unique(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'command-unique.db'}"
    _alembic(db_url, "0008_p1b2b_commands")
    _seed_minimal(db_url)
    insert = sa.text(
        "INSERT INTO device_command "
        "(command_id, tenant_id, device_id, service, params, status, "
        "requested_at, expires_at, retries) "
        "VALUES ('cmd-1', 1, 1, 'switch', '{}', 'pending', "
        "'2026-11-22 00:00:00', '2026-11-22 00:05:00', 0)"
    )
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(insert)
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(insert)
        with engine.connect() as conn:
            count = conn.execute(
                sa.text("SELECT COUNT(*) FROM device_command")
            ).scalar_one()
        assert count == 1
    finally:
        engine.dispose()


def test_idempotency_key_is_unique_per_tenant_and_requester(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'idempotency.db'}"
    _alembic(db_url, "0008_p1b2b_commands")
    _seed_minimal(db_url)
    insert = sa.text(
        "INSERT INTO device_command "
        "(command_id, tenant_id, device_id, service, params, status, "
        "requested_by, requested_at, expires_at, retries, idempotency_key) "
        "VALUES (:command_id, 1, 1, 'switch', '{}', 'pending', "
        "7, '2026-11-22 00:00:00', '2026-11-22 00:05:00', 0, :key)"
    )
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                insert, {"command_id": "cmd-1", "key": "same-key"}
            )
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    insert, {"command_id": "cmd-2", "key": "same-key"}
                )
        # Calls without a key keep working: NULL is not constrained.
        with engine.begin() as conn:
            conn.execute(insert, {"command_id": "cmd-3", "key": None})
            conn.execute(insert, {"command_id": "cmd-4", "key": None})
        with engine.connect() as conn:
            keys = conn.execute(
                sa.text(
                    "SELECT command_id, idempotency_key FROM device_command "
                    "ORDER BY command_id"
                )
            ).all()
        assert keys == [
            ("cmd-1", "same-key"),
            ("cmd-3", None),
            ("cmd-4", None),
        ]
    finally:
        engine.dispose()


def test_outbox_reference_is_optional(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'outbox-reference.db'}"
    _alembic(db_url, "0008_p1b2b_commands")
    insert = (
        "INSERT INTO mqtt_outbox "
        "(tenant_id, topic, payload, qos, retain, attempts, created_at, "
        "reference_type, reference_id) "
        "VALUES (1, 'iot/v1/D/command/cmd-1', '{}', 1, 0, 0, "
        "'2026-11-22 00:00:00', :reference_type, :reference_id)"
    )
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(insert),
                {"reference_type": "command", "reference_id": 7},
            )
            # Existing rows have no reference and must keep working.
            conn.execute(
                sa.text(insert),
                {"reference_type": None, "reference_id": None},
            )
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT reference_type, reference_id FROM mqtt_outbox "
                    "ORDER BY id"
                )
            ).all()
        assert rows == [("command", 7), (None, None)]
    finally:
        engine.dispose()


def test_0008_preserves_existing_outbox_rows(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'outbox-survives.db'}"
    # Production may already have shadow/telemetry outbox rows at 0007.
    _alembic(db_url, "0007_p1b2a_shadow_events")
    _seed_minimal(db_url)
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO mqtt_outbox "
                    "(tenant_id, topic, payload, qos, retain, attempts, created_at) "
                    "VALUES (1, 'iot/v1/D/shadow/desired', '{}', 1, 1, 0, "
                    "'2026-11-22 00:00:00')"
                )
            )
    finally:
        engine.dispose()

    _alembic(db_url, "0008_p1b2b_commands")

    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT topic, reference_type, reference_id FROM mqtt_outbox"
                )
            ).all()
    finally:
        engine.dispose()
    # The old row is kept and the new nullable reference columns stay empty.
    assert rows == [("iot/v1/D/shadow/desired", None, None)]


def test_0008_round_trips_through_downgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'round-trip.db'}"
    # Rehearse the production starting point: 0007 has no command table and
    # no outbox reference columns.
    _alembic(db_url, "0007_p1b2a_shadow_events")
    assert B2B_TABLE not in _tables(db_url)
    assert not REFERENCE_COLUMNS & set(_columns(db_url, "mqtt_outbox"))

    _alembic(db_url, "0008_p1b2b_commands")
    _assert_b2b_schema(db_url)

    _alembic(db_url, "0007_p1b2a_shadow_events", action="downgrade")
    assert B2B_TABLE not in _tables(db_url)
    outbox_columns = _columns(db_url, "mqtt_outbox")
    assert not REFERENCE_COLUMNS & set(outbox_columns)
    # Downgrading 0008 must leave the 0007 outbox schema intact.
    assert "payload" in outbox_columns
    assert _has_index(
        _indexes(db_url, "mqtt_outbox"), ("published_at",), unique=False
    )

    _alembic(db_url, "0008_p1b2b_commands")
    _assert_b2b_schema(db_url)
