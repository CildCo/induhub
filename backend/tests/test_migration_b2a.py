import os
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parents[1]
B2A_TABLES = {"device_shadow", "device_event", "mqtt_outbox"}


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
                    for col in conn.execute(
                        sa.text(f"PRAGMA index_info('{row[1]}')")
                    )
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
        is_unique == unique and cols == columns
        for _, is_unique, cols in indexes
    )


def _assert_b2a_schema(db_url: str) -> None:
    assert B2A_TABLES <= _tables(db_url)

    shadow_columns = _columns(db_url, "device_shadow")
    assert shadow_columns["reported"] == "JSON"
    assert shadow_columns["desired"] == "JSON"
    shadow_indexes = _indexes(db_url, "device_shadow")
    # One shadow row per device, enforced at the database level.
    assert _has_index(shadow_indexes, ("device_id",), unique=True)
    assert _has_index(shadow_indexes, ("tenant_id",), unique=False)

    event_columns = _columns(db_url, "device_event")
    assert event_columns["params"] == "JSON"
    event_indexes = _indexes(db_url, "device_event")
    # Events are deduplicated by device, key and device timestamp.
    assert _has_index(
        event_indexes, ("device_id", "event_key", "device_ts"), unique=True
    )
    # Query path: tenant + device + time range.
    assert _has_index(
        event_indexes, ("tenant_id", "device_id", "device_ts"), unique=False
    )
    assert _has_index(event_indexes, ("device_ts",), unique=False)

    outbox_columns = _columns(db_url, "mqtt_outbox")
    assert outbox_columns["payload"] == "JSON"
    assert "published_at" in outbox_columns
    # Publisher scans for unpublished rows ordered by id.
    assert _has_index(
        _indexes(db_url, "mqtt_outbox"), ("published_at",), unique=False
    )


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


def test_shadow_event_outbox_schema(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'b2a.db'}"
    _alembic(db_url, "0007_p1b2a_shadow_events")
    _assert_b2a_schema(db_url)


def test_shadow_is_unique_per_device(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'shadow-unique.db'}"
    _alembic(db_url, "0007_p1b2a_shadow_events")
    _seed_minimal(db_url)
    insert = sa.text(
        "INSERT INTO device_shadow "
        "(tenant_id, device_id, reported, desired, version, updated_at) "
        "VALUES (1, 1, '{}', '{}', 0, '2026-11-22 00:00:00')"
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
                sa.text("SELECT COUNT(*) FROM device_shadow WHERE device_id = 1")
            ).scalar_one()
        assert count == 1
    finally:
        engine.dispose()


def test_event_deduplicates_on_device_key_and_timestamp(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'event-unique.db'}"
    _alembic(db_url, "0007_p1b2a_shadow_events")
    _seed_minimal(db_url)
    insert = (
        "INSERT INTO device_event "
        "(tenant_id, device_id, event_key, level, params, device_ts, received_ts) "
        "VALUES (1, 1, 'overheat', 'warning', '{}', :device_ts, "
        "'2026-11-22 00:00:01')"
    )
    engine = _engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(sa.text(insert), {"device_ts": "2026-11-22 00:00:00"})
        # Same device/key/time is a duplicate regardless of the rest of the row.
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(sa.text(insert), {"device_ts": "2026-11-22 00:00:00"})
        # A different device timestamp is a distinct event.
        with engine.begin() as conn:
            conn.execute(sa.text(insert), {"device_ts": "2026-11-22 00:00:05"})
        with engine.connect() as conn:
            count = conn.execute(sa.text("SELECT COUNT(*) FROM device_event")).scalar_one()
        assert count == 2
    finally:
        engine.dispose()


def test_outbox_round_trips_json_payload(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'outbox-json.db'}"
    # The ORM model tracks the current schema, so round-trip at head.
    _alembic(db_url, "head")
    from induhub.models import MqttOutbox

    engine = _engine(db_url)
    try:
        with sa.orm.Session(engine) as session:
            row = MqttOutbox(
                tenant_id=1,
                topic="iot/v1/D/shadow/desired",
                payload={"desired": {"power": True}, "version": 1},
                qos=1,
                retain=True,
            )
            session.add(row)
            session.commit()
            row_id = row.id
        with sa.orm.Session(engine) as session:
            stored = session.get(MqttOutbox, row_id)
            assert stored.payload == {"desired": {"power": True}, "version": 1}
            assert stored.published_at is None
            assert stored.attempts == 0
    finally:
        engine.dispose()


def test_0007_round_trips_through_downgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'round-trip.db'}"
    # Rehearse the production starting point first: 0006 must have no B2a tables.
    _alembic(db_url, "0006_p1b1_drop_device_status")
    assert not B2A_TABLES & _tables(db_url)

    _alembic(db_url, "0007_p1b2a_shadow_events")
    _assert_b2a_schema(db_url)

    _alembic(db_url, "0006_p1b1_drop_device_status", action="downgrade")
    assert not B2A_TABLES & _tables(db_url)
    # Downgrading 0007 must leave the pre-existing schema untouched.
    device_indexes = _indexes(db_url, "device")
    assert _has_index(device_indexes, ("tenant_id", "code"), unique=True)
    assert _has_index(device_indexes, ("tenant_id",), unique=False)

    _alembic(db_url, "0007_p1b2a_shadow_events")
    _assert_b2a_schema(db_url)
