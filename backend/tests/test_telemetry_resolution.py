from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from induhub.core.errors import AppError
from induhub.ingest.normalize import normalize_payload
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.telemetry import service
from induhub.modules.telemetry.service import (
    choose_resolution,
    get_series,
    write_readings,
)
from induhub.modules.tenant.models import Tenant

START = datetime(2026, 11, 20, tzinfo=UTC)
END = START + timedelta(days=1)


def _seed(db, data_type: str = "number"):
    tenant = Tenant(code="default", name="Default")
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code="P", name="P", thing_model={})
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code="D",
        name="D",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    point = Point(
        tenant_id=tenant.id,
        device_id=device.id,
        code="T01",
        name="T",
        data_type=data_type,
    )
    db.add(point)
    db.commit()
    return device, point


def _seed_readings(db, values=(20.0, 21.5)):
    device, point = _seed(db)
    for ts, value in zip(
        ["2026-11-20T08:00:00Z", "2026-11-20T08:15:00Z"], values, strict=True
    ):
        write_readings(
            db, device, normalize_payload({"ts": ts, "points": {"T01": value}})
        )
    return device, point


@pytest.mark.parametrize(
    ("span_seconds", "expected"),
    [
        (0, "raw"),
        (1, "raw"),
        (1000, "raw"),
        (1001, "1m"),
        (60_000, "1m"),
        (60_001, "1h"),
        (3_600_000, "1h"),
        (3_600_001, "1d"),
        (7 * 24 * 3600, "1h"),
        (60 * 24 * 3600, "1d"),
    ],
)
def test_choose_resolution_boundaries(span_seconds, expected):
    end = START + timedelta(seconds=span_seconds)
    assert choose_resolution(START, end, 2000) == expected


def test_choose_resolution_uses_fixed_auto_budget():
    # A caller-supplied limit must not change the auto target of 1000 points.
    end = START + timedelta(seconds=60_000)
    assert choose_resolution(START, end, 50) == "1m"


def test_raw_series_keeps_existing_shape_and_order(db):
    device, _ = _seed_readings(db)
    items, resolution = get_series(
        db,
        device.id,
        device.tenant_id,
        "T01",
        START,
        END,
        resolution="raw",
    )
    assert resolution == "raw"
    assert [item["value"] for item in items] == [20.0, 21.5]
    assert [item["quality"] for item in items] == [0, 0]
    assert all(set(item) == {"time", "value", "quality"} for item in items)


def test_auto_resolves_to_raw_on_sqlite(db):
    device, _ = _seed_readings(db)
    items, resolution = get_series(
        db, device.id, device.tenant_id, "T01", START, END
    )
    assert resolution == "raw"
    assert [item["value"] for item in items] == [20.0, 21.5]


def test_text_point_refuses_aggregation(db):
    device, _ = _seed(db, data_type="string")
    write_readings(
        db,
        device,
        normalize_payload({"ts": "2026-11-20T08:00:00Z", "points": {"T01": "OPEN"}}),
    )
    with pytest.raises(AppError) as exc:
        get_series(
            db,
            device.id,
            device.tenant_id,
            "T01",
            START,
            END,
            resolution="1m",
        )
    assert exc.value.code == "AGG_TEXT_UNSUPPORTED"
    assert exc.value.status_code == 422


def test_aggregate_is_unavailable_on_sqlite(db):
    device, _ = _seed_readings(db)
    with pytest.raises(AppError) as exc:
        get_series(
            db,
            device.id,
            device.tenant_id,
            "T01",
            START,
            END,
            resolution="1h",
        )
    assert exc.value.code == "AGG_UNAVAILABLE"
    assert exc.value.status_code == 503


def test_unknown_aggregate_is_rejected(db):
    device, _ = _seed_readings(db)
    with pytest.raises(AppError) as exc:
        get_series(
            db,
            device.id,
            device.tenant_id,
            "T01",
            START,
            END,
            agg="median",
        )
    assert exc.value.code == "AGG_INVALID"
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    ("resolution", "view", "agg"),
    [
        ("1m", "reading_1m", "avg"),
        ("1h", "reading_1h", "min"),
        ("1d", "reading_1d", "max"),
        ("1m", "reading_1m", "count"),
    ],
)
def test_aggregate_queries_chosen_view_and_column(
    db, monkeypatch, resolution, view, agg
):
    device, _ = _seed(db)
    bucket_one = datetime(2026, 11, 20, 8, 0, tzinfo=UTC)
    bucket_two = datetime(2026, 11, 20, 8, 1, tzinfo=UTC)
    rows = [
        SimpleNamespace(bucket=bucket_one, value=20.0),
        SimpleNamespace(bucket=bucket_two, value=21.5),
    ]
    captured: dict = {}

    class FakeResult:
        def all(self):
            return rows

    def fake_execute(statement, params=None):
        captured["sql"] = str(statement)
        captured["params"] = params
        return FakeResult()

    monkeypatch.setattr(service, "_dialect_name", lambda _db: "postgresql")
    monkeypatch.setattr(db, "execute", fake_execute)

    items, chosen = get_series(
        db,
        device.id,
        device.tenant_id,
        "T01",
        START,
        END,
        limit=100,
        resolution=resolution,
        agg=agg,
    )

    assert chosen == resolution
    assert items == [
        {"time": bucket_one, "value": 20.0, "quality": None},
        {"time": bucket_two, "value": 21.5, "quality": None},
    ]
    assert f"FROM {view}" in captured["sql"]
    assert f"{agg} AS value" in captured["sql"]
    assert captured["params"]["tenant_id"] == device.tenant_id
    assert captured["params"]["device_id"] == device.id
    assert captured["params"]["limit"] == 100


def _seed_api(client, headers, data_type: str = "number"):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "PQ", "name": "P", "thing_model": {"properties": []}},
    ).json()
    device = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": "DQ", "name": "D", "product_id": product["id"]},
    ).json()
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=headers,
        json={"code": "T01", "name": "温度", "data_type": data_type},
    )
    return device


def _write_api_reading(db, device, value=20.0):
    model = db.get(Device, device["id"])
    write_readings(
        db, model, normalize_payload({"ts": "2026-11-20T08:00:00Z", "points": {"T01": value}})
    )


def test_series_router_returns_resolution_and_agg(client, db, admin, auth_headers):
    device = _seed_api(client, auth_headers)
    _write_api_reading(db, device)
    response = client.get(
        f"/api/v1/telemetry/series?device_id={device['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z"
        "&resolution=raw&agg=avg",
        headers=auth_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["resolution"] == "raw"
    assert body["agg"] == "avg"
    assert [item["value"] for item in body["items"]] == [20.0]


def test_series_router_rejects_unknown_resolution(client, db, admin, auth_headers):
    device = _seed_api(client, auth_headers)
    response = client.get(
        f"/api/v1/telemetry/series?device_id={device['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z"
        "&resolution=5m",
        headers=auth_headers,
    )
    assert response.status_code == 422


def test_series_router_rejects_unknown_agg(client, db, admin, auth_headers):
    device = _seed_api(client, auth_headers)
    response = client.get(
        f"/api/v1/telemetry/series?device_id={device['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z"
        "&agg=median",
        headers=auth_headers,
    )
    assert response.status_code == 422


def test_series_router_returns_503_for_aggregate_on_sqlite(
    client, db, admin, auth_headers
):
    device = _seed_api(client, auth_headers)
    _write_api_reading(db, device)
    response = client.get(
        f"/api/v1/telemetry/series?device_id={device['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z"
        "&resolution=1m",
        headers=auth_headers,
    )
    assert response.status_code == 503
    assert response.json()["code"] == "AGG_UNAVAILABLE"


def test_series_router_returns_422_for_text_aggregate(
    client, db, admin, auth_headers
):
    device = _seed_api(client, auth_headers, data_type="string")
    _write_api_reading(db, device, value="OPEN")
    response = client.get(
        f"/api/v1/telemetry/series?device_id={device['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z"
        "&resolution=1m",
        headers=auth_headers,
    )
    assert response.status_code == 422
    assert response.json()["code"] == "AGG_TEXT_UNSUPPORTED"
