def test_create_product_with_valid_thing_model(client, admin, auth_headers):
    response = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={
            "code": "TEMP_SENSOR",
            "name": "温度传感器",
            "category": "sensor",
            "thing_model": {
                "properties": [
                    {
                        "key": "temperature",
                        "name": "温度",
                        "type": "number",
                        "unit": "C",
                        "min": -40,
                        "max": 125,
                    }
                ]
            },
        },
    )
    assert response.status_code == 201
    assert response.json()["thing_model"]["properties"][0]["key"] == "temperature"


def test_product_rejects_invalid_thing_model(client, admin, auth_headers):
    response = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={
            "code": "BAD",
            "name": "坏模型",
            "thing_model": {"properties": [{"key": "x", "name": "X"}]},
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_THING_MODEL"
    assert "type" in str(response.json()["details"])


def test_product_rejects_inverted_range(client, admin, auth_headers):
    response = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={
            "code": "BAD_RANGE",
            "name": "坏量程",
            "thing_model": {
                "properties": [
                    {"key": "t", "name": "T", "type": "number", "min": 10, "max": 5}
                ]
            },
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_THING_MODEL"


def test_product_rejects_non_string_key(client, admin, auth_headers):
    response = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={
            "code": "BAD_KEY",
            "name": "坏键",
            "thing_model": {
                "properties": [{"key": ["a"], "name": "X", "type": "number"}]
            },
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_THING_MODEL"


def test_product_rejects_non_numeric_range(client, admin, auth_headers):
    response = client.post(
        "/api/v1/products",
        headers=auth_headers,
        json={
            "code": "BAD_RANGE_TYPE",
            "name": "坏量程类型",
            "thing_model": {
                "properties": [
                    {"key": "t", "name": "T", "type": "number", "min": "oops", "max": 10}
                ]
            },
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_THING_MODEL"


def test_duplicate_product_code_conflicts(client, admin, auth_headers):
    payload = {"code": "DUP-PRODUCT", "name": "重复", "thing_model": {"properties": []}}
    client.post("/api/v1/products", headers=auth_headers, json=payload)
    response = client.post("/api/v1/products", headers=auth_headers, json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_PRODUCT_CODE"
