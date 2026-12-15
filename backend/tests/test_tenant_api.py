from sqlalchemy.exc import IntegrityError


def _platform_headers(db):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import Role, User, UserRole

    user = User(tenant_id=None, username="platform", password_hash="hash", status="active")
    db.add(user)
    db.flush()
    role = Role(tenant_id=None, code="platform_admin", name="Platform", permissions=["*"])
    db.add(role)
    db.flush()
    db.add(UserRole(tenant_id=None, user_id=user.id, role_id=role.id, scope_type="platform"))
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, None)}"}


def _create_tenant(client, headers, code, admin_username, name=None):
    return client.post(
        "/api/v1/tenants",
        headers=headers,
        json={
            "code": code,
            "name": name or f"Tenant {code}",
            "admin_username": admin_username,
            "admin_password": f"{admin_username}123",
        },
    )


def _racing_flush(db, session_factory, winner):
    """Insert a competing row from another session, then fail the flush."""
    original_flush = db.flush
    state = {"raised": False}

    def flush(*args, **kwargs):
        if state["raised"] or not db.new:
            return original_flush(*args, **kwargs)
        state["raised"] = True
        with session_factory() as other:
            other.add(winner)
            other.commit()
        raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed"))

    return flush


def test_platform_admin_creates_tenant(client, db):
    headers = _platform_headers(db)
    response = client.post(
        "/api/v1/tenants",
        headers=headers,
        json={
            "code": "T2",
            "name": "Tenant 2",
            "admin_username": "t2admin",
            "admin_password": "t2admin123",
        },
    )
    assert response.status_code == 201
    assert response.json()["code"] == "T2"

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "t2admin", "password": "t2admin123"},
    )
    assert login.status_code == 200
    tenant_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/devices", headers=tenant_headers).status_code == 200


def test_tenant_user_cannot_create_tenant(client, auth_headers):
    response = client.post(
        "/api/v1/tenants",
        headers=auth_headers,
        json={"code": "T3", "name": "T3", "admin_username": "x", "admin_password": "x12345678"},
    )
    assert response.status_code == 403


def test_platform_admin_lists_and_gets_tenant(client, db):
    headers = _platform_headers(db)
    created = _create_tenant(client, headers, "T4", "t4admin", name="Tenant 4")
    assert created.status_code == 201
    tenant_id = created.json()["id"]

    listed = client.get("/api/v1/tenants", headers=headers)
    assert listed.status_code == 200
    assert any(item["id"] == tenant_id for item in listed.json()["items"])

    detail = client.get(f"/api/v1/tenants/{tenant_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["code"] == "T4"

    missing = client.get("/api/v1/tenants/9999", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND_TENANT"


def test_duplicate_tenant_code_is_conflict(client, db):
    headers = _platform_headers(db)
    payload = {
        "code": "T5",
        "name": "Tenant 5",
        "admin_username": "t5admin",
        "admin_password": "t5admin123",
    }
    assert client.post("/api/v1/tenants", headers=headers, json=payload).status_code == 201

    response = client.post(
        "/api/v1/tenants",
        headers=headers,
        json={**payload, "admin_username": "t5other"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_TENANT_CODE"


def test_duplicate_username_is_conflict(client, db):
    headers = _platform_headers(db)
    assert _create_tenant(client, headers, "U1", "dupadmin").status_code == 201

    response = _create_tenant(client, headers, "U2", "dupadmin")
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_USERNAME"


def test_concurrent_duplicate_code_returns_conflict(client, db, session_factory, monkeypatch):
    from induhub.modules.tenant.models import Tenant

    headers = _platform_headers(db)
    winner = Tenant(code="RACE", name="Race Winner")
    monkeypatch.setattr(db, "flush", _racing_flush(db, session_factory, winner))

    response = _create_tenant(client, headers, "RACE", "raceadmin")
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_TENANT_CODE"


def test_concurrent_duplicate_username_returns_conflict(
    client, db, session_factory, monkeypatch
):
    from induhub.modules.iam.models import User

    headers = _platform_headers(db)
    winner = User(
        tenant_id=None,
        username="raceadmin",
        password_hash="hash",
        status="active",
    )
    monkeypatch.setattr(db, "flush", _racing_flush(db, session_factory, winner))

    response = _create_tenant(client, headers, "RACEU", "raceadmin")
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_USERNAME"


def test_platform_admin_updates_tenant(client, db):
    headers = _platform_headers(db)
    created = _create_tenant(client, headers, "T6", "t6admin", name="Tenant 6")
    assert created.status_code == 201
    tenant_id = created.json()["id"]

    response = client.put(
        f"/api/v1/tenants/{tenant_id}",
        headers=headers,
        json={"name": "  Renamed 6  ", "status": "disabled", "code": "HACK"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Renamed 6"
    assert body["status"] == "disabled"
    assert body["code"] == "T6"

    fetched = client.get(f"/api/v1/tenants/{tenant_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Renamed 6"
    assert fetched.json()["status"] == "disabled"


def test_update_missing_tenant_returns_404(client, db):
    headers = _platform_headers(db)
    response = client.put(
        "/api/v1/tenants/9999",
        headers=headers,
        json={"name": "Nobody"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_TENANT"


def test_update_invalid_status_is_422(client, db):
    headers = _platform_headers(db)
    created = _create_tenant(client, headers, "T8", "t8admin")
    assert created.status_code == 201
    tenant_id = created.json()["id"]

    response = client.put(
        f"/api/v1/tenants/{tenant_id}",
        headers=headers,
        json={"status": "paused"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"


def test_tenant_token_cannot_read_or_update_tenants(client, auth_headers):
    assert client.get("/api/v1/tenants", headers=auth_headers).status_code == 403
    assert client.get("/api/v1/tenants/1", headers=auth_headers).status_code == 403
    response = client.put(
        "/api/v1/tenants/1",
        headers=auth_headers,
        json={"name": "Hijacked"},
    )
    assert response.status_code == 403


def test_tenant_create_validates_and_strips_input(client, db):
    headers = _platform_headers(db)
    created = client.post(
        "/api/v1/tenants",
        headers=headers,
        json={
            "code": "  T7  ",
            "name": "  Tenant 7  ",
            "admin_username": "  t7admin  ",
            "admin_password": "secret123",
        },
    )
    assert created.status_code == 201
    assert created.json()["code"] == "T7"
    assert created.json()["name"] == "Tenant 7"

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "t7admin", "password": "secret123"},
    )
    assert login.status_code == 200

    blank = client.post(
        "/api/v1/tenants",
        headers=headers,
        json={
            "code": "   ",
            "name": "Blank",
            "admin_username": "blankadmin",
            "admin_password": "secret123",
        },
    )
    assert blank.status_code == 422

    too_long = client.post(
        "/api/v1/tenants",
        headers=headers,
        json={
            "code": "X" * 65,
            "name": "Long",
            "admin_username": "longadmin",
            "admin_password": "secret123",
        },
    )
    assert too_long.status_code == 422


def test_tenant_create_rejects_code_with_slash(client, db):
    headers = _platform_headers(db)
    response = client.post(
        "/api/v1/tenants",
        headers=headers,
        json={
            "code": "bad/code",
            "name": "Bad",
            "admin_username": "badadmin",
            "admin_password": "secret123",
        },
    )
    assert response.status_code == 422
