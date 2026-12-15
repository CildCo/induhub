import hashlib
from datetime import UTC, datetime, timedelta, timezone


def _create_key(client, headers, **overrides) -> dict:
    payload = {"name": "integration", "scopes": ["iam.user.read"]}
    payload.update(overrides)
    response = client.post("/api/v1/api-keys", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_and_use_api_key(client, db, auth_headers):
    from induhub.modules.iam.api_key_models import ApiKey

    created = _create_key(client, auth_headers)
    raw = created["key"]
    assert raw.startswith("oi_")
    assert created["prefix"] == raw.split("_")[1]

    stored = db.query(ApiKey).one()
    assert stored.key_hash == hashlib.sha256(raw.encode()).hexdigest()
    assert raw not in (stored.key_hash, stored.prefix)

    response = client.get("/api/v1/me", headers={"X-API-Key": raw})
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "api:key"
    assert body["id"] == 0
    assert body["email"] is None
    assert body["status"] == "active"


def test_list_api_keys_does_not_expose_secrets(client, auth_headers):
    created = _create_key(client, auth_headers)

    response = client.get("/api/v1/api-keys", headers=auth_headers)

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["id"] == created["id"]
    assert item["prefix"] == created["prefix"]
    assert item["name"] == "integration"
    assert item["scopes"] == ["iam.user.read"]
    assert item["revoked"] is False
    assert "key" not in item
    assert "key_hash" not in item


def test_revoked_api_key_is_rejected(client, auth_headers):
    created = _create_key(client, auth_headers)

    revoked = client.delete(f"/api/v1/api-keys/{created['id']}", headers=auth_headers)
    assert revoked.status_code == 200
    assert revoked.json() == {"revoked": True}

    response = client.get("/api/v1/me", headers={"X-API-Key": created["key"]})
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_INVALID_API_KEY"

    listed = client.get("/api/v1/api-keys", headers=auth_headers).json()["items"]
    assert listed[0]["revoked"] is True


def test_invalid_api_key_is_rejected_without_leaking_prefix(client, auth_headers):
    created = _create_key(client, auth_headers)

    for raw in ("garbage", "oi_not-a-prefix", f"oi_{created['prefix']}_wrong-secret"):
        response = client.get("/api/v1/me", headers={"X-API-Key": raw})
        assert response.status_code == 401
        assert response.json()["code"] == "AUTH_INVALID_API_KEY"


def test_expired_api_key_is_rejected_and_future_key_works(client, auth_headers):
    expired = _create_key(
        client,
        auth_headers,
        name="expired",
        expires_at="2020-01-01T00:00:00Z",
    )
    response = client.get("/api/v1/me", headers={"X-API-Key": expired["key"]})
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_INVALID_API_KEY"

    future = _create_key(
        client,
        auth_headers,
        name="future",
        expires_at=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
    )
    response = client.get("/api/v1/me", headers={"X-API-Key": future["key"]})
    assert response.status_code == 200


def test_api_key_scopes_are_enforced_as_permissions(client, auth_headers):
    allowed = _create_key(client, auth_headers, scopes=["iam.user.read"])["key"]
    assert client.get("/api/v1/users", headers={"X-API-Key": allowed}).status_code == 200

    denied = _create_key(client, auth_headers, name="denied", scopes=["iam.role.read"])["key"]
    response = client.get("/api/v1/users", headers={"X-API-Key": denied})
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_api_key_takes_precedence_over_bearer(client, auth_headers):
    response = client.get(
        "/api/v1/me",
        headers={**auth_headers, "X-API-Key": "garbage"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_INVALID_API_KEY"


def test_api_key_list_and_revoke_are_tenant_scoped(client, db, admin, auth_headers):
    from induhub.core.api_keys import generate_api_key
    from induhub.modules.iam.api_key_models import ApiKey
    from induhub.modules.tenant.models import Tenant

    created = _create_key(client, auth_headers)
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.commit()

    _raw, prefix, key_hash = generate_api_key()
    foreign = ApiKey(
        tenant_id=other.id,
        name="foreign",
        prefix=prefix,
        key_hash=key_hash,
        scopes=["iam.user.read"],
    )
    db.add(foreign)
    db.commit()

    listed = client.get("/api/v1/api-keys", headers=auth_headers).json()["items"]
    assert {item["id"] for item in listed} == {created["id"]}

    response = client.delete(f"/api/v1/api-keys/{foreign.id}", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_API_KEY"
    db.refresh(foreign)
    assert foreign.revoked is False


def test_disabled_tenant_rejects_bearer_principal(client, db, admin, auth_headers):
    from induhub.modules.tenant.models import Tenant

    tenant = db.get(Tenant, admin.tenant_id)
    tenant.status = "disabled"
    db.commit()

    response = client.get("/api/v1/me", headers=auth_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "TENANT_DISABLED"


def test_disabled_tenant_rejects_api_key_principal(client, db, admin, auth_headers):
    from induhub.modules.tenant.models import Tenant

    created = _create_key(client, auth_headers)
    tenant = db.get(Tenant, admin.tenant_id)
    tenant.status = "disabled"
    db.commit()

    response = client.get("/api/v1/me", headers={"X-API-Key": created["key"]})

    assert response.status_code == 403
    assert response.json()["code"] == "TENANT_DISABLED"


def test_disabled_tenant_rejects_legacy_user_routes(client, db, admin, auth_headers):
    from induhub.modules.tenant.models import Tenant

    tenant = db.get(Tenant, admin.tenant_id)
    tenant.status = "disabled"
    db.commit()

    response = client.get("/api/v1/devices", headers=auth_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "TENANT_DISABLED"


def _platform_headers(db) -> dict:
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import Role, User, UserRole

    user = User(
        tenant_id=None, username="platform-api-keys", password_hash="hash", status="active"
    )
    db.add(user)
    db.flush()
    role = Role(
        tenant_id=None, code="platform_api_keys", name="Platform", permissions=["*"]
    )
    db.add(role)
    db.flush()
    db.add(
        UserRole(
            tenant_id=None, user_id=user.id, role_id=role.id, scope_type="platform"
        )
    )
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, None)}"}


def test_restricted_key_cannot_mint_escalated_scopes(client, auth_headers):
    restricted = _create_key(
        client, auth_headers, name="restricted", scopes=["iam.api_key.write"]
    )["key"]
    headers = {"X-API-Key": restricted}

    allowed = client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={"name": "delegated", "scopes": ["iam.api_key.write"]},
    )
    assert allowed.status_code == 201

    for scopes in (["*"], ["iam.*"], ["device.*"], ["iam.user.read"]):
        response = client.post(
            "/api/v1/api-keys",
            headers=headers,
            json={"name": "escalated", "scopes": scopes},
        )
        assert response.status_code == 403, scopes
        assert response.json()["code"] == "PERM_DENIED"


def test_wildcard_issuer_can_grant_wildcard_scopes(client, db, auth_headers):
    from induhub.modules.iam.api_key_models import ApiKey

    created = _create_key(client, auth_headers, name="super", scopes=["*"])

    stored = db.get(ApiKey, created["id"])
    assert stored.scopes == ["*"]


def test_platform_admin_cannot_manage_api_keys(client, db):
    headers = _platform_headers(db)

    assert client.get("/api/v1/api-keys", headers=headers).status_code == 403
    created = client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={"name": "platform-key", "scopes": []},
    )
    assert created.status_code == 403
    assert created.json()["code"] == "PERM_DENIED"
    deleted = client.delete("/api/v1/api-keys/1", headers=headers)
    assert deleted.status_code == 403
    assert deleted.json()["code"] == "PERM_DENIED"


def test_empty_scopes_deny_protected_route(client, auth_headers):
    key = _create_key(client, auth_headers, name="empty", scopes=[])["key"]

    response = client.get("/api/v1/users", headers={"X-API-Key": key})

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_create_response_is_not_cacheable(client, auth_headers):
    response = client.post(
        "/api/v1/api-keys",
        headers=auth_headers,
        json={"name": "no-cache", "scopes": []},
    )

    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"


def test_api_key_input_is_bounded(client, auth_headers):
    for payload in (
        {"name": "", "scopes": []},
        {"name": "x" * 129, "scopes": []},
        {"name": "too-many", "scopes": [f"scope.{index}" for index in range(257)]},
    ):
        response = client.post("/api/v1/api-keys", headers=auth_headers, json=payload)
        assert response.status_code == 422, payload["name"][:16]


def test_non_utc_expiry_is_normalized_at_creation(client, db, auth_headers):
    from induhub.modules.iam.api_key_models import ApiKey

    # One hour ago in UTC is still in the future as a +08:00 wall clock. If the
    # offset were dropped, SQLite would treat it as a future UTC time.
    offset = timezone(timedelta(hours=8))
    expired_wall_clock = (datetime.now(UTC) - timedelta(hours=1)).astimezone(offset)
    created = _create_key(
        client, auth_headers, name="tz-expired", expires_at=expired_wall_clock.isoformat()
    )

    stored = db.get(ApiKey, created["id"])
    assert stored.expires_at == expired_wall_clock.astimezone(UTC).replace(tzinfo=None)
    response = client.get("/api/v1/me", headers={"X-API-Key": created["key"]})
    assert response.status_code == 401

    future = (datetime.now(UTC) + timedelta(days=1)).astimezone(timezone(timedelta(hours=-5)))
    working = _create_key(
        client, auth_headers, name="tz-future", expires_at=future.isoformat()
    )
    assert (
        client.get("/api/v1/me", headers={"X-API-Key": working["key"]}).status_code
        == 200
    )


def test_naive_expiry_is_rejected(client, auth_headers):
    response = client.post(
        "/api/v1/api-keys",
        headers=auth_headers,
        json={"name": "naive", "scopes": [], "expires_at": "2030-01-01T00:00:00"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"
