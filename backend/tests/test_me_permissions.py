"""Focused coverage for the permission/tenant/scope payload of ``GET /me``."""

from induhub.core.security import create_access_token, hash_password
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.tenant.models import Tenant

ME_URL = "/api/v1/me"


def _bearer(user: User) -> dict[str, str]:
    token = create_access_token(user.id, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


def _tenant_user(db, *, code: str, permissions: list[str]) -> tuple[Tenant, User]:
    tenant = Tenant(code=code, name=f"{code.title()} Corp")
    db.add(tenant)
    db.flush()
    role = Role(
        tenant_id=tenant.id,
        code=f"{code}-role",
        name="Test Role",
        permissions=permissions,
    )
    user = User(
        tenant_id=tenant.id,
        username=f"{code}-user",
        email=f"{code}@example.com",
        password_hash=hash_password("secret123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=tenant.id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
            scope_id=tenant.id,
        )
    )
    db.commit()
    return tenant, user


def test_tenant_admin_me_reports_permissions_tenant_and_tenant_wide_scope(client, db):
    tenant, user = _tenant_user(
        db, code="acme", permissions=["device.*", "iam.*", "edge.*"]
    )

    response = client.get(ME_URL, headers=_bearer(user))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == user.id
    assert body["tenant_id"] == tenant.id
    assert body["tenant_code"] == "acme"
    assert body["tenant_name"] == "Acme Corp"
    assert body["is_platform_admin"] is False
    assert body["permissions"] == sorted(["device.*", "iam.*", "edge.*"])
    assert {"device.*", "iam.*", "edge.*"} <= set(body["permissions"])
    assert body["scope"] == {
        "site_ids": None,
        "asset_ids": None,
        "device_ids": None,
        "group_ids": None,
    }


def test_site_scoped_user_me_reports_only_its_site(client, db):
    tenant = Tenant(code="site-co", name="Site Co")
    db.add(tenant)
    db.flush()
    role = Role(
        tenant_id=tenant.id,
        code="site-operator",
        name="Site Operator",
        permissions=["device.device.read"],
    )
    user = User(
        tenant_id=tenant.id,
        username="site-user",
        password_hash=hash_password("secret123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=tenant.id,
            user_id=user.id,
            role_id=role.id,
            scope_type="site",
            scope_id=42,
        )
    )
    db.commit()

    response = client.get(ME_URL, headers=_bearer(user))

    assert response.status_code == 200
    scope = response.json()["scope"]
    assert scope["site_ids"] == [42]
    assert scope["asset_ids"] in (None, [])
    assert scope["device_ids"] in (None, [])
    assert scope["group_ids"] in (None, [])


def test_platform_admin_me_flags_platform_admin_without_tenant(client, db):
    user = User(
        tenant_id=None,
        username="platform-me",
        password_hash=hash_password("secret123"),
        status="active",
    )
    db.add(user)
    db.flush()
    role = Role(
        tenant_id=None,
        code="platform-me-role",
        name="Platform",
        permissions=["platform.admin", "tenant.*"],
    )
    db.add(role)
    db.flush()
    db.add(
        UserRole(
            tenant_id=None,
            user_id=user.id,
            role_id=role.id,
            scope_type="platform",
        )
    )
    db.commit()

    response = client.get(ME_URL, headers=_bearer(user))

    assert response.status_code == 200
    body = response.json()
    assert body["is_platform_admin"] is True
    assert body["tenant_id"] is None
    assert body["tenant_code"] is None
    assert body["tenant_name"] is None
    assert body["permissions"] == ["platform.admin", "tenant.*"]
    assert body["scope"] == {
        "site_ids": None,
        "asset_ids": None,
        "device_ids": None,
        "group_ids": None,
    }


def test_api_key_me_uses_key_identity_and_permissions(client, auth_headers):
    created = client.post(
        "/api/v1/api-keys",
        headers=auth_headers,
        json={"name": "me-key", "scopes": ["device.*", "iam.user.read"]},
    )
    assert created.status_code == 201, created.text
    raw = created.json()["key"]

    response = client.get(ME_URL, headers={"X-API-Key": raw})

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == 0
    assert body["username"] == "api:key"
    assert body["email"] is None
    assert body["status"] == "active"
    assert body["is_platform_admin"] is False
    assert body["permissions"] == ["device.*", "iam.user.read"]
    assert body["scope"] == {
        "site_ids": None,
        "asset_ids": None,
        "device_ids": None,
        "group_ids": None,
    }


def test_me_does_not_leak_password_hash(client, auth_headers):
    response = client.get(ME_URL, headers=auth_headers)

    assert response.status_code == 200
    assert "password_hash" not in response.json()
    assert "password_hash" not in response.text
