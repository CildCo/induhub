import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from induhub.core.db import get_db
from induhub.core.deps import require_permission
from induhub.core.errors import install_error_handlers
from induhub.core.permissions import (
    get_user_site_ids,
    permission_covers,
    permissions_cover,
)
from induhub.modules.iam.models import Role, UserRole


def _app(db):
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/read")
    def read(user=Depends(require_permission("device.device.read"))):
        return {"ok": True}

    def override():
        yield db

    app.dependency_overrides[get_db] = override
    return app


def test_admin_wildcard_allows_permission(db, admin, auth_headers):
    response = TestClient(_app(db)).get("/read", headers=auth_headers)
    assert response.status_code == 200


def test_missing_permission_is_denied(db, admin):
    role = db.query(Role).filter_by(code="admin").one()
    role.permissions = ["site.site.read"]
    db.commit()
    from induhub.core.security import create_access_token

    headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"}
    response = TestClient(_app(db)).get("/read", headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_site_scope_returns_site_ids(db, admin):
    user_role = db.query(UserRole).filter_by(user_id=admin.id).one()
    user_role.scope_type = "site"
    user_role.scope_id = 7
    db.commit()
    assert get_user_site_ids(db, admin) == {7}


@pytest.mark.parametrize(
    ("granted", "requested", "expected"),
    [
        ("*", "*", True),
        ("*", "iam.*", True),
        ("*", "iam.user.read", True),
        ("iam.*", "iam.*", True),
        ("iam.*", "iam.user.read", True),
        ("iam.*", "*", False),
        ("iam.user.read", "iam.user.read", True),
        ("iam.user.read", "iam.user.*", False),
        ("iam.user.read", "iam.role.read", False),
        ("iam.user.*", "iam.user.read", True),
        ("iam.user.*", "iam.*", False),
        ("device.*", "iam.user.read", False),
    ],
)
def test_permission_covers_scope(granted, requested, expected):
    assert permission_covers(granted, requested) is expected


def test_permissions_cover_any_granted_permission():
    assert permissions_cover(frozenset({"iam.user.read"}), "iam.user.read") is True
    assert permissions_cover(frozenset({"iam.user.read"}), "iam.user.write") is False
    assert permissions_cover(frozenset(), "iam.user.read") is False
