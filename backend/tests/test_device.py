def _create_product(client, headers):
    return client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "SENSOR", "name": "传感器", "thing_model": {"properties": []}},
    ).json()


def test_register_device_and_issue_credential(client, admin, auth_headers):
    product = _create_product(client, auth_headers)
    device = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "DEV-001", "name": "一号设备", "product_id": product["id"]},
    )
    assert device.status_code == 201
    device_id = device.json()["id"]

    credential = client.post(
        f"/api/v1/devices/{device_id}/credentials", headers=auth_headers
    )
    assert credential.status_code == 201
    body = credential.json()
    assert body["secret"]
    assert body["credential_id"]


def test_device_code_with_slash_is_rejected(client, auth_headers):
    product = _create_product(client, auth_headers)
    response = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "DEV/1", "name": "bad", "product_id": product["id"]},
    )
    assert response.status_code == 422


def test_duplicate_device_code_conflicts(client, admin, auth_headers):
    product = _create_product(client, auth_headers)
    payload = {"code": "DEV-DUP", "name": "重复", "product_id": product["id"]}
    client.post("/api/v1/devices", headers=auth_headers, json=payload)
    response = client.post("/api/v1/devices", headers=auth_headers, json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_CODE"


def test_revoked_credential_fails_authentication(client, db, admin, auth_headers):
    from induhub.modules.device.service import authenticate_device

    product = _create_product(client, auth_headers)
    device = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "DEV-REVOKE", "name": "吊销", "product_id": product["id"]},
    ).json()
    credential = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    ).json()
    assert authenticate_device(db, "DEV-REVOKE", credential["secret"]) is not None
    client.post(
        f"/api/v1/devices/{device['id']}/credentials/{credential['credential_id']}/revoke",
        headers=auth_headers,
    )
    assert authenticate_device(db, "DEV-REVOKE", credential["secret"]) is None


def test_device_scope_hides_other_sites(client, db, admin, auth_headers):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import UserRole

    site_a = client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "DEV-A", "name": "A", "timezone": "Asia/Shanghai"},
    ).json()
    site_b = client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "DEV-B", "name": "B", "timezone": "Asia/Shanghai"},
    ).json()
    product = _create_product(client, auth_headers)
    client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": "D-A",
            "name": "A",
            "product_id": product["id"],
            "site_id": site_a["id"],
        },
    )
    device_b = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": "D-B",
            "name": "B",
            "product_id": product["id"],
            "site_id": site_b["id"],
        },
    ).json()
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "site"
    relation.scope_id = site_a["id"]
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"}
    listed = client.get("/api/v1/devices", headers=headers).json()["items"]
    assert [item["code"] for item in listed] == ["D-A"]
    denied = client.get(f"/api/v1/devices/{device_b['id']}", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"


def test_site_scope_guards_telemetry_and_writes(client, db, admin, auth_headers):
    from induhub.core.security import create_access_token
    from induhub.ingest.normalize import normalize_payload
    from induhub.modules.device.models import Device
    from induhub.modules.iam.models import UserRole
    from induhub.modules.telemetry.service import write_readings

    site_a = client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "GUARD-A", "name": "A", "timezone": "Asia/Shanghai"},
    ).json()
    site_b = client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "GUARD-B", "name": "B", "timezone": "Asia/Shanghai"},
    ).json()
    product = _create_product(client, auth_headers)
    client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": "GUARD-DEV-A",
            "name": "A",
            "product_id": product["id"],
            "site_id": site_a["id"],
        },
    )
    device_b = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": "GUARD-DEV-B",
            "name": "B",
            "product_id": product["id"],
            "site_id": site_b["id"],
        },
    ).json()
    client.post(
        f"/api/v1/devices/{device_b['id']}/points",
        headers=auth_headers,
        json={"code": "T01", "name": "温度"},
    )
    write_readings(
        db,
        db.get(Device, device_b["id"]),
        normalize_payload(
            {"ts": "2026-11-20T08:30:00Z", "points": {"T01": 42.0}}
        ),
    )
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "site"
    relation.scope_id = site_a["id"]
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"}

    assert client.get(
        f"/api/v1/devices/{device_b['id']}/latest", headers=headers
    ).status_code == 403
    assert client.get(
        f"/api/v1/devices/{device_b['id']}/points", headers=headers
    ).status_code == 403
    series = client.get(
        f"/api/v1/telemetry/series?device_id={device_b['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z",
        headers=headers,
    )
    assert series.status_code == 403
    assert client.get("/api/v1/overview", headers=headers).json()["devices_total"] == 1
    assert client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "site_id": site_b["id"],
            "code": "DENIED",
            "name": "denied",
            "type": "group",
        },
    ).status_code == 403
    assert client.post(
        f"/api/v1/devices/{device_b['id']}/points",
        headers=headers,
        json={"code": "T02", "name": "denied"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/devices/{device_b['id']}/credentials", headers=headers
    ).status_code == 403


def test_device_with_missing_product_is_rejected(client, admin, auth_headers):
    response = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "NO-PRODUCT", "name": "X", "product_id": 999999},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_PRODUCT"
