"""Tenant OIDC SSO: admin CRUD, login URL/state, callback provisioning."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from induhub.core.config import settings
from induhub.core.security import create_access_token, decode_access_token, hash_password
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.rules.crypto import decrypt_config, encrypt_config
from induhub.modules.sso import service as sso_service
from induhub.modules.sso.models import SsoProvider
from induhub.modules.tenant.models import Tenant

ISSUER = "https://idp.example.com"
DISCOVERY = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/authorize",
    "token_endpoint": f"{ISSUER}/token",
    "userinfo_endpoint": f"{ISSUER}/userinfo",
    "jwks_uri": f"{ISSUER}/jwks",
}
PROFILE = {
    "sub": "sub-1",
    "email": "alice@example.com",
    "preferred_username": "alice",
    "name": "Alice",
}


class FakeResponse:
    def __init__(self, payload, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", ISSUER)
            raise httpx.HTTPStatusError(
                "provider error",
                request=request,
                response=httpx.Response(self.status_code, request=request),
            )


class FakeClient:
    def __init__(self, routes: dict):
        self.routes = routes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, **kwargs):
        return self._respond("GET", url)

    def post(self, url, **kwargs):
        return self._respond("POST", url)

    def _respond(self, method: str, url: str):
        result = self.routes.get((method, url))
        if result is None:
            raise AssertionError(f"unexpected provider call: {method} {url}")
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def fake_http(monkeypatch):
    routes: dict = {}
    monkeypatch.setattr(
        sso_service, "_http_client", lambda: FakeClient(routes)
    )
    return routes


def _discovery(fake_http, tokens=None, userinfo=None):
    fake_http[("GET", f"{ISSUER}/.well-known/openid-configuration")] = (
        FakeResponse(DISCOVERY)
    )
    fake_http[("POST", f"{ISSUER}/token")] = FakeResponse(
        tokens or {"access_token": "access-1", "token_type": "Bearer"}
    )
    fake_http[("GET", f"{ISSUER}/userinfo")] = FakeResponse(
        userinfo or dict(PROFILE)
    )


def _provider(db, tenant_id: int, **over) -> SsoProvider:
    values = {
        "tenant_id": tenant_id,
        "code": "oidc",
        "name": "Corporate OIDC",
        "issuer": ISSUER,
        "client_id": "client-1",
        "client_secret_encrypted": encrypt_config(
            {"client_secret": "super-secret"}
        ),
        "scopes": "openid email profile",
        "auto_create_users": True,
        "enabled": True,
    }
    values.update(over)
    provider = SsoProvider(**values)
    db.add(provider)
    db.commit()
    db.refresh(provider)
    return provider


def _create_body(**over):
    body = {
        "code": "oidc",
        "name": "Corporate OIDC",
        "issuer": ISSUER,
        "client_id": "client-1",
        "client_secret": "super-secret",
    }
    body.update(over)
    return body


def _login_state(client, provider_id: int, next_path: str = "/overview"):
    response = client.get(
        f"/api/v1/auth/sso/{provider_id}/login", params={"next": next_path}
    )
    assert response.status_code == 200, response.text
    url = response.json()["authorization_url"]
    query = parse_qs(urlsplit(url).query)
    return url, query["state"][0], query


def _callback(client, state: str, code: str = "auth-code"):
    return client.get(
        "/api/v1/auth/sso/callback",
        params={"code": code, "state": state},
        follow_redirects=False,
    )


def _fragment_token(response) -> tuple[str, str, int]:
    location = urlsplit(response.headers["location"])
    assert location.query == ""
    fragment = parse_qs(location.fragment)
    return fragment["token"][0], fragment["next"][0], location


# ---------------------------------------------------------------------------
# Admin CRUD
# ---------------------------------------------------------------------------


def test_create_and_list_redacts_client_secret(
    client, db, admin, auth_headers
):
    response = client.post(
        "/api/v1/sso/providers", headers=auth_headers, json=_create_body()
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["code"] == "oidc"
    assert body["has_client_secret"] is True
    assert "client_secret" not in body
    assert "super-secret" not in response.text

    provider = db.scalar(select(SsoProvider))
    assert provider.client_secret_encrypted != "super-secret"
    assert decrypt_config(provider.client_secret_encrypted) == {
        "client_secret": "super-secret"
    }

    listed = client.get("/api/v1/sso/providers", headers=auth_headers)
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["has_client_secret"] is True
    assert "super-secret" not in listed.text


def test_update_blank_secret_keeps_stored_secret(
    client, db, admin, auth_headers
):
    created = client.post(
        "/api/v1/sso/providers", headers=auth_headers, json=_create_body()
    ).json()
    provider = db.get(SsoProvider, created["id"])
    encrypted_before = provider.client_secret_encrypted

    kept = client.put(
        f"/api/v1/sso/providers/{created['id']}",
        headers=auth_headers,
        json={"name": "Renamed", "client_secret": ""},
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["name"] == "Renamed"
    db.expire_all()
    assert db.get(SsoProvider, created["id"]).client_secret_encrypted == encrypted_before

    replaced = client.put(
        f"/api/v1/sso/providers/{created['id']}",
        headers=auth_headers,
        json={"client_secret": "new-secret"},
    )
    assert replaced.status_code == 200
    assert "new-secret" not in replaced.text
    db.expire_all()
    assert decrypt_config(
        db.get(SsoProvider, created["id"]).client_secret_encrypted
    ) == {"client_secret": "new-secret"}


def test_duplicate_provider_code_is_conflict(client, admin, auth_headers):
    first = client.post(
        "/api/v1/sso/providers", headers=auth_headers, json=_create_body()
    )
    assert first.status_code == 201
    second = client.post(
        "/api/v1/sso/providers", headers=auth_headers, json=_create_body()
    )
    assert second.status_code == 409
    assert second.json()["code"] == "CONFLICT_SSO_PROVIDER_CODE"


def test_providers_are_isolated_per_tenant(client, db, admin, auth_headers):
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.commit()
    foreign = _provider(db, other.id, code="foreign")
    _provider(db, admin.tenant_id, code="mine")

    listed = client.get("/api/v1/sso/providers", headers=auth_headers).json()
    assert [item["code"] for item in listed["items"]] == ["mine"]

    forbidden = client.put(
        f"/api/v1/sso/providers/{foreign.id}",
        headers=auth_headers,
        json={"name": "Nope"},
    )
    assert forbidden.status_code == 403

    removed = client.delete(
        f"/api/v1/sso/providers/{foreign.id}", headers=auth_headers
    )
    assert removed.status_code == 403
    assert db.get(SsoProvider, foreign.id) is not None


def test_sso_admin_requires_tenant_level_permission(client, db, admin):
    role = Role(
        tenant_id=admin.tenant_id,
        code="site_sso_admin",
        name="Site SSO Admin",
        permissions=["iam.user.write"],
    )
    user = User(
        tenant_id=admin.tenant_id,
        username="site-admin",
        password_hash=hash_password("site-admin-123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=user.id,
            role_id=role.id,
            scope_type="site",
            scope_id=1,
        )
    )
    db.commit()
    headers = {
        "Authorization": f"Bearer {create_access_token(user.id, user.tenant_id)}"
    }
    response = client.get("/api/v1/sso/providers", headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_provider_test_reports_discovery(
    client, db, admin, auth_headers, fake_http
):
    created = client.post(
        "/api/v1/sso/providers", headers=auth_headers, json=_create_body()
    ).json()
    _discovery(fake_http)

    ok = client.post(
        f"/api/v1/sso/providers/{created['id']}/test", headers=auth_headers
    )
    assert ok.status_code == 200
    assert ok.json() == {
        "ok": True,
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/authorize",
        "token_endpoint": f"{ISSUER}/token",
        "error": None,
    }

    fake_http[("GET", f"{ISSUER}/.well-known/openid-configuration")] = (
        httpx.ConnectError("unreachable")
    )
    failed = client.post(
        f"/api/v1/sso/providers/{created['id']}/test", headers=auth_headers
    )
    assert failed.status_code == 200
    assert failed.json()["ok"] is False
    assert failed.json()["error"]


def test_delete_provider(client, db, admin, auth_headers):
    created = client.post(
        "/api/v1/sso/providers", headers=auth_headers, json=_create_body()
    ).json()
    response = client.delete(
        f"/api/v1/sso/providers/{created['id']}", headers=auth_headers
    )
    assert response.status_code == 204
    assert db.get(SsoProvider, created["id"]) is None


# ---------------------------------------------------------------------------
# Public provider directory and login URL
# ---------------------------------------------------------------------------


def test_public_providers_only_lists_enabled_active_tenants(
    client, db, admin
):
    active = _provider(db, admin.tenant_id, code="active")
    _provider(db, admin.tenant_id, code="disabled", enabled=False)

    disabled_tenant = Tenant(code="disabled", name="Disabled", status="disabled")
    db.add(disabled_tenant)
    db.commit()
    _provider(db, disabled_tenant.id, code="tenant-disabled")

    response = client.get("/api/v1/auth/sso/providers")
    assert response.status_code == 200
    assert response.json()["items"] == [
        {"id": active.id, "code": "active", "name": "Corporate OIDC"}
    ]


def test_login_builds_authorization_url_and_signed_state(
    client, db, admin, fake_http
):
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)

    url, state, query = _login_state(client, provider.id, "/devices?page=2")

    assert url.startswith(f"{ISSUER}/authorize?")
    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["client-1"]
    assert query["redirect_uri"] == [
        f"{settings.public_url}/api/v1/auth/sso/callback"
    ]
    assert query["scope"] == ["openid email profile"]

    payload = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])
    assert payload["purpose"] == "sso_state"
    assert payload["provider_id"] == provider.id
    assert payload["next"] == "/devices?page=2"
    assert payload["exp"] - payload["iat"] <= 600
    assert query["nonce"] == [payload["nonce"]]


def test_login_rejects_external_next_path(client, db, admin, fake_http):
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)

    for unsafe in ("//evil.example.com", "https://evil.example.com", "evil"):
        _, state, _ = _login_state(client, provider.id, unsafe)
        payload = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])
        assert payload["next"] == "/overview"


def test_login_unknown_and_disabled_provider_returns_404(
    client, db, admin, fake_http
):
    _discovery(fake_http)
    missing = client.get("/api/v1/auth/sso/999/login")
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND_SSO_PROVIDER"

    disabled = _provider(db, admin.tenant_id, enabled=False)
    response = client.get(f"/api/v1/auth/sso/{disabled.id}/login")
    assert response.status_code == 404


def test_login_for_disabled_tenant_returns_403(client, db, admin, fake_http):
    tenant = Tenant(code="sleep", name="Sleep", status="disabled")
    db.add(tenant)
    db.commit()
    provider = _provider(db, tenant.id)
    _discovery(fake_http)

    response = client.get(f"/api/v1/auth/sso/{provider.id}/login")
    assert response.status_code == 403
    assert response.json()["code"] == "TENANT_DISABLED"


# ---------------------------------------------------------------------------
# Callback
# ---------------------------------------------------------------------------


def test_callback_logs_in_existing_user(
    client, db, admin, fake_http
):
    existing = User(
        tenant_id=admin.tenant_id,
        username="alice",
        email="alice@example.com",
        password_hash=hash_password("alice-password"),
        status="active",
    )
    db.add(existing)
    db.commit()
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)

    _, state, _ = _login_state(client, provider.id)
    response = _callback(client, state)

    assert response.status_code == 302
    token, next_path, location = _fragment_token(response)
    assert next_path == "/overview"
    assert location.scheme == "http" and location.netloc == "localhost:5173"
    payload = decode_access_token(token)
    assert payload.user_id == existing.id
    assert payload.tenant_id == admin.tenant_id
    assert db.scalar(select(User).where(User.username == "alice")).id == existing.id
    assert db.scalar(select(User).where(User.email == "bob@example.com")) is None


def test_callback_auto_provisions_user_with_default_role(
    client, db, admin, fake_http
):
    role = Role(
        tenant_id=admin.tenant_id,
        code="operator",
        name="Operator",
        permissions=["device.device.read"],
    )
    db.add(role)
    db.commit()
    provider = _provider(
        db, admin.tenant_id, default_role_code="operator"
    )
    _discovery(
        fake_http,
        userinfo={**PROFILE, "email": "bob@example.com", "preferred_username": "bob"},
    )

    _, state, _ = _login_state(client, provider.id)
    response = _callback(client, state)

    assert response.status_code == 302
    token, _, _ = _fragment_token(response)
    user = db.scalar(select(User).where(User.email == "bob@example.com"))
    assert user is not None
    assert user.username == "bob"
    assert user.status == "active"
    assert user.password_hash
    relation = db.scalar(
        select(UserRole).where(UserRole.user_id == user.id)
    )
    assert relation.role_id == role.id
    assert relation.scope_type == "tenant"
    assert relation.scope_id == admin.tenant_id
    assert decode_access_token(token).user_id == user.id


def test_callback_auto_provision_without_role_is_allowed(
    client, db, admin, fake_http
):
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)

    _, state, _ = _login_state(client, provider.id)
    response = _callback(client, state)

    assert response.status_code == 302
    user = db.scalar(select(User).where(User.username == "alice"))
    assert user is not None
    assert db.scalar(select(UserRole).where(UserRole.user_id == user.id)) is None


def test_callback_missing_default_role_returns_400(
    client, db, admin, fake_http
):
    provider = _provider(
        db, admin.tenant_id, default_role_code="does-not-exist"
    )
    _discovery(fake_http)

    _, state, _ = _login_state(client, provider.id)
    response = _callback(client, state)

    assert response.status_code == 400
    assert response.json()["code"] == "SSO_ROLE_MISSING"
    assert db.scalar(select(User).where(User.username == "alice")) is None


def test_callback_rejects_tampered_and_expired_state(
    client, db, admin, fake_http
):
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)

    _, state, _ = _login_state(client, provider.id)
    tampered = state[:-1] + ("a" if state[-1] != "a" else "b")
    response = _callback(client, tampered)
    assert response.status_code == 400
    assert response.json()["code"] == "SSO_STATE_INVALID"

    now = datetime.now(UTC)
    expired = jwt.encode(
        {
            "purpose": "sso_state",
            "provider_id": provider.id,
            "nonce": "nonce",
            "next": "/overview",
            "iat": now - timedelta(minutes=30),
            "exp": now - timedelta(minutes=20),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    response = _callback(client, expired)
    assert response.status_code == 400
    assert response.json()["code"] == "SSO_STATE_INVALID"


def test_callback_disabled_provider_and_tenant(
    client, db, admin, fake_http
):
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)
    _, state, _ = _login_state(client, provider.id)
    provider.enabled = False
    db.commit()

    response = _callback(client, state)
    assert response.status_code == 404

    tenant = Tenant(code="gone", name="Gone")
    db.add(tenant)
    db.commit()
    tenant_provider = _provider(db, tenant.id)
    _, tenant_state, _ = _login_state(client, tenant_provider.id)
    tenant.status = "disabled"
    db.commit()

    response = _callback(client, tenant_state)
    assert response.status_code == 403
    assert response.json()["code"] == "TENANT_DISABLED"


def test_callback_verifies_id_token_with_jwks(
    client, db, admin, fake_http, monkeypatch
):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class FakeJWKClient:
        def __init__(self, uri, **kwargs):
            self.uri = uri

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=key.public_key())

    monkeypatch.setattr(sso_service.jwt, "PyJWKClient", FakeJWKClient)
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)
    _, state, _ = _login_state(client, provider.id)
    nonce = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])["nonce"]
    now = datetime.now(UTC)

    id_token = jwt.encode(
        {
            "sub": "idp-sub",
            "email": "carol@example.com",
            "preferred_username": "carol",
            "name": "Carol",
            "iss": ISSUER,
            "aud": "client-1",
            "nonce": nonce,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    fake_http[("POST", f"{ISSUER}/token")] = FakeResponse(
        {"access_token": "access-2", "id_token": id_token}
    )

    response = _callback(client, state)
    assert response.status_code == 302
    user = db.scalar(select(User).where(User.email == "carol@example.com"))
    assert user is not None
    assert user.username == "carol"


def test_callback_rejects_id_token_nonce_mismatch(
    client, db, admin, fake_http, monkeypatch
):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class FakeJWKClient:
        def __init__(self, uri, **kwargs):
            pass

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=key.public_key())

    monkeypatch.setattr(sso_service.jwt, "PyJWKClient", FakeJWKClient)
    provider = _provider(db, admin.tenant_id)
    _discovery(fake_http)
    _, state, _ = _login_state(client, provider.id)
    now = datetime.now(UTC)
    id_token = jwt.encode(
        {
            "sub": "idp-sub",
            "email": "dave@example.com",
            "iss": ISSUER,
            "aud": "client-1",
            "nonce": "wrong-nonce",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    fake_http[("POST", f"{ISSUER}/token")] = FakeResponse(
        {"access_token": "access-3", "id_token": id_token}
    )

    response = _callback(client, state)
    assert response.status_code == 400
    assert response.json()["code"] == "SSO_ID_TOKEN_INVALID"
    assert db.scalar(select(User).where(User.email == "dave@example.com")) is None
