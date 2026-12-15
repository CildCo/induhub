from datetime import UTC, datetime, timedelta

from induhub.modules.device.models import Device
from induhub.modules.iam.models import UserRole
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.telemetry.models import Reading
from induhub.modules.telemetry.service import read_new_readings
from induhub.modules.tenant.models import Tenant

BASE = datetime(2026, 11, 20, 8, 0, tzinfo=UTC)


def _device(db, tenant, device_code):
    product = Product(
        tenant_id=tenant.id, code=f"P-{device_code}", name="P", thing_model={}
    )
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=device_code,
        name=device_code,
    )
    db.add(device)
    db.flush()
    point = Point(
        tenant_id=tenant.id,
        device_id=device.id,
        code="T01",
        name="T",
        data_type="number",
    )
    db.add(point)
    db.flush()
    return device, point


def _seed(db, code="default", device_code="D"):
    tenant = Tenant(code=code, name=code)
    db.add(tenant)
    db.flush()
    device, point = _device(db, tenant, device_code)
    return tenant, device, point


def _point(db, tenant, device, code):
    point = Point(
        tenant_id=tenant.id,
        device_id=device.id,
        code=code,
        name=code,
        data_type="number",
    )
    db.add(point)
    db.flush()
    return point


def _reading(db, tenant, device, point, received, time, value):
    db.add(
        Reading(
            tenant_id=tenant.id,
            device_id=device.id,
            point_id=point.id,
            time=time,
            value_double=value,
            value_text=None,
            quality=0,
            received_ts=received,
        )
    )
    db.flush()


def _cursor(received):
    """A cursor strictly before ``received`` for the first test poll."""
    earlier = received - timedelta(seconds=1)
    return (earlier, 0, 0, earlier)


def _values(items):
    return [item["value"] for item in items]


def test_equal_received_ts_rows_returned_once_across_polls(db):
    tenant, device, point = _seed(db)
    for index in range(5):
        _reading(
            db,
            tenant,
            device,
            point,
            received=BASE,
            time=BASE + timedelta(seconds=index),
            value=float(index),
        )

    first, cursor, more = read_new_readings(
        db, tenant.id, [device.id], _cursor(BASE), limit=2
    )
    second, cursor, more_second = read_new_readings(
        db, tenant.id, [device.id], cursor, limit=2
    )
    third, cursor, more_third = read_new_readings(
        db, tenant.id, [device.id], cursor, limit=2
    )
    fourth, _cursor_out, more_fourth = read_new_readings(
        db, tenant.id, [device.id], cursor, limit=2
    )

    assert _values(first) == [0.0, 1.0]
    assert more is True
    assert _values(second) == [2.0, 3.0]
    assert more_second is True
    assert _values(third) == [4.0]
    assert more_third is False
    assert fourth == []
    assert more_fourth is False
    assert _values(first) + _values(second) + _values(third) == [
        0.0,
        1.0,
        2.0,
        3.0,
        4.0,
    ]


def test_readings_ordered_by_received_device_point_time(db):
    tenant, device_a, point_a = _seed(db, device_code="DA")
    device_b, point_b = _device(db, tenant, "DB")
    point_a2 = _point(db, tenant, device_a, "T02")

    # Insert out of order; expected order is the cursor tuple order.
    _reading(db, tenant, device_b, point_b, BASE, BASE + timedelta(seconds=9), 2)
    _reading(db, tenant, device_a, point_a, BASE + timedelta(seconds=2), BASE, 1)
    _reading(db, tenant, device_b, point_b, BASE + timedelta(seconds=1), BASE, 5)
    _reading(db, tenant, device_a, point_a2, BASE, BASE + timedelta(seconds=3), 6)
    _reading(db, tenant, device_a, point_a, BASE, BASE + timedelta(seconds=5), 3)
    _reading(db, tenant, device_a, point_a, BASE, BASE + timedelta(seconds=1), 4)

    items, _next, _more = read_new_readings(
        db, tenant.id, None, _cursor(BASE), limit=100
    )

    # BASE / device A / point 1 (times 1s then 5s), then BASE / device A /
    # point 2, then BASE / device B, then later received timestamps.
    assert _values(items) == [4.0, 3.0, 6.0, 2.0, 5.0, 1.0]
    assert [item["device_id"] for item in items] == [
        device_a.id,
        device_a.id,
        device_a.id,
        device_b.id,
        device_b.id,
        device_a.id,
    ]


def test_device_filter_returns_only_requested_devices(db):
    tenant, device_a, point_a = _seed(db, device_code="DA")
    device_b, point_b = _device(db, tenant, "DB")
    _reading(db, tenant, device_a, point_a, BASE, BASE, 10.0)
    _reading(db, tenant, device_b, point_b, BASE, BASE, 20.0)

    only_a, _next, _more = read_new_readings(
        db, tenant.id, [device_a.id], _cursor(BASE), limit=10
    )
    both, _next, _more = read_new_readings(
        db, tenant.id, [device_a.id, device_b.id], _cursor(BASE), limit=10
    )

    assert _values(only_a) == [10.0]
    assert sorted(_values(both)) == [10.0, 20.0]


def test_read_new_readings_is_tenant_isolated(db):
    tenant_one, device_one, point_one = _seed(db, code="tenant-one")
    tenant_two, device_two, point_two = _seed(db, code="tenant-two")
    _reading(db, tenant_one, device_one, point_one, BASE, BASE, 1.0)
    _reading(db, tenant_two, device_two, point_two, BASE, BASE, 2.0)

    all_visible, _next, _more = read_new_readings(
        db, tenant_one.id, None, _cursor(BASE), limit=10
    )
    cross_tenant, _next, _more = read_new_readings(
        db, tenant_one.id, [device_two.id], _cursor(BASE), limit=10
    )

    assert _values(all_visible) == [1.0]
    assert cross_tenant == []


def test_none_cursor_uses_recent_five_second_window(db):
    tenant, device, point = _seed(db)
    now = datetime.now(UTC)
    old = now - timedelta(seconds=60)
    _reading(db, tenant, device, point, old, old, 0.0)
    _reading(db, tenant, device, point, now, now, 1.0)

    items, _next, _more = read_new_readings(db, tenant.id, [device.id], None)

    assert _values(items) == [1.0]


def test_event_payload_shape(db):
    tenant, device, point = _seed(db)
    _reading(db, tenant, device, point, BASE, BASE, 23.5)

    items, _next, _more = read_new_readings(
        db, tenant.id, [device.id], _cursor(BASE)
    )

    assert set(items[0]) == {
        "device_id",
        "point_code",
        "value",
        "quality",
        "device_ts",
        "received_ts",
    }
    assert items[0]["device_id"] == device.id
    assert items[0]["point_code"] == "T01"
    assert items[0]["value"] == 23.5


# --- Router contract (validation happens before any stream starts) ----------


def _seed_api_device(client, headers, code="DQ"):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": f"P-{code}", "name": "P", "thing_model": {"properties": []}},
    ).json()
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product["id"]},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def _seed_other_tenant_device(db):
    tenant = Tenant(code="stream-other", name="Other")
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code="OP", name="OP", thing_model={})
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id, product_id=product.id, code="OD", name="OD"
    )
    db.add(device)
    db.commit()
    return device


def _narrow_scope_to_device(db, admin, device_id):
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device"
    relation.scope_id = device_id
    db.commit()


def test_stream_rejects_cross_tenant_device_before_streaming(
    client, db, admin, auth_headers
):
    other = _seed_other_tenant_device(db)

    response = client.get(
        f"/api/v1/telemetry/stream?device_ids={other.id}", headers=auth_headers
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_stream_rejects_device_outside_scope(client, db, admin, auth_headers):
    allowed = _seed_api_device(client, auth_headers, "DA")
    denied = _seed_api_device(client, auth_headers, "DB")
    _narrow_scope_to_device(db, admin, allowed["id"])

    response = client.get(
        f"/api/v1/telemetry/stream?device_ids={denied['id']}", headers=auth_headers
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_stream_without_device_ids_resolves_narrowed_scope(
    client, db, admin, auth_headers, monkeypatch
):
    allowed = _seed_api_device(client, auth_headers, "DA")
    _seed_api_device(client, auth_headers, "DB")
    _narrow_scope_to_device(db, admin, allowed["id"])
    captured = {}

    async def fake_stream(request, tenant_id, device_ids):
        captured["device_ids"] = device_ids
        yield "event: ping\n\n"

    monkeypatch.setattr(
        "induhub.modules.telemetry.stream.iter_reading_events", fake_stream
    )

    response = client.get("/api/v1/telemetry/stream", headers=auth_headers)

    assert response.status_code == 200
    assert captured["device_ids"] == [allowed["id"]]


def test_stream_rejects_more_than_fifty_device_ids(
    client, db, admin, auth_headers
):
    ids = ",".join(str(index + 1) for index in range(51))

    response = client.get(
        f"/api/v1/telemetry/stream?device_ids={ids}", headers=auth_headers
    )

    assert response.status_code == 422


def test_stream_sets_sse_headers_and_formats_events(
    client, db, admin, auth_headers, monkeypatch
):
    device = _seed_api_device(client, auth_headers)

    async def fake_stream(request, tenant_id, device_ids):
        yield "event: ping\n\n"
        yield (
            'event: reading\ndata: {"device_id": 1, "point_code": "T01", '
            '"value": 23.5, "quality": 0, "device_ts": "2026-11-20T08:00:00+00:00", '
            '"received_ts": "2026-11-20T08:00:01+00:00"}\n\n'
        )

    monkeypatch.setattr(
        "induhub.modules.telemetry.stream.iter_reading_events", fake_stream
    )

    response = client.get(
        f"/api/v1/telemetry/stream?device_ids={device['id']}", headers=auth_headers
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert "event: ping" in response.text
    assert "event: reading" in response.text
