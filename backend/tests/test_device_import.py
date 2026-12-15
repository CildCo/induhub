"""Bulk device/point import and the device commissioning card."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from induhub.ingest.normalize import normalize_payload
from induhub.modules.command.models import DeviceCommand
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.quota.models import TenantQuota
from induhub.modules.telemetry.service import write_readings


def _product(client, headers, code, *, auto_activate=True):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "code": code,
            "name": code,
            "auto_activate": auto_activate,
            "thing_model": {"properties": []},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _site(client, headers, code):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id, **extra):
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product_id, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _import_devices(client, headers, csv_text, mapping=None, skip_existing=False):
    body = {
        "csv": csv_text,
        "mapping": mapping
        or {
            "code": "code",
            "name": "name",
            "product_code": "product",
            "site_code": "site",
        },
    }
    if skip_existing:
        body["skip_existing"] = True
    return client.post("/api/v1/devices/import", headers=headers, json=body)


def _import_points(client, headers, device_id, csv_text, mapping=None):
    return client.post(
        f"/api/v1/devices/{device_id}/points/import",
        headers=headers,
        json={
            "csv": csv_text,
            "mapping": mapping
            or {
                "code": "code",
                "name": "name",
                "data_type": "type",
                "unit": "unit",
            },
        },
    )


def _other_tenant_headers(client, db, code, username):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    create_tenant(
        db,
        TenantCreate(
            code=code,
            name=code,
            admin_username=username,
            admin_password=f"{username}123",
        ),
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _set_scope(db, admin, scope_type, scope_id):
    from induhub.modules.iam.models import UserRole

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


# ---------------------------------------------------------------------------
# Device import
# ---------------------------------------------------------------------------


def test_device_import_creates_rows_with_lifecycle_and_site(
    client, db, admin, auth_headers
):
    auto = _product(client, auth_headers, "IMP-AUTO", auto_activate=True)
    manual = _product(client, auth_headers, "IMP-MANUAL", auto_activate=False)
    site = _site(client, auth_headers, "IMP-SITE")
    csv_text = (
        "code,name,product,site\n"
        "IMP-001,一号,IMP-AUTO,IMP-SITE\n"
        "IMP-002,二号,IMP-MANUAL,\n"
    )

    response = _import_devices(client, auth_headers, csv_text)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 2
    assert body["skipped"] == 0
    assert body["failed"] == 0
    assert [item["row"] for item in body["items"]] == [1, 2]
    assert [item["status"] for item in body["items"]] == ["created", "created"]
    assert all(item["device_id"] for item in body["items"])

    first = db.get(Device, body["items"][0]["device_id"])
    second = db.get(Device, body["items"][1]["device_id"])
    assert first.lifecycle_status == "active"
    assert first.site_id == site["id"]
    assert first.product_id == auto["id"]
    assert first.connectivity_status == "offline"
    assert second.lifecycle_status == "pre_registered"
    assert second.site_id is None
    assert second.product_id == manual["id"]


def test_device_import_skips_existing_when_requested(
    client, db, admin, auth_headers
):
    product = _product(client, auth_headers, "IMP-SKIP")
    existing = _device(client, auth_headers, "IMP-EXIST", product["id"])
    csv_text = (
        "code,name,product\n"
        "IMP-EXIST,已存在,IMP-SKIP\n"
        "IMP-NEW,新设备,IMP-SKIP\n"
    )

    response = _import_devices(
        client,
        auth_headers,
        csv_text,
        mapping={"code": "code", "name": "name", "product_code": "product"},
        skip_existing=True,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 1
    assert body["skipped"] == 1
    assert body["failed"] == 0
    assert body["items"][0]["status"] == "skipped"
    assert body["items"][0]["device_id"] == existing["id"]
    assert body["items"][1]["status"] == "created"


def test_device_import_reports_existing_duplicate_and_missing_product(
    client, db, admin, auth_headers
):
    product = _product(client, auth_headers, "IMP-FAIL")
    existing = _device(client, auth_headers, "IMP-EXIST", product["id"])
    csv_text = (
        "code,name,product\n"
        "IMP-EXIST,已存在,IMP-FAIL\n"
        "IMP-DUP,第一次,IMP-FAIL\n"
        "IMP-DUP,第二次,IMP-FAIL\n"
        "IMP-NOPROD,缺产品,MISSING-PRODUCT\n"
        "IMP-GOOD,正常,IMP-FAIL\n"
    )

    response = _import_devices(
        client,
        auth_headers,
        csv_text,
        mapping={"code": "code", "name": "name", "product_code": "product"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 2
    assert body["skipped"] == 0
    assert body["failed"] == 3
    statuses = [item["status"] for item in body["items"]]
    assert statuses == ["failed", "created", "failed", "failed", "created"]
    assert body["items"][0]["error"] == "设备编码已存在"
    assert body["items"][0]["device_id"] is None
    assert body["items"][2]["error"] == "CSV 内设备编码重复"
    assert body["items"][3]["error"] == "产品不存在"
    assert body["items"][1]["device_id"] is not None
    assert body["items"][4]["device_id"] is not None
    assert db.query(Device).filter_by(tenant_id=admin.tenant_id).count() == 3
    assert db.get(Device, existing["id"]) is not None
    assert (
        db.query(Device)
        .filter_by(tenant_id=admin.tenant_id, code="IMP-DUP")
        .count()
        == 1
    )


def test_device_import_rejects_missing_mapped_header(client, auth_headers):
    csv_text = "code,name,product\nIMP-1,一号,ANY\n"

    response = _import_devices(
        client,
        auth_headers,
        csv_text,
        mapping={"code": "code", "name": "name", "product_code": "not_a_header"},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALID_IMPORT_HEADER"
    assert body["details"]["missing"] == ["not_a_header"]


def test_device_import_rejects_more_than_1000_rows(client, auth_headers):
    lines = ["code,name,product"]
    lines.extend(f"IMP-{index},设备,ANY" for index in range(1001))

    response = _import_devices(
        client,
        auth_headers,
        "\n".join(lines) + "\n",
        mapping={"code": "code", "name": "name", "product_code": "product"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_IMPORT_TOO_MANY_ROWS"


def test_device_import_quota_rejects_whole_batch(client, db, admin, auth_headers):
    _product(client, auth_headers, "IMP-QUOTA")
    db.add(TenantQuota(tenant_id=admin.tenant_id, max_devices=1))
    db.commit()
    csv_text = (
        "code,name,product\n"
        "QUOTA-1,一,IMP-QUOTA\n"
        "QUOTA-2,二,IMP-QUOTA\n"
    )

    response = _import_devices(
        client,
        auth_headers,
        csv_text,
        mapping={"code": "code", "name": "name", "product_code": "product"},
    )

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "QUOTA_EXCEEDED"
    assert body["details"] == {"quota": "max_devices", "limit": 1, "used": 0}
    assert db.query(Device).filter_by(tenant_id=admin.tenant_id).count() == 0


def test_device_import_requires_tenant_level_scope(
    client, db, admin, auth_headers
):
    _product(client, auth_headers, "IMP-SCOPE")
    site = _site(client, auth_headers, "IMP-SCOPE-SITE")
    _set_scope(db, admin, "site", site["id"])
    csv_text = "code,name,product\nIMP-SCOPED,设备,IMP-SCOPE\n"

    response = _import_devices(
        client,
        auth_headers,
        csv_text,
        mapping={"code": "code", "name": "name", "product_code": "product"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"
    assert db.query(Device).filter_by(tenant_id=admin.tenant_id).count() == 0


# ---------------------------------------------------------------------------
# Point import
# ---------------------------------------------------------------------------


def test_point_import_creates_rows_and_reports_duplicates(
    client, db, admin, auth_headers
):
    product = _product(client, auth_headers, "P-IMP")
    device = _device(client, auth_headers, "P-IMP-D", product["id"])
    csv_text = (
        "code,name,type,unit\n"
        "T01,温度,number,C\n"
        "T02,压力,number,MPa\n"
        "T01,重复,num,\n"
    )

    response = _import_points(client, auth_headers, device["id"], csv_text)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 2
    assert body["skipped"] == 0
    assert body["failed"] == 1
    assert [item["status"] for item in body["items"]] == [
        "created",
        "created",
        "failed",
    ]
    assert body["items"][2]["error"] == "测点编码已存在"
    points = db.query(Point).filter_by(device_id=device["id"]).all()
    assert {point.code for point in points} == {"T01", "T02"}
    first = next(point for point in points if point.code == "T01")
    assert first.unit == "C"
    assert first.data_type == "number"


def test_point_import_reports_existing_codes(client, db, admin, auth_headers):
    product = _product(client, auth_headers, "P-EXIST")
    device = _device(client, auth_headers, "P-EXIST-D", product["id"])
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json={"code": "T01", "name": "已有"},
    )
    csv_text = "code,name\nT01,重复\nT02,新增\n"

    response = _import_points(
        client,
        auth_headers,
        device["id"],
        csv_text,
        mapping={"code": "code", "name": "name"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 1
    assert body["failed"] == 1
    assert body["items"][0]["error"] == "测点编码已存在"
    assert db.query(Point).filter_by(device_id=device["id"]).count() == 2


def test_point_import_rejects_more_than_500_rows(client, auth_headers):
    product = _product(client, auth_headers, "P-MANY")
    device = _device(client, auth_headers, "P-MANY-D", product["id"])
    lines = ["code,name"]
    lines.extend(f"T{index},测点" for index in range(501))

    response = _import_points(
        client,
        auth_headers,
        device["id"],
        "\n".join(lines) + "\n",
        mapping={"code": "code", "name": "name"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_IMPORT_TOO_MANY_ROWS"


def test_point_import_honours_device_scope(client, db, admin, auth_headers):
    product = _product(client, auth_headers, "P-SCOPE")
    site_a = _site(client, auth_headers, "P-SCOPE-A")
    site_b = _site(client, auth_headers, "P-SCOPE-B")
    device = _device(
        client,
        auth_headers,
        "P-SCOPE-D",
        product["id"],
        site_id=site_b["id"],
    )
    _set_scope(db, admin, "site", site_a["id"])
    csv_text = "code,name\nT01,温度\n"

    response = _import_points(
        client,
        auth_headers,
        device["id"],
        csv_text,
        mapping={"code": "code", "name": "name"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"
    assert db.query(Point).filter_by(device_id=device["id"]).count() == 0


# ---------------------------------------------------------------------------
# Commissioning
# ---------------------------------------------------------------------------


def test_commissioning_without_data_reports_empty_checks(
    client, auth_headers
):
    product = _product(client, auth_headers, "COMM-EMPTY")
    device = _device(client, auth_headers, "COMM-EMPTY-D", product["id"])

    response = client.get(
        f"/api/v1/devices/{device['id']}/commissioning", headers=auth_headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["device"] == {
        "id": device["id"],
        "code": "COMM-EMPTY-D",
        "name": "COMM-EMPTY-D",
        "lifecycle_status": "active",
        "connectivity_status": "offline",
    }
    assert body["endpoints"] == {
        "http_ingest": "/api/v1/ingest/http/COMM-EMPTY-D",
        "mqtt_topic": "iot/v1/default/COMM-EMPTY-D/telemetry",
        "mqtt_unqualified_topic": "iot/v1/COMM-EMPTY-D/telemetry",
    }
    assert body["checks"] == {
        "active": True,
        "credential": False,
        "telemetry": False,
        "command": False,
        "shadow": False,
    }
    assert body["latest_received_at"] is None
    assert body["last_command_status"] is None
    assert body["credential_count"] == 0


def test_commissioning_reports_credentials_telemetry_command_and_shadow(
    client, db, auth_headers
):
    product = _product(client, auth_headers, "COMM-FULL")
    device = _device(client, auth_headers, "COMM-FULL-D", product["id"])
    credential = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert credential.status_code == 201
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json={"code": "T01", "name": "温度"},
    )
    stored = db.get(Device, device["id"])
    write_readings(
        db,
        stored,
        normalize_payload(
            {"ts": "2026-11-26T08:30:00Z", "points": {"T01": 42.5}}
        ),
    )
    now = datetime.now(UTC)
    db.add(
        DeviceCommand(
            tenant_id=stored.tenant_id,
            device_id=stored.id,
            command_id="comm-command-1",
            service="reboot",
            params={},
            status="success",
            requested_at=now,
            expires_at=now + timedelta(minutes=5),
        )
    )
    db.commit()
    shadow = client.patch(
        f"/api/v1/devices/{device['id']}/shadow",
        headers=auth_headers,
        json={"desired": {"power": "on"}},
    )
    assert shadow.status_code == 200, shadow.text

    response = client.get(
        f"/api/v1/devices/{device['id']}/commissioning", headers=auth_headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["checks"] == {
        "active": True,
        "credential": True,
        "telemetry": True,
        "command": True,
        "shadow": True,
    }
    assert body["credential_count"] == 1
    assert body["latest_received_at"] is not None
    assert body["last_command_status"] == "success"
    assert body["device"]["connectivity_status"] == "online"


def test_commissioning_is_tenant_isolated(client, db, auth_headers):
    other = _other_tenant_headers(client, db, "COMMT", "commtadmin")
    product = _product(client, other, "COMMT-P")
    device = _device(client, other, "COMMT-D", product["id"])

    response = client.get(
        f"/api/v1/devices/{device['id']}/commissioning", headers=auth_headers
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"
