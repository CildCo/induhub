from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

import induhub.modules.shadow.service as shadow_service
from induhub.core.errors import AppError
from induhub.core.json_safety import NonFiniteJSONError, reject_non_finite
from induhub.core.mqtt_topics import device_topic
from induhub.modules.device.models import Device
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.product.models import Product
from induhub.modules.shadow.models import DeviceShadow
from induhub.modules.shadow.schemas import ShadowOut, ShadowPatch
from induhub.modules.shadow.service import (
    ShadowState,
    _lock_device,
    compute_delta,
    get_shadow,
    merge_patch,
    patch_desired,
    update_reported,
)
from induhub.modules.tenant.models import Tenant


def _seed_device(db, *, tenant_code="default", device_code="DEV-1"):
    tenant = Tenant(code=tenant_code, name=tenant_code)
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code="P", name="P", thing_model={})
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=device_code,
        name=device_code,
        lifecycle_status="active",
    )
    db.add(device)
    db.commit()
    return device


def _outbox(db):
    return list(db.scalars(select(MqttOutbox).order_by(MqttOutbox.id)))


def test_merge_patch_nested_and_null_delete():
    assert merge_patch({"a": {"b": 1, "c": 2}}, {"a": {"b": 3, "c": None}}) == {
        "a": {"b": 3}
    }
    assert merge_patch({"a": 1}, {"b": 2}) == {"a": 1, "b": 2}
    assert merge_patch({"a": [1, 2]}, {"a": [3]}) == {"a": [3]}


def test_merge_patch_rejects_non_object():
    with pytest.raises(AppError) as exc:
        merge_patch({}, ["not", "an", "object"])  # type: ignore[arg-type]
    assert exc.value.code == "VALID_SHADOW_PATCH"
    assert exc.value.status_code == 422


def test_merge_patch_nested_object_replaces_scalar():
    assert merge_patch({"a": 1}, {"a": {"b": 2}}) == {"a": {"b": 2}}


def test_delta_contains_only_different_or_missing_keys():
    assert compute_delta({"a": 1, "b": 2}, {"a": 1}) == {"b": 2}
    assert compute_delta({"a": 1}, {"a": 2}) == {"a": 1}
    assert compute_delta({"a": 1}, {"a": 1}) == {}


def test_device_topic_legacy_and_qualified():
    assert device_topic("default", "D1", "shadow/desired") == (
        "iot/v1/D1/shadow/desired"
    )
    assert device_topic("acme", "D1", "shadow/desired") == (
        "iot/v1/acme/D1/shadow/desired"
    )


def test_shadow_schemas_accept_state():
    patch = ShadowPatch(desired={"power": "on"})
    assert patch.desired == {"power": "on"}
    state = ShadowState(
        reported={},
        desired={"power": "on"},
        delta={"power": "on"},
        version=1,
        updated_at=datetime.now(UTC),
    )
    out = ShadowOut.model_validate(state)
    assert out.desired == {"power": "on"}
    assert out.version == 1


def test_patch_desired_rejects_non_object_before_writing(db):
    device = _seed_device(db)
    with pytest.raises(AppError) as exc:
        patch_desired(db, device, ["bad"])  # type: ignore[arg-type]
    assert exc.value.code == "VALID_SHADOW_PATCH"
    assert db.query(DeviceShadow).count() == 0
    assert _outbox(db) == []


# --- Shared non-finite JSON guard ---


def test_reject_non_finite_allows_large_finite_numbers_and_booleans():
    reject_non_finite(
        {
            "big_int": 10**100,
            "big_float": 1e308,
            "nested": [1, 2.5, True, None, "ok", {"n": -1e-308}],
        }
    )


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        {"power": float("nan")},
        {"config": {"limits": [1.0, float("inf")]}},
        {"deep": {"items": ({"x": float("-inf")},)}},
    ],
)
def test_reject_non_finite_rejects_nested_values(value):
    with pytest.raises(NonFiniteJSONError):
        reject_non_finite(value)


@pytest.mark.parametrize(
    "patch",
    [
        {"power": float("nan")},
        {"config": {"limits": [1.0, float("inf")]}},
        {"deep": {"items": ({"x": float("-inf")},)}},
    ],
)
def test_patch_desired_rejects_non_finite_before_writing(db, patch):
    device = _seed_device(db)
    with pytest.raises(AppError) as exc:
        patch_desired(db, device, patch)
    assert exc.value.code == "VALID_SHADOW_PATCH"
    assert exc.value.status_code == 422
    assert db.query(DeviceShadow).count() == 0
    assert _outbox(db) == []


def test_patch_desired_non_finite_leaves_existing_shadow_untouched(db):
    device = _seed_device(db)
    patch_desired(db, device, {"power": "on"})
    before = len(_outbox(db))

    with pytest.raises(AppError) as exc:
        patch_desired(db, device, {"power": float("nan")})

    assert exc.value.code == "VALID_SHADOW_PATCH"
    row = db.scalar(
        select(DeviceShadow).where(DeviceShadow.device_id == device.id)
    )
    db.refresh(row)
    assert row.version == 1
    assert row.desired == {"power": "on"}
    assert len(_outbox(db)) == before


def test_update_reported_rejects_non_finite_before_writing(db):
    device = _seed_device(db)
    with pytest.raises(AppError) as exc:
        update_reported(db, device, {"power": float("inf")})
    assert exc.value.code == "VALID_SHADOW_PATCH"
    assert db.query(DeviceShadow).count() == 0
    assert _outbox(db) == []


def test_get_shadow_creates_version_zero(db):
    device = _seed_device(db)
    state = get_shadow(db, device)
    assert isinstance(state, ShadowState)
    assert (state.reported, state.desired, state.delta, state.version) == (
        {},
        {},
        {},
        0,
    )
    row = db.scalar(
        select(DeviceShadow).where(DeviceShadow.device_id == device.id)
    )
    assert row is not None
    assert row.version == 0


def test_get_shadow_locks_device_and_is_idempotent(monkeypatch, db):
    device = _seed_device(db)
    calls = []
    original = shadow_service._lock_device

    def spy(session, target):
        calls.append(target.id)
        return original(session, target)

    monkeypatch.setattr(shadow_service, "_lock_device", spy)

    first = shadow_service.get_shadow(db, device)
    second = shadow_service.get_shadow(db, device)

    assert calls == [device.id, device.id]
    assert first.version == second.version == 0
    assert db.query(DeviceShadow).count() == 1


@pytest.mark.parametrize("tenant_id", [1, 9999])
def test_tenant_code_never_guesses_missing_tenant(db, tenant_id):
    with pytest.raises(AppError) as exc:
        shadow_service._tenant_code(db, tenant_id)
    assert exc.value.code == "NOT_FOUND_TENANT"
    assert exc.value.status_code == 404


def test_patch_desired_increments_version_and_enqueues(db):
    device = _seed_device(db)
    state = patch_desired(db, device, {"power": "on"})
    assert state.version == 1
    assert state.desired == {"power": "on"}
    assert state.delta == {"power": "on"}

    desired, delta = _outbox(db)
    assert desired.topic == "iot/v1/DEV-1/shadow/desired"
    assert desired.retain is True
    assert desired.payload == {"desired": {"power": "on"}, "version": 1}

    assert delta.topic == "iot/v1/DEV-1/shadow/delta"
    assert delta.retain is False
    assert delta.payload == {"delta": {"power": "on"}, "version": 1}


def test_patch_desired_merges_nested_and_deletes_null(db):
    device = _seed_device(db)
    patch_desired(db, device, {"config": {"a": 1, "b": 2}})
    state = patch_desired(db, device, {"config": {"b": None, "c": 3}})
    assert state.version == 2
    assert state.desired == {"config": {"a": 1, "c": 3}}


def test_update_reported_clears_delta_and_skips_empty_delta_enqueue(db):
    device = _seed_device(db)
    patch_desired(db, device, {"power": "on"})
    assert len(_outbox(db)) == 2

    state = update_reported(db, device, {"power": "on"})
    assert state.version == 2
    assert state.reported == {"power": "on"}
    assert state.delta == {}
    assert [row.topic for row in _outbox(db)] == [
        "iot/v1/DEV-1/shadow/desired",
        "iot/v1/DEV-1/shadow/delta",
    ]


def test_update_reported_never_enqueues_desired(db):
    device = _seed_device(db)
    patch_desired(db, device, {"power": "on"})

    update_reported(db, device, {"power": "off"})

    rows = _outbox(db)
    assert len(rows) == 3
    assert rows[-1].topic == "iot/v1/DEV-1/shadow/delta"
    assert not any(row.topic.endswith("/shadow/desired") for row in rows[1:])


def test_patch_desired_matching_reported_enqueues_only_desired(db):
    device = _seed_device(db)
    patch_desired(db, device, {"power": "on"})
    update_reported(db, device, {"power": "on"})
    before = len(_outbox(db))

    state = patch_desired(db, device, {"power": "on"})

    assert state.version == 3
    assert state.delta == {}
    rows = _outbox(db)
    assert len(rows) == before + 1
    assert rows[-1].topic == "iot/v1/DEV-1/shadow/desired"
    assert rows[-1].retain is True


def test_update_reported_enqueues_remaining_delta(db):
    device = _seed_device(db)
    patch_desired(db, device, {"power": "on", "mode": "auto"})

    state = update_reported(db, device, {"power": "on"})
    assert state.delta == {"mode": "auto"}

    last = _outbox(db)[-1]
    assert last.topic == "iot/v1/DEV-1/shadow/delta"
    assert last.retain is False
    assert last.payload == {"delta": {"mode": "auto"}, "version": 2}


def test_patch_desired_uses_qualified_topic_for_non_default_tenant(db):
    device = _seed_device(db, tenant_code="acme", device_code="D9")
    patch_desired(db, device, {"power": "on"})
    topics = [row.topic for row in _outbox(db)]
    assert topics == [
        "iot/v1/acme/D9/shadow/desired",
        "iot/v1/acme/D9/shadow/delta",
    ]


class _CapturedResult:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value


def test_lock_device_uses_for_update(monkeypatch, db):
    device = _seed_device(db)
    captured = {}

    def fake_execute(statement):
        captured["statement"] = statement
        return _CapturedResult(device)

    monkeypatch.setattr(db, "execute", fake_execute)
    assert _lock_device(db, device) is device

    sql = str(captured["statement"].compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in sql
    assert "device.tenant_id" in sql


# --- Shadow API and HTTP reported ingest (P1-B2a Task 3) ---


def _seed_api_device(client, headers, *, code="SHADOW-API"):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "code": f"P-{code}",
            "name": code,
            "thing_model": {"properties": []},
        },
    )
    assert product.status_code == 201, product.text
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product.json()["id"]},
    )
    assert device.status_code == 201, device.text
    return device.json()


def _seed_api_device_with_secret(client, headers, *, code="SHADOW-SECRET"):
    device = _seed_api_device(client, headers, code=code)
    credential = client.post(
        f"/api/v1/devices/{device['id']}/credentials", headers=headers
    )
    assert credential.status_code == 201, credential.text
    return device, credential.json()["secret"]


def _tenant_admin_headers(client, db, code, username):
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


def _shadow_url(device):
    return f"/api/v1/devices/{device['id']}/shadow"


def test_shadow_api_get_creates_version_zero(client, auth_headers):
    device = _seed_api_device(client, auth_headers, code="SH-GET")

    response = client.get(_shadow_url(device), headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["reported"] == {}
    assert body["desired"] == {}
    assert body["delta"] == {}
    assert body["version"] == 0
    assert body["updated_at"]


def test_shadow_api_patch_desired_and_get(client, auth_headers):
    device = _seed_api_device(client, auth_headers, code="SH-PATCH")

    patched = client.patch(
        _shadow_url(device),
        headers=auth_headers,
        json={"desired": {"power": "on"}},
    )

    assert patched.status_code == 200
    body = patched.json()
    assert body["desired"] == {"power": "on"}
    assert body["reported"] == {}
    assert body["delta"] == {"power": "on"}
    assert body["version"] == 1

    got = client.get(_shadow_url(device), headers=auth_headers)
    assert got.status_code == 200
    assert got.json()["version"] == body["version"]
    assert got.json()["desired"] == {"power": "on"}

    second = client.patch(
        _shadow_url(device),
        headers=auth_headers,
        json={"desired": {"mode": "auto"}},
    )
    assert second.status_code == 200
    assert second.json()["version"] == 2
    assert second.json()["desired"] == {"power": "on", "mode": "auto"}


def test_shadow_api_patch_requires_desired_object(client, auth_headers):
    device = _seed_api_device(client, auth_headers, code="SH-BAD")

    response = client.patch(_shadow_url(device), headers=auth_headers, json={})

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"


def test_http_reported_clears_delta(client, auth_headers):
    device, secret = _seed_api_device_with_secret(
        client, auth_headers, code="SH-REPORT"
    )
    client.patch(
        _shadow_url(device), headers=auth_headers, json={"desired": {"power": "on"}}
    )

    response = client.post(
        f"/api/v1/ingest/http/{device['code']}/shadow/reported",
        headers={"X-Device-Secret": secret},
        json={"power": "on"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["reported"] == {"power": "on"}
    assert body["desired"] == {"power": "on"}
    assert body["delta"] == {}
    assert body["version"] == 2


def test_http_reported_requires_device_secret(client, auth_headers):
    device, _secret = _seed_api_device_with_secret(
        client, auth_headers, code="SH-NOSECRET"
    )

    response = client.post(
        f"/api/v1/ingest/http/{device['code']}/shadow/reported",
        headers={"X-Device-Secret": "wrong"},
        json={"power": "on"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"


def test_http_reported_rejects_inactive_device(client, db, auth_headers):
    device, secret = _seed_api_device_with_secret(
        client, auth_headers, code="SH-DISABLED"
    )
    stored = db.get(Device, device["id"])
    stored.lifecycle_status = "disabled"
    db.commit()

    response = client.post(
        f"/api/v1/ingest/http/{device['code']}/shadow/reported",
        headers={"X-Device-Secret": secret},
        json={"power": "on"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"


def test_http_reported_qualified_tenant(client, db, auth_headers):
    headers = _tenant_admin_headers(client, db, "SH-TENANT", "shtenant")
    device, secret = _seed_api_device_with_secret(
        client, headers, code="SH-TENANT-DEV"
    )
    # A same-code device in the default tenant must stay untouched.
    default_device = _seed_api_device(client, auth_headers, code="SH-TENANT-DEV")
    client.patch(
        _shadow_url(device), headers=headers, json={"desired": {"power": "on"}}
    )

    response = client.post(
        "/api/v1/ingest/http/SH-TENANT/SH-TENANT-DEV/shadow/reported",
        headers={"X-Device-Secret": secret},
        json={"power": "on"},
    )

    assert response.status_code == 200
    assert response.json()["reported"] == {"power": "on"}
    assert response.json()["delta"] == {}

    owned = client.get(_shadow_url(device), headers=headers)
    assert owned.status_code == 200
    assert owned.json()["reported"] == {"power": "on"}
    assert owned.json()["delta"] == {}

    untouched = client.get(_shadow_url(default_device), headers=auth_headers)
    assert untouched.status_code == 200
    assert untouched.json()["version"] == 0
    assert untouched.json()["reported"] == {}

    # The qualified device's secret must not authenticate the legacy path.
    legacy = client.post(
        f"/api/v1/ingest/http/{device['code']}/shadow/reported",
        headers={"X-Device-Secret": secret},
        json={"power": "off"},
    )
    assert legacy.status_code == 401


def test_shadow_api_cross_tenant_is_denied(client, db, auth_headers):
    headers = _tenant_admin_headers(client, db, "SH-OTHER", "shother")
    device = _seed_api_device(client, headers, code="SH-OTHER-DEV")

    assert (
        client.get(_shadow_url(device), headers=auth_headers).status_code == 403
    )
    assert (
        client.patch(
            _shadow_url(device),
            headers=auth_headers,
            json={"desired": {"power": "on"}},
        ).status_code
        == 403
    )


def test_shadow_api_device_scope_is_denied(client, db, admin, auth_headers):
    from induhub.modules.iam.models import UserRole

    allowed = _seed_api_device(client, auth_headers, code="SH-SCOPE-A")
    denied = _seed_api_device(client, auth_headers, code="SH-SCOPE-B")
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device"
    relation.scope_id = allowed["id"]
    db.commit()

    assert client.get(_shadow_url(allowed), headers=auth_headers).status_code == 200
    assert client.get(_shadow_url(denied), headers=auth_headers).status_code == 403
    assert (
        client.patch(
            _shadow_url(denied),
            headers=auth_headers,
            json={"desired": {"power": "on"}},
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    ("code", "body"),
    [
        ("SH-NF-NAN", '{"desired": {"power": NaN}}'),
        ("SH-NF-INF", '{"desired": {"config": {"limits": [1.0, Infinity]}}}'),
    ],
)
def test_shadow_api_patch_rejects_non_finite(client, db, auth_headers, code, body):
    device = _seed_api_device(client, auth_headers, code=code)

    response = client.patch(
        _shadow_url(device),
        headers={**auth_headers, "Content-Type": "application/json"},
        content=body,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_SHADOW_PATCH"
    assert db.query(DeviceShadow).filter_by(device_id=device["id"]).count() == 0
    assert db.query(MqttOutbox).count() == 0


def test_http_reported_rejects_non_finite(client, db, auth_headers):
    device, secret = _seed_api_device_with_secret(
        client, auth_headers, code="SH-REPORT-NF"
    )

    response = client.post(
        f"/api/v1/ingest/http/{device['code']}/shadow/reported",
        headers={
            "X-Device-Secret": secret,
            "Content-Type": "application/json",
        },
        content='{"power": NaN}',
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_SHADOW_PATCH"
    assert db.query(DeviceShadow).filter_by(device_id=device["id"]).count() == 0
    assert db.query(MqttOutbox).count() == 0


def test_shadow_api_patch_allowed_for_active_device(client, auth_headers):
    device = _seed_api_device(client, auth_headers, code="SH-STATE-ACTIVE")

    response = client.patch(
        _shadow_url(device), headers=auth_headers, json={"desired": {"power": "on"}}
    )

    assert response.status_code == 200, response.text
    assert response.json()["version"] == 1


def test_shadow_api_patch_allowed_for_pre_registered_device(client, auth_headers):
    product = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={
            "code": "P-SH-STATE-PRE",
            "name": "P-SH-STATE-PRE",
            "auto_activate": False,
            "thing_model": {"properties": []},
        },
    )
    assert product.status_code == 201, product.text
    device = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={
            "code": "SH-STATE-PRE",
            "name": "SH-STATE-PRE",
            "product_id": product.json()["id"],
        },
    ).json()
    assert device["lifecycle_status"] == "pre_registered"

    response = client.patch(
        _shadow_url(device), headers=auth_headers, json={"desired": {"power": "on"}}
    )

    assert response.status_code == 200, response.text
    assert response.json()["desired"] == {"power": "on"}


@pytest.mark.parametrize("action", ["disable", "retire"])
def test_shadow_api_patch_rejects_disabled_and_retired(
    client, db, auth_headers, action
):
    device = _seed_api_device(client, auth_headers, code=f"SH-STATE-{action}")
    transition = client.post(
        f"/api/v1/devices/{device['id']}/{action}", headers=auth_headers
    )
    assert transition.status_code == 200, transition.text

    response = client.patch(
        _shadow_url(device), headers=auth_headers, json={"desired": {"power": "on"}}
    )

    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_STATE"
    assert response.json()["details"]["current"] == (
        "disabled" if action == "disable" else "retired"
    )
    assert db.query(DeviceShadow).filter_by(device_id=device["id"]).count() == 0
    assert db.query(MqttOutbox).count() == 0


def test_shadow_api_requires_write_permission_to_patch(client, db, auth_headers):
    from induhub.core.security import create_access_token, hash_password
    from induhub.modules.iam.models import Role, User, UserRole
    from induhub.modules.tenant.models import Tenant

    device = _seed_api_device(client, auth_headers, code="SH-READONLY")
    tenant = db.query(Tenant).filter_by(code="default").one()
    role = Role(
        tenant_id=tenant.id,
        code="shadow_reader",
        name="Reader",
        permissions=["device.device.read"],
    )
    user = User(
        tenant_id=tenant.id,
        username="shadowreader",
        password_hash=hash_password("reader123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=tenant.id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
            scope_id=tenant.id,
        )
    )
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id, tenant.id)}"}

    assert client.get(_shadow_url(device), headers=headers).status_code == 200
    response = client.patch(
        _shadow_url(device), headers=headers, json={"desired": {"power": "on"}}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"
