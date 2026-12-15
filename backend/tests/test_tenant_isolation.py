import pytest


def _tenant_admin(client, db, code, username):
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
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    ).json()["access_token"]


def test_cross_tenant_device_is_hidden(client, db, admin, auth_headers):
    token = _tenant_admin(client, db, "TA", "taadmin")
    headers = {"Authorization": f"Bearer {token}"}
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "P-A", "name": "A", "thing_model": {"properties": []}},
    ).json()
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": "D-A", "name": "A", "product_id": product["id"]},
    ).json()

    # The default tenant admin must not see tenant TA's device.
    listed = client.get("/api/v1/devices", headers=auth_headers).json()["items"]
    assert all(item["code"] != "D-A" for item in listed)
    response = client.get(f"/api/v1/devices/{device['id']}", headers=auth_headers)
    assert response.status_code == 403


def test_platform_admin_cannot_write_tenant_data(client, db):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import Role, User, UserRole

    platform = User(
        tenant_id=None, username="platform-write", password_hash="hash", status="active"
    )
    db.add(platform)
    db.flush()
    role = Role(
        tenant_id=None, code="platform_admin", name="Platform", permissions=["*"]
    )
    db.add(role)
    db.flush()
    db.add(
        UserRole(
            tenant_id=None, user_id=platform.id, role_id=role.id, scope_type="platform"
        )
    )
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(platform.id, None)}"}

    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "PLATFORM-WRITE", "name": "X", "thing_model": {"properties": []}},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def _seed_device(client, headers, code="DUP"):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    ).json()
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product["id"]},
    ).json()
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=headers,
        json={"code": "T01", "name": "温度"},
    )
    secret = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=headers
    ).json()["secret"]
    return device, secret


def test_same_device_code_in_two_tenants_and_qualified_ingest(client, db):
    token_a = _tenant_admin(client, db, "TA", "taadmin")
    token_b = _tenant_admin(client, db, "TB", "tbadmin")
    device_a, secret_a = _seed_device(client, {"Authorization": f"Bearer {token_a}"})
    device_b, _secret_b = _seed_device(client, {"Authorization": f"Bearer {token_b}"})
    assert device_a["code"] == device_b["code"] == "DUP"

    response = client.post(
        "/api/v1/ingest/http/TA/DUP",
        headers={"X-Device-Secret": secret_a},
        json={"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1.5}},
    )
    assert response.status_code == 200
    assert response.json()["accepted"] == 1

    from induhub.modules.device.models import Device
    from induhub.modules.telemetry.models import Reading

    reading = db.query(Reading).filter_by(device_id=device_a["id"]).one()
    assert reading.tenant_id == db.get(Device, device_a["id"]).tenant_id
    assert db.query(Reading).filter_by(device_id=device_b["id"]).count() == 0


def test_mqtt_qualified_topic_routes_to_the_named_tenant(client, db):
    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.telemetry.models import Reading

    token_a = _tenant_admin(client, db, "TA", "taadmin")
    token_b = _tenant_admin(client, db, "TB", "tbadmin")
    device_a, _ = _seed_device(client, {"Authorization": f"Bearer {token_a}"})
    device_b, _ = _seed_device(client, {"Authorization": f"Bearer {token_b}"})
    payload = b'{"ts":"2026-11-20T08:30:00Z","points":{"T01":2.5}}'

    assert handle_mqtt_message(db, "iot/v1/TA/DUP/telemetry", payload) == 1
    assert db.query(Reading).filter_by(device_id=device_a["id"]).count() == 1
    assert db.query(Reading).filter_by(device_id=device_b["id"]).count() == 0


def test_duplicate_device_code_within_tenant_is_conflict(client, db):
    token = _tenant_admin(client, db, "TD", "tdadmin")
    headers = {"Authorization": f"Bearer {token}"}
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "P-DUP", "name": "P", "thing_model": {"properties": []}},
    ).json()
    payload = {"code": "DEV-DUP", "name": "DUP", "product_id": product["id"]}
    first = client.post("/api/v1/devices", headers=headers, json=payload)
    assert first.status_code == 201
    response = client.post("/api/v1/devices", headers=headers, json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_CODE"


def test_duplicate_product_code_within_tenant_is_conflict(client, db):
    token = _tenant_admin(client, db, "TE", "teadmin")
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"code": "P-DUP", "name": "P", "thing_model": {"properties": []}}
    assert client.post("/api/v1/products", headers=headers, json=payload).status_code == 201
    response = client.post("/api/v1/products", headers=headers, json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_PRODUCT_CODE"


def test_same_product_code_is_allowed_across_tenants(client, db):
    token_a = _tenant_admin(client, db, "TF", "tfadmin")
    token_b = _tenant_admin(client, db, "TG", "tgadmin")
    payload = {"code": "SHARED", "name": "P", "thing_model": {"properties": []}}
    assert (
        client.post(
            "/api/v1/products", headers={"Authorization": f"Bearer {token_a}"}, json=payload
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/products", headers={"Authorization": f"Bearer {token_b}"}, json=payload
        ).status_code
        == 201
    )


def _platform_headers(db):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import Role, User, UserRole

    user = User(
        tenant_id=None, username="platform-fix", password_hash="hash", status="active"
    )
    db.add(user)
    db.flush()
    role = Role(
        tenant_id=None, code="platform_admin_fix", name="Platform", permissions=["*"]
    )
    db.add(role)
    db.flush()
    db.add(
        UserRole(tenant_id=None, user_id=user.id, role_id=role.id, scope_type="platform")
    )
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, None)}"}


def _site(client, headers, code):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _product(client, headers, code):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset(client, headers, site_id, code, parent_id=None):
    payload = {"site_id": site_id, "code": code, "name": code, "type": "group"}
    if parent_id is not None:
        payload["parent_id"] = parent_id
    response = client.post("/api/v1/assets", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id, site_id=None, asset_id=None):
    payload = {"code": code, "name": code, "product_id": product_id}
    if site_id is not None:
        payload["site_id"] = site_id
    if asset_id is not None:
        payload["asset_id"] = asset_id
    response = client.post("/api/v1/devices", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _set_scope(db, admin, scope_type, scope_id):
    from induhub.modules.iam.models import UserRole

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


def _tree_codes(nodes):
    codes = []
    for node in nodes:
        codes.append(node["code"])
        codes.extend(_tree_codes(node["children"]))
    return codes


def test_cross_tenant_business_rows_are_hidden(client, db, admin, auth_headers):
    token = _tenant_admin(client, db, "TH", "thadmin")
    headers = {"Authorization": f"Bearer {token}"}
    site = _site(client, headers, "TH-SITE")
    asset = _asset(client, headers, site["id"], "TH-ASSET")
    product = _product(client, headers, "TH-PRODUCT")
    device = _device(
        client,
        headers,
        "TH-DEVICE",
        product["id"],
        site_id=site["id"],
        asset_id=asset["id"],
    )
    assert (
        client.post(
            f"/api/v1/devices/{device['id']}/points",
            headers=headers,
            json={"code": "T01", "name": "温度"},
        ).status_code
        == 201
    )
    secret = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=headers
    ).json()["secret"]
    assert (
        client.post(
            "/api/v1/ingest/http/TH/TH-DEVICE",
            headers={"X-Device-Secret": secret},
            json={"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1.0}},
        ).status_code
        == 200
    )

    # The default-tenant admin sees none of tenant TH's rows.
    assert client.get("/api/v1/sites", headers=auth_headers).json()["items"] == []
    assert (
        client.get(
            f"/api/v1/assets/tree?site_id={site['id']}", headers=auth_headers
        ).status_code
        == 403
    )
    assert client.get("/api/v1/products", headers=auth_headers).json()["items"] == []
    assert (
        client.get(f"/api/v1/products/{product['id']}", headers=auth_headers).status_code
        == 403
    )
    assert client.get("/api/v1/devices", headers=auth_headers).json()["items"] == []
    assert (
        client.get(f"/api/v1/devices/{device['id']}", headers=auth_headers).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/devices/{device['id']}/points", headers=auth_headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/devices/{device['id']}/latest", headers=auth_headers
        ).status_code
        == 403
    )
    series = client.get(
        f"/api/v1/telemetry/series?device_id={device['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z",
        headers=auth_headers,
    )
    assert series.status_code == 403
    overview = client.get("/api/v1/overview", headers=auth_headers).json()
    assert overview["devices_total"] == 0
    assert overview["readings_total"] == 0

    # The owning tenant still sees its own rows.
    owned = client.get("/api/v1/devices", headers=headers).json()["items"]
    assert [item["id"] for item in owned] == [device["id"]]


def test_site_scope_limits_sites_and_asset_creates(client, db, admin, auth_headers):
    site_a = _site(client, auth_headers, "SC-A")
    site_b = _site(client, auth_headers, "SC-B")
    _asset(client, auth_headers, site_b["id"], "SC-ASSET")
    _set_scope(db, admin, "site", site_a["id"])

    listed = client.get("/api/v1/sites", headers=auth_headers).json()["items"]
    assert [item["code"] for item in listed] == ["SC-A"]
    assert (
        client.get(
            f"/api/v1/assets/tree?site_id={site_b['id']}", headers=auth_headers
        ).status_code
        == 403
    )
    denied = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={"site_id": site_b["id"], "code": "SC-DENY", "name": "x", "type": "group"},
    )
    assert denied.status_code == 403


def test_asset_scope_limits_assets_and_devices(client, db, admin, auth_headers):
    site = _site(client, auth_headers, "AS-SITE")
    root = _asset(client, auth_headers, site["id"], "AS-ROOT")
    child = _asset(client, auth_headers, site["id"], "AS-CHILD", parent_id=root["id"])
    outside = _asset(client, auth_headers, site["id"], "AS-OUT")
    product = _product(client, auth_headers, "AS-P")
    inside_device = _device(
        client,
        auth_headers,
        "AS-IN",
        product["id"],
        site_id=site["id"],
        asset_id=child["id"],
    )
    _device(
        client,
        auth_headers,
        "AS-OUT-DEV",
        product["id"],
        site_id=site["id"],
        asset_id=outside["id"],
    )
    _set_scope(db, admin, "asset", root["id"])

    tree = client.get(
        f"/api/v1/assets/tree?site_id={site['id']}", headers=auth_headers
    ).json()
    assert set(_tree_codes(tree)) == {"AS-ROOT", "AS-CHILD"}
    devices = client.get("/api/v1/devices", headers=auth_headers).json()["items"]
    assert [item["id"] for item in devices] == [inside_device["id"]]
    denied = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={
            "site_id": site["id"],
            "parent_id": outside["id"],
            "code": "AS-DENY",
            "name": "x",
            "type": "group",
        },
    )
    assert denied.status_code == 403


def test_device_scope_limits_devices_and_blocks_unscoped_create(
    client, db, admin, auth_headers
):
    product = _product(client, auth_headers, "DS-P")
    device_a = _device(client, auth_headers, "DS-A", product["id"])
    device_b = _device(client, auth_headers, "DS-B", product["id"])
    _set_scope(db, admin, "device", device_a["id"])

    listed = client.get("/api/v1/devices", headers=auth_headers).json()["items"]
    assert [item["id"] for item in listed] == [device_a["id"]]
    assert (
        client.get(f"/api/v1/devices/{device_b['id']}", headers=auth_headers).status_code
        == 403
    )
    denied = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "DS-NEW", "name": "N", "product_id": product["id"]},
    )
    assert denied.status_code == 403
    assert client.get("/api/v1/overview", headers=auth_headers).json()["devices_total"] == 1


def test_disabled_tenant_cannot_ingest(client, db, admin, auth_headers):
    from induhub.core.errors import AppError
    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.ingest.normalize import normalize_payload
    from induhub.modules.device.models import Device
    from induhub.modules.telemetry.models import Reading
    from induhub.modules.telemetry.service import write_readings

    device, secret = _seed_device(client, auth_headers, code="DIS")
    ok = client.post(
        "/api/v1/ingest/http/DIS",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1.0}},
    )
    assert ok.status_code == 200

    platform = _platform_headers(db)
    disabled = client.put(
        f"/api/v1/tenants/{admin.tenant_id}",
        headers=platform,
        json={"status": "disabled"},
    )
    assert disabled.status_code == 200

    blocked = {"ts": "2026-11-20T09:00:00Z", "points": {"T01": 2.0}}
    assert (
        client.post(
            "/api/v1/ingest/http/DIS",
            headers={"X-Device-Secret": secret},
            json=blocked,
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/ingest/http/default/DIS",
            headers={"X-Device-Secret": secret},
            json=blocked,
        ).status_code
        == 401
    )
    mqtt_payload = b'{"ts":"2026-11-20T09:00:00Z","points":{"T01":3.0}}'
    assert handle_mqtt_message(db, "iot/v1/DIS/telemetry", mqtt_payload) == 0
    assert handle_mqtt_message(db, "iot/v1/default/DIS/telemetry", mqtt_payload) == 0

    stored = db.get(Device, device["id"])
    with pytest.raises(AppError) as exc_info:
        write_readings(
            db,
            stored,
            normalize_payload({"ts": "2026-11-20T10:00:00Z", "points": {"T01": 4.0}}),
        )
    assert exc_info.value.code == "TENANT_DISABLED"
    assert db.query(Reading).filter_by(device_id=device["id"]).count() == 1


def test_legacy_acl_prefix_does_not_match_qualified_topics(
    client, db, auth_headers
):
    # Default tenant owns device code "TA"; tenant "TA" owns device "DUP".
    _seed_device(client, auth_headers, code="TA")
    token = _tenant_admin(client, db, "TA", "taadmin")
    headers = {"Authorization": f"Bearer {token}"}
    product = _product(client, headers, "ACL-P")
    _device(client, headers, "DUP", product["id"])

    allowed = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "TA", "topic": "iot/v1/TA/telemetry", "acc": 2},
    )
    assert allowed.status_code == 200
    denied = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "TA", "topic": "iot/v1/TA/DUP/telemetry", "acc": 2},
    )
    assert denied.status_code == 403


def test_qualified_device_keeps_legacy_prefix_denied(client, db):
    token = _tenant_admin(client, db, "TQ", "tqadmin")
    headers = {"Authorization": f"Bearer {token}"}
    _seed_device(client, headers, code="QD")

    allowed = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "TQ/QD", "topic": "iot/v1/TQ/QD/telemetry", "acc": 2},
    )
    assert allowed.status_code == 200
    denied = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "TQ/QD", "topic": "iot/v1/QD/telemetry", "acc": 2},
    )
    assert denied.status_code == 403


def test_platform_username_is_reserved_as_device_code(client, db, auth_headers):
    from induhub.core.config import settings

    product = _product(client, auth_headers, "RSV-P")
    response = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": settings.mqtt_platform_username,
            "name": "X",
            "product_id": product["id"],
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_DEVICE_CODE_RESERVED"


def test_events_segment_is_reserved_as_device_code(client, db, auth_headers):
    # The legacy event route ``/ingest/http/{device_code}/events`` would shadow
    # the qualified telemetry route for a device literally named ``events``.
    product = _product(client, auth_headers, "RSV-EVENTS")
    response = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "events", "name": "X", "product_id": product["id"]},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_DEVICE_CODE_RESERVED"


def test_cross_site_parent_and_device_asset_are_rejected(client, db, auth_headers):
    site_a = _site(client, auth_headers, "XS-A")
    site_b = _site(client, auth_headers, "XS-B")
    parent = _asset(client, auth_headers, site_a["id"], "XS-PARENT")
    product = _product(client, auth_headers, "XS-P")

    asset_response = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={
            "site_id": site_b["id"],
            "parent_id": parent["id"],
            "code": "XS-CHILD",
            "name": "x",
            "type": "group",
        },
    )
    assert asset_response.status_code == 422
    assert asset_response.json()["code"] == "VALID_ASSET_PARENT_SITE"

    device_response = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": "XS-DEVICE",
            "name": "x",
            "product_id": product["id"],
            "site_id": site_b["id"],
            "asset_id": parent["id"],
        },
    )
    assert device_response.status_code == 422
    assert device_response.json()["code"] == "VALID_DEVICE_ASSET_SITE"
