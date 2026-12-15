from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from induhub.core.config import settings
from induhub.core.db import get_db
from induhub.core.deps import (
    get_principal,
    require_platform_admin,
    require_tenant_permission,
)
from induhub.core.errors import AppError, install_error_handlers
from induhub.core.principal import Principal, principal_from_user
from induhub.core.security import create_access_token, decode_access_token


def test_token_carries_tenant():
    payload = decode_access_token(create_access_token(7, 3))
    assert payload.user_id == 7
    assert payload.tenant_id == 3


def test_token_rejects_tampering():
    with pytest.raises(ValueError):
        decode_access_token(create_access_token(7, 3) + "x")


def test_principal_from_user_has_tenant_and_scope(db, admin):
    principal = principal_from_user(db, admin)
    assert principal.tenant_id == admin.tenant_id
    assert principal.is_platform_admin is False
    assert principal.scope.tenant_id == admin.tenant_id


def test_exact_permission_matches():
    principal = Principal(
        tenant_id=1,
        user_id=1,
        permissions=frozenset({"iam.user.read"}),
        is_platform_admin=False,
        scope=None,
    )
    principal.require("iam.user.read")


def test_star_permission_matches_anything():
    principal = Principal(
        tenant_id=1,
        user_id=1,
        permissions=frozenset({"*"}),
        is_platform_admin=False,
        scope=None,
    )
    principal.require("iam.user.read")


def test_missing_permission_is_denied():
    principal = Principal(
        tenant_id=1,
        user_id=1,
        permissions=frozenset({"iam.role.read"}),
        is_platform_admin=False,
        scope=None,
    )
    with pytest.raises(AppError) as exc_info:
        principal.require("iam.user.read")
    assert exc_info.value.code == "PERM_DENIED"
    assert exc_info.value.status_code == 403


def test_wildcard_permission_matches_suffix():
    principal = Principal(
        tenant_id=1,
        user_id=1,
        permissions=frozenset({"iam.*"}),
        is_platform_admin=False,
        scope=None,
    )
    principal.require("iam.user.read")


def test_tenant_permission_rejects_platform_admin(db):
    from induhub.modules.iam.models import Role, User, UserRole

    platform = User(tenant_id=None, username="platform", password_hash="hash", status="active")
    db.add(platform)
    db.flush()
    role = Role(tenant_id=None, code="platform_admin", name="Platform", permissions=["*"])
    db.add(role)
    db.flush()
    db.add(UserRole(tenant_id=None, user_id=platform.id, role_id=role.id, scope_type="platform"))
    db.commit()

    app = FastAPI()
    install_error_handlers(app)

    @app.get("/tenant-only")
    def tenant_only(principal=Depends(require_tenant_permission("device.device.read"))):
        return {"ok": True}

    def override():
        yield db

    app.dependency_overrides[get_db] = override
    token = create_access_token(platform.id, None)
    response = TestClient(app).get("/tenant-only", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_tenant_route_rejects_token_without_tenant(db, admin):
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/tenant-only")
    def tenant_only(principal=Depends(require_tenant_permission("device.device.read"))):
        return {"ok": True}

    def override():
        yield db

    app.dependency_overrides[get_db] = override
    token = create_access_token(admin.id)
    response = TestClient(app).get("/tenant-only", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_INVALID_TOKEN"


def test_platform_admin_dependency_allows_platform_and_rejects_tenant(db, admin):
    from induhub.modules.iam.models import Role, User, UserRole

    platform = User(tenant_id=None, username="platform2", password_hash="hash", status="active")
    db.add(platform)
    db.flush()
    role = Role(tenant_id=None, code="platform_admin2", name="Platform", permissions=["*"])
    db.add(role)
    db.flush()
    db.add(UserRole(tenant_id=None, user_id=platform.id, role_id=role.id, scope_type="platform"))
    db.commit()

    app = FastAPI()
    install_error_handlers(app)

    @app.get("/platform-only")
    def platform_only(principal=Depends(require_platform_admin)):
        return {"ok": True}

    def override():
        yield db

    app.dependency_overrides[get_db] = override
    platform_token = create_access_token(platform.id, None)
    tenant_token = create_access_token(admin.id, admin.tenant_id)
    allowed = TestClient(app).get(
        "/platform-only", headers={"Authorization": f"Bearer {platform_token}"}
    )
    denied = TestClient(app).get(
        "/platform-only", headers={"Authorization": f"Bearer {tenant_token}"}
    )
    assert allowed.status_code == 200
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"


def _platform_only_app(db):
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/platform-only")
    def platform_only(principal=Depends(require_platform_admin)):
        return {"ok": True}

    def override():
        yield db

    app.dependency_overrides[get_db] = override
    return app


def test_tenantless_user_without_role_is_not_platform_admin(db):
    from induhub.modules.iam.models import User

    user = User(
        tenant_id=None, username="lonely", password_hash="hash", status="active"
    )
    db.add(user)
    db.commit()

    principal = principal_from_user(db, user)
    assert principal.is_platform_admin is False
    with pytest.raises(AppError) as exc_info:
        principal.require("device.device.read")
    assert exc_info.value.code == "PERM_DENIED"

    token = create_access_token(user.id, None)
    response = TestClient(_platform_only_app(db)).get(
        "/platform-only", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_tenantless_user_with_platform_admin_grant_is_platform_admin(db):
    from induhub.modules.iam.models import Role, User, UserRole

    user = User(
        tenant_id=None, username="padmin", password_hash="hash", status="active"
    )
    db.add(user)
    db.flush()
    role = Role(
        tenant_id=None,
        code="platform_admin_grant",
        name="Platform",
        permissions=["platform.admin"],
    )
    db.add(role)
    db.flush()
    db.add(
        UserRole(
            tenant_id=None, user_id=user.id, role_id=role.id, scope_type="platform"
        )
    )
    db.commit()

    principal = principal_from_user(db, user)
    assert principal.is_platform_admin is True

    token = create_access_token(user.id, None)
    response = TestClient(_platform_only_app(db)).get(
        "/platform-only", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200


def test_tenant_admin_with_star_is_not_platform_admin(db, admin):
    principal = principal_from_user(db, admin)
    assert "*" in principal.permissions
    assert principal.is_platform_admin is False


def test_get_principal_rejects_different_tenant_claim(db, admin):
    from induhub.modules.tenant.models import Tenant

    other = Tenant(code="other", name="Other")
    db.add(other)
    db.commit()

    app = FastAPI()
    install_error_handlers(app)

    @app.get("/whoami")
    def whoami(principal=Depends(get_principal)):
        return {"ok": True}

    def override():
        yield db

    app.dependency_overrides[get_db] = override
    token = create_access_token(admin.id, other.id)
    response = TestClient(app).get(
        "/whoami", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_INVALID_TOKEN"


def test_decode_coerces_string_tenant_claim():
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": "7",
            "tenant_id": "3",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    payload = decode_access_token(token)
    assert payload.user_id == 7
    assert payload.tenant_id == 3
