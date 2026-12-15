from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import event, select

from induhub.core.errors import AppError
from induhub.core.security import create_access_token, hash_password
from induhub.modules.device.models import Device
from induhub.modules.event.models import DeviceEvent
from induhub.modules.event.schemas import EventIn, EventOut
from induhub.modules.event.service import _current_model, record_event, validate_event
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.product.models import Product, ThingModelVersion
from induhub.modules.tenant.models import Tenant

MODEL = {
    "events": [
        {
            "key": "overheat",
            "name": "过热",
            "level": "warning",
            "params": [
                {"key": "temperature", "name": "温度", "type": "number"},
                {"key": "sensor", "name": "传感器", "type": "string", "required": True},
            ],
        },
        {
            "key": "door",
            "name": "门",
            "level": "info",
            "params": [
                {
                    "key": "mode",
                    "name": "模式",
                    "type": "enum",
                    "values": ["open", "closed"],
                },
                {"key": "count", "name": "次数", "type": "integer"},
                {"key": "active", "name": "激活", "type": "boolean"},
                {"key": "detail", "name": "详情", "type": "object"},
            ],
        },
        {
            "key": "boot",
            "name": "启动",
            "level": "info",
            "params": [],
        },
    ]
}

OTHER_MODEL = {
    "events": [
        {
            "key": "special",
            "name": "特殊",
            "level": "critical",
            "params": [],
        }
    ]
}

PAYLOAD = {
    "ts": "2026-11-20T08:30:00Z",
    "event_key": "overheat",
    "params": {"temperature": 92.5, "sensor": "S-01"},
}


def _utc(value):
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _seed_device(
    db,
    *,
    tenant_code="default",
    device_code="EV-1",
    model=MODEL,
    with_model=True,
    device_version=False,
):
    tenant = Tenant(code=tenant_code, name=tenant_code)
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code=f"P-{device_code}", name="P")
    db.add(product)
    db.flush()
    version = None
    if with_model:
        version = ThingModelVersion(
            tenant_id=tenant.id,
            product_id=product.id,
            version=1,
            model=model,
            status="published",
        )
        db.add(version)
        db.flush()
        product.current_model_version_id = version.id
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=device_code,
        name=device_code,
        lifecycle_status="active",
        model_version_id=version.id if (version is not None and device_version) else None,
    )
    db.add(device)
    db.commit()
    return device


def _events(db):
    return list(db.scalars(select(DeviceEvent).order_by(DeviceEvent.id)))


# --- validate_event ---


def test_validate_event_returns_model_level_by_default():
    assert validate_event(MODEL, "overheat", {"temperature": 92.5, "sensor": "S-01"}, None) == (
        "warning"
    )


def test_validate_event_payload_level_overrides_model_level():
    assert (
        validate_event(
            MODEL, "overheat", {"temperature": 92.5, "sensor": "S-01"}, "critical"
        )
        == "critical"
    )


def test_validate_event_unknown_key_is_rejected():
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "missing", {}, None)
    assert exc.value.code == "INGEST_UNKNOWN_EVENT"
    assert exc.value.status_code == 422


def test_validate_event_rejects_bad_param_type():
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "overheat", {"temperature": "hot", "sensor": "S"}, None)
    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"mode": "ajar"}, "mode"),
        ({"count": 1.5}, "count"),
        ({"count": True}, "count"),
        ({"active": 1}, "active"),
        ({"detail": []}, "detail"),
    ],
)
def test_validate_event_checks_value_types(params, field):
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "door", params, None)
    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert exc.value.details.get("field") == field


def test_validate_event_accepts_integer_boolean_enum_and_object_params():
    params = {
        "mode": "open",
        "count": 3,
        "active": True,
        "detail": {"room": "A-1", "samples": [1, 2, 3]},
    }
    assert validate_event(MODEL, "door", params, None) == "info"


def test_validate_event_accepts_large_finite_numbers():
    params = {"detail": {"big_int": 10**60, "big_float": 1e308, "samples": [1, 2.5]}}
    assert validate_event(MODEL, "door", params, None) == "info"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_validate_event_rejects_nested_non_finite(bad):
    params = {"detail": {"samples": [1.0, bad]}}
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "door", params, None)
    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert exc.value.status_code == 422
    assert exc.value.details.get("field") == "params"


def test_validate_event_rejects_unknown_param():
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "overheat", {"temperature": 1, "sensor": "S", "nope": 1}, None)
    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert exc.value.details.get("field") == "nope"


def test_validate_event_requires_required_param():
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "overheat", {"temperature": 92.5}, None)
    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert exc.value.details.get("field") == "sensor"


def test_validate_event_rejects_invalid_requested_level():
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "overheat", {"temperature": 92.5, "sensor": "S"}, "debug")
    assert exc.value.code == "VALID_EVENT_LEVEL"
    assert exc.value.status_code == 422


def test_validate_event_rejects_invalid_model_level():
    model = {"events": [{"key": "bad", "name": "坏", "level": "debug", "params": []}]}
    with pytest.raises(AppError) as exc:
        validate_event(model, "bad", {}, None)
    assert exc.value.code == "VALID_EVENT_LEVEL"
    assert exc.value.status_code == 422


def test_validate_event_falls_back_to_info_without_model_level():
    model = {"events": [{"key": "plain", "name": "普通", "params": []}]}
    assert validate_event(model, "plain", {}, None) == "info"


def test_validate_event_rejects_non_dict_params():
    with pytest.raises(AppError) as exc:
        validate_event(MODEL, "door", ["not", "a", "dict"], None)
    assert exc.value.code == "VALID_EVENT_PARAMS"


# --- _current_model ---


def test_current_model_prefers_device_version(db):
    device = _seed_device(db, with_model=False, device_version=True)
    product = db.get(Product, device.product_id)
    product.current_model_version_id = None
    version = ThingModelVersion(
        tenant_id=device.tenant_id,
        product_id=device.product_id,
        version=1,
        model=MODEL,
        status="published",
    )
    db.add(version)
    db.flush()
    device.model_version_id = version.id
    db.commit()

    assert _current_model(db, device) == MODEL


def test_current_model_falls_back_to_product_version(db):
    device = _seed_device(db)
    assert _current_model(db, device) == MODEL


def test_current_model_missing_is_rejected(db):
    device = _seed_device(db, with_model=False)
    with pytest.raises(AppError) as exc:
        _current_model(db, device)
    assert exc.value.code == "INGEST_NO_MODEL"
    assert exc.value.status_code == 422


def test_current_model_never_uses_another_tenants_version(db):
    other = _seed_device(db, tenant_code="other", device_code="EV-OTHER")
    device = _seed_device(db, with_model=False)
    device.model_version_id = db.get(Device, other.id).model_version_id
    if device.model_version_id is None:
        device.model_version_id = db.scalar(
            select(ThingModelVersion.id).where(
                ThingModelVersion.tenant_id == other.tenant_id
            )
        )
    db.commit()

    with pytest.raises(AppError) as exc:
        _current_model(db, device)
    assert exc.value.code == "INGEST_NO_MODEL"


def test_current_model_rejects_non_published_version(db):
    device = _seed_device(db)
    product = db.get(Product, device.product_id)
    version = db.get(ThingModelVersion, product.current_model_version_id)
    version.status = "draft"
    db.commit()

    with pytest.raises(AppError) as exc:
        _current_model(db, device)
    assert exc.value.code == "INGEST_NO_MODEL"


def test_current_model_rejects_version_from_another_product(db):
    device = _seed_device(db)
    other_product = Product(
        tenant_id=device.tenant_id, code="P-OTHER", name="Other"
    )
    db.add(other_product)
    db.flush()
    other_version = ThingModelVersion(
        tenant_id=device.tenant_id,
        product_id=other_product.id,
        version=1,
        model=OTHER_MODEL,
        status="published",
    )
    db.add(other_version)
    db.flush()
    device.model_version_id = other_version.id
    db.commit()

    with pytest.raises(AppError) as exc:
        _current_model(db, device)
    assert exc.value.code == "INGEST_NO_MODEL"


# --- record_event ---


def test_record_event_inserts_row_from_authenticated_device(db):
    device = _seed_device(db)

    assert record_event(db, device, PAYLOAD) == 1

    rows = _events(db)
    assert len(rows) == 1
    row = rows[0]
    assert row.tenant_id == device.tenant_id
    assert row.device_id == device.id
    assert row.event_key == "overheat"
    assert row.level == "warning"
    assert row.params == {"temperature": 92.5, "sensor": "S-01"}
    assert _utc(row.device_ts) == datetime(2026, 11, 20, 8, 30, tzinfo=UTC)
    assert row.received_ts is not None


def test_record_event_stores_integer_boolean_enum_and_object_params(db):
    device = _seed_device(db)
    params = {
        "mode": "closed",
        "count": 7,
        "active": False,
        "detail": {"room": "B-2", "samples": [1, 2]},
    }

    assert record_event(
        db, device, {"ts": "2026-11-20T09:00:00Z", "event_key": "door", "params": params}
    ) == 1

    row = _events(db)[0]
    assert row.tenant_id == device.tenant_id
    assert row.event_key == "door"
    assert row.level == "info"
    assert row.params == params


def test_record_event_normalizes_offset_timestamp_and_received_ts_is_aware(db):
    device = _seed_device(db)
    captured = []

    def capture(session, flush_context, instances):
        captured.extend(
            obj.received_ts for obj in session.new if isinstance(obj, DeviceEvent)
        )

    event.listen(db, "before_flush", capture)
    try:
        assert record_event(
            db, device, {**PAYLOAD, "ts": "2026-11-20T16:30:00+08:00"}
        ) == 1
    finally:
        event.remove(db, "before_flush", capture)

    assert captured and captured[0].tzinfo is not None
    row = _events(db)[0]
    assert _utc(row.device_ts) == datetime(2026, 11, 20, 8, 30, tzinfo=UTC)


def test_record_event_same_key_with_different_timestamps_both_insert(db):
    device = _seed_device(db)

    assert record_event(db, device, PAYLOAD) == 1
    assert record_event(db, device, {**PAYLOAD, "ts": "2026-11-20T08:30:01Z"}) == 1

    assert len(_events(db)) == 2


def test_record_event_accepts_paramless_event_without_params_key(db):
    device = _seed_device(db)
    payload = {"ts": "2026-11-20T08:30:00Z", "event_key": "boot"}

    assert record_event(db, device, payload) == 1

    row = _events(db)[0]
    assert row.event_key == "boot"
    assert row.params == {}
    assert row.level == "info"


def test_record_event_stamps_device_tenant_not_payload(db):
    _seed_device(db, tenant_code="default", device_code="EV-DEFAULT")
    device = _seed_device(db, tenant_code="acme", device_code="EV-ACME")
    payload = {**PAYLOAD, "tenant_id": 1, "device_id": 1}

    assert record_event(db, device, payload) == 1

    row = _events(db)[0]
    assert row.tenant_id == device.tenant_id
    assert row.device_id == device.id
    assert device.tenant_id != 1
    assert row.tenant_id != payload["tenant_id"]
    assert row.device_id != payload["device_id"]


def test_record_event_duplicate_is_idempotent(db):
    device = _seed_device(db)

    assert record_event(db, device, PAYLOAD) == 1
    assert record_event(db, device, PAYLOAD) == 0

    assert len(_events(db)) == 1


def test_record_event_invalid_params_insert_nothing(db):
    device = _seed_device(db)
    payload = {**PAYLOAD, "params": {"temperature": "hot", "sensor": "S"}}

    with pytest.raises(AppError) as exc:
        record_event(db, device, payload)

    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert _events(db) == []


def test_record_event_nested_nan_inserts_nothing(db):
    device = _seed_device(db)
    payload = {
        "ts": "2026-11-20T08:30:00Z",
        "event_key": "door",
        "params": {"detail": {"samples": [1.0, float("nan")]}},
    }

    with pytest.raises(AppError) as exc:
        record_event(db, device, payload)

    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert exc.value.status_code == 422
    assert _events(db) == []


def test_record_event_invalid_model_level_inserts_nothing(db):
    model = {"events": [{"key": "boot", "name": "启动", "level": "debug", "params": []}]}
    device = _seed_device(db, model=model)

    with pytest.raises(AppError) as exc:
        record_event(db, device, {"ts": "2026-11-20T08:30:00Z", "event_key": "boot"})

    assert exc.value.code == "VALID_EVENT_LEVEL"
    assert _events(db) == []


def test_record_event_unknown_key_inserts_nothing(db):
    device = _seed_device(db)
    payload = {**PAYLOAD, "event_key": "missing"}

    with pytest.raises(AppError) as exc:
        record_event(db, device, payload)

    assert exc.value.code == "INGEST_UNKNOWN_EVENT"
    assert _events(db) == []


def test_record_event_requires_timestamp(db):
    device = _seed_device(db)
    payload = {key: value for key, value in PAYLOAD.items() if key != "ts"}

    with pytest.raises(AppError) as exc:
        record_event(db, device, payload)

    assert exc.value.code == "INGEST_MISSING_TIMESTAMP"
    assert _events(db) == []


def test_record_event_rejects_bad_timestamp(db):
    device = _seed_device(db)
    payload = {**PAYLOAD, "ts": "not-a-date"}

    with pytest.raises(AppError) as exc:
        record_event(db, device, payload)

    assert exc.value.code == "INGEST_BAD_TIMESTAMP"
    assert _events(db) == []


def test_record_event_requires_params_object(db):
    device = _seed_device(db)
    payload = {**PAYLOAD, "params": ["bad"]}

    with pytest.raises(AppError) as exc:
        record_event(db, device, payload)

    assert exc.value.code == "VALID_EVENT_PARAMS"
    assert _events(db) == []


def test_record_event_without_model_is_rejected(db):
    device = _seed_device(db, with_model=False)

    with pytest.raises(AppError) as exc:
        record_event(db, device, PAYLOAD)

    assert exc.value.code == "INGEST_NO_MODEL"
    assert _events(db) == []


def test_record_event_does_not_store_raw_payload(db):
    device = _seed_device(db)
    secret = "raw-payload-only-value"
    payload = {**PAYLOAD, "raw": secret}

    assert record_event(db, device, payload) == 1

    row = _events(db)[0]
    assert "raw" not in row.params
    assert secret not in str(row.params)


# --- schemas ---


def test_event_in_forbids_extra_fields():
    event = EventIn(
        ts="2026-11-20T08:30:00Z",
        event_key="overheat",
        level="warning",
        params={"temperature": 92.5},
    )
    assert event.event_key == "overheat"

    with pytest.raises(ValidationError):
        EventIn(
            ts="2026-11-20T08:30:00Z",
            event_key="overheat",
            params={},
            raw={"secret": 1},
        )


def test_event_in_requires_key_and_params_object():
    with pytest.raises(ValidationError):
        EventIn(ts="2026-11-20T08:30:00Z", event_key="", params={})
    with pytest.raises(ValidationError):
        EventIn(ts="2026-11-20T08:30:00Z", event_key="overheat", params=["bad"])


def test_event_in_defaults_params_to_empty_object():
    event = EventIn(ts="2026-11-20T08:30:00Z", event_key="boot")
    assert event.params == {}


def test_event_out_serializes_stored_row(db):
    device = _seed_device(db)
    record_event(db, device, PAYLOAD)

    out = EventOut.model_validate(_events(db)[0])

    assert out.id > 0
    assert out.event_key == "overheat"
    assert out.level == "warning"
    assert out.params == {"temperature": 92.5, "sensor": "S-01"}
    assert _utc(out.device_ts) == datetime(2026, 11, 20, 8, 30, tzinfo=UTC)
    assert out.received_ts is not None


# --- Event HTTP ingest and query API (P1-B2a Task 5) ---

API_MODEL = {
    "properties": [],
    "events": [
        {
            "key": "overheat",
            "name": "过热",
            "level": "warning",
            "params": [{"key": "temperature", "name": "温度", "type": "number"}],
        },
        {"key": "door", "name": "门", "level": "info", "params": []},
    ],
}


def _seed_event_api_device(client, headers, *, code="EV-API"):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": f"P-{code}", "name": code, "thing_model": API_MODEL},
    )
    assert product.status_code == 201, product.text
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product.json()["id"]},
    )
    assert device.status_code == 201, device.text
    credential = client.post(
        f"/api/v1/devices/{device.json()['id']}/credentials", headers=headers
    )
    assert credential.status_code == 201, credential.text
    return device.json(), credential.json()["secret"]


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


def _role_headers(db, permissions, username):
    tenant = db.query(Tenant).filter_by(code="default").one()
    role = Role(
        tenant_id=tenant.id,
        code=f"role_{username}",
        name=username,
        permissions=permissions,
    )
    user = User(
        tenant_id=tenant.id,
        username=username,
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
    return {"Authorization": f"Bearer {create_access_token(user.id, tenant.id)}"}


def _event_urls(device):
    return (
        f"/api/v1/ingest/http/{device['code']}/events",
        f"/api/v1/devices/{device['id']}/events",
    )


def _post_event(client, device, secret, *, ts, event_key="overheat", params=None):
    url, _ = _event_urls(device)
    return client.post(
        url,
        headers={"X-Device-Secret": secret},
        json={
            "ts": ts,
            "event_key": event_key,
            "params": {"temperature": 92.5} if params is None else params,
        },
    )


def test_event_http_ingest_and_query(client, auth_headers):
    device, secret = _seed_event_api_device(client, auth_headers)

    response = client.post(
        _event_urls(device)[0],
        headers={"X-Device-Secret": secret},
        json={
            "ts": "2026-11-22T08:30:00Z",
            "event_key": "overheat",
            "params": {"temperature": 92.5},
            "raw": {"must": "not persist"},
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"accepted": 1}

    listed = client.get(_event_urls(device)[1], headers=auth_headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["id"] > 0
    assert item["event_key"] == "overheat"
    assert item["level"] == "warning"
    assert item["params"] == {"temperature": 92.5}
    assert item["device_ts"].startswith("2026-11-22T08:30:00")
    assert item["received_ts"]
    assert "raw" not in item


def test_event_http_unknown_event_is_422(client, auth_headers):
    device, secret = _seed_event_api_device(client, auth_headers, code="EV-UNKNOWN")

    response = _post_event(
        client, device, secret, ts="2026-11-22T08:30:00Z", event_key="missing", params={}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INGEST_UNKNOWN_EVENT"
    assert client.get(_event_urls(device)[1], headers=auth_headers).json()["items"] == []


def test_event_http_preserves_timestamp_error_codes(client, auth_headers):
    device, secret = _seed_event_api_device(client, auth_headers, code="EV-TS")
    url, _ = _event_urls(device)

    missing = client.post(
        url,
        headers={"X-Device-Secret": secret},
        json={"event_key": "overheat", "params": {"temperature": 1}},
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "INGEST_MISSING_TIMESTAMP"

    bad = client.post(
        url,
        headers={"X-Device-Secret": secret},
        json={"ts": "not-a-date", "event_key": "overheat", "params": {}},
    )
    assert bad.status_code == 422
    assert bad.json()["code"] == "INGEST_BAD_TIMESTAMP"


def test_event_http_duplicate_is_accepted_zero(client, auth_headers):
    device, secret = _seed_event_api_device(client, auth_headers, code="EV-DUP")
    first = _post_event(client, device, secret, ts="2026-11-22T08:30:00Z")
    second = _post_event(client, device, secret, ts="2026-11-22T08:30:00Z")

    assert first.status_code == 200
    assert first.json() == {"accepted": 1}
    assert second.status_code == 200
    assert second.json() == {"accepted": 0}
    assert len(client.get(_event_urls(device)[1], headers=auth_headers).json()["items"]) == 1


def test_event_http_requires_device_secret(client, auth_headers):
    device, _secret = _seed_event_api_device(client, auth_headers, code="EV-AUTH")

    response = client.post(
        _event_urls(device)[0],
        headers={"X-Device-Secret": "wrong"},
        json={"ts": "2026-11-22T08:30:00Z", "event_key": "overheat", "params": {}},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"


def test_event_http_rejects_retired_device(client, db, auth_headers):
    device, secret = _seed_event_api_device(client, auth_headers, code="EV-RETIRED")
    model = db.get(Device, device["id"])
    model.lifecycle_status = "retired"
    db.commit()

    response = _post_event(client, device, secret, ts="2026-11-22T08:30:00Z")

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"
    assert client.get(_event_urls(device)[1], headers=auth_headers).json()["items"] == []


def test_event_http_rejects_disabled_device(client, db, auth_headers):
    device, secret = _seed_event_api_device(client, auth_headers, code="EV-DISABLED")
    model = db.get(Device, device["id"])
    model.lifecycle_status = "disabled"
    db.commit()

    response = _post_event(client, device, secret, ts="2026-11-22T08:30:00Z")

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"


def test_event_http_rejects_revoked_credential(client, db, auth_headers):
    from induhub.modules.device.models import DeviceCredential

    device, secret = _seed_event_api_device(client, auth_headers, code="EV-REVOKED")
    credential = (
        db.query(DeviceCredential).filter_by(device_id=device["id"]).one()
    )
    credential.revoked = True
    db.commit()

    response = _post_event(client, device, secret, ts="2026-11-22T08:30:00Z")

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"


def test_event_http_rejects_expired_credential(client, db, auth_headers):
    from induhub.modules.device.models import DeviceCredential

    device, secret = _seed_event_api_device(client, auth_headers, code="EV-EXPIRED")
    credential = (
        db.query(DeviceCredential).filter_by(device_id=device["id"]).one()
    )
    credential.expires_at = datetime(2020, 1, 1)  # naive, as SQLite returns it
    db.commit()

    response = _post_event(client, device, secret, ts="2026-11-22T08:30:00Z")

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_DEVICE_INVALID"


def test_event_http_qualified_tenant_and_isolation(client, db, auth_headers):
    headers = _tenant_headers(client, db, "EV-TENANT", "evtenant")
    device, secret = _seed_event_api_device(client, headers, code="EV-SHARED")
    default_device, default_secret = _seed_event_api_device(
        client, auth_headers, code="EV-SHARED"
    )

    accepted = client.post(
        "/api/v1/ingest/http/EV-TENANT/EV-SHARED/events",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-22T08:30:00Z", "event_key": "door", "params": {}},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {"accepted": 1}

    listed = client.get(
        f"/api/v1/devices/{device['id']}/events", headers=headers
    ).json()["items"]
    assert [item["event_key"] for item in listed] == ["door"]

    # The qualified device secret must not authenticate the legacy path.
    legacy = client.post(
        f"/api/v1/ingest/http/{device['code']}/events",
        headers={"X-Device-Secret": secret},
        json={"ts": "2026-11-22T09:00:00Z", "event_key": "door", "params": {}},
    )
    assert legacy.status_code == 401

    # Neither tenant can read the other tenant's events.
    assert (
        client.get(
            f"/api/v1/devices/{device['id']}/events", headers=auth_headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/devices/{default_device['id']}/events", headers=headers
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/devices/{default_device['id']}/events", headers=auth_headers
        ).json()["items"]
        == []
    )
    # The default device's secret still works on the unqualified route.
    assert _post_event(
        client, default_device, default_secret, ts="2026-11-22T08:30:00Z"
    ).json() == {"accepted": 1}


def test_event_query_requires_device_event_permission(client, db, auth_headers):
    device, _secret = _seed_event_api_device(client, auth_headers, code="EV-PERM")
    url = _event_urls(device)[1]

    allowed = _role_headers(db, ["device.event.read"], "event_reader")
    assert client.get(url, headers=allowed).status_code == 200

    denied = client.get(url, headers=_role_headers(db, ["device.device.read"], "device_reader"))
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"


def test_event_query_device_scope_is_enforced(client, db, admin, auth_headers):
    allowed, _ = _seed_event_api_device(client, auth_headers, code="EV-SCOPE-A")
    denied, _ = _seed_event_api_device(client, auth_headers, code="EV-SCOPE-B")
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device"
    relation.scope_id = allowed["id"]
    db.commit()

    assert (
        client.get(f"/api/v1/devices/{allowed['id']}/events", headers=auth_headers).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/devices/{denied['id']}/events", headers=auth_headers).status_code
        == 403
    )


def test_event_query_filters_and_newest_first(client, auth_headers):
    device, secret = _seed_event_api_device(client, auth_headers, code="EV-FILTER")
    for ts, key in (
        ("2026-11-22T08:00:00Z", "overheat"),
        ("2026-11-22T09:00:00Z", "overheat"),
        ("2026-11-22T10:00:00Z", "door"),
        ("2026-11-22T11:00:00Z", "door"),
    ):
        params = {"temperature": 1.0} if key == "overheat" else {}
        response = _post_event(client, device, secret, ts=ts, event_key=key, params=params)
        assert response.status_code == 200, response.text
        assert response.json() == {"accepted": 1}

    base = _event_urls(device)[1]
    everything = client.get(base, headers=auth_headers).json()["items"]
    assert [item["device_ts"][:16] for item in everything] == [
        "2026-11-22T11:00",
        "2026-11-22T10:00",
        "2026-11-22T09:00",
        "2026-11-22T08:00",
    ]

    doors = client.get(f"{base}?event_key=door", headers=auth_headers).json()["items"]
    assert [item["event_key"] for item in doors] == ["door", "door"]

    window = client.get(
        f"{base}?start=2026-11-22T09:30:00Z&end=2026-11-22T10:30:00Z",
        headers=auth_headers,
    ).json()["items"]
    assert [item["device_ts"][:16] for item in window] == ["2026-11-22T10:00"]

    limited = client.get(f"{base}?limit=2", headers=auth_headers).json()["items"]
    assert [item["device_ts"][:16] for item in limited] == [
        "2026-11-22T11:00",
        "2026-11-22T10:00",
    ]


def test_event_query_limit_bounds(client, auth_headers):
    device, _secret = _seed_event_api_device(client, auth_headers, code="EV-LIMIT")
    base = _event_urls(device)[1]

    for limit in ("0", "501"):
        response = client.get(f"{base}?limit={limit}", headers=auth_headers)
        assert response.status_code == 422
        assert response.json()["code"] == "VALID_BAD_INPUT"

    for limit in ("1", "500"):
        assert client.get(f"{base}?limit={limit}", headers=auth_headers).status_code == 200
