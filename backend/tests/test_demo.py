def test_demo_seed_is_idempotent_and_clearable(client, admin, auth_headers):
    seed = client.post("/api/v1/demo/seed", headers=auth_headers)
    assert seed.status_code == 201, seed.text
    body = seed.json()
    assert body["present"] is True
    assert body["devices"] == 2
    assert body["dashboard"] is True
    assert body["readings"] > 0

    again = client.post("/api/v1/demo/seed", headers=auth_headers)
    assert again.status_code == 201, again.text
    assert again.json()["devices"] == 2
    assert again.json()["inserted_readings"] == 0

    devices = client.get("/api/v1/devices", headers=auth_headers).json()["items"]
    codes = {item["code"] for item in devices}
    assert {"DEMO-001", "DEMO-002"} <= codes

    dashboards = client.get("/api/v1/dashboards", headers=auth_headers).json()
    assert any(item["code"] == "demo-overview" for item in dashboards["items"])

    cleared = client.delete("/api/v1/demo", headers=auth_headers)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["devices"] == 2

    status = client.get("/api/v1/demo", headers=auth_headers).json()
    assert status["present"] is False

    devices = client.get("/api/v1/devices", headers=auth_headers).json()["items"]
    assert not any(item["code"].startswith("DEMO-") for item in devices)


def test_demo_seed_refuses_a_tenant_with_real_devices(client, admin, auth_headers):
    product = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={"code": "REAL-P", "name": "真实产品", "thing_model": {"properties": []}},
    ).json()
    created = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "REAL-1", "name": "真实设备", "product_id": product["id"]},
    )
    assert created.status_code == 201, created.text

    response = client.post("/api/v1/demo/seed", headers=auth_headers)
    assert response.status_code == 409
    assert "示例数据" in response.text

    # Clearing is a no-op rather than an error when nothing was seeded.
    cleared = client.delete("/api/v1/demo", headers=auth_headers)
    assert cleared.status_code == 200
    assert cleared.json()["devices"] == 0
