def _device(client, headers):
    product = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": "P1", "name": "产品", "thing_model": {"properties": []}},
    ).json()
    return client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": "D1", "name": "设备", "product_id": product["id"]},
    ).json()


def test_create_point(client, admin, auth_headers):
    device = _device(client, auth_headers)
    response = client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json={
            "code": "T01",
            "name": "上部温度",
            "unit": "C",
            "range_min": -40,
            "range_max": 125,
        },
    )
    assert response.status_code == 201
    assert response.json()["code"] == "T01"


def test_duplicate_point_code_conflicts(client, admin, auth_headers):
    device = _device(client, auth_headers)
    payload = {"code": "T01", "name": "温度"}
    client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json=payload,
    )
    response = client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json=payload,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_POINT_CODE"


def test_inverted_range_is_rejected(client, admin, auth_headers):
    device = _device(client, auth_headers)
    response = client.post(
        f"/api/v1/devices/{device['id']}/points",
        headers=auth_headers,
        json={"code": "T02", "name": "温度", "range_min": 10, "range_max": 5},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_POINT_RANGE"


def test_point_on_missing_device_is_rejected(client, admin, auth_headers):
    response = client.post(
        "/api/v1/devices/999999/points",
        headers=auth_headers,
        json={"code": "T01", "name": "温度"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_DEVICE"
