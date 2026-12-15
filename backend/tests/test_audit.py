def test_user_creation_is_audited(client, admin, auth_headers):
    client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={"username": "audited", "password": "audited123"},
    )
    response = client.get("/api/v1/audit-events", headers=auth_headers)
    assert response.status_code == 200
    actions = [item["action"] for item in response.json()["items"]]
    assert any("POST /api/v1/users" == action for action in actions)
