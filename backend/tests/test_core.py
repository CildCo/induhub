from fastapi.testclient import TestClient

from induhub.core.errors import AppError
from induhub.main import app


def test_app_error_returns_envelope():
    @app.get("/api/v1/_test/boom")
    def boom():
        raise AppError(
            "VALID_BAD_INPUT", "bad input", status_code=422, details={"field": "x"}
        )

    client = TestClient(app)
    response = client.get("/api/v1/_test/boom")
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALID_BAD_INPUT"
    assert body["message"] == "bad input"
    assert body["details"] == {"field": "x"}
    assert "trace_id" in body


def test_unknown_route_returns_envelope():
    client = TestClient(app)
    response = client.get("/api/v1/_test/missing")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_pagination_rejects_non_positive_page():
    from fastapi import Depends

    from induhub.core.pagination import Pagination, pagination

    client = TestClient(app)

    @app.get("/api/v1/_test/page")
    def page(p: Pagination = Depends(pagination)):
        return {"page": p.page, "page_size": p.page_size}

    response = client.get("/api/v1/_test/page?page=0")
    assert response.status_code == 422
