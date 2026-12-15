"""OTA jobs, rollout, device delivery and Range artifact tests."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from sqlalchemy import select

from induhub.core.config import settings
from induhub.modules.iam.models import Role, UserRole
from induhub.modules.ota.models import OtaJob, OtaPackage, OtaTarget
from induhub.modules.tenant.schemas import TenantCreate
from induhub.modules.tenant.service import create_tenant

BASE = "/api/v1/ota"
INGEST = "/api/v1/ingest/http"


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def ota_env(tmp_path, monkeypatch):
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


def _product(client, headers, code="P1"):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id):
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": f"{code}-name", "product_id": product_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _secret(client, headers, device_id):
    response = client.post(
        f"/api/v1/devices/{device_id}/credentials", headers=headers
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["secret"]


def _group(client, headers, code="G1"):
    response = client.post(
        "/api/v1/device-groups", headers=headers, json={"code": code, "name": code}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _add_member(client, headers, group_id, device_id):
    response = client.post(
        f"/api/v1/device-groups/{group_id}/members",
        headers=headers,
        json={"device_id": device_id},
    )
    assert response.status_code == 201, response.text


def _tag(client, headers, device_id, key, value):
    response = client.post(
        f"/api/v1/devices/{device_id}/tags",
        headers=headers,
        json={"key": key, "value": value},
    )
    assert response.status_code == 201, response.text


def _store_package(
    client, headers, payload, *, name="firmware", version="1.0.0", file_name=None
):
    body = {"name": name, "version": version, "size_bytes": len(payload)}
    if file_name is not None:
        body["file_name"] = file_name
    created = client.post(f"{BASE}/uploads", headers=headers, json=body)
    assert created.status_code == 201, created.text
    upload_id = created.json()["upload_id"]
    appended = client.put(
        f"{BASE}/uploads/{upload_id}",
        params={"offset": 0},
        content=payload,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )
    assert appended.status_code == 200, appended.text
    completed = client.post(f"{BASE}/uploads/{upload_id}/complete", headers=headers)
    assert completed.status_code == 201, completed.text
    return completed.json()


def _create_job(
    client, headers, package_id, target, *, percent=100, batch_size=0, name=None
):
    body = {
        "package_id": package_id,
        "target": target,
        "rollout_percent": percent,
        "batch_size": batch_size,
    }
    if name is not None:
        body["name"] = name
    return client.post(f"{BASE}/jobs", headers=headers, json=body)


def _action(client, headers, job_id, action):
    return client.post(f"{BASE}/jobs/{job_id}/{action}", headers=headers)


def _device_jobs(client, code, secret):
    return client.get(f"{INGEST}/{code}/ota/jobs", headers={"X-Device-Secret": secret})


def _device_status(client, code, secret, job_id, status, progress=None, error=None):
    body = {"status": status}
    if progress is not None:
        body["progress"] = progress
    if error is not None:
        body["error"] = error
    return client.post(
        f"{INGEST}/{code}/ota/jobs/{job_id}/status",
        headers={"X-Device-Secret": secret},
        json=body,
    )


def _artifact(client, code, secret, job_id, range_header=None):
    headers = {"X-Device-Secret": secret}
    if range_header is not None:
        headers["Range"] = range_header
    return client.get(f"{INGEST}/{code}/ota/jobs/{job_id}/artifact", headers=headers)


def _drive_to_success(client, code, secret, job_id, progress=50):
    for status, value in (
        ("downloading", 10),
        ("verifying", progress),
        ("applying", 90),
        ("success", None),
    ):
        response = _device_status(client, code, secret, job_id, status, value)
        assert response.status_code == 200, response.text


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


def _set_scope(db, user, scope_type, scope_id):
    relation = db.query(UserRole).filter_by(user_id=user.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


def _devices(client, headers, count, prefix="D"):
    product = _product(client, headers, code=f"P{prefix}")
    return [
        _device(client, headers, f"{prefix}{i}", product["id"])
        for i in range(1, count + 1)
    ]


# ---------------------------------------------------------------------------
# Target resolution
# ---------------------------------------------------------------------------


def test_create_job_all_devices_with_counts_and_detail(
    client, auth_headers, ota_env
):
    devices = _devices(client, auth_headers, 3)
    package = _store_package(client, auth_headers, b"firmware-image")

    response = _create_job(client, auth_headers, package["id"], {"all": True})
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["status"] == "pending"
    assert job["batch_index"] == 0
    assert job["counts"] == {
        "total": 3,
        "pending": 3,
        "dispatched": 0,
        "active": 0,
        "success": 0,
        "failed": 0,
        "cancelled": 0,
        "rollback_pending": 0,
        "rolled_back": 0,
    }
    assert job["package"]["id"] == package["id"]
    assert job["package"]["sha256"] == package["sha256"]
    assert job["package"]["signature"] == package["signature"]

    detail = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert {item["device_code"] for item in body["targets"]} == {
        device["code"] for device in devices
    }
    assert all(item["status"] == "pending" for item in body["targets"])
    assert [item["device_id"] for item in body["targets"]] == sorted(
        device["id"] for device in devices
    )

    listed = client.get(f"{BASE}/jobs", headers=auth_headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [job["id"]]


def test_device_ids_group_and_tag_selectors(client, auth_headers, ota_env):
    devices = _devices(client, auth_headers, 3)
    package = _store_package(client, auth_headers, b"selector")

    by_ids = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"], devices[2]["id"]]},
    )
    assert by_ids.status_code == 201, by_ids.text
    assert by_ids.json()["counts"]["total"] == 2

    group = _group(client, auth_headers)
    _add_member(client, auth_headers, group["id"], devices[0]["id"])
    _add_member(client, auth_headers, group["id"], devices[1]["id"])
    by_group = _create_job(
        client, auth_headers, package["id"], {"group_id": group["id"]}
    )
    assert by_group.status_code == 201, by_group.text
    assert by_group.json()["counts"]["total"] == 2

    _tag(client, auth_headers, devices[0]["id"], "env", "prod")
    _tag(client, auth_headers, devices[2]["id"], "env", "prod")
    by_tag = _create_job(
        client,
        auth_headers,
        package["id"],
        {"tag_key": "env", "tag_value": "prod"},
    )
    assert by_tag.status_code == 201, by_tag.text
    assert by_tag.json()["counts"]["total"] == 2

    detail = client.get(
        f"{BASE}/jobs/{by_tag.json()['id']}", headers=auth_headers
    ).json()
    assert {item["device_id"] for item in detail["targets"]} == {
        devices[0]["id"],
        devices[2]["id"],
    }


@pytest.mark.parametrize(
    "target",
    [
        {},
        {"all": False},
        {"device_ids": []},
        {"tag_key": "env"},
        {"tag_value": "prod"},
        {"all": True, "device_ids": [1]},
        {"group_id": 1, "tag_key": "env", "tag_value": "prod"},
    ],
)
def test_invalid_or_ambiguous_selectors_are_422(
    client, auth_headers, ota_env, target
):
    package = _store_package(client, auth_headers, b"bad-selector")
    response = _create_job(client, auth_headers, package["id"], target)
    assert response.status_code == 422, response.text
    assert response.json()["code"] in {"OTA_TARGET_SELECTOR", "VALID_BAD_INPUT"}


def test_missing_foreign_and_out_of_scope_device_ids(
    client, db, auth_headers, admin, ota_env
):
    devices = _devices(client, auth_headers, 2)
    package = _store_package(client, auth_headers, b"ids")

    missing = _create_job(
        client, auth_headers, package["id"], {"device_ids": [999999]}
    )
    assert missing.status_code == 404, missing.text
    assert missing.json()["code"] == "NOT_FOUND_DEVICE"

    other = _tenant_headers(client, db)
    _store_package(client, other, b"other")
    other_product = _product(client, other, code="OP")
    other_device = _device(client, other, "OD1", other_product["id"])
    foreign = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [other_device["id"]]},
    )
    assert foreign.status_code == 403, foreign.text
    assert foreign.json()["code"] == "PERM_DENIED"

    # Restrict the caller to one device; asking for both must be rejected.
    _set_scope(db, admin, "device", devices[0]["id"])
    out_of_scope = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"], devices[1]["id"]]},
    )
    assert out_of_scope.status_code == 403, out_of_scope.text

    in_scope = _create_job(
        client, auth_headers, package["id"], {"device_ids": [devices[0]["id"]]}
    )
    assert in_scope.status_code == 201, in_scope.text
    assert in_scope.json()["counts"]["total"] == 1


def test_scope_filters_all_and_group_resolution(client, db, auth_headers, admin, ota_env):
    devices = _devices(client, auth_headers, 3)
    package = _store_package(client, auth_headers, b"scope")
    group = _group(client, auth_headers)
    for device in devices:
        _add_member(client, auth_headers, group["id"], device["id"])

    _set_scope(db, admin, "device", devices[1]["id"])

    all_job = _create_job(client, auth_headers, package["id"], {"all": True})
    assert all_job.status_code == 201, all_job.text
    assert all_job.json()["counts"]["total"] == 1

    group_job = _create_job(
        client, auth_headers, package["id"], {"group_id": group["id"]}
    )
    assert group_job.status_code == 201, group_job.text
    assert group_job.json()["counts"]["total"] == 1


def test_empty_target_set_is_422(client, db, auth_headers, ota_env):
    other = _tenant_headers(client, db)
    package = _store_package(client, other, b"nothing")
    response = _create_job(client, other, package["id"], {"all": True})
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "OTA_TARGET_EMPTY"


def test_package_must_exist_and_be_ready(client, db, auth_headers, ota_env):
    _devices(client, auth_headers, 1)
    missing = _create_job(client, auth_headers, 999999, {"all": True})
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND_OTA_PACKAGE"

    package = _store_package(client, auth_headers, b"disabled")
    row = db.get(OtaPackage, package["id"])
    row.status = "disabled"
    db.commit()
    disabled = _create_job(client, auth_headers, package["id"], {"all": True})
    assert disabled.status_code == 409, disabled.text
    assert disabled.json()["code"] == "OTA_PACKAGE_NOT_READY"


@pytest.mark.parametrize(
    ("device_count", "percent", "expected"),
    [(4, 50, 2), (3, 10, 1), (5, 100, 5), (1, 1, 1), (3, 0, None)],
)
def test_canary_subset_is_sorted_and_rounded(
    client, auth_headers, ota_env, device_count, percent, expected
):
    devices = _devices(client, auth_headers, device_count)
    package = _store_package(client, auth_headers, b"canary")
    response = _create_job(
        client, auth_headers, package["id"], {"all": True}, percent=percent
    )
    if expected is None:
        assert response.status_code == 422
        return
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["counts"]["total"] == expected
    detail = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert [item["device_id"] for item in detail["targets"]] == sorted(
        device["id"] for device in devices
    )[:expected]


# ---------------------------------------------------------------------------
# Rollout actions
# ---------------------------------------------------------------------------


def _started_job(client, headers, package_id, device_count=2, batch_size=1):
    devices = _devices(client, headers, device_count, prefix="R")
    secrets = {device["code"]: _secret(client, headers, device["id"]) for device in devices}
    job = _create_job(
        client,
        headers,
        package_id,
        {"all": True},
        batch_size=batch_size,
    )
    assert job.status_code == 201, job.text
    started = _action(client, headers, job.json()["id"], "start")
    assert started.status_code == 200, started.text
    return devices, secrets, started.json()


def test_start_dispatches_first_batch_and_double_start_is_409(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"batch")
    devices = _devices(client, auth_headers, 4)
    job = _create_job(
        client, auth_headers, package["id"], {"all": True}, batch_size=2
    ).json()

    started = _action(client, auth_headers, job["id"], "start")
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["status"] == "running"
    assert body["batch_index"] == 1
    assert body["started_at"]
    assert body["counts"]["dispatched"] == 2
    assert body["counts"]["pending"] == 2

    detail = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    dispatched = [
        item["device_id"] for item in detail["targets"] if item["status"] == "dispatched"
    ]
    assert dispatched == sorted(device["id"] for device in devices)[:2]

    again = _action(client, auth_headers, job["id"], "start")
    assert again.status_code == 409, again.text
    assert again.json()["code"] == "OTA_JOB_STATE"


def test_advance_blocks_while_batch_active_then_dispatches_next(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"advance")
    devices, secrets, job = _started_job(
        client, auth_headers, package["id"], device_count=2, batch_size=1
    )
    first, second = devices
    first_secret = secrets[first["code"]]
    second_secret = secrets[second["code"]]

    assert (
        _device_status(
            client, first["code"], first_secret, job["id"], "downloading", 20
        ).status_code
        == 200
    )
    blocked = _action(client, auth_headers, job["id"], "advance")
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["code"] == "OTA_JOB_STATE"

    _device_status(client, first["code"], first_secret, job["id"], "verifying", 50)
    _device_status(client, first["code"], first_secret, job["id"], "applying", 90)
    _device_status(client, first["code"], first_secret, job["id"], "success")

    still_running = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers)
    assert still_running.json()["status"] == "running"

    advanced = _action(client, auth_headers, job["id"], "advance")
    assert advanced.status_code == 200, advanced.text
    body = advanced.json()
    assert body["batch_index"] == 2
    assert body["counts"]["dispatched"] == 1
    assert body["counts"]["pending"] == 0
    assert body["counts"]["success"] == 1

    _drive_to_success(client, second["code"], second_secret, job["id"])
    finished = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert finished["status"] == "completed"
    assert finished["finished_at"]
    assert finished["counts"]["success"] == 2

    assert _action(client, auth_headers, job["id"], "advance").status_code == 409


def test_advance_finalizes_completed_or_failed(client, db, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"finalize")

    def prepare(second_status):
        devices = _devices(
            client, auth_headers, 2, prefix=f"F{second_status[:1]}"
        )
        job = _create_job(
            client,
            auth_headers,
            package["id"],
            {"device_ids": [device["id"] for device in devices]},
            batch_size=0,
        ).json()
        assert _action(client, auth_headers, job["id"], "start").status_code == 200
        targets = db.scalars(
            select(OtaTarget)
            .where(OtaTarget.job_id == job["id"])
            .order_by(OtaTarget.device_id)
        ).all()
        targets[0].status = "success"
        targets[1].status = second_status
        db.commit()
        return job

    completed_job = prepare("success")
    completed = _action(client, auth_headers, completed_job["id"], "advance")
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"

    failed_job = prepare("failed")
    failed = _action(client, auth_headers, failed_job["id"], "advance")
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"


# ---------------------------------------------------------------------------
# Device status reports
# ---------------------------------------------------------------------------


def test_device_status_transitions_progress_and_error(
    client, db, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"status")
    devices = _devices(client, auth_headers, 2)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    assert _action(client, auth_headers, job["id"], "start").status_code == 200

    # A status the device may not report is rejected before any transition.
    invalid = _device_status(client, devices[0]["code"], secret, job["id"], "pending")
    assert invalid.status_code == 422, invalid.text
    assert invalid.json()["code"] == "VALID_BAD_INPUT"

    out_of_order = _device_status(
        client, devices[0]["code"], secret, job["id"], "verifying", 10
    )
    assert out_of_order.status_code == 409, out_of_order.text
    assert out_of_order.json()["code"] == "OTA_TARGET_STATE"
    assert out_of_order.json()["details"] == {
        "status": "dispatched",
        "requested": "verifying",
    }

    downloading = _device_status(
        client, devices[0]["code"], secret, job["id"], "downloading", 15
    )
    assert downloading.status_code == 200, downloading.text
    assert downloading.json() == {
        "job_id": job["id"],
        "status": "downloading",
        "progress": 15,
    }

    verifying = _device_status(
        client,
        devices[0]["code"],
        secret,
        job["id"],
        "verifying",
        55,
        error="checksum retry",
    )
    assert verifying.status_code == 200, verifying.text

    _device_status(client, devices[0]["code"], secret, job["id"], "applying", 80)
    success = _device_status(client, devices[0]["code"], secret, job["id"], "success")
    assert success.status_code == 200
    assert success.json()["status"] == "success"
    assert success.json()["progress"] == 100

    detail = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    target = next(
        item for item in detail["targets"] if item["device_id"] == devices[0]["id"]
    )
    assert target["status"] == "success"
    assert target["progress"] == 100
    # A successful report clears any earlier transient error.
    assert target["error"] is None
    assert target["reported_at"]
    # One target is still dispatched, so the job stays running.
    assert detail["status"] == "running"

    failed = _device_status(
        client,
        devices[1]["code"],
        _secret(client, auth_headers, devices[1]["id"]),
        job["id"],
        "failed",
        40,
        error="install failed",
    )
    assert failed.status_code == 200, failed.text
    # Reporting failed straight from dispatched is allowed.
    detail = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert detail["status"] == "failed"
    assert detail["counts"]["failed"] == 1

    repeated = _device_status(
        client, devices[0]["code"], secret, job["id"], "failed", 1
    )
    assert repeated.status_code == 409, repeated.text


def test_progress_and_error_validation(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"validate")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    too_long = _device_status(
        client,
        devices[0]["code"],
        secret,
        job["id"],
        "failed",
        10,
        error="x" * 513,
    )
    assert too_long.status_code == 422

    bad_progress = _device_status(
        client, devices[0]["code"], secret, job["id"], "downloading", 101
    )
    assert bad_progress.status_code == 422

    foreign = _device_status(client, devices[0]["code"], secret, 999999, "downloading")
    assert foreign.status_code == 404
    assert foreign.json()["code"] in {
        "NOT_FOUND_OTA_TARGET",
        "NOT_FOUND_OTA_JOB",
    }


# ---------------------------------------------------------------------------
# Cancel and rollback
# ---------------------------------------------------------------------------


def test_cancel_pending_and_running_jobs(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"cancel")
    devices = _devices(client, auth_headers, 2)
    pending = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    cancelled = _action(client, auth_headers, pending["id"], "cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["counts"]["cancelled"] == 2
    assert cancelled.json()["finished_at"]
    assert _action(client, auth_headers, pending["id"], "cancel").status_code == 409

    running = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, running["id"], "start")
    first_secret = _secret(client, auth_headers, devices[0]["id"])
    second_secret = _secret(client, auth_headers, devices[1]["id"])
    _drive_to_success(client, devices[0]["code"], first_secret, running["id"])
    assert (
        _device_status(
            client, devices[1]["code"], second_secret, running["id"], "downloading", 30
        ).status_code
        == 200
    )
    stopped = _action(client, auth_headers, running["id"], "cancel")
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["status"] == "cancelled"
    assert stopped.json()["counts"]["success"] == 1
    assert stopped.json()["counts"]["cancelled"] == 1

    # A cancelled target stays cancelled and accepts no reports.
    rejected = _device_status(
        client, devices[1]["code"], second_secret, running["id"], "verifying", 60
    )
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "OTA_TARGET_STATE"
    detail = client.get(
        f"{BASE}/jobs/{running['id']}", headers=auth_headers
    ).json()
    statuses = {item["device_id"]: item["status"] for item in detail["targets"]}
    assert statuses[devices[1]["id"]] == "cancelled"

    assert _action(client, auth_headers, running["id"], "rollback").status_code == 409


def test_rollback_completed_job_then_device_reports(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"rollback")
    devices = _devices(client, auth_headers, 2)
    secrets = {device["id"]: _secret(client, auth_headers, device["id"]) for device in devices}
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")
    for device in devices:
        _drive_to_success(client, device["code"], secrets[device["id"]], job["id"])

    completed = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert completed["status"] == "completed"

    rolled = _action(client, auth_headers, job["id"], "rollback")
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["status"] == "rollback_requested"
    assert rolled.json()["counts"]["rollback_pending"] == 2

    listed = _device_jobs(client, devices[0]["code"], secrets[devices[0]["id"]])
    item = listed.json()["items"][0]
    assert item["action"] == "rollback"
    assert item["status"] == "rollback_pending"

    for device in devices:
        response = _device_status(
            client, device["code"], secrets[device["id"]], job["id"], "rolled_back"
        )
        assert response.status_code == 200, response.text

    final = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert final["status"] == "rolled_back"
    assert final["counts"]["rolled_back"] == 2
    assert final["finished_at"]

    assert _action(client, auth_headers, job["id"], "rollback").status_code == 409


def test_rollback_without_successes_finishes_immediately(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"rollback-none")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")
    _device_status(
        client, devices[0]["code"], secret, job["id"], "failed", 5, error="bad"
    )

    failed = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert failed["status"] == "failed"

    rolled = _action(client, auth_headers, job["id"], "rollback")
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["status"] == "rollback_failed"
    assert rolled.json()["counts"]["failed"] == 1

    # Retrying a failed rollback maps failed targets back to rollback_pending.
    retry = _action(client, auth_headers, job["id"], "rollback")
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "rollback_requested"
    assert retry.json()["counts"]["rollback_pending"] == 1
    done = _device_status(
        client, devices[0]["code"], secret, job["id"], "rolled_back", 0
    )
    assert done.status_code == 200, done.text
    final = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert final["status"] == "rolled_back"


def test_rollback_report_failure_aggregates_rolled_back(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"rollback-fail")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")
    _drive_to_success(client, devices[0]["code"], secret, job["id"])
    _action(client, auth_headers, job["id"], "rollback")

    response = _device_status(
        client,
        devices[0]["code"],
        secret,
        job["id"],
        "failed",
        0,
        error="rollback failed",
    )
    assert response.status_code == 200, response.text
    final = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert final["status"] == "rollback_failed"
    assert final["counts"]["failed"] == 1

    # Retry the rollback: the failed target becomes rollback_pending and a
    # device confirmation converges the job to rolled_back.
    retry = _action(client, auth_headers, job["id"], "rollback")
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "rollback_requested"
    assert retry.json()["counts"]["rollback_pending"] == 1
    confirmed = _device_status(
        client, devices[0]["code"], secret, job["id"], "rolled_back", 0
    )
    assert confirmed.status_code == 200, confirmed.text
    final = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert final["status"] == "rolled_back"
    assert final["counts"]["rolled_back"] == 1


def test_rollback_pending_job_is_409(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"rollback-pending")
    _devices(client, auth_headers, 1)
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    response = _action(client, auth_headers, job["id"], "rollback")
    assert response.status_code == 409
    assert response.json()["code"] == "OTA_JOB_STATE"


# ---------------------------------------------------------------------------
# Device listing and artifact delivery
# ---------------------------------------------------------------------------


def test_device_listing_excludes_cancelled_and_reports_action(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"listing")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])

    active_job = _create_job(
        client, auth_headers, package["id"], {"all": True}, name="active"
    ).json()
    _action(client, auth_headers, active_job["id"], "start")

    listed = _device_jobs(client, devices[0]["code"], secret)
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["job_id"] == active_job["id"]
    assert item["job_status"] == "running"
    assert item["status"] == "dispatched"
    assert item["action"] == "install"
    assert item["progress"] == 0
    assert item["package"]["name"] == package["name"]
    assert item["package"]["sha256"] == package["sha256"]
    assert item["package"]["signature"] == package["signature"]
    assert item["package"]["size_bytes"] == package["size_bytes"]

    _action(client, auth_headers, active_job["id"], "cancel")
    assert _device_jobs(client, devices[0]["code"], secret).json()["items"] == []


def test_device_endpoints_require_a_valid_secret(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"secret")
    devices = _devices(client, auth_headers, 1)
    _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    missing = client.get(f"{INGEST}/{devices[0]['code']}/ota/jobs")
    assert missing.status_code == 401
    assert missing.json()["code"] == "AUTH_DEVICE_INVALID"

    wrong = client.get(
        f"{INGEST}/{devices[0]['code']}/ota/jobs",
        headers={"X-Device-Secret": "wrong"},
    )
    assert wrong.status_code == 401


def test_qualified_device_paths_work(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"qualified")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    base = f"{INGEST}/default/{devices[0]['code']}/ota/jobs"
    listed = client.get(base, headers={"X-Device-Secret": secret})
    assert listed.status_code == 200, listed.text
    assert listed.json()["items"][0]["job_id"] == job["id"]

    status = client.post(
        f"{base}/{job['id']}/status",
        headers={"X-Device-Secret": secret},
        json={"status": "downloading", "progress": 5},
    )
    assert status.status_code == 200, status.text

    artifact = client.get(
        f"{base}/{job['id']}/artifact",
        headers={"X-Device-Secret": secret, "Range": "bytes=0-3"},
    )
    assert artifact.status_code == 206, artifact.text


def test_artifact_full_download_and_sha(client, auth_headers, ota_env):
    payload = bytes(range(256)) * 4
    package = _store_package(client, auth_headers, payload, file_name="fw.bin")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    response = _artifact(client, devices[0]["code"], secret, job["id"])
    assert response.status_code == 200, response.text
    assert response.content == payload
    assert hashlib.sha256(response.content).hexdigest() == package["sha256"]
    assert response.headers["content-length"] == str(len(payload))
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"] == (
        'attachment; filename="fw.bin"; filename*=UTF-8\'\'fw.bin'
    )


@pytest.mark.parametrize(
    ("range_header", "start", "end"),
    [
        ("bytes=10-19", 10, 19),
        ("bytes=990-", 990, 999),
        ("bytes=-10", 990, 999),
        ("bytes=0-999", 0, 999),
        ("bytes=0-0", 0, 0),
        ("bytes=500-5000", 500, 999),
    ],
)
def test_artifact_range_206(
    client, auth_headers, ota_env, range_header, start, end
):
    payload = bytes(range(250)) * 4
    package = _store_package(client, auth_headers, payload)
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    response = _artifact(
        client, devices[0]["code"], secret, job["id"], range_header
    )
    assert response.status_code == 206, response.text
    assert response.content == payload[start : end + 1]
    assert response.headers["content-range"] == f"bytes {start}-{end}/{len(payload)}"
    assert response.headers["content-length"] == str(end - start + 1)
    assert response.headers["accept-ranges"] == "bytes"


@pytest.mark.parametrize(
    "range_header",
    [
        "bytes=1000-",
        "bytes=5-4",
        "bytes=-0",
        "bytes=abc",
        "bytes=0-1,3-4",
        "items=0-1",
        "bytes=",
    ],
)
def test_artifact_invalid_range_is_416(
    client, auth_headers, ota_env, range_header
):
    payload = b"x" * 1000
    package = _store_package(client, auth_headers, payload)
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    response = _artifact(
        client, devices[0]["code"], secret, job["id"], range_header
    )
    assert response.status_code == 416, response.text
    assert response.headers["content-range"] == f"bytes */{len(payload)}"


def test_artifact_content_disposition_is_sanitized(
    client, db, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"disposition")
    row = db.get(OtaPackage, package["id"])
    row.file_name = 'bad"\r\nname\\x.bin'
    db.commit()
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    response = _artifact(client, devices[0]["code"], secret, job["id"])
    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    assert disposition == (
        'attachment; filename="badnamex.bin"; '
        "filename*=UTF-8''bad%22name%5Cx.bin"
    )
    assert "\r" not in disposition and "\n" not in disposition


def test_artifact_cross_device_and_tenant_denied(
    client, db, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"denied")
    devices = _devices(client, auth_headers, 2)
    first_secret = _secret(client, auth_headers, devices[0]["id"])
    second_secret = _secret(client, auth_headers, devices[1]["id"])
    job = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"]]},
    ).json()
    _action(client, auth_headers, job["id"], "start")

    # A device with no target row for the job cannot read the artifact.
    other_device = _artifact(
        client, devices[1]["code"], second_secret, job["id"]
    )
    assert other_device.status_code == 404, other_device.text
    assert other_device.json()["code"] == "NOT_FOUND_OTA_TARGET"

    other = _tenant_headers(client, db)
    other_product = _product(client, other, code="OP")
    other_device_row = _device(client, other, "OD1", other_product["id"])
    other_secret = _secret(client, other, other_device_row["id"])
    qualified_code = f"TENANTB/{other_device_row['code']}"
    cross_tenant = _artifact(
        client, qualified_code, other_secret, job["id"]
    )
    assert cross_tenant.status_code == 404, cross_tenant.text

    # Cross-tenant device/job access is also denied for reports.
    cross_report = _device_status(
        client, qualified_code, other_secret, job["id"], "downloading"
    )
    assert cross_report.status_code == 404

    # The visible device still works.
    allowed = _artifact(client, devices[0]["code"], first_secret, job["id"])
    assert allowed.status_code == 200


def test_artifact_requires_ready_package(client, db, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"not-ready")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    row = db.get(OtaPackage, package["id"])
    row.status = "disabled"
    db.commit()

    response = _artifact(client, devices[0]["code"], secret, job["id"])
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "OTA_PACKAGE_NOT_READY"


# ---------------------------------------------------------------------------
# Tenant isolation, permissions and persistence
# ---------------------------------------------------------------------------


def test_jobs_are_tenant_scoped(client, db, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"tenant")
    _devices(client, auth_headers, 1)
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()

    other = _tenant_headers(client, db)
    assert client.get(f"{BASE}/jobs", headers=other).json()["items"] == []
    assert client.get(f"{BASE}/jobs/{job['id']}", headers=other).status_code == 404
    for action in ("start", "advance", "cancel", "rollback"):
        response = _action(client, other, job["id"], action)
        assert response.status_code == 404, (action, response.text)


def test_job_permissions(client, db, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"perms")
    _devices(client, auth_headers, 1)
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()

    role = db.scalar(select(Role).where(Role.code == "admin"))
    role.permissions = ["device.ota.read"]
    db.commit()

    assert client.get(f"{BASE}/jobs", headers=auth_headers).status_code == 200
    assert (
        client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).status_code
        == 200
    )
    assert _create_job(
        client, auth_headers, package["id"], {"all": True}
    ).status_code == 403
    assert _action(client, auth_headers, job["id"], "start").status_code == 403

    role.permissions = ["device.device.read"]
    db.commit()
    assert client.get(f"{BASE}/jobs", headers=auth_headers).status_code == 403


def test_job_rows_are_persisted_with_expected_state(
    client, db, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"persist")
    devices = _devices(client, auth_headers, 2)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(
        client, auth_headers, package["id"], {"all": True}, batch_size=1
    ).json()
    _action(client, auth_headers, job["id"], "start")

    job_row = db.get(OtaJob, job["id"])
    assert job_row is not None
    assert job_row.status == "running"
    assert job_row.batch_index == 1
    assert job_row.started_at is not None
    assert job_row.finished_at is None

    targets = db.scalars(
        select(OtaTarget)
        .where(OtaTarget.job_id == job["id"])
        .order_by(OtaTarget.device_id)
    ).all()
    assert [target.status for target in targets] == ["dispatched", "pending"]
    assert all(target.tenant_id == job_row.tenant_id for target in targets)

    _device_status(
        client, devices[0]["code"], secret, job["id"], "downloading", 42
    )
    db.refresh(targets[0])
    assert targets[0].progress == 42
    assert targets[0].reported_at is not None


# ---------------------------------------------------------------------------
# Review follow-up: encoding, rollback convergence, gating and scope
# ---------------------------------------------------------------------------


def _encoded(name: str) -> str:
    return quote(name, safe="")


def test_artifact_non_latin_filename_200_and_206(
    client, auth_headers, ota_env
):
    payload = b"unicode-firmware-" * 20
    package = _store_package(
        client, auth_headers, payload, name="固件", file_name="固件.bin"
    )
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    full = _artifact(client, devices[0]["code"], secret, job["id"])
    assert full.status_code == 200, full.text
    assert full.content == payload
    disposition = full.headers["content-disposition"]
    disposition.encode("ascii")
    assert "filename*=UTF-8''" in disposition
    assert _encoded("固件.bin") in disposition
    assert 'filename="__.bin"' in disposition

    partial = _artifact(
        client, devices[0]["code"], secret, job["id"], "bytes=0-4"
    )
    assert partial.status_code == 206, partial.text
    assert partial.content == payload[:5]
    partial.headers["content-disposition"].encode("ascii")
    assert _encoded("固件.bin") in partial.headers["content-disposition"]


def test_artifact_default_non_latin_name_is_ascii_safe(
    client, auth_headers, ota_env
):
    payload = b"default-name"
    package = _store_package(
        client, auth_headers, payload, name="固件", version="1.0.0"
    )
    assert package["file_name"] == "固件-1.0.0.bin"
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    response = _artifact(client, devices[0]["code"], secret, job["id"])
    assert response.status_code == 200, response.text
    disposition = response.headers["content-disposition"]
    disposition.encode("ascii")
    assert _encoded("固件-1.0.0.bin") in disposition


def test_running_rollback_converges_without_dead_end(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"rollback-running")
    devices = _devices(client, auth_headers, 4, prefix="RB")
    secrets = {
        device["code"]: _secret(client, auth_headers, device["id"])
        for device in devices
    }
    job = _create_job(
        client, auth_headers, package["id"], {"all": True}, batch_size=2
    ).json()
    _action(client, auth_headers, job["id"], "start")

    first, second, third, fourth = devices
    # The active target keeps reporting; the other dispatched target and the
    # two undispatched targets must not block the rollback forever.
    response = _device_status(
        client,
        first["code"],
        secrets[first["code"]],
        job["id"],
        "downloading",
        20,
    )
    assert response.status_code == 200, response.text

    rolled = _action(client, auth_headers, job["id"], "rollback")
    assert rolled.status_code == 200, rolled.text
    body = rolled.json()
    assert body["status"] == "rollback_requested"
    assert body["finished_at"] is None
    assert body["counts"]["cancelled"] == 3
    assert body["counts"]["active"] == 1

    detail = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    statuses = {item["device_id"]: item["status"] for item in detail["targets"]}
    assert statuses[first["id"]] == "downloading"
    for device in (second, third, fourth):
        assert statuses[device["id"]] == "cancelled"

    # A success after rollback was requested becomes rollback_pending.
    success = _device_status(
        client,
        first["code"],
        secrets[first["code"]],
        job["id"],
        "success",
        40,
    )
    assert success.status_code == 200, success.text
    assert success.json()["status"] == "rollback_pending"
    assert success.json()["progress"] == 100

    done = _device_status(
        client,
        first["code"],
        secrets[first["code"]],
        job["id"],
        "rolled_back",
        10,
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "rolled_back"
    assert done.json()["progress"] == 100

    final = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()
    assert final["status"] == "rolled_back"
    assert final["finished_at"]
    assert final["counts"]["rolled_back"] == 1
    assert final["counts"]["cancelled"] == 3


@pytest.mark.parametrize(
    "state", ["dispatched", "downloading", "verifying", "applying"]
)
def test_rollback_accepts_rolled_back_from_actionable_state(
    client, db, auth_headers, ota_env, state
):
    package = _store_package(client, auth_headers, b"rollback-abort")
    devices = _devices(client, auth_headers, 1, prefix=f"RA{state[:1]}")
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    job_row = db.get(OtaJob, job["id"])
    job_row.status = "rollback_requested"
    target = db.scalar(select(OtaTarget).where(OtaTarget.job_id == job["id"]))
    target.status = state
    db.commit()

    response = _device_status(
        client, devices[0]["code"], secret, job["id"], "rolled_back", 5
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rolled_back"
    assert response.json()["progress"] == 100
    db.refresh(job_row)
    assert job_row.status == "rolled_back"


def test_cancel_is_an_escape_from_rollback_requested(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"rollback-cancel")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")
    _drive_to_success(client, devices[0]["code"], secret, job["id"])
    _action(client, auth_headers, job["id"], "rollback")

    cancelled = _action(client, auth_headers, job["id"], "cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["counts"]["cancelled"] == 1
    assert cancelled.json()["finished_at"]


def test_device_listing_only_actionable_targets(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"actionable")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])

    pending_job = _create_job(
        client, auth_headers, package["id"], {"all": True}
    ).json()
    assert _device_jobs(client, devices[0]["code"], secret).json()["items"] == []

    _action(client, auth_headers, pending_job["id"], "start")
    listed = _device_jobs(client, devices[0]["code"], secret).json()["items"]
    assert [item["job_id"] for item in listed] == [pending_job["id"]]

    _drive_to_success(client, devices[0]["code"], secret, pending_job["id"])
    assert _device_jobs(client, devices[0]["code"], secret).json()["items"] == []

    cancelled_job = _create_job(
        client, auth_headers, package["id"], {"all": True}
    ).json()
    _action(client, auth_headers, cancelled_job["id"], "start")
    _action(client, auth_headers, cancelled_job["id"], "cancel")
    assert _device_jobs(client, devices[0]["code"], secret).json()["items"] == []


def test_artifact_gating_blocked_states(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"gate")
    devices = _devices(client, auth_headers, 2)
    secret = _secret(client, auth_headers, devices[0]["id"])

    pending_job = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"]]},
    ).json()
    blocked = _artifact(client, devices[0]["code"], secret, pending_job["id"])
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["code"] == "OTA_TARGET_NOT_ACTIONABLE"

    _action(client, auth_headers, pending_job["id"], "start")
    assert (
        _artifact(
            client, devices[0]["code"], secret, pending_job["id"]
        ).status_code
        == 200
    )

    # A running job whose target already succeeded serves nothing.
    two_target_job = _create_job(
        client, auth_headers, package["id"], {"all": True}
    ).json()
    _action(client, auth_headers, two_target_job["id"], "start")
    _drive_to_success(client, devices[0]["code"], secret, two_target_job["id"])
    succeeded = _artifact(
        client, devices[0]["code"], secret, two_target_job["id"]
    )
    assert succeeded.status_code == 409, succeeded.text
    assert succeeded.json()["code"] == "OTA_TARGET_NOT_ACTIONABLE"

    # A completed job serves nothing.
    second_secret = _secret(client, auth_headers, devices[1]["id"])
    _drive_to_success(
        client, devices[1]["code"], second_secret, two_target_job["id"]
    )
    completed = _artifact(
        client, devices[0]["code"], secret, two_target_job["id"]
    )
    assert completed.status_code == 409, completed.text

    # A cancelled target (and its cancelled job) serves nothing.
    cancelled_job = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"]]},
    ).json()
    _action(client, auth_headers, cancelled_job["id"], "start")
    _action(client, auth_headers, cancelled_job["id"], "cancel")
    cancelled = _artifact(
        client, devices[0]["code"], secret, cancelled_job["id"]
    )
    assert cancelled.status_code == 409, cancelled.text
    assert cancelled.json()["code"] == "OTA_TARGET_NOT_ACTIONABLE"


def test_job_reads_and_actions_enforce_principal_scope(
    client, db, auth_headers, admin, ota_env
):
    package = _store_package(client, auth_headers, b"scope-reads")
    devices = _devices(client, auth_headers, 2)
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    extra = _devices(client, auth_headers, 1, prefix="SX")[0]

    _set_scope(db, admin, "device", extra["id"])
    assert client.get(f"{BASE}/jobs", headers=auth_headers).json()["items"] == []
    assert (
        client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).status_code
        == 403
    )
    for action in ("start", "advance", "cancel", "rollback"):
        response = _action(client, auth_headers, job["id"], action)
        assert response.status_code == 403, (action, response.text)

    # A scope covering only part of the job is still not enough.
    _set_scope(db, admin, "device", devices[0]["id"])
    assert (
        client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).status_code
        == 403
    )
    assert client.get(f"{BASE}/jobs", headers=auth_headers).json()["items"] == []


def test_duplicate_device_ids_are_deduped(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"dedupe")
    devices = _devices(client, auth_headers, 2)
    job = _create_job(
        client,
        auth_headers,
        package["id"],
        {
            "device_ids": [
                devices[0]["id"],
                devices[0]["id"],
                devices[1]["id"],
            ]
        },
    )
    assert job.status_code == 201, job.text
    assert job.json()["counts"]["total"] == 2


def test_batch_size_larger_than_remaining_dispatches_all(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"big-batch")
    _devices(client, auth_headers, 2)
    job = _create_job(
        client, auth_headers, package["id"], {"all": True}, batch_size=10
    ).json()
    started = _action(client, auth_headers, job["id"], "start")
    assert started.status_code == 200, started.text
    assert started.json()["batch_index"] == 1
    assert started.json()["counts"]["dispatched"] == 2
    assert started.json()["counts"]["pending"] == 0


def test_group_and_tag_selectors_are_tenant_scoped(
    client, db, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"tenant-selectors")
    own = _devices(client, auth_headers, 1)[0]
    _tag(client, auth_headers, own["id"], "env", "prod")

    other = _tenant_headers(client, db)
    other_product = _product(client, other, code="OP")
    other_device = _device(client, other, "OD1", other_product["id"])
    other_group = _group(client, other, code="OG1")
    _add_member(client, other, other_group["id"], other_device["id"])
    _tag(client, other, other_device["id"], "env", "prod")

    foreign_group = _create_job(
        client, auth_headers, package["id"], {"group_id": other_group["id"]}
    )
    assert foreign_group.status_code == 404, foreign_group.text
    assert foreign_group.json()["code"] == "NOT_FOUND_DEVICE_GROUP"

    tagged = _create_job(
        client,
        auth_headers,
        package["id"],
        {"tag_key": "env", "tag_value": "prod"},
    )
    assert tagged.status_code == 201, tagged.text
    detail = client.get(
        f"{BASE}/jobs/{tagged.json()['id']}", headers=auth_headers
    ).json()
    assert [item["device_id"] for item in detail["targets"]] == [own["id"]]


def test_artifact_and_status_require_secret_individually(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"auth-artifact")
    devices = _devices(client, auth_headers, 1)
    _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    artifact = client.get(
        f"{INGEST}/{devices[0]['code']}/ota/jobs/{job['id']}/artifact"
    )
    assert artifact.status_code == 401
    status = client.post(
        f"{INGEST}/{devices[0]['code']}/ota/jobs/{job['id']}/status",
        json={"status": "downloading"},
    )
    assert status.status_code == 401


def test_job_counts_active_groups_in_flight_states(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"active-count")
    devices = _devices(client, auth_headers, 2)
    first_secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    downloading = _device_status(
        client, devices[0]["code"], first_secret, job["id"], "downloading", 10
    )
    assert downloading.status_code == 200, downloading.text
    counts = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()[
        "counts"
    ]
    assert counts["active"] == 1
    assert counts["dispatched"] == 1

    _device_status(
        client, devices[0]["code"], first_secret, job["id"], "verifying", 40
    )
    _device_status(
        client, devices[0]["code"], first_secret, job["id"], "applying", 80
    )
    counts = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers).json()[
        "counts"
    ]
    assert counts["active"] == 1


# ---------------------------------------------------------------------------
# Final review: active targets, disabled mode, public key and visibility
# ---------------------------------------------------------------------------


def _set_lifecycle(db, device_id, status):
    from induhub.modules.device.models import Device

    device = db.get(Device, device_id)
    device.lifecycle_status = status
    db.commit()


def test_rollout_targets_only_active_devices(
    client, db, auth_headers, ota_env
):
    devices = _devices(client, auth_headers, 2)
    package = _store_package(client, auth_headers, b"active-only")
    _set_lifecycle(db, devices[1]["id"], "pre_registered")
    group = _group(client, auth_headers)
    _add_member(client, auth_headers, group["id"], devices[0]["id"])
    _add_member(client, auth_headers, group["id"], devices[1]["id"])
    _tag(client, auth_headers, devices[0]["id"], "env", "prod")
    _tag(client, auth_headers, devices[1]["id"], "env", "prod")

    for target in (
        {"all": True},
        {"group_id": group["id"]},
        {"tag_key": "env", "tag_value": "prod"},
    ):
        response = _create_job(client, auth_headers, package["id"], target)
        assert response.status_code == 201, response.text
        assert response.json()["counts"]["total"] == 1

    explicit = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"], devices[1]["id"]]},
    )
    assert explicit.status_code == 422, explicit.text
    body = explicit.json()
    assert body["code"] == "OTA_TARGET_DEVICE_INACTIVE"
    assert body["details"]["devices"] == [
        {
            "device_id": devices[1]["id"],
            "code": devices[1]["code"],
            "status": "pre_registered",
        }
    ]


def test_device_public_key_requires_device_secret(
    client, auth_headers, ota_env
):
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])

    ok = client.get(
        f"{INGEST}/{devices[0]['code']}/ota/public-key",
        headers={"X-Device-Secret": secret},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["algorithm"] == "ed25519"
    assert ok.json()["public_key_pem"].startswith("-----BEGIN PUBLIC KEY-----")

    qualified = client.get(
        f"{INGEST}/default/{devices[0]['code']}/ota/public-key",
        headers={"X-Device-Secret": secret},
    )
    assert qualified.status_code == 200, qualified.text

    assert (
        client.get(f"{INGEST}/{devices[0]['code']}/ota/public-key").status_code
        == 401
    )
    wrong = client.get(
        f"{INGEST}/{devices[0]['code']}/ota/public-key",
        headers={"X-Device-Secret": "wrong"},
    )
    assert wrong.status_code == 401


def test_tenant_device_jobs_endpoint_returns_target_rows(
    client, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"device-tab")
    devices = _devices(client, auth_headers, 2)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")
    _device_status(
        client, devices[0]["code"], secret, job["id"], "downloading", 30
    )

    response = client.get(
        f"{BASE}/devices/{devices[0]['id']}/jobs", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["job_id"] == job["id"]
    assert item["job_name"] == job["name"]
    assert item["job_status"] == "running"
    assert item["status"] == "downloading"
    assert item["progress"] == 30
    assert item["package"]["id"] == package["id"]
    assert item["package"]["sha256"] == package["sha256"]

    limited = client.get(
        f"{BASE}/devices/{devices[0]['id']}/jobs?limit=0",
        headers=auth_headers,
    )
    assert limited.status_code == 422


def test_tenant_device_jobs_endpoint_scope_denied(
    client, db, auth_headers, admin, ota_env
):
    package = _store_package(client, auth_headers, b"device-tab-scope")
    devices = _devices(client, auth_headers, 2)
    job = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"]]},
    ).json()
    _action(client, auth_headers, job["id"], "start")

    _set_scope(db, admin, "device", devices[1]["id"])
    denied = client.get(
        f"{BASE}/devices/{devices[0]['id']}/jobs", headers=auth_headers
    )
    assert denied.status_code == 403, denied.text


def test_lists_expose_total_and_pagination(client, auth_headers, ota_env):
    packages = [
        _store_package(
            client, auth_headers, f"pkg-{index}".encode(), version=str(index)
        )
        for index in range(3)
    ]
    _devices(client, auth_headers, 1)
    for index in range(3):
        _create_job(
            client,
            auth_headers,
            packages[0]["id"],
            {"all": True},
            name=f"job-{index}",
        )

    first = client.get(
        f"{BASE}/packages?limit=2&offset=0", headers=auth_headers
    ).json()
    assert first["total"] == 3
    assert len(first["items"]) == 2
    second = client.get(
        f"{BASE}/packages?limit=2&offset=2", headers=auth_headers
    ).json()
    assert second["total"] == 3
    assert len(second["items"]) == 1

    jobs = client.get(
        f"{BASE}/jobs?limit=2&offset=0", headers=auth_headers
    ).json()
    assert jobs["total"] == 3
    assert len(jobs["items"]) == 2
    tail = client.get(
        f"{BASE}/jobs?limit=2&offset=2", headers=auth_headers
    ).json()
    assert tail["total"] == 3
    assert len(tail["items"]) == 1
    assert (
        client.get(f"{BASE}/jobs?limit=501", headers=auth_headers).status_code
        == 422
    )


def test_missing_package_is_tombstoned_in_job_list(
    client, db, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"tombstone")
    _devices(client, auth_headers, 1)
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    db.query(OtaPackage).filter(OtaPackage.id == package["id"]).delete(
        synchronize_session=False
    )
    db.commit()

    listed = client.get(f"{BASE}/jobs", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["items"][0]["package"] is None
    detail = client.get(f"{BASE}/jobs/{job['id']}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["package"] is None


def test_ota_disabled_gates_routes_but_status_reports_disabled(
    client, db, auth_headers, ota_env, monkeypatch
):
    from induhub.core.config import settings

    package = _store_package(client, auth_headers, b"disabled-mode")
    devices = _devices(client, auth_headers, 1)
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    monkeypatch.setattr(settings, "ota_enabled", False)

    status = client.get(f"{BASE}/status", headers=auth_headers)
    assert status.status_code == 200, status.text
    assert status.json() == {
        "enabled": False,
        "max_bytes": settings.ota_max_bytes,
    }

    for response in (
        client.get(f"{BASE}/packages", headers=auth_headers),
        client.get(f"{BASE}/jobs", headers=auth_headers),
        client.post(f"{BASE}/jobs/{job['id']}/start", headers=auth_headers),
        client.get(
            f"{INGEST}/{devices[0]['code']}/ota/jobs",
            headers={"X-Device-Secret": "anything"},
        ),
        client.get(f"{INGEST}/{devices[0]['code']}/ota/public-key"),
    ):
        assert response.status_code == 404, response.text
        assert response.json()["code"] == "OTA_DISABLED"


def test_delete_device_cleans_up_stale_ota_targets(
    client, db, auth_headers, ota_env
):
    package = _store_package(client, auth_headers, b"delete-targets")
    devices = _devices(client, auth_headers, 2)
    job = _create_job(
        client,
        auth_headers,
        package["id"],
        {"device_ids": [devices[0]["id"]]},
    ).json()
    _set_lifecycle(db, devices[0]["id"], "pre_registered")
    assert db.query(OtaTarget).filter(
        OtaTarget.job_id == job["id"]
    ).count() == 1

    deleted = client.delete(
        f"/api/v1/devices/{devices[0]['id']}", headers=auth_headers
    )
    assert deleted.status_code == 200, deleted.text
    assert db.query(OtaTarget).filter(
        OtaTarget.device_id == devices[0]["id"]
    ).count() == 0


def test_artifact_security_headers(client, auth_headers, ota_env):
    package = _store_package(client, auth_headers, b"headers")
    devices = _devices(client, auth_headers, 1)
    secret = _secret(client, auth_headers, devices[0]["id"])
    job = _create_job(client, auth_headers, package["id"], {"all": True}).json()
    _action(client, auth_headers, job["id"], "start")

    response = _artifact(client, devices[0]["code"], secret, job["id"])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert "X-Device-Secret" in response.headers["vary"]
    invalid = _artifact(
        client, devices[0]["code"], secret, job["id"], "bytes=0-1,3-4"
    )
    assert invalid.status_code == 416
    assert invalid.headers["cache-control"] == "private, no-store"
    assert "X-Device-Secret" in invalid.headers["vary"]
