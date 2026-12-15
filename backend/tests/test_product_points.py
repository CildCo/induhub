def _create_product(client, headers, code: str) -> dict:
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_device(client, headers, code: str, product_id: int) -> dict:
    response = client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_point(client, headers, device_id: int, code: str, unit: str) -> None:
    response = client.post(
        f"/api/v1/devices/{device_id}/points",
        headers=headers,
        json={"code": code, "name": f"点位 {code}", "unit": unit},
    )
    assert response.status_code == 201, response.text


def test_product_points_are_distinct_across_devices(client, admin, auth_headers):
    product = _create_product(client, auth_headers, "P-POINTS")
    first = _create_device(client, auth_headers, "D-POINTS-1", product["id"])
    second = _create_device(client, auth_headers, "D-POINTS-2", product["id"])
    _create_point(client, auth_headers, first["id"], "T01", "°C")
    _create_point(client, auth_headers, second["id"], "T01", "°C")
    _create_point(client, auth_headers, second["id"], "H01", "%")

    response = client.get(
        f"/api/v1/products/{product['id']}/points", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["code"] for item in items] == ["H01", "T01"]
    temperature = next(item for item in items if item["code"] == "T01")
    assert temperature["name"] == "点位 T01"
    assert temperature["unit"] == "°C"


def test_product_points_are_empty_without_devices(client, admin, auth_headers):
    product = _create_product(client, auth_headers, "P-EMPTY-POINTS")
    response = client.get(
        f"/api/v1/products/{product['id']}/points", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_product_points_unknown_product_is_404(client, admin, auth_headers):
    response = client.get("/api/v1/products/99999/points", headers=auth_headers)
    assert response.status_code == 404
