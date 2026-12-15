def _seed(client, headers):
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
        json={"code": "T01", "name": "温度", "unit": "C"},
    )
    return device


def test_latest_returns_last_value(client, db, admin, auth_headers):
    from induhub.ingest.normalize import normalize_payload
    from induhub.modules.device.models import Device
    from induhub.modules.telemetry.service import write_readings

    device = _seed(client, auth_headers)
    model = db.get(Device, device["id"])
    write_readings(
        db,
        model,
        normalize_payload({"ts": "2026-11-20T08:00:00Z", "points": {"T01": 20.0}}),
    )
    write_readings(
        db,
        model,
        normalize_payload({"ts": "2026-11-20T08:15:00Z", "points": {"T01": 21.5}}),
    )
    response = client.get(
        f"/api/v1/devices/{device['id']}/latest", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["items"][0]["value"] == 21.5


def test_series_returns_ordered_values(client, db, admin, auth_headers):
    from induhub.ingest.normalize import normalize_payload
    from induhub.modules.device.models import Device
    from induhub.modules.telemetry.service import write_readings

    device = _seed(client, auth_headers)
    model = db.get(Device, device["id"])
    for ts, value in [("2026-11-20T08:00:00Z", 20.0), ("2026-11-20T08:15:00Z", 21.5)]:
        write_readings(
            db, model, normalize_payload({"ts": ts, "points": {"T01": value}})
        )
    response = client.get(
        f"/api/v1/telemetry/series?device_id={device['id']}&point_code=T01"
        "&start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z",
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert [item["value"] for item in response.json()["items"]] == [20.0, 21.5]
