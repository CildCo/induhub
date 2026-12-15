from fastapi.testclient import TestClient

from induhub.main import app


def test_health_returns_ok():
    client = TestClient(app)
    response = client.get("/api/v1/system/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["version"] == "0.1.0"


def test_system_info():
    client = TestClient(app)
    response = client.get("/api/v1/system/info")
    assert response.status_code == 200
    assert response.json()["version"] == "0.1.0"
    assert "api" in response.json()["components"]

