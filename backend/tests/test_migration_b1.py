import json
import os
import subprocess
import sys
from pathlib import Path

import sqlalchemy as sa

BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = {"schemaVersion": 2, "properties": [], "events": [], "services": []}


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


def _seed_p0(engine, *, thing_model: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO tenant (id, code, name, status, created_at) "
                "VALUES (1, 'default', 'Default', 'active', '2026-11-20 00:00:00')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO product "
                "(id, tenant_id, code, name, category, thing_model, created_at) "
                "VALUES (1, 1, 'P', 'P', NULL, :model, '2026-11-20 00:00:00')"
            ),
            {"model": thing_model},
        )
        conn.execute(
            sa.text(
                "INSERT INTO device "
                "(id, tenant_id, site_id, product_id, asset_id, code, name, status, created_at) "
                "VALUES (1, 1, NULL, 1, NULL, 'D', 'D', 'online', '2026-11-20 00:00:00')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO device "
                "(id, tenant_id, site_id, product_id, asset_id, code, name, status, created_at) "
                "VALUES (2, 1, NULL, 1, NULL, 'D2', 'D2', 'disabled', '2026-11-20 00:00:00')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO device "
                "(id, tenant_id, site_id, product_id, asset_id, code, name, status, created_at) "
                "VALUES (3, 1, NULL, 1, NULL, 'D3', 'D3', 'retired', '2026-11-20 00:00:00')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO device "
                "(id, tenant_id, site_id, product_id, asset_id, code, name, status, created_at) "
                "VALUES (4, 1, NULL, 1, NULL, 'D4', 'D4', 'offline', '2026-11-20 00:00:00')"
            )
        )
        # A second product whose P0 snapshot is empty: 0005 must seed exactly one
        # published version with the default schema and keep the snapshot in sync.
        conn.execute(
            sa.text(
                "INSERT INTO product "
                "(id, tenant_id, code, name, category, thing_model, created_at) "
                "VALUES (2, 1, 'P2', 'P2', 'sensor', '{}', '2026-11-20 00:00:00')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO device_credential "
                "(id, tenant_id, device_id, secret_hash, revoked, created_at) "
                "VALUES (1, 1, 1, 'hash', 0, '2026-11-20 00:00:00')"
            )
        )


def test_p0_product_becomes_published_version(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'b1.db'}"
    _alembic(db_url, "0004_p1_api_keys")
    engine = sa.create_engine(db_url)
    _seed_p0(
        engine,
        thing_model=json.dumps(
            {"properties": [{"key": "t", "name": "T", "type": "number"}]}
        ),
    )

    _alembic(db_url, "0005_p1b1_thing_model_lifecycle")

    with engine.connect() as conn:
        row = conn.execute(
            sa.text(
                "SELECT id, version, status, model FROM thing_model_version "
                "WHERE product_id = 1"
            )
        ).one()
        assert row.version == 1
        assert row.status == "published"
        assert json.loads(row.model)["properties"][0]["key"] == "t"

        pointer = conn.execute(
            sa.text("SELECT current_model_version_id FROM product WHERE id = 1")
        ).scalar()
        assert pointer == row.id

        # Every P0 product must end up with exactly one published version 1,
        # with the current pointer aimed at it and the snapshot equal to the
        # version model.
        for product_id in (1, 2):
            versions = conn.execute(
                sa.text(
                    "SELECT id, version, status, model FROM thing_model_version "
                    "WHERE product_id = :pid"
                ),
                {"pid": product_id},
            ).all()
            assert len(versions) == 1
            (version_row,) = versions
            assert version_row.version == 1
            assert version_row.status == "published"
            current_id, snapshot = conn.execute(
                sa.text(
                    "SELECT current_model_version_id, thing_model "
                    "FROM product WHERE id = :pid"
                ),
                {"pid": product_id},
            ).one()
            assert current_id == version_row.id
            assert json.loads(snapshot) == json.loads(version_row.model)

        # Product 2 started from an empty snapshot; the seeded version and the
        # snapshot both carry the default schema.
        second_model = conn.execute(
            sa.text(
                "SELECT model FROM thing_model_version WHERE product_id = 2"
            )
        ).scalar()
        assert json.loads(second_model) == DEFAULT_MODEL

        assert (
            conn.execute(
                sa.text("SELECT lifecycle_status FROM device WHERE id = 1")
            ).scalar()
            == "active"
        )
        assert (
            conn.execute(
                sa.text("SELECT connectivity_status FROM device WHERE id = 1")
            ).scalar()
            == "online"
        )
        assert (
            conn.execute(
                sa.text("SELECT status FROM device WHERE id = 1")
            ).scalar()
            == "online"
        )
        for device_id, p0_status, expected_lifecycle, expected_connectivity in (
            (2, "disabled", "disabled", "offline"),
            (3, "retired", "retired", "offline"),
            (4, "offline", "active", "offline"),
        ):
            lifecycle, connectivity, status = conn.execute(
                sa.text(
                    "SELECT lifecycle_status, connectivity_status, status "
                    "FROM device WHERE id = :id"
                ),
                {"id": device_id},
            ).one()
            assert lifecycle == expected_lifecycle
            assert connectivity == expected_connectivity
            assert status == p0_status  # untouched until 0006
        assert (
            conn.execute(sa.text("SELECT model_version_id FROM device WHERE id = 1")).scalar()
            is None
        )

        credential = conn.execute(
            sa.text(
                "SELECT type, name, expires_at, last_used_at, secret_hash, revoked "
                "FROM device_credential WHERE id = 1"
            )
        ).one()
        assert credential.type == "secret"
        assert credential.name == "default"
        assert credential.expires_at is None
        assert credential.last_used_at is None
        # Existing material must survive the metadata backfill untouched.
        assert credential.secret_hash == "hash"
        assert bool(credential.revoked) is False

        profile, auto_activate = conn.execute(
            sa.text("SELECT profile, auto_activate FROM product WHERE id = 1")
        ).one()
        assert json.loads(profile) == {}
        assert bool(auto_activate) is True


def test_0006_drops_status_and_round_trips(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'drop-status.db'}"
    _alembic(db_url, "0004_p1_api_keys")
    engine = sa.create_engine(db_url)
    _seed_p0(engine, thing_model=json.dumps(DEFAULT_MODEL))

    _alembic(db_url, "0005_p1b1_thing_model_lifecycle")
    # Simulate stale rows so 0006's defensive mapping is exercised: the old
    # ``status`` must win over an out-of-date connectivity/lifecycle value.
    # A terminal P0 state must also force connectivity back to offline.
    with engine.begin() as conn:
        conn.execute(
            sa.text("UPDATE device SET connectivity_status = 'offline' WHERE id = 1")
        )
        conn.execute(
            sa.text("UPDATE device SET lifecycle_status = 'active' WHERE id = 2")
        )
        conn.execute(
            sa.text("UPDATE device SET connectivity_status = 'online' WHERE id = 2")
        )

    _alembic(db_url, "0006_p1b1_drop_device_status")

    columns = {
        col["name"]: col for col in sa.inspect(engine).get_columns("device")
    }
    assert "status" not in columns
    assert {"lifecycle_status", "connectivity_status", "model_version_id"} <= set(
        columns
    )
    # 0006 aligns the schema with the ORM: no server defaults and required
    # connectivity.
    assert columns["lifecycle_status"]["nullable"] is False
    assert columns["lifecycle_status"]["default"] is None
    assert columns["connectivity_status"]["nullable"] is False
    assert columns["connectivity_status"]["default"] is None
    with engine.connect() as conn:
        lifecycle, connectivity = conn.execute(
            sa.text(
                "SELECT lifecycle_status, connectivity_status FROM device WHERE id = 1"
            )
        ).one()
        assert lifecycle == "active"
        assert connectivity == "online"
        for device_id, p0_status in ((2, "disabled"), (3, "retired")):
            lifecycle, connectivity = conn.execute(
                sa.text(
                    "SELECT lifecycle_status, connectivity_status "
                    "FROM device WHERE id = :id"
                ),
                {"id": device_id},
            ).one()
            assert lifecycle == p0_status
            assert connectivity == "offline"

    _alembic(
        db_url, "0005_p1b1_thing_model_lifecycle", action="downgrade"
    )
    columns = {
        col["name"]: col for col in sa.inspect(engine).get_columns("device")
    }
    assert "status" in columns
    # 0006 restores the P0 column; 0005-owned columns remain until 0005's own
    # downgrade removes them.
    assert "lifecycle_status" in columns
    assert "connectivity_status" in columns
    # Downgrade parity: P0 ``status`` is NOT NULL without a server default,
    # connectivity is nullable again, lifecycle keeps 0005's default.
    assert columns["status"]["nullable"] is False
    assert columns["status"]["default"] is None
    assert columns["connectivity_status"]["nullable"] is True
    assert columns["lifecycle_status"]["default"] is not None
    with engine.connect() as conn:
        assert (
            conn.execute(sa.text("SELECT status FROM device WHERE id = 1")).scalar()
            == "online"
        )
        assert (
            conn.execute(sa.text("SELECT status FROM device WHERE id = 2")).scalar()
            == "disabled"
        )
        assert (
            conn.execute(sa.text("SELECT status FROM device WHERE id = 3")).scalar()
            == "retired"
        )

    _alembic(db_url, "0006_p1b1_drop_device_status")
    columns = {
        col["name"]: col for col in sa.inspect(engine).get_columns("device")
    }
    assert "status" not in columns
    assert columns["connectivity_status"]["nullable"] is False
    assert columns["lifecycle_status"]["default"] is None


def test_empty_thing_model_seeds_default_schema(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'empty.db'}"
    _alembic(db_url, "0004_p1_api_keys")
    engine = sa.create_engine(db_url)
    _seed_p0(engine, thing_model="{}")

    _alembic(db_url, "0005_p1b1_thing_model_lifecycle")

    with engine.connect() as conn:
        model = conn.execute(
            sa.text("SELECT model FROM thing_model_version WHERE product_id = 1")
        ).scalar()
        snapshot = conn.execute(
            sa.text("SELECT thing_model FROM product WHERE id = 1")
        ).scalar()
        assert json.loads(model) == DEFAULT_MODEL
        assert json.loads(snapshot) == json.loads(model)
        assert (
            conn.execute(
                sa.text("SELECT current_model_version_id FROM product WHERE id = 1")
            ).scalar()
            is not None
        )


def test_non_empty_legacy_model_is_normalized_to_v2(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'legacy-model.db'}"
    _alembic(db_url, "0004_p1_api_keys")
    engine = sa.create_engine(db_url)
    _seed_p0(
        engine,
        thing_model=json.dumps(
            {
                "properties": [
                    {"key": "t", "name": "T", "type": "number"},
                    {"key": "s", "name": "S", "type": "string", "access": "rw"},
                ],
                "legacy": {"kept": True},
            }
        ),
    )

    _alembic(db_url, "0005_p1b1_thing_model_lifecycle")

    with engine.connect() as conn:
        model = json.loads(
            conn.execute(
                sa.text("SELECT model FROM thing_model_version WHERE product_id = 1")
            ).scalar()
        )
        snapshot = json.loads(
            conn.execute(
                sa.text("SELECT thing_model FROM product WHERE id = 1")
            ).scalar()
        )
    assert model["schemaVersion"] == 2
    assert model["events"] == []
    assert model["services"] == []
    assert [item["key"] for item in model["properties"]] == ["t", "s"]
    assert model["properties"][0]["access"] == "r"
    assert model["properties"][1]["access"] == "rw"
    # Unknown legacy keys survive the lenient normalizer.
    assert model["legacy"] == {"kept": True}
    assert snapshot == model


def test_non_object_model_becomes_default_without_error(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'non-object.db'}"
    _alembic(db_url, "0004_p1_api_keys")
    engine = sa.create_engine(db_url)
    _seed_p0(engine, thing_model="[]")

    # A parseable non-object snapshot must not abort the migration (and must
    # not leave product output unrenderable).
    _alembic(db_url, "0005_p1b1_thing_model_lifecycle")

    with engine.connect() as conn:
        model = json.loads(
            conn.execute(
                sa.text("SELECT model FROM thing_model_version WHERE product_id = 1")
            ).scalar()
        )
        snapshot = json.loads(
            conn.execute(
                sa.text("SELECT thing_model FROM product WHERE id = 1")
            ).scalar()
        )
        pointer = conn.execute(
            sa.text("SELECT current_model_version_id FROM product WHERE id = 1")
        ).scalar()
    assert model == DEFAULT_MODEL
    assert isinstance(snapshot, dict)
    assert snapshot == DEFAULT_MODEL
    assert pointer is not None
