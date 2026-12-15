from datetime import UTC


def test_overview_counts_devices(client, admin, auth_headers):
    product = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={"code": "OV", "name": "P", "thing_model": {"properties": []}},
    ).json()
    for code in ("OV-1", "OV-2"):
        client.post(
            "/api/v1/devices",
            headers=auth_headers,
            json={"code": code, "name": code, "product_id": product["id"]},
        )
    response = client.get("/api/v1/overview", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["devices_total"] == 2
    assert body["devices_online"] == 0
    assert len(body["recent_devices"]) == 2


def test_worker_marks_stale_devices_offline(client, db, admin, auth_headers):
    from datetime import datetime, timedelta

    from induhub.modules.device.models import Device
    from induhub.modules.device.service import mark_offline_devices

    product = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={"code": "OFF", "name": "P", "thing_model": {"properties": []}},
    ).json()
    created = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "OFF-1", "name": "OFF", "product_id": product["id"]},
    ).json()
    device = db.get(Device, created["id"])
    device.connectivity_status = "online"
    device.last_seen_at = datetime.now(UTC) - timedelta(minutes=10)
    db.commit()
    assert mark_offline_devices(db) == 1
    db.refresh(device)
    assert device.connectivity_status == "offline"
