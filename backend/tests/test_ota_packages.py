"""OTA package API: resumable uploads, signing, listing and deletion."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from sqlalchemy import select

from induhub.core.config import settings
from induhub.modules.iam.models import Role
from induhub.modules.ota.models import OtaJob, OtaPackage, OtaUpload
from induhub.modules.ota.signing import verify_signature
from induhub.modules.ota.storage import MAX_CHUNK_BYTES, OtaStorage
from induhub.modules.tenant.schemas import TenantCreate
from induhub.modules.tenant.service import create_tenant

BASE = "/api/v1/ota"
UPLOAD_FIELDS = {
    "upload_id",
    "name",
    "version",
    "size_bytes",
    "received_bytes",
    "status",
    "max_chunk_bytes",
}
PACKAGE_FIELDS = {
    "id",
    "name",
    "version",
    "file_name",
    "size_bytes",
    "sha256",
    "signature",
    "status",
    "created_at",
}


@pytest.fixture
def ota_env(tmp_path, monkeypatch):
    """Point the API at a temporary storage root and a fresh Ed25519 key."""
    root = tmp_path / "ota-storage"
    key = ed25519.Ed25519PrivateKey.generate()
    key_path = tmp_path / "ota-signing.key"
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    monkeypatch.setattr(settings, "ota_storage_dir", str(root))
    monkeypatch.setattr(settings, "ota_max_bytes", 64 * 1024 * 1024)
    monkeypatch.setattr(settings, "ota_signing_key_file", str(key_path))
    return SimpleNamespace(root=root, key=key, key_path=key_path)


def _create_upload(
    client,
    headers,
    size_bytes,
    *,
    name="firmware",
    version="1.0.0",
    file_name=None,
):
    body = {"name": name, "version": version, "size_bytes": size_bytes}
    if file_name is not None:
        body["file_name"] = file_name
    return client.post(f"{BASE}/uploads", headers=headers, json=body)


def _append(client, headers, upload_id, offset, data):
    return client.put(
        f"{BASE}/uploads/{upload_id}",
        params={"offset": offset},
        content=data,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )


def _complete(client, headers, upload_id):
    return client.post(f"{BASE}/uploads/{upload_id}/complete", headers=headers)


def _store_package(client, headers, payload, **kwargs):
    created = _create_upload(client, headers, len(payload), **kwargs)
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    appended = _append(client, headers, upload_id, 0, payload)
    assert appended.status_code == 200, appended.text
    completed = _complete(client, headers, upload_id)
    assert completed.status_code == 201, completed.text
    return completed.json()


def _tenant_headers(client, db, code="TENANTB", username="tenantb"):
    create_tenant(
        db,
        TenantCreate(
            code=code,
            name=code,
            admin_username=username,
            admin_password=f"{username}123",
        ),
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _stored_path(relative: str) -> Path:
    return OtaStorage(settings.ota_storage_dir).resolve_stored(relative)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_upload_append_complete_list_and_get(client, auth_headers, ota_env, db):
    payload = b"\x00firmware\nbinary\r\n" + bytes(range(256)) * 16
    split = len(payload) // 2

    created = _create_upload(
        client, auth_headers, len(payload), name="Firmware", file_name="fw.bin"
    )
    assert created.status_code == 201, created.text
    upload = created.json()
    assert set(upload) == UPLOAD_FIELDS
    assert upload["received_bytes"] == 0
    assert upload["status"] == "uploading"
    assert upload["max_chunk_bytes"] == MAX_CHUNK_BYTES
    upload_id = upload["upload_id"]

    first = _append(client, auth_headers, upload_id, 0, payload[:split])
    assert first.status_code == 200, first.text
    assert first.json() == {"upload_id": upload_id, "received_bytes": split}

    # Resume from the offset reported by GET rather than assuming it.
    resumed = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["received_bytes"] == split

    second = _append(
        client, auth_headers, upload_id, resumed.json()["received_bytes"], payload[split:]
    )
    assert second.status_code == 200, second.text
    assert second.json()["received_bytes"] == len(payload)

    completed = _complete(client, auth_headers, upload_id)
    assert completed.status_code == 201, completed.text
    package = completed.json()
    assert set(package) == PACKAGE_FIELDS
    assert package["name"] == "Firmware"
    assert package["version"] == "1.0.0"
    assert package["file_name"] == "fw.bin"
    assert package["size_bytes"] == len(payload)
    assert package["sha256"] == hashlib.sha256(payload).hexdigest()
    assert len(package["signature"]) == 128
    int(package["signature"], 16)
    assert package["status"] == "ready"
    assert "PRIVATE" not in completed.text
    upload_row = db.get(OtaUpload, upload_id)
    assert upload_row is not None
    assert upload_row.file_name == "fw.bin"
    assert upload_row.status == "completed"
    # Completion consumes the in-progress artifact.
    assert not (ota_env.root / "uploads" / f"{upload_id}.part").exists()

    public = client.get(f"{BASE}/public-key", headers=auth_headers)
    assert public.status_code == 200, public.text
    assert public.json()["algorithm"] == "ed25519"
    assert public.json()["public_key_pem"].startswith("-----BEGIN PUBLIC KEY-----")
    assert "PRIVATE" not in public.text
    assert verify_signature(
        public.json()["public_key_pem"],
        hashlib.sha256(payload).digest(),
        package["signature"],
    )

    finished = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "completed"

    listed = client.get(f"{BASE}/packages", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["items"]] == [package["id"]]

    fetched = client.get(f"{BASE}/packages/{package['id']}", headers=auth_headers)
    assert fetched.status_code == 200, fetched.text
    fetched_package = fetched.json()
    # SQLite drops timezone information on a round trip, so compare every
    # field except the timestamp representation.
    assert {
        key: value for key, value in fetched_package.items() if key != "created_at"
    } == {key: value for key, value in package.items() if key != "created_at"}
    assert fetched_package["created_at"]

    row = db.scalar(select(OtaPackage).where(OtaPackage.id == package["id"]))
    assert row is not None
    assert _stored_path(row.storage_path).read_bytes() == payload


# ---------------------------------------------------------------------------
# Offset, size and completion rules
# ---------------------------------------------------------------------------


def test_wrong_offset_is_409(client, auth_headers, ota_env):
    created = _create_upload(client, auth_headers, 10)
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"abcd").status_code == 200

    response = _append(client, auth_headers, upload_id, 2, b"x")
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "OTA_UPLOAD_OFFSET"
    assert response.json()["details"] == {"expected": 4, "received": 2}
    assert (ota_env.root / "uploads" / f"{upload_id}.part").read_bytes() == b"abcd"


def test_upload_reconciles_stale_db_offset_and_resumes(client, auth_headers, ota_env):
    payload = b"abcdefghij"
    created = _create_upload(client, auth_headers, len(payload))
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    part = ota_env.root / "uploads" / f"{upload_id}.part"
    assert _append(client, auth_headers, upload_id, 0, payload[:4]).status_code == 200

    # Simulate a crash after storage.append fsynced but before the offset
    # commit: the file is ahead of the DB row.
    with open(part, "ab") as handle:
        handle.write(payload[4:7])

    reported = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert reported.status_code == 200, reported.text
    assert reported.json()["received_bytes"] == 7

    stale = _append(client, auth_headers, upload_id, 4, payload[7:])
    assert stale.status_code == 409, stale.text
    assert stale.json()["details"] == {"expected": 7, "received": 4}

    resumed = _append(client, auth_headers, upload_id, 7, payload[7:])
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["received_bytes"] == len(payload)

    completed = _complete(client, auth_headers, upload_id)
    assert completed.status_code == 201, completed.text
    assert completed.json()["sha256"] == hashlib.sha256(payload).hexdigest()


def test_append_reconciles_durable_offset_without_a_prior_get(
    client, auth_headers, ota_env
):
    payload = b"abcdefghij"
    created = _create_upload(client, auth_headers, len(payload))
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    part = ota_env.root / "uploads" / f"{upload_id}.part"
    assert _append(client, auth_headers, upload_id, 0, payload[:4]).status_code == 200

    with open(part, "ab") as handle:
        handle.write(payload[4:7])

    # Resume directly at the durable offset; no GET reconciliation first.
    resumed = _append(client, auth_headers, upload_id, 7, payload[7:])
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["received_bytes"] == len(payload)
    assert part.read_bytes() == payload


def test_complete_adopts_durable_size_after_crash(client, auth_headers, ota_env):
    payload = b"firmware-image"
    created = _create_upload(client, auth_headers, len(payload))
    upload_id = created.json()["upload_id"]
    part = ota_env.root / "uploads" / f"{upload_id}.part"
    assert _append(client, auth_headers, upload_id, 0, payload[:5]).status_code == 200

    with open(part, "ab") as handle:
        handle.write(payload[5:])

    completed = _complete(client, auth_headers, upload_id)
    assert completed.status_code == 201, completed.text
    assert completed.json()["sha256"] == hashlib.sha256(payload).hexdigest()

    upload_row = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert upload_row.json()["status"] == "completed"


def test_complete_recovers_artifact_moved_before_commit(
    client, auth_headers, admin, ota_env, db
):
    payload = b"recover-me"
    created = _create_upload(client, auth_headers, len(payload))
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, payload).status_code == 200
    part = ota_env.root / "uploads" / f"{upload_id}.part"

    # Simulate a crash after the atomic move but before the package row
    # commit: the part is gone and a same-size orphan sits under packages/.
    packages_dir = ota_env.root / "packages" / str(admin.tenant_id)
    packages_dir.mkdir(parents=True, exist_ok=True)
    orphan = packages_dir / "999999.bin"
    os.replace(part, orphan)
    assert not part.exists() and orphan.is_file()

    completed = _complete(client, auth_headers, upload_id)
    assert completed.status_code == 201, completed.text
    package = completed.json()
    assert package["sha256"] == hashlib.sha256(payload).hexdigest()

    row = db.get(OtaPackage, package["id"])
    assert row is not None
    assert _stored_path(row.storage_path).read_bytes() == payload
    assert not orphan.exists()
    assert not part.exists()


def test_complete_with_truncated_artifact_is_422(client, auth_headers, ota_env):
    created = _create_upload(client, auth_headers, 5)
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"abcde").status_code == 200
    (ota_env.root / "uploads" / f"{upload_id}.part").write_bytes(b"ab")

    response = _complete(client, auth_headers, upload_id)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "OTA_UPLOAD_INCOMPLETE"
    assert response.json()["details"] == {"received_bytes": 2, "size_bytes": 5}


def test_chunk_larger_than_8_mib_is_413(client, auth_headers, ota_env):
    payload = b"x" * (MAX_CHUNK_BYTES + 1)
    created = _create_upload(client, auth_headers, len(payload))
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]

    response = _append(client, auth_headers, upload_id, 0, payload)
    assert response.status_code == 413, response.text
    assert response.json()["code"] == "OTA_CHUNK_TOO_LARGE"
    assert (ota_env.root / "uploads" / f"{upload_id}.part").stat().st_size == 0


def test_unauthenticated_chunk_is_401_before_body_read(client, ota_env):
    response = client.put(
        f"{BASE}/uploads/unknown",
        params={"offset": 0},
        content=b"x" * (MAX_CHUNK_BYTES + 1),
    )
    assert response.status_code == 401, response.text
    assert response.json()["code"] == "AUTH_MISSING_TOKEN"


def test_upload_cannot_exceed_configured_max_bytes(
    client, auth_headers, ota_env, monkeypatch
):
    monkeypatch.setattr(settings, "ota_max_bytes", 10)
    too_large = _create_upload(client, auth_headers, 11)
    assert too_large.status_code == 422, too_large.text
    assert too_large.json()["code"] == "VALID_BAD_INPUT"

    created = _create_upload(client, auth_headers, 10)
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]

    response = _append(client, auth_headers, upload_id, 0, b"x" * 11)
    assert response.status_code == 413, response.text
    assert response.json()["code"] == "OTA_TOO_LARGE"
    assert (ota_env.root / "uploads" / f"{upload_id}.part").stat().st_size == 0


def test_partial_complete_is_422(client, auth_headers, ota_env):
    created = _create_upload(client, auth_headers, 5)
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"ab").status_code == 200

    response = _complete(client, auth_headers, upload_id)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "OTA_UPLOAD_INCOMPLETE"
    assert response.json()["details"] == {"received_bytes": 2, "size_bytes": 5}
    assert (ota_env.root / "uploads" / f"{upload_id}.part").read_bytes() == b"ab"

    status = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers).json()
    assert status["status"] == "uploading"
    assert status["received_bytes"] == 2


def test_duplicate_complete_is_409(client, auth_headers, ota_env):
    created = _create_upload(client, auth_headers, 4)
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"data").status_code == 200
    assert _complete(client, auth_headers, upload_id).status_code == 201

    duplicate = _complete(client, auth_headers, upload_id)
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["code"] == "OTA_UPLOAD_COMPLETED"


def test_abort_removes_the_part_file(client, auth_headers, ota_env):
    created = _create_upload(client, auth_headers, 4, file_name="firmware.bin")
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"data").status_code == 200
    part = ota_env.root / "uploads" / f"{upload_id}.part"
    assert part.is_file()

    response = client.delete(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"aborted": True}
    assert not part.exists()

    status = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers).json()
    assert status["status"] == "aborted"

    # A finished session accepts no more bytes.
    again = _append(client, auth_headers, upload_id, 4, b"more")
    assert again.status_code == 409
    assert again.json()["code"] == "OTA_UPLOAD_STATE"


def test_abort_completed_upload_is_409(client, auth_headers, ota_env):
    created = _create_upload(client, auth_headers, 4)
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"data").status_code == 200
    assert _complete(client, auth_headers, upload_id).status_code == 201

    response = client.delete(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "OTA_UPLOAD_STATE"
    assert response.json()["details"] == {"status": "completed"}


def test_abort_cleanup_failure_still_marks_aborted(
    client, auth_headers, ota_env, monkeypatch
):
    created = _create_upload(client, auth_headers, 4)
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"data").status_code == 200

    def fail_delete(self, relative):
        raise OSError("disk failure")

    monkeypatch.setattr(OtaStorage, "delete", fail_delete)
    response = client.delete(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert response.status_code == 500, response.text
    assert response.json()["code"] == "OTA_UPLOAD_CLEANUP_FAILED"
    assert response.json()["details"] == {"upload_id": upload_id}

    status = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert status.status_code == 200
    assert status.json()["status"] == "aborted"


def test_complete_without_signing_key_is_503_and_keeps_upload(
    client, auth_headers, ota_env, monkeypatch
):
    monkeypatch.setattr(settings, "ota_signing_key_file", None)
    created = _create_upload(client, auth_headers, 4)
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"data").status_code == 200

    response = _complete(client, auth_headers, upload_id)
    assert response.status_code == 503, response.text
    assert response.json()["code"] == "OTA_SIGNING_UNAVAILABLE"
    assert (ota_env.root / "uploads" / f"{upload_id}.part").read_bytes() == b"data"

    public = client.get(f"{BASE}/public-key", headers=auth_headers)
    assert public.status_code == 503
    assert public.json()["code"] == "OTA_SIGNING_UNAVAILABLE"

    status = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers).json()
    assert status["status"] == "uploading"


def test_binary_payload_with_newlines_and_nul_survives(
    client, auth_headers, ota_env, db
):
    payload = b"line1\nline2\r\n\x00\x00tail\n\x1a"
    package = _store_package(client, auth_headers, payload)

    assert package["size_bytes"] == len(payload)
    assert package["sha256"] == hashlib.sha256(payload).hexdigest()

    row = db.scalar(select(OtaPackage).where(OtaPackage.id == package["id"]))
    assert row is not None
    assert _stored_path(row.storage_path).read_bytes() == payload


def test_default_file_name_is_derived_when_absent(client, auth_headers, ota_env):
    package = _store_package(
        client, auth_headers, b"firmware", name="fw", version="2.1.0"
    )
    assert package["file_name"] == "fw-2.1.0.bin"


# ---------------------------------------------------------------------------
# Package deletion
# ---------------------------------------------------------------------------


def test_delete_package_removes_row_and_file(client, auth_headers, ota_env, db):
    package = _store_package(client, auth_headers, b"delete-me")
    row = db.scalar(select(OtaPackage).where(OtaPackage.id == package["id"]))
    assert row is not None
    stored = _stored_path(row.storage_path)
    assert stored.read_bytes() == b"delete-me"

    response = client.delete(
        f"{BASE}/packages/{package['id']}", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": True}
    assert not stored.exists()
    assert db.scalar(select(OtaPackage).where(OtaPackage.id == package["id"])) is None

    missing = client.get(f"{BASE}/packages/{package['id']}", headers=auth_headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND_OTA_PACKAGE"


def test_delete_package_with_jobs_is_409(client, auth_headers, admin, ota_env, db):
    package = _store_package(client, auth_headers, b"in-use")
    row = db.scalar(select(OtaPackage).where(OtaPackage.id == package["id"]))
    stored = _stored_path(row.storage_path)
    db.add(
        OtaJob(
            tenant_id=admin.tenant_id,
            package_id=package["id"],
            name="rollout",
            status="pending",
        )
    )
    db.commit()

    response = client.delete(
        f"{BASE}/packages/{package['id']}", headers=auth_headers
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "OTA_PACKAGE_IN_USE"
    assert response.json()["details"] == {"jobs": 1}
    assert stored.exists()
    assert db.scalar(select(OtaPackage).where(OtaPackage.id == package["id"])) is not None


def test_delete_package_cleanup_failure_is_reported(
    client, auth_headers, ota_env, db, monkeypatch
):
    package = _store_package(client, auth_headers, b"orphan-me")
    row = db.get(OtaPackage, package["id"])
    assert row is not None
    stored = _stored_path(row.storage_path)

    def fail_delete(self, relative):
        raise OSError("disk failure")

    monkeypatch.setattr(OtaStorage, "delete", fail_delete)
    response = client.delete(
        f"{BASE}/packages/{package['id']}", headers=auth_headers
    )
    assert response.status_code == 500, response.text
    assert response.json()["code"] == "OTA_PACKAGE_CLEANUP_FAILED"
    assert response.json()["details"] == {"package_id": package["id"]}
    assert db.get(OtaPackage, package["id"]) is None
    assert stored.exists()


# ---------------------------------------------------------------------------
# Tenant isolation and permissions
# ---------------------------------------------------------------------------


def test_foreign_uploads_and_packages_are_404(client, db, auth_headers, ota_env):
    created = _create_upload(client, auth_headers, 4)
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, b"data").status_code == 200
    package = _store_package(client, auth_headers, b"mine")

    other = _tenant_headers(client, db)

    for response in (
        client.get(f"{BASE}/uploads/{upload_id}", headers=other),
        _append(client, other, upload_id, 4, b"more"),
        client.delete(f"{BASE}/uploads/{upload_id}", headers=other),
        client.post(f"{BASE}/uploads/{upload_id}/complete", headers=other),
        client.get(f"{BASE}/packages/{package['id']}", headers=other),
        client.delete(f"{BASE}/packages/{package['id']}", headers=other),
    ):
        assert response.status_code == 404, response.text

    other_package = _store_package(client, other, b"theirs")
    admin_items = client.get(f"{BASE}/packages", headers=auth_headers).json()["items"]
    other_items = client.get(f"{BASE}/packages", headers=other).json()["items"]
    assert {item["id"] for item in admin_items} == {package["id"]}
    assert {item["id"] for item in other_items} == {other_package["id"]}


def test_ota_permissions_are_enforced(client, db, auth_headers, ota_env):
    role = db.scalar(select(Role).where(Role.code == "admin"))
    role.permissions = ["device.ota.read"]
    db.commit()

    assert client.get(f"{BASE}/packages", headers=auth_headers).status_code == 200
    assert client.get(f"{BASE}/public-key", headers=auth_headers).status_code == 200

    created = _create_upload(client, auth_headers, 4)
    assert created.status_code == 403
    assert created.json()["code"] == "PERM_DENIED"

    role.permissions = ["device.device.read"]
    db.commit()
    assert client.get(f"{BASE}/packages", headers=auth_headers).status_code == 403
    assert client.get(f"{BASE}/public-key", headers=auth_headers).status_code == 403


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"name": "", "version": "1", "size_bytes": 1},
        {"name": "x" * 129, "version": "1", "size_bytes": 1},
        {"name": "fw", "version": "", "size_bytes": 1},
        {"name": "fw", "version": "v" * 65, "size_bytes": 1},
        {"name": "fw", "version": "1", "size_bytes": 0},
        {"name": "fw", "version": "1", "size_bytes": -1},
        {"name": "fw", "version": "1", "size_bytes": 1, "file_name": "n" * 256},
        {"name": "fw", "version": "1", "size_bytes": 1, "file_name": "fw\x00.bin"},
        {"name": "fw", "version": "1", "size_bytes": 1, "extra": True},
    ],
)
def test_create_upload_validation_is_422(client, auth_headers, ota_env, body):
    response = client.post(f"{BASE}/uploads", headers=auth_headers, json=body)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "VALID_BAD_INPUT"


def test_get_upload_never_rewinds_the_reported_offset(
    client, auth_headers, ota_env
):
    payload = b"abcdefghij"
    created = _create_upload(client, auth_headers, len(payload))
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, payload[:5]).status_code == 200

    part = ota_env.root / "uploads" / f"{upload_id}.part"
    part.write_bytes(payload[:2])

    reported = client.get(f"{BASE}/uploads/{upload_id}", headers=auth_headers)
    assert reported.status_code == 200, reported.text
    # A truncated file is an operator problem; it must not silently move the
    # durable offset backwards.
    assert reported.json()["received_bytes"] == 5


def test_recovery_refuses_ambiguous_same_size_candidates(
    client, auth_headers, admin, ota_env, caplog
):
    payload = b"ambiguous-artifact"
    created = _create_upload(client, auth_headers, len(payload))
    upload_id = created.json()["upload_id"]
    assert _append(client, auth_headers, upload_id, 0, payload).status_code == 200
    part = ota_env.root / "uploads" / f"{upload_id}.part"

    packages_dir = ota_env.root / "packages" / str(admin.tenant_id)
    packages_dir.mkdir(parents=True, exist_ok=True)
    first = packages_dir / "111.bin"
    second = packages_dir / "222.bin"
    os.replace(part, first)
    second.write_bytes(payload)

    with caplog.at_level("WARNING", logger="induhub.modules.ota.package_service"):
        response = _complete(client, auth_headers, upload_id)
    assert response.status_code == 404, response.text
    assert response.json()["code"] == "OTA_ARTIFACT_MISSING"
    assert first.exists() and second.exists()
    assert "ambiguous" in caplog.text.lower()


def test_package_list_reports_total(client, auth_headers, ota_env):
    _store_package(client, auth_headers, b"one", name="one", version="1")
    _store_package(client, auth_headers, b"two", name="two", version="2")

    first = client.get(
        f"{BASE}/packages?limit=1&offset=0", headers=auth_headers
    )
    assert first.status_code == 200, first.text
    assert first.json()["total"] == 2
    assert len(first.json()["items"]) == 1
    second = client.get(
        f"{BASE}/packages?limit=1&offset=1", headers=auth_headers
    )
    assert second.json()["total"] == 2
    assert second.json()["items"][0]["id"] != first.json()["items"][0]["id"]
