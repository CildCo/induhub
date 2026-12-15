import pytest


def _product(client, headers, code, *, auto_activate):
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


def _device(client, headers, code, product_id):
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device_with_credential(client, headers, code, *, auto_activate=True):
    product = _product(client, headers, f"{code}-P", auto_activate=auto_activate)
    device = _device(client, headers, code, product["id"])
    secret = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=headers
    ).json()["secret"]
    return device, secret


def test_new_device_is_active_when_product_auto_activates(client, auth_headers):
    product = _product(client, auth_headers, "AUTO", auto_activate=True)
    device = _device(client, auth_headers, "AUTO-D", product["id"])

    assert device["lifecycle_status"] == "active"
    assert device["connectivity_status"] == "offline"
    assert device["model_version_id"] is None
    assert "status" not in device


def test_new_device_is_pre_registered_when_product_does_not_auto_activate(
    client, auth_headers
):
    product = _product(client, auth_headers, "MANUAL", auto_activate=False)
    device = _device(client, auth_headers, "MANUAL-D", product["id"])

    assert device["lifecycle_status"] == "pre_registered"
    assert device["connectivity_status"] == "offline"


def test_device_out_exposes_lifecycle_fields(client, auth_headers):
    product = _product(client, auth_headers, "OUT", auto_activate=True)
    created = _device(client, auth_headers, "OUT-D", product["id"])

    fetched = client.get(f"/api/v1/devices/{created['id']}", headers=auth_headers)
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["lifecycle_status"] == "active"
    assert body["connectivity_status"] == "offline"
    assert body["model_version_id"] is None
    assert "status" not in body


@pytest.mark.parametrize("lifecycle", ["pre_registered", "disabled", "retired"])
def test_non_active_device_cannot_authenticate(client, db, auth_headers, lifecycle):
    from induhub.modules.device.models import Device
    from induhub.modules.device.service import authenticate_device

    device, secret = _device_with_credential(client, auth_headers, "AUTH")
    model = db.get(Device, device["id"])
    model.lifecycle_status = lifecycle
    db.commit()

    assert authenticate_device(db, "AUTH", secret) is None


@pytest.mark.parametrize("lifecycle", ["pre_registered", "disabled", "retired"])
def test_mqtt_acl_rejects_non_active_device(client, db, auth_headers, lifecycle):
    from induhub.modules.device.models import Device

    device, _secret = _device_with_credential(client, auth_headers, "ACL")
    model = db.get(Device, device["id"])
    model.lifecycle_status = lifecycle
    db.commit()

    response = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": "ACL", "topic": "iot/v1/ACL/telemetry", "acc": 2},
    )
    assert response.status_code == 403


def test_http_ingest_rejects_non_active_device(client, db, auth_headers):
    from induhub.modules.device.models import Device

    device, secret = _device_with_credential(client, auth_headers, "INACTIVE")
    model = db.get(Device, device["id"])
    model.lifecycle_status = "disabled"
    db.commit()

    response = client.post(
        "/api/v1/ingest/http/INACTIVE",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1}},
    )
    assert response.status_code == 401


def test_telemetry_sets_connectivity_online_without_changing_lifecycle(
    client, db, auth_headers
):
    from induhub.ingest.normalize import normalize_payload
    from induhub.modules.device.models import Device
    from induhub.modules.telemetry.service import write_readings

    product = _product(client, auth_headers, "TEL", auto_activate=True)
    device = _device(client, auth_headers, "TEL-D", product["id"])
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json={"code": "T01", "name": "温度"},
    )
    model = db.get(Device, device["id"])
    assert model.lifecycle_status == "active"

    write_readings(
        db,
        model,
        normalize_payload({"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1.5}}),
    )

    db.refresh(model)
    assert model.connectivity_status == "online"
    assert model.lifecycle_status == "active"


def test_telemetry_rejects_non_active_lifecycle(client, db, auth_headers):
    from induhub.core.errors import AppError
    from induhub.ingest.normalize import normalize_payload
    from induhub.modules.device.models import Device
    from induhub.modules.telemetry.models import Reading
    from induhub.modules.telemetry.service import write_readings

    product = _product(client, auth_headers, "TELOFF", auto_activate=True)
    device = _device(client, auth_headers, "TELOFF-D", product["id"])
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json={"code": "T01", "name": "温度"},
    )
    model = db.get(Device, device["id"])
    model.lifecycle_status = "retired"
    db.commit()

    with pytest.raises(AppError) as exc:
        write_readings(
            db,
            model,
            normalize_payload({"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1.5}}),
        )
    assert exc.value.code == "DEVICE_INACTIVE"
    assert db.query(Reading).count() == 0


def _site(client, headers, code):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset(client, headers, site_id, code):
    response = client.post(
        "/api/v1/assets",
        headers=headers,
        json={"site_id": site_id, "code": code, "name": code, "type": "group"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _transition(client, headers, device_id, action):
    return client.post(f"/api/v1/devices/{device_id}/{action}", headers=headers)


def _set_scope(db, admin, scope_type, scope_id):
    from induhub.modules.iam.models import UserRole

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


def _tenant_headers(client, db, code, username):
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


def test_lifecycle_transitions_and_retire(client, auth_headers):
    product = _product(client, auth_headers, "LC", auto_activate=True)
    device = _device(client, auth_headers, "LC-D", product["id"])

    retired = _transition(client, auth_headers, device["id"], "retire")
    assert retired.status_code == 200, retired.text
    assert retired.json()["lifecycle_status"] == "retired"

    blocked = _transition(client, auth_headers, device["id"], "activate")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "CONFLICT_DEVICE_STATE"


def test_activate_from_pre_registered_and_disabled(client, auth_headers):
    product = _product(client, auth_headers, "ACT", auto_activate=False)
    device = _device(client, auth_headers, "ACT-D", product["id"])
    assert device["lifecycle_status"] == "pre_registered"

    activated = _transition(client, auth_headers, device["id"], "activate")
    assert activated.status_code == 200, activated.text
    assert activated.json()["lifecycle_status"] == "active"
    assert activated.json()["connectivity_status"] == "offline"

    assert _transition(client, auth_headers, device["id"], "disable").status_code == 200
    reactivated = _transition(client, auth_headers, device["id"], "activate")
    assert reactivated.status_code == 200
    assert reactivated.json()["lifecycle_status"] == "active"


def test_activate_is_idempotent_for_active_device(client, auth_headers):
    product = _product(client, auth_headers, "ACTID", auto_activate=True)
    device = _device(client, auth_headers, "ACTID-D", product["id"])

    response = _transition(client, auth_headers, device["id"], "activate")
    assert response.status_code == 200
    assert response.json()["lifecycle_status"] == "active"


def test_disable_transitions_and_idempotency(client, auth_headers):
    product = _product(client, auth_headers, "DIS", auto_activate=True)
    active = _device(client, auth_headers, "DIS-A", product["id"])

    disabled = _transition(client, auth_headers, active["id"], "disable")
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["lifecycle_status"] == "disabled"
    assert disabled.json()["connectivity_status"] == "offline"

    again = _transition(client, auth_headers, active["id"], "disable")
    assert again.status_code == 200
    assert again.json()["lifecycle_status"] == "disabled"

    manual = _product(client, auth_headers, "DIS-M", auto_activate=False)
    pre = _device(client, auth_headers, "DIS-P", manual["id"])
    blocked = _transition(client, auth_headers, pre["id"], "disable")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "CONFLICT_DEVICE_STATE"


def test_disable_retired_device_conflicts(client, auth_headers):
    product = _product(client, auth_headers, "DISR", auto_activate=True)
    device = _device(client, auth_headers, "DISR-D", product["id"])
    assert _transition(client, auth_headers, device["id"], "retire").status_code == 200

    blocked = _transition(client, auth_headers, device["id"], "disable")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "CONFLICT_DEVICE_STATE"


@pytest.mark.parametrize("auto_activate,prepare", [(False, None), (True, None), (True, "disable")])
def test_retire_from_any_non_retired_state(client, auth_headers, auto_activate, prepare):
    product = _product(client, auth_headers, "RET", auto_activate=auto_activate)
    device = _device(client, auth_headers, "RET-D", product["id"])
    if prepare is not None:
        assert _transition(client, auth_headers, device["id"], prepare).status_code == 200

    retired = _transition(client, auth_headers, device["id"], "retire")
    assert retired.status_code == 200, retired.text
    assert retired.json()["lifecycle_status"] == "retired"

    again = _transition(client, auth_headers, device["id"], "retire")
    assert again.status_code == 200
    assert again.json()["lifecycle_status"] == "retired"


def test_leaving_active_sets_connectivity_offline(client, db, auth_headers):
    from induhub.modules.device.models import Device

    product = _product(client, auth_headers, "CONN", auto_activate=True)
    device = _device(client, auth_headers, "CONN-D", product["id"])
    model = db.get(Device, device["id"])
    model.connectivity_status = "online"
    db.commit()

    disabled = _transition(client, auth_headers, device["id"], "disable")
    assert disabled.status_code == 200
    assert disabled.json()["connectivity_status"] == "offline"


def test_activate_does_not_mark_device_online(client, auth_headers):
    product = _product(client, auth_headers, "ONLINE", auto_activate=False)
    device = _device(client, auth_headers, "ONLINE-D", product["id"])

    activated = _transition(client, auth_headers, device["id"], "activate")
    assert activated.status_code == 200
    assert activated.json()["connectivity_status"] == "offline"


def test_transition_missing_device_returns_404(client, auth_headers):
    response = _transition(client, auth_headers, 999999, "activate")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_DEVICE"


def test_update_device_name_site_and_asset(client, db, auth_headers):
    from induhub.modules.device.models import Device

    site = _site(client, auth_headers, "UP-SITE")
    asset = _asset(client, auth_headers, site["id"], "UP-ASSET")
    product = _product(client, auth_headers, "UP", auto_activate=True)
    device = _device(client, auth_headers, "UP-D", product["id"])

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "new name", "site_id": site["id"], "asset_id": asset["id"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "new name"
    assert body["site_id"] == site["id"]

    model = db.get(Device, device["id"])
    db.refresh(model)
    assert model.asset_id == asset["id"]

    cleared = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"site_id": None, "asset_id": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["site_id"] is None
    db.refresh(model)
    assert model.asset_id is None


@pytest.mark.parametrize("prepare", ["disable", "retire"])
def test_update_rejects_disabled_and_retired_device(client, db, auth_headers, prepare):
    from induhub.modules.device.models import Device

    product = _product(client, auth_headers, "UPDX", auto_activate=True)
    device = _device(client, auth_headers, "UPDX-D", product["id"])
    assert _transition(client, auth_headers, device["id"], prepare).status_code == 200

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "renamed"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_STATE"

    model = db.get(Device, device["id"])
    db.refresh(model)
    assert model.name == "UPDX-D"
    assert model.lifecycle_status == ("disabled" if prepare == "disable" else "retired")


def test_update_allowed_for_pre_registered_and_active_device(client, auth_headers):
    product = _product(client, auth_headers, "UPOK", auto_activate=False)
    device = _device(client, auth_headers, "UPOK-D", product["id"])
    assert device["lifecycle_status"] == "pre_registered"

    pre = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "pre"},
    )
    assert pre.status_code == 200, pre.text
    assert pre.json()["name"] == "pre"

    assert _transition(client, auth_headers, device["id"], "activate").status_code == 200
    active = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "active"},
    )
    assert active.status_code == 200, active.text
    assert active.json()["name"] == "active"


def test_update_rejects_asset_from_other_site(client, auth_headers):
    site_a = _site(client, auth_headers, "UA-A")
    site_b = _site(client, auth_headers, "UA-B")
    asset_b = _asset(client, auth_headers, site_b["id"], "UA-B-ASSET")
    product = _product(client, auth_headers, "UA", auto_activate=True)
    device = _device(client, auth_headers, "UA-D", product["id"])

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"site_id": site_a["id"], "asset_id": asset_b["id"]},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_DEVICE_ASSET_SITE"


def test_update_rejects_cross_tenant_site_and_asset(client, db, auth_headers):
    other = _tenant_headers(client, db, "TU", "tuadmin")
    foreign_site = _site(client, other, "TU-SITE")
    foreign_asset = _asset(client, other, foreign_site["id"], "TU-ASSET")
    product = _product(client, auth_headers, "TU-P", auto_activate=True)
    device = _device(client, auth_headers, "TU-D", product["id"])

    site_response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"site_id": foreign_site["id"]},
    )
    assert site_response.status_code == 403
    asset_response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"asset_id": foreign_asset["id"]},
    )
    assert asset_response.status_code == 403


def test_update_respects_site_scope(client, db, admin, auth_headers):
    site_a = _site(client, auth_headers, "US-A")
    site_b = _site(client, auth_headers, "US-B")
    product = _product(client, auth_headers, "US", auto_activate=True)
    own = _device(client, auth_headers, "US-OWN", product["id"])
    client.put(
        f"/api/v1/devices/{own['id']}",
        headers=auth_headers,
        json={"site_id": site_a["id"]},
    )
    outside = _device(client, auth_headers, "US-OUT", product["id"])
    client.put(
        f"/api/v1/devices/{outside['id']}",
        headers=auth_headers,
        json={"site_id": site_b["id"]},
    )
    _set_scope(db, admin, "site", site_a["id"])

    moved = client.put(
        f"/api/v1/devices/{own['id']}",
        headers=auth_headers,
        json={"site_id": site_b["id"]},
    )
    assert moved.status_code == 403
    assert moved.json()["code"] == "PERM_DENIED"

    hidden = client.put(
        f"/api/v1/devices/{outside['id']}",
        headers=auth_headers,
        json={"name": "hidden"},
    )
    assert hidden.status_code == 403


def test_device_scope_can_update_name_without_placement(client, db, admin, auth_headers):
    product = _product(client, auth_headers, "UD", auto_activate=True)
    device = _device(client, auth_headers, "UD-D", product["id"])
    _set_scope(db, admin, "device", device["id"])

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "renamed"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "renamed"
    assert _transition(client, auth_headers, device["id"], "disable").status_code == 200


def test_asset_scope_can_update_name_of_placed_device(client, db, admin, auth_headers):
    site = _site(client, auth_headers, "UAS-SITE")
    asset = _asset(client, auth_headers, site["id"], "UAS-ASSET")
    product = _product(client, auth_headers, "UAS", auto_activate=True)
    device = _device(client, auth_headers, "UAS-D", product["id"])
    client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"site_id": site["id"], "asset_id": asset["id"]},
    )
    _set_scope(db, admin, "asset", asset["id"])

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "renamed"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "renamed"


def test_delete_pre_registered_device_removes_children(client, db, auth_headers):
    from induhub.modules.device.models import Device, DeviceCredential
    from induhub.modules.point.models import Point

    product = _product(client, auth_headers, "DEL", auto_activate=False)
    device = _device(client, auth_headers, "DEL-D", product["id"])
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json={"code": "T01", "name": "温度"},
    )
    credential = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=auth_headers
    )
    assert credential.status_code == 201

    response = client.delete(f"/api/v1/devices/{device['id']}", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": True}

    assert db.get(Device, device["id"]) is None
    assert db.query(DeviceCredential).filter_by(device_id=device["id"]).count() == 0
    assert db.query(Point).filter_by(device_id=device["id"]).count() == 0
    assert client.get(
        f"/api/v1/devices/{device['id']}", headers=auth_headers
    ).status_code == 404


def test_delete_pre_registered_device_removes_shadow_and_event_rows(
    client, db, auth_headers
):
    from datetime import UTC, datetime

    from induhub.modules.device.models import Device
    from induhub.modules.event.models import DeviceEvent
    from induhub.modules.shadow.models import DeviceShadow

    product = _product(client, auth_headers, "DELSH", auto_activate=False)
    device = _device(client, auth_headers, "DELSH-D", product["id"])
    patched = client.patch(
        f"/api/v1/devices/{device['id']}/shadow",
        headers=auth_headers,
        json={"desired": {"power": "on"}},
    )
    assert patched.status_code == 200, patched.text

    model = db.get(Device, device["id"])
    db.add(
        DeviceEvent(
            tenant_id=model.tenant_id,
            device_id=model.id,
            event_key="boot",
            level="info",
            params={},
            device_ts=datetime(2026, 11, 22, 8, 30, tzinfo=UTC),
            received_ts=datetime.now(UTC),
        )
    )
    db.commit()
    assert db.query(DeviceShadow).filter_by(device_id=device["id"]).count() == 1
    assert db.query(DeviceEvent).filter_by(device_id=device["id"]).count() == 1

    response = client.delete(f"/api/v1/devices/{device['id']}", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": True}
    assert db.get(Device, device["id"]) is None
    assert db.query(DeviceShadow).filter_by(device_id=device["id"]).count() == 0
    assert db.query(DeviceEvent).filter_by(device_id=device["id"]).count() == 0


def test_delete_pre_registered_device_with_shadow_under_foreign_keys(
    db, admin, auth_headers
):
    """Exercise the delete path with SQLite foreign keys enforced.

    The default test engine does not enable ``PRAGMA foreign_keys``, so a
    missing child delete would pass unnoticed; PostgreSQL enforces the
    non-cascading ``device_id`` FKs and rejects the device delete.
    """
    from datetime import UTC, datetime

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy import event as sa_event
    from sqlalchemy.orm import sessionmaker

    from induhub.core.db import get_db
    from induhub.main import app
    from induhub.modules.device.models import Device
    from induhub.modules.event.models import DeviceEvent
    from induhub.modules.shadow.models import DeviceShadow

    db.commit()
    engine = create_engine(
        db.get_bind().url, connect_args={"check_same_thread": False}
    )

    @sa_event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as fk_client:
            with session_factory() as session:
                assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1

            product = _product(fk_client, auth_headers, "DELFK", auto_activate=False)
            device = _device(fk_client, auth_headers, "DELFK-D", product["id"])
            patched = fk_client.patch(
                f"/api/v1/devices/{device['id']}/shadow",
                headers=auth_headers,
                json={"desired": {"power": "on"}},
            )
            assert patched.status_code == 200, patched.text

            with session_factory() as session:
                model = session.get(Device, device["id"])
                session.add(
                    DeviceEvent(
                        tenant_id=model.tenant_id,
                        device_id=model.id,
                        event_key="boot",
                        level="info",
                        params={},
                        device_ts=datetime(2026, 11, 22, 8, 30, tzinfo=UTC),
                        received_ts=datetime.now(UTC),
                    )
                )
                session.commit()
                assert session.query(DeviceShadow).count() == 1
                assert session.query(DeviceEvent).count() == 1

            response = fk_client.delete(
                f"/api/v1/devices/{device['id']}", headers=auth_headers
            )
            assert response.status_code == 200, response.text
            assert response.json() == {"deleted": True}

            with session_factory() as session:
                assert session.get(Device, device["id"]) is None
                assert (
                    session.query(DeviceShadow)
                    .filter_by(device_id=device["id"])
                    .count()
                    == 0
                )
                assert (
                    session.query(DeviceEvent)
                    .filter_by(device_id=device["id"])
                    .count()
                    == 0
                )
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_delete_device_with_rule_alarm_children_under_foreign_keys(
    db, admin, auth_headers
):
    """Device deletion removes rule/alarm children before the device row."""
    from datetime import UTC, datetime

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy import event as sa_event
    from sqlalchemy.orm import sessionmaker

    from induhub.core.db import get_db
    from induhub.main import app
    from induhub.modules.device.models import Device
    from induhub.modules.rules.models import (
        Alarm,
        AlarmEvent,
        NotificationChannel,
        NotificationDelivery,
        Rule,
        RuleExecution,
    )

    db.commit()
    engine = create_engine(
        db.get_bind().url, connect_args={"check_same_thread": False}
    )

    @sa_event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as fk_client:
            product = _product(fk_client, auth_headers, "DELRULE", auto_activate=False)
            device = _device(fk_client, auth_headers, "DELRULE-D", product["id"])
            now = datetime.now(UTC)
            with session_factory() as session:
                model = session.get(Device, device["id"])
                rule = Rule(
                    tenant_id=model.tenant_id,
                    name="delete guard",
                    enabled=True,
                    trigger={"type": "telemetry"},
                    condition={"logic": "all", "conditions": []},
                    actions=[{"type": "alarm", "message": "x"}],
                    severity="info",
                )
                channel = NotificationChannel(
                    tenant_id=model.tenant_id,
                    name="hook",
                    type="webhook",
                    config_encrypted="{}",
                    enabled=True,
                )
                session.add_all([rule, channel])
                session.flush()
                alarm = Alarm(
                    tenant_id=model.tenant_id,
                    rule_id=rule.id,
                    device_id=model.id,
                    fingerprint="f" * 64,
                    severity="info",
                    status="active",
                    message="m",
                    labels={},
                    first_triggered_at=now,
                    last_triggered_at=now,
                    count=1,
                    created_at=now,
                )
                session.add(alarm)
                session.flush()
                session.add_all(
                    [
                        AlarmEvent(
                            tenant_id=model.tenant_id,
                            alarm_id=alarm.id,
                            type="trigger",
                        ),
                        NotificationDelivery(
                            tenant_id=model.tenant_id,
                            alarm_id=alarm.id,
                            channel_id=channel.id,
                            status="pending",
                            attempts=0,
                            next_attempt_at=now,
                            created_at=now,
                        ),
                        RuleExecution(
                            tenant_id=model.tenant_id,
                            rule_id=rule.id,
                            device_id=model.id,
                            matched=True,
                            summary={},
                        ),
                    ]
                )
                session.commit()

            response = fk_client.delete(
                f"/api/v1/devices/{device['id']}", headers=auth_headers
            )
            assert response.status_code == 200, response.text

            with session_factory() as session:
                assert session.get(Device, device["id"]) is None
                assert session.query(Alarm).count() == 0
                assert session.query(AlarmEvent).count() == 0
                assert session.query(NotificationDelivery).count() == 0
                assert session.query(RuleExecution).count() == 0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


@pytest.mark.parametrize("prepare", [None, "disable", "retire"])
def test_delete_non_pre_registered_device_conflicts(client, db, auth_headers, prepare):
    from induhub.modules.device.models import Device

    product = _product(client, auth_headers, "DELX", auto_activate=True)
    device = _device(client, auth_headers, "DELX-D", product["id"])
    if prepare is not None:
        assert _transition(client, auth_headers, device["id"], prepare).status_code == 200

    response = client.delete(f"/api/v1/devices/{device['id']}", headers=auth_headers)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_STATE"
    assert db.get(Device, device["id"]) is not None


def test_cross_tenant_lifecycle_is_denied(client, db, auth_headers):
    other = _tenant_headers(client, db, "TX", "txadmin")
    product = _product(client, other, "TX-P", auto_activate=False)
    device = _device(client, other, "TX-D", product["id"])

    for action in ("activate", "disable", "retire"):
        denied = _transition(client, auth_headers, device["id"], action)
        assert denied.status_code == 403
        assert denied.json()["code"] == "PERM_DENIED"
    update_denied = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "x"},
    )
    assert update_denied.status_code == 403
    assert update_denied.json()["code"] == "PERM_DENIED"
    delete_denied = client.delete(
        f"/api/v1/devices/{device['id']}", headers=auth_headers
    )
    assert delete_denied.status_code == 403
    assert delete_denied.json()["code"] == "PERM_DENIED"


def test_scoped_user_cannot_transition_out_of_scope(client, db, admin, auth_headers):
    site_a = _site(client, auth_headers, "TS-A")
    site_b = _site(client, auth_headers, "TS-B")
    product = _product(client, auth_headers, "TS", auto_activate=True)
    inside = _device(client, auth_headers, "TS-IN", product["id"])
    outside = _device(client, auth_headers, "TS-OUT", product["id"])
    client.put(
        f"/api/v1/devices/{inside['id']}",
        headers=auth_headers,
        json={"site_id": site_a["id"]},
    )
    client.put(
        f"/api/v1/devices/{outside['id']}",
        headers=auth_headers,
        json={"site_id": site_b["id"]},
    )
    _set_scope(db, admin, "site", site_a["id"])

    for action in ("activate", "disable", "retire"):
        denied = _transition(client, auth_headers, outside["id"], action)
        assert denied.status_code == 403
        assert denied.json()["code"] == "PERM_DENIED"
    assert (
        client.delete(
            f"/api/v1/devices/{outside['id']}", headers=auth_headers
        ).status_code
        == 403
    )

    allowed = _transition(client, auth_headers, inside["id"], "disable")
    assert allowed.status_code == 200
    assert allowed.json()["lifecycle_status"] == "disabled"


def test_retire_sets_connectivity_offline(client, db, auth_headers):
    from induhub.modules.device.models import Device

    product = _product(client, auth_headers, "RETC", auto_activate=True)
    device = _device(client, auth_headers, "RETC-D", product["id"])
    model = db.get(Device, device["id"])
    model.connectivity_status = "online"
    db.commit()

    retired = _transition(client, auth_headers, device["id"], "retire")
    assert retired.status_code == 200
    assert retired.json()["connectivity_status"] == "offline"


def test_device_out_exposes_asset_placement(client, auth_headers):
    site = _site(client, auth_headers, "AID-SITE")
    asset = _asset(client, auth_headers, site["id"], "AID-ASSET")
    product = _product(client, auth_headers, "AID", auto_activate=True)
    created = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": "AID-D",
            "name": "AID",
            "product_id": product["id"],
            "site_id": site["id"],
            "asset_id": asset["id"],
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["asset_id"] == asset["id"]

    fetched = client.get(f"/api/v1/devices/{created.json()['id']}", headers=auth_headers)
    assert fetched.status_code == 200
    assert fetched.json()["asset_id"] == asset["id"]

    cleared = client.put(
        f"/api/v1/devices/{created.json()['id']}",
        headers=auth_headers,
        json={"asset_id": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["asset_id"] is None

    read_back = client.get(
        f"/api/v1/devices/{created.json()['id']}", headers=auth_headers
    )
    assert read_back.json()["asset_id"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"code": "RENAMED"},
        {"lifecycle_status": "retired"},
        {"product_id": 1},
    ],
)
def test_update_rejects_unknown_or_immutable_fields(client, auth_headers, payload):
    product = _product(client, auth_headers, "IMM", auto_activate=True)
    device = _device(client, auth_headers, "IMM-D", product["id"])

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json=payload,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"


@pytest.mark.parametrize("name", [None, "", "   "])
def test_update_rejects_null_or_blank_name(client, auth_headers, name):
    product = _product(client, auth_headers, "NM", auto_activate=True)
    device = _device(client, auth_headers, "NM-D", product["id"])

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": name},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"


def test_update_preserves_lifecycle_and_connectivity(client, db, auth_headers):
    from induhub.modules.device.models import Device

    site = _site(client, auth_headers, "KEEP-SITE")
    asset = _asset(client, auth_headers, site["id"], "KEEP-ASSET")
    product = _product(client, auth_headers, "KEEP", auto_activate=True)
    device = _device(client, auth_headers, "KEEP-D", product["id"])
    model = db.get(Device, device["id"])
    model.connectivity_status = "online"
    db.commit()

    response = client.put(
        f"/api/v1/devices/{device['id']}",
        headers=auth_headers,
        json={"name": "kept", "site_id": site["id"], "asset_id": asset["id"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lifecycle_status"] == "active"
    assert body["connectivity_status"] == "online"
    assert body["asset_id"] == asset["id"]

    db.refresh(model)
    assert model.lifecycle_status == "active"
    assert model.connectivity_status == "online"
