from datetime import datetime


def _seed(client, headers):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "PI", "name": "P", "thing_model": {"properties": []}},
    ).json()
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": "DI", "name": "D", "product_id": product["id"]},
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


def test_http_ingest_writes_reading(client, auth_headers):
    device, secret = _seed(client, auth_headers)
    response = client.post(
        "/api/v1/ingest/http/DI",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-20T08:30:00Z", "points": {"T01": 23.5}},
    )
    assert response.status_code == 200
    assert response.json()["accepted"] == 1

    latest = client.get(
        f"/api/v1/devices/{device['id']}/latest", headers=auth_headers
    )
    assert latest.json()["items"][0]["value"] == 23.5


def test_http_ingest_rejects_wrong_secret(client, auth_headers):
    _seed(client, auth_headers)
    response = client.post(
        "/api/v1/ingest/http/DI",
        headers={"X-Device-Secret": "wrong"},
        json={"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1}},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"


def test_http_ingest_reports_unknown_point(client, auth_headers):
    _device, secret = _seed(client, auth_headers)
    response = client.post(
        "/api/v1/ingest/http/DI",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-20T08:30:00Z", "points": {"NOPE": 1}},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INGEST_UNKNOWN_POINT"


def test_mqtt_auth_endpoint(client, auth_headers):
    _device, secret = _seed(client, auth_headers)
    response = client.post(
        "/api/v1/auth/mqtt/user",
        json={"username": "DI", "password": secret},
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_mqtt_acl_allows_own_topic_only(client, auth_headers):
    _device, _secret = _seed(client, auth_headers)
    allowed = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "DI", "topic": "iot/v1/DI/telemetry", "acc": 2},
    )
    assert allowed.status_code == 200
    denied = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "DI", "topic": "iot/v1/OTHER/telemetry", "acc": 2},
    )
    assert denied.status_code == 403


def test_mqtt_handler_survives_malformed_payload(db):
    from induhub.ingest.mqtt import handle_mqtt_message

    assert handle_mqtt_message(db, "iot/v1/UNKNOWN/telemetry", b"not-json") == 0
    assert handle_mqtt_message(db, "iot/v1/UNKNOWN/telemetry", b'{"bad": true}') == 0


def test_mqtt_handler_logs_rejected_payload(db, caplog):
    from induhub.ingest.mqtt import handle_mqtt_message

    with caplog.at_level("WARNING", logger="induhub.ingest.mqtt"):
        assert handle_mqtt_message(db, "iot/v1/UNKNOWN/telemetry", b"not-json") == 0
    assert any("reject" in record.message.lower() for record in caplog.records)


def test_mqtt_handler_rejects_disabled_device(client, db, auth_headers):
    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.device.models import Device
    from induhub.modules.telemetry.models import Reading

    device, _secret = _seed(client, auth_headers)
    model = db.get(Device, device["id"])
    model.lifecycle_status = "disabled"
    db.commit()
    payload = b'{"ts":"2026-11-20T08:30:00Z","points":{"T01":1}}'
    assert handle_mqtt_message(db, "iot/v1/DI/telemetry", payload) == 0
    assert db.query(Reading).count() == 0


def test_mqtt_handler_rejects_device_without_active_credential(
    client, db, auth_headers
):
    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.device.models import DeviceCredential
    from induhub.modules.telemetry.models import Reading

    device, _secret = _seed(client, auth_headers)
    credential = (
        db.query(DeviceCredential).filter_by(device_id=device["id"]).one()
    )
    credential.revoked = True
    db.commit()
    payload = b'{"ts":"2026-11-20T08:30:00Z","points":{"T01":1}}'
    assert handle_mqtt_message(db, "iot/v1/DI/telemetry", payload) == 0
    assert db.query(Reading).count() == 0


def test_mqtt_handler_rejects_expired_credential(client, db, auth_headers):
    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.device.models import DeviceCredential
    from induhub.modules.telemetry.models import Reading

    device, _secret = _seed(client, auth_headers)
    credential = db.query(DeviceCredential).filter_by(device_id=device["id"]).one()
    credential.expires_at = datetime(2020, 1, 1)  # naive, as SQLite returns it
    db.commit()
    payload = b'{"ts":"2026-11-20T08:30:00Z","points":{"T01":1}}'
    assert handle_mqtt_message(db, "iot/v1/DI/telemetry", payload) == 0
    assert db.query(Reading).count() == 0


def test_mqtt_handler_allows_valid_sibling_credential(client, db, auth_headers):
    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.device.models import DeviceCredential

    device, _secret = _seed(client, auth_headers)
    client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    expired = (
        db.query(DeviceCredential)
        .filter_by(device_id=device["id"])
        .order_by(DeviceCredential.id)
        .first()
    )
    expired.expires_at = datetime(2020, 1, 1)
    db.commit()
    payload = b'{"ts":"2026-11-20T08:30:00Z","points":{"T01":1}}'
    assert handle_mqtt_message(db, "iot/v1/DI/telemetry", payload) == 1


def test_mqtt_acl_rejects_expired_credential(client, db, auth_headers):
    from induhub.modules.device.models import DeviceCredential

    device, _secret = _seed(client, auth_headers)
    credential = db.query(DeviceCredential).filter_by(device_id=device["id"]).one()
    credential.expires_at = datetime(2020, 1, 1)
    db.commit()
    response = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "DI", "topic": "iot/v1/DI/telemetry", "acc": 2},
    )
    assert response.status_code == 403


def test_mqtt_acl_allows_valid_sibling_credential(client, db, auth_headers):
    from induhub.modules.device.models import DeviceCredential

    device, _secret = _seed(client, auth_headers)
    client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    expired = (
        db.query(DeviceCredential)
        .filter_by(device_id=device["id"])
        .order_by(DeviceCredential.id)
        .first()
    )
    expired.expires_at = datetime(2020, 1, 1)
    db.commit()
    response = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "DI", "topic": "iot/v1/DI/telemetry", "acc": 2},
    )
    assert response.status_code == 200


def test_mqtt_platform_account_authenticates(client):
    from induhub.core.config import settings

    response = client.post(
        "/api/v1/auth/mqtt/user",
        json={
            "username": settings.mqtt_platform_username,
            "password": settings.mqtt_platform_password,
        },
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_mqtt_platform_account_rejects_wrong_password(client):
    from induhub.core.config import settings

    response = client.post(
        "/api/v1/auth/mqtt/user",
        json={
            "username": settings.mqtt_platform_username,
            "password": "wrong",
        },
    )
    assert response.status_code == 403


def test_mqtt_platform_account_can_subscribe_any_topic(client):
    from induhub.core.config import settings

    response = client.post(
        "/api/v1/auth/mqtt/acl",
        json={
            "username": settings.mqtt_platform_username,
            "topic": "iot/v1/ANY/telemetry",
            "acc": 4,
        },
    )
    assert response.status_code == 200


# --- MQTT dispatch for shadow reports and events (P1-B2a Task 6) ---

EVENT_MODEL = {
    "properties": [],
    "events": [
        {"key": "boot", "name": "启动", "level": "info", "params": []},
    ],
}


def _seed_event_device(client, headers, code="EVT"):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": f"P-{code}", "name": code, "thing_model": EVENT_MODEL},
    ).json()
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product["id"]},
    ).json()
    client.post(f"/api/v1/devices/{device['id']}/credentials", headers=headers)
    return device


def test_mqtt_handler_dispatches_shadow_reported(client, db, auth_headers):
    from sqlalchemy import select

    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.shadow.models import DeviceShadow

    device, _secret = _seed(client, auth_headers)
    assert (
        handle_mqtt_message(
            db, "iot/v1/DI/shadow/reported", b'{"temperature": 21.5}'
        )
        == 1
    )
    shadow = db.scalar(
        select(DeviceShadow).where(DeviceShadow.device_id == device["id"])
    )
    assert shadow.reported == {"temperature": 21.5}


def test_mqtt_handler_dispatches_qualified_shadow_reported(db):
    from sqlalchemy import select

    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.device.models import (
        Device,
        DeviceCredential,
        hashed_secret,
        new_secret,
    )
    from induhub.modules.product.models import Product
    from induhub.modules.shadow.models import DeviceShadow
    from induhub.modules.tenant.models import Tenant

    tenant = Tenant(code="TA", name="TA")
    db.add(tenant)
    db.flush()
    product = Product(
        tenant_id=tenant.id, code="P-DQ", name="P", thing_model={}
    )
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code="DQ",
        name="DQ",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    db.add(
        DeviceCredential(
            tenant_id=tenant.id,
            device_id=device.id,
            secret_hash=hashed_secret(new_secret()),
        )
    )
    db.commit()

    assert (
        handle_mqtt_message(
            db, "iot/v1/TA/DQ/shadow/reported", b'{"mode": "auto"}'
        )
        == 1
    )
    shadow = db.scalar(
        select(DeviceShadow).where(DeviceShadow.device_id == device.id)
    )
    assert shadow.reported == {"mode": "auto"}


def test_mqtt_handler_dispatches_event(client, db, auth_headers):
    from sqlalchemy import select

    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.event.models import DeviceEvent

    device = _seed_event_device(client, auth_headers)
    payload = (
        b'{"ts": "2026-11-20T08:30:00Z", "event_key": "boot", "params": {}}'
    )
    assert handle_mqtt_message(db, "iot/v1/EVT/event", payload) == 1

    row = db.scalar(
        select(DeviceEvent).where(DeviceEvent.device_id == device["id"])
    )
    assert row.event_key == "boot"
    assert row.level == "info"


def test_mqtt_handler_skips_unhandled_topics(client, db, auth_headers):
    from sqlalchemy import select

    from induhub.ingest.mqtt import handle_mqtt_message
    from induhub.modules.shadow.models import DeviceShadow

    device, _secret = _seed(client, auth_headers)
    for topic in (
        "iot/v1/DI/shadow/desired",
        "iot/v1/DI/shadow/delta",
        "iot/v1/DI/command",
    ):
        assert handle_mqtt_message(db, topic, b'{"target": "x"}') == 0
    shadow = db.scalar(
        select(DeviceShadow).where(DeviceShadow.device_id == device["id"])
    )
    assert shadow is None
