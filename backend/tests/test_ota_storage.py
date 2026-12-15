"""OTA storage, signing, config and migration primitives."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import sqlalchemy as sa
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

import induhub.models  # noqa: F401
from induhub.core.config import Settings
from induhub.core.db import Base
from induhub.core.errors import AppError
from induhub.modules.ota import storage as storage_module
from induhub.modules.ota.models import OtaJob, OtaTarget
from induhub.modules.ota.signing import (
    SigningKey,
    load_signing_key,
    sign_digest,
    verify_signature,
)
from induhub.modules.ota.storage import (
    MAX_CHUNK_BYTES,
    OtaStorage,
    content_range_header,
    unsatisfied_range_header,
)

BACKEND = Path(__file__).resolve().parents[1]
REVISION = "0013_p2b_ota"
PREVIOUS = "0012_p2a_device_certificates"
OTA_TABLES = {"ota_package", "ota_upload", "ota_job", "ota_target"}


def _storage(tmp_path: Path) -> OtaStorage:
    storage = OtaStorage(tmp_path / "ota")
    storage.ensure_ready()
    return storage


def _create_upload(storage: OtaStorage, upload_id: str = "upload-1") -> Path:
    path = storage.upload_path(upload_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


def test_ensure_ready_creates_root_and_subdirectories(tmp_path):
    storage = OtaStorage(tmp_path / "ota")
    storage.ensure_ready()
    assert (tmp_path / "ota" / "uploads").is_dir()
    assert (tmp_path / "ota" / "packages").is_dir()


def test_append_at_correct_offset_and_resume_after_restart(tmp_path):
    storage = _storage(tmp_path)
    path = _create_upload(storage)

    assert storage.append("upload-1", 0, b"hello", max_bytes=1024) == 5
    assert storage.append("upload-1", 5, b" world", max_bytes=1024) == 11
    assert path.read_bytes() == b"hello world"

    # A fresh instance pointed at the same root continues from the durable
    # size, as it would after an API restart.
    resumed = OtaStorage(tmp_path / "ota")
    assert resumed.append("upload-1", 11, b"!", max_bytes=1024) == 12
    assert path.read_bytes() == b"hello world!"


def test_append_rejects_wrong_offset(tmp_path):
    storage = _storage(tmp_path)
    _create_upload(storage)
    storage.append("upload-1", 0, b"abc", max_bytes=1024)

    with pytest.raises(AppError) as caught:
        storage.append("upload-1", 2, b"x", max_bytes=1024)

    assert caught.value.code == "OTA_UPLOAD_OFFSET"
    assert caught.value.status_code == 409
    assert caught.value.details == {"expected": 3, "received": 2}
    assert storage.size(storage.relative_upload_path("upload-1")) == 3


def test_append_rejects_missing_upload(tmp_path):
    storage = _storage(tmp_path)
    with pytest.raises(AppError) as caught:
        storage.append("missing", 0, b"x", max_bytes=1024)
    assert caught.value.code == "OTA_UPLOAD_NOT_FOUND"
    assert caught.value.status_code == 404


def test_append_enforces_chunk_limit(tmp_path, monkeypatch):
    storage = _storage(tmp_path)
    _create_upload(storage)
    monkeypatch.setattr(storage_module, "MAX_CHUNK_BYTES", 4)

    with pytest.raises(AppError) as caught:
        storage.append("upload-1", 0, b"12345", max_bytes=1024)

    assert caught.value.code == "OTA_CHUNK_TOO_LARGE"
    assert caught.value.status_code == 413
    assert caught.value.details == {"max_chunk_bytes": 4}
    assert storage.size(storage.relative_upload_path("upload-1")) == 0


def test_append_enforces_total_limit_across_chunks(tmp_path):
    storage = _storage(tmp_path)
    path = _create_upload(storage)
    storage.append("upload-1", 0, b"abcd", max_bytes=6)

    with pytest.raises(AppError) as caught:
        storage.append("upload-1", 4, b"efg", max_bytes=6)

    assert caught.value.code == "OTA_TOO_LARGE"
    assert caught.value.status_code == 413
    assert path.read_bytes() == b"abcd"

    # A chunk that exactly fills the limit is still accepted.
    assert storage.append("upload-1", 4, b"ef", max_bytes=6) == 6
    assert path.read_bytes() == b"abcdef"


def test_sha256_and_size_match_stored_bytes(tmp_path):
    storage = _storage(tmp_path)
    path = _create_upload(storage)
    payload = b"firmware-bytes" * 1000
    storage.append("upload-1", 0, payload, max_bytes=1024 * 1024)
    relative = storage.relative_upload_path("upload-1")

    assert storage.size(relative) == len(payload)
    assert storage.sha256(relative) == hashlib.sha256(payload).hexdigest()
    assert storage.sha256_digest(relative) == hashlib.sha256(payload).digest()
    assert len(storage.sha256_digest(relative)) == 32
    assert path.stat().st_size == len(payload)


def test_append_preserves_binary_bytes(tmp_path):
    """Windows CRT newline translation must not touch upload bytes."""
    storage = _storage(tmp_path)
    path = _create_upload(storage)
    payload = b"line1\nline2\r\n\x00\x00end\n"
    relative = storage.relative_upload_path("upload-1")

    size = storage.append("upload-1", 0, payload, max_bytes=1024)

    assert size == len(payload)
    assert path.read_bytes() == payload
    assert storage.size(relative) == len(payload)
    assert storage.sha256(relative) == hashlib.sha256(payload).hexdigest()

    continuation = b"\x00tail\r\n"
    assert (
        storage.append("upload-1", size, continuation, max_bytes=1024)
        == size + len(continuation)
    )
    assert path.read_bytes() == payload + continuation


def test_append_accepts_exact_8_mib_chunk_and_rejects_one_more(tmp_path):
    storage = _storage(tmp_path)
    _create_upload(storage)
    payload = b"x" * MAX_CHUNK_BYTES

    assert (
        storage.append("upload-1", 0, payload, max_bytes=MAX_CHUNK_BYTES * 2)
        == MAX_CHUNK_BYTES
    )
    with pytest.raises(AppError) as caught:
        storage.append(
            "upload-1",
            MAX_CHUNK_BYTES,
            b"x" * (MAX_CHUNK_BYTES + 1),
            max_bytes=MAX_CHUNK_BYTES * 2,
        )

    assert caught.value.code == "OTA_CHUNK_TOO_LARGE"
    assert storage.size(storage.relative_upload_path("upload-1")) == MAX_CHUNK_BYTES


def test_concurrent_append_at_same_offset_one_wins_one_conflicts(tmp_path):
    """Outcome is deterministic; actual lock contention is timing-dependent.

    The barrier makes a genuine overlap likely, exercising the OS lock.  Even
    if the threads serialize, the second append must still see offset 0
    against a non-empty file and return 409, so the assertions do not depend
    on scheduler order.
    """
    storage = _storage(tmp_path)
    path = _create_upload(storage)
    barrier = threading.Barrier(2)
    results: list[tuple] = []
    payloads = [b"a" * 64, b"b" * 64]

    def worker(payload: bytes) -> None:
        barrier.wait()
        try:
            size = storage.append("upload-1", 0, payload, max_bytes=1024)
            results.append(("ok", size, payload))
        except AppError as exc:
            results.append(("error", exc.code, exc.status_code))

    threads = [threading.Thread(target=worker, args=(p,)) for p in payloads]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    winners = [result for result in results if result[0] == "ok"]
    losers = [result for result in results if result[0] == "error"]
    assert len(winners) == 1
    assert len(losers) == 1
    assert losers[0][1:] == ("OTA_UPLOAD_OFFSET", 409)
    assert path.read_bytes() in payloads


def test_move_upload_to_package_is_atomic_and_returns_relative_path(tmp_path):
    # Use an absolute root to prove stored paths stay relative to it.
    root = (tmp_path / "ota").resolve()
    storage = OtaStorage(root)
    storage.ensure_ready()
    source = _create_upload(storage)
    storage.append("upload-1", 0, b"package-data", max_bytes=1024)

    relative = storage.move_upload_to_package("upload-1", 7, 42)

    assert relative == "packages/7/42.bin"
    destination = storage.package_path(7, 42)
    assert destination.is_absolute()
    assert destination.read_bytes() == b"package-data"
    assert not source.exists()
    assert storage.sha256(relative) == hashlib.sha256(b"package-data").hexdigest()
    leftovers = [p for p in destination.parent.iterdir() if p != destination]
    assert leftovers == []


def test_move_upload_to_package_requires_upload(tmp_path):
    storage = _storage(tmp_path)
    with pytest.raises(AppError) as caught:
        storage.move_upload_to_package("missing", 1, 1)
    assert caught.value.code == "OTA_UPLOAD_NOT_FOUND"


def test_delete_is_idempotent(tmp_path):
    storage = _storage(tmp_path)
    path = _create_upload(storage)
    relative = storage.relative_upload_path("upload-1")
    storage.delete(relative)
    assert not path.exists()
    storage.delete(relative)


@pytest.mark.parametrize(
    "bad_id",
    ["..", "../escape", "a/b", "a\\b", "", ".hidden", "x" * 65],
)
def test_upload_path_rejects_traversal_ids(tmp_path, bad_id):
    storage = _storage(tmp_path)
    with pytest.raises(ValueError):
        storage.upload_path(bad_id)


def test_package_path_rejects_traversal_components(tmp_path):
    storage = _storage(tmp_path)
    with pytest.raises(ValueError):
        storage.package_path("1/2", 3)
    with pytest.raises(ValueError):
        storage.package_path(1, "..")
    with pytest.raises(ValueError):
        storage.package_path(1, "../2")


@pytest.mark.parametrize(
    "bad_path",
    [
        "/etc/passwd",
        "C:/outside.bin",
        "packages/C:/outside.bin",
        "../outside.bin",
        "packages/../../outside.bin",
        "packages\\outside.bin",
        "packages//outside.bin",
        "packages/./outside.bin",
    ],
)
def test_resolve_stored_rejects_unsafe_paths(tmp_path, bad_path):
    storage = _storage(tmp_path)
    with pytest.raises(ValueError):
        storage.resolve_stored(bad_path)


def test_resolve_stored_rejects_symlink_escape(tmp_path):
    root = (tmp_path / "ota").resolve()
    storage = OtaStorage(root)
    storage.ensure_ready()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.bin").write_bytes(b"secret")
    link = root / "packages" / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        if os.name != "nt":
            pytest.skip(f"symlinks unavailable: {exc}")
        # Windows without symlink privilege can still create a junction,
        # which Path.resolve() also follows.
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            pytest.skip(f"directory links unavailable: {exc}")

    with pytest.raises(ValueError):
        storage.resolve_stored("packages/escape/secret.bin")


def test_missing_artifact_is_404_app_error(tmp_path):
    storage = _storage(tmp_path)
    relative = "packages/9/9.bin"
    calls = (
        lambda: storage.size(relative),
        lambda: storage.sha256(relative),
        lambda: storage.sha256_digest(relative),
        lambda: storage.open_range(relative, 0, 1),
        lambda: list(storage.iter_range(relative, 0, 1)),
    )
    for call in calls:
        with pytest.raises(AppError) as caught:
            call()
        assert caught.value.code == "OTA_ARTIFACT_MISSING"
        assert caught.value.status_code == 404


def test_open_range_is_inclusive_and_clamped(tmp_path):
    storage = _storage(tmp_path)
    _create_upload(storage)
    storage.append("upload-1", 0, b"0123456789", max_bytes=1024)
    relative = storage.relative_upload_path("upload-1")

    assert storage.open_range(relative, 0, 3) == b"0123"
    assert storage.open_range(relative, 5, 5) == b"5"
    # An end past EOF is clamped to the final byte.
    assert storage.open_range(relative, 8, 99) == b"89"


def test_open_range_rejects_out_of_bounds(tmp_path):
    storage = _storage(tmp_path)
    _create_upload(storage)
    storage.append("upload-1", 0, b"abc", max_bytes=1024)
    relative = storage.relative_upload_path("upload-1")

    for start, end in ((3, 3), (4, 5), (-1, 1), (2, 1)):
        with pytest.raises(AppError) as caught:
            storage.open_range(relative, start, end)
        assert caught.value.code == "OTA_RANGE_INVALID"
        assert caught.value.status_code == 416


def test_open_range_caps_single_allocation(tmp_path, monkeypatch):
    storage = _storage(tmp_path)
    _create_upload(storage)
    storage.append("upload-1", 0, b"abcde", max_bytes=1024)
    monkeypatch.setattr(storage_module, "MAX_CHUNK_BYTES", 3)

    with pytest.raises(AppError) as caught:
        storage.open_range(storage.relative_upload_path("upload-1"), 0, 4)

    assert caught.value.code == "OTA_RANGE_TOO_LARGE"
    assert caught.value.status_code == 413


def test_iter_range_streams_in_bounded_chunks(tmp_path):
    storage = _storage(tmp_path)
    _create_upload(storage)
    storage.append("upload-1", 0, b"0123456789", max_bytes=1024)
    relative = storage.relative_upload_path("upload-1")

    assert list(storage.iter_range(relative, 0, 9, chunk_size=4)) == [
        b"0123",
        b"4567",
        b"89",
    ]
    assert list(storage.iter_range(relative, 8, 99, chunk_size=4)) == [b"89"]
    with pytest.raises(ValueError):
        storage.iter_range(relative, 0, 1, chunk_size=0)


def test_iter_range_caps_chunk_size_above_8_mib(tmp_path):
    storage = _storage(tmp_path)
    _create_upload(storage)
    storage.append("upload-1", 0, b"z" * MAX_CHUNK_BYTES, max_bytes=MAX_CHUNK_BYTES * 2)
    storage.append("upload-1", MAX_CHUNK_BYTES, b"z", max_bytes=MAX_CHUNK_BYTES * 2)
    relative = storage.relative_upload_path("upload-1")

    lengths = [
        len(block)
        for block in storage.iter_range(
            relative,
            0,
            MAX_CHUNK_BYTES,
            chunk_size=MAX_CHUNK_BYTES * 2,
        )
    ]

    assert lengths == [MAX_CHUNK_BYTES, 1]


def test_content_range_header_helpers():
    assert content_range_header(0, 3, 10) == "bytes 0-3/10"
    assert unsatisfied_range_header(10) == "bytes */10"


# ---------------------------------------------------------------------------
# Signing
# ---------------------------------------------------------------------------


def _write_key(path: Path, key, *, password: bytes | None = None) -> Path:
    encryption = (
        serialization.NoEncryption()
        if password is None
        else serialization.BestAvailableEncryption(password)
    )
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            encryption,
        )
    )
    return path


@pytest.fixture
def signing_key(tmp_path):
    path = _write_key(tmp_path / "signing.key", ed25519.Ed25519PrivateKey.generate())
    return load_signing_key(path)


def test_load_signing_key_exposes_public_pem_without_key_material(
    tmp_path, signing_key
):
    assert isinstance(signing_key, SigningKey)
    assert signing_key.public_pem.startswith("-----BEGIN PUBLIC KEY-----")
    assert "PRIVATE KEY" not in repr(signing_key)
    assert signing_key.public_pem.endswith("-----END PUBLIC KEY-----\n")


@pytest.mark.parametrize("path_value", [None, "", "does-not-exist.key"])
def test_load_signing_key_missing_is_503(tmp_path, path_value):
    value = path_value
    if value == "does-not-exist.key":
        value = str(tmp_path / value)
    with pytest.raises(AppError) as caught:
        load_signing_key(value)
    assert caught.value.code == "OTA_SIGNING_UNAVAILABLE"
    assert caught.value.message == "OTA 签名未配置"
    assert caught.value.status_code == 503


def test_load_signing_key_invalid_pem_is_503(tmp_path):
    path = tmp_path / "bad.key"
    path.write_text("not a key")
    with pytest.raises(AppError) as caught:
        load_signing_key(path)
    assert caught.value.code == "OTA_SIGNING_UNAVAILABLE"


def test_load_signing_key_rejects_non_ed25519(tmp_path):
    ec_key = ec.generate_private_key(ec.SECP256R1())
    path = _write_key(tmp_path / "ec.key", ec_key)
    with pytest.raises(AppError) as caught:
        load_signing_key(path)
    assert caught.value.code == "OTA_SIGNING_UNAVAILABLE"


def test_load_signing_key_rejects_encrypted_key(tmp_path):
    key = ed25519.Ed25519PrivateKey.generate()
    path = _write_key(tmp_path / "encrypted.key", key, password=b"secret")
    with pytest.raises(AppError) as caught:
        load_signing_key(path)
    assert caught.value.code == "OTA_SIGNING_UNAVAILABLE"


def test_sign_and_verify_round_trip(signing_key):
    digest = hashlib.sha256(b"firmware").digest()
    signature = sign_digest(signing_key, digest)

    assert len(digest) == 32
    assert len(signature) == 128
    int(signature, 16)
    assert verify_signature(signing_key.public_pem, digest, signature)


def test_verify_rejects_hex_encoded_digest(signing_key):
    digest = hashlib.sha256(b"firmware").digest()
    signature = sign_digest(signing_key, digest)

    # Signing/verifying the 64-character ASCII hex form is the wrong contract.
    assert not verify_signature(
        signing_key.public_pem, digest.hex().encode("ascii"), signature
    )


def test_sign_and_verify_reject_non_32_byte_digests(signing_key):
    digest = hashlib.sha256(b"firmware").digest()
    signature = sign_digest(signing_key, digest)

    for bad_digest in (b"", b"x" * 31, b"x" * 33, digest.hex().encode("ascii")):
        with pytest.raises(ValueError):
            sign_digest(signing_key, bad_digest)
        assert not verify_signature(signing_key.public_pem, bad_digest, signature)


def test_verify_rejects_tampered_digest_signature_and_hex(signing_key):
    digest = hashlib.sha256(b"firmware").digest()
    signature = sign_digest(signing_key, digest)

    assert not verify_signature(
        signing_key.public_pem, hashlib.sha256(b"other").digest(), signature
    )
    tampered = ("0" if signature[0] != "0" else "1") + signature[1:]
    assert not verify_signature(signing_key.public_pem, digest, tampered)
    assert not verify_signature(signing_key.public_pem, digest, "not-hex")
    assert not verify_signature("not a pem", digest, signature)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


def test_ota_config_defaults(monkeypatch):
    for name in (
        "INDUHUB_OTA_STORAGE_DIR",
        "INDUHUB_OTA_MAX_BYTES",
        "INDUHUB_OTA_SIGNING_KEY_FILE",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert settings.ota_storage_dir == "./ota-storage"
    assert settings.ota_max_bytes == 536870912
    assert settings.ota_signing_key_file is None


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------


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


def _index_signature(db_url: str, table: str) -> set[tuple[bool, tuple[str, ...]]]:
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            return {
                (
                    bool(row[2]),
                    tuple(
                        col[2]
                        for col in conn.execute(
                            sa.text(f"PRAGMA index_info('{row[1]}')")
                        )
                    ),
                )
                for row in conn.execute(sa.text(f"PRAGMA index_list('{table}')"))
            }
    finally:
        engine.dispose()


def _foreign_keys(db_url: str, table: str) -> set[tuple[str, str, str]]:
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


def test_documented_status_vocabulary_fits_columns():
    job_statuses = {
        "pending",
        "running",
        "completed",
        "failed",
        "cancelled",
        "rollback_requested",
        "rolled_back",
    }
    target_statuses = {
        "pending",
        "dispatched",
        "downloading",
        "verifying",
        "applying",
        "success",
        "failed",
        "cancelled",
        "rollback_pending",
        "rolled_back",
    }
    job_width = OtaJob.__table__.c.status.type.length
    target_width = OtaTarget.__table__.c.status.type.length

    assert job_width == 32
    assert target_width == 24
    assert all(len(status) <= job_width for status in job_statuses)
    assert all(len(status) <= target_width for status in target_statuses)


def test_ota_migration_round_trip_and_schema(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'ota-migrate.db'}"

    _alembic(db_url, REVISION)
    assert OTA_TABLES <= _tables(db_url)

    assert _columns(db_url, "ota_package") == {
        "id": "INTEGER",
        "tenant_id": "INTEGER",
        "name": "VARCHAR(128)",
        "version": "VARCHAR(64)",
        "file_name": "VARCHAR(255)",
        "size_bytes": "BIGINT",
        "sha256": "VARCHAR(64)",
        "signature": "VARCHAR(128)",
        "storage_path": "VARCHAR(255)",
        "status": "VARCHAR(16)",
        "created_at": "DATETIME",
        "created_by": "INTEGER",
    }
    upload_columns = _columns(db_url, "ota_upload")
    assert upload_columns["id"] == "VARCHAR(36)"
    assert upload_columns["file_name"] == "VARCHAR(255)"
    assert upload_columns["received_bytes"] == "BIGINT"
    job_columns = _columns(db_url, "ota_job")
    assert job_columns["status"] == "VARCHAR(32)"
    assert job_columns["rollout_percent"] == "INTEGER"
    target_columns = _columns(db_url, "ota_target")
    assert target_columns["status"] == "VARCHAR(24)"
    assert target_columns["error"] == "VARCHAR(512)"
    assert "error" not in _not_null_columns(db_url, "ota_target")

    assert (True, ("job_id", "device_id")) in _index_signature(db_url, "ota_target")
    assert (False, ("tenant_id",)) in _index_signature(db_url, "ota_job")
    assert (False, ("package_id",)) in _index_signature(db_url, "ota_job")
    assert (False, ("device_id",)) in _index_signature(db_url, "ota_target")

    assert ("tenant_id", "tenant", "id") in _foreign_keys(db_url, "ota_package")
    assert ("package_id", "ota_package", "id") in _foreign_keys(db_url, "ota_job")
    assert ("job_id", "ota_job", "id") in _foreign_keys(db_url, "ota_target")
    assert ("device_id", "device", "id") in _foreign_keys(db_url, "ota_target")

    # Existing rows are removed with their tables on downgrade and the schema
    # can be recreated cleanly.
    engine = _engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO tenant (id, code, name, status, created_at) "
                "VALUES (1, 'default', 'Default', 'active', '2026-11-23')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO ota_package (id, tenant_id, name, version, "
                "file_name, size_bytes, sha256, signature, storage_path, "
                "status, created_at, created_by) VALUES (1, 1, 'fw', '1.0', "
                "'fw.bin', 4, :sha, :sig, 'packages/1/1.bin', 'ready', "
                "'2026-11-23', NULL)"
            ),
            {"sha": "a" * 64, "sig": "b" * 128},
        )
    engine.dispose()

    _alembic(db_url, PREVIOUS, action="downgrade")
    assert not (OTA_TABLES & _tables(db_url))

    _alembic(db_url, REVISION)
    assert OTA_TABLES <= _tables(db_url)
    engine = _engine(db_url)
    try:
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM ota_package")).scalar() == 0
    finally:
        engine.dispose()


def test_ota_models_match_migration_schema(tmp_path):
    migrated_url = f"sqlite:///{tmp_path / 'migrated.db'}"
    model_url = f"sqlite:///{tmp_path / 'models.db'}"
    _alembic(migrated_url, REVISION)

    engine = _engine(model_url)
    Base.metadata.create_all(engine)
    engine.dispose()

    for table in OTA_TABLES:
        assert _columns(migrated_url, table) == _columns(model_url, table), table
        assert _not_null_columns(migrated_url, table) == _not_null_columns(
            model_url, table
        ), table
        assert _index_signature(migrated_url, table) == _index_signature(
            model_url, table
        ), table
        assert _foreign_keys(migrated_url, table) == _foreign_keys(
            model_url, table
        ), table
