"""User and role lifecycle API coverage (Phase B task 1)."""

from induhub.core.security import hash_password, verify_password
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.tenant.models import Tenant


def _create_user(db, tenant_id, username, password="secret123"):
    user = User(
        tenant_id=tenant_id,
        username=username,
        password_hash=hash_password(password),
        status="active",
    )
    db.add(user)
    db.commit()
    return user


def _create_role(db, tenant_id, code, name=None, permissions=None):
    role = Role(
        tenant_id=tenant_id,
        code=code,
        name=name or code,
        permissions=permissions or [],
    )
    db.add(role)
    db.commit()
    return role


def _create_other_tenant(db):
    tenant = Tenant(code="other", name="Other Corp")
    db.add(tenant)
    db.flush()
    user = User(
        tenant_id=tenant.id,
        username="other-admin",
        password_hash=hash_password("secret123"),
        status="active",
    )
    role = Role(
        tenant_id=tenant.id,
        code="tenant_admin",
        name="Tenant Admin",
        permissions=["*"],
    )
    db.add_all([user, role])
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
    return tenant, user, role


def test_update_user_email_and_status(client, db, admin, auth_headers):
    user = _create_user(db, admin.tenant_id, "operator")

    response = client.put(
        f"/api/v1/users/{user.id}",
        headers=auth_headers,
        json={"email": "operator@example.com", "status": "disabled"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["email"] == "operator@example.com"
    assert body["status"] == "disabled"
    assert "password_hash" not in response.text

    db.expire_all()
    refreshed = db.get(User, user.id)
    assert refreshed.email == "operator@example.com"
    assert refreshed.status == "disabled"
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "operator", "password": "secret123"},
    )
    assert login.status_code == 401


def test_update_user_rejects_invalid_email_and_status(client, db, admin, auth_headers):
    user = _create_user(db, admin.tenant_id, "operator")

    for payload in ({"email": "not-an-email"}, {"status": "bogus"}):
        response = client.put(
            f"/api/v1/users/{user.id}", headers=auth_headers, json=payload
        )
        assert response.status_code == 422, (payload, response.text)


def test_update_user_rejects_self_disable(client, db, admin, auth_headers):
    response = client.put(
        f"/api/v1/users/{admin.id}",
        headers=auth_headers,
        json={"status": "disabled"},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "CANNOT_DISABLE_SELF"
    db.expire_all()
    assert db.get(User, admin.id).status == "active"


def test_update_user_rejects_cross_tenant(client, db, admin, auth_headers):
    _, other_user, _ = _create_other_tenant(db)

    response = client.put(
        f"/api/v1/users/{other_user.id}",
        headers=auth_headers,
        json={"email": "hijack@example.com"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_USER"


def test_password_reset_changes_login(client, db, admin, auth_headers):
    user = _create_user(db, admin.tenant_id, "operator", password="oldsecret1")

    response = client.post(
        f"/api/v1/users/{user.id}/password",
        headers=auth_headers,
        json={"password": "newsecret1"},
    )

    assert response.status_code == 204, response.text
    old_login = client.post(
        "/api/v1/auth/login",
        json={"username": "operator", "password": "oldsecret1"},
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/v1/auth/login",
        json={"username": "operator", "password": "newsecret1"},
    )
    assert new_login.status_code == 200

    db.expire_all()
    stored = db.get(User, user.id).password_hash
    assert verify_password("newsecret1", stored) is True
    assert verify_password("oldsecret1", stored) is False


def test_password_reset_rejects_short_password(client, db, admin, auth_headers):
    user = _create_user(db, admin.tenant_id, "operator")

    response = client.post(
        f"/api/v1/users/{user.id}/password",
        headers=auth_headers,
        json={"password": "short"},
    )

    assert response.status_code == 422


def test_password_reset_rejects_cross_tenant(client, db, admin, auth_headers):
    _, other_user, _ = _create_other_tenant(db)

    response = client.post(
        f"/api/v1/users/{other_user.id}/password",
        headers=auth_headers,
        json={"password": "newsecret1"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_USER"


def test_user_roles_list_and_remove(client, db, admin, auth_headers):
    user = _create_user(db, admin.tenant_id, "operator")
    role = _create_role(db, admin.tenant_id, "operator", "Operator", ["device.*"])
    assigned = client.post(
        f"/api/v1/users/{user.id}/roles",
        headers=auth_headers,
        json={"role_id": role.id, "scope_type": "tenant"},
    )
    assert assigned.status_code == 201, assigned.text
    relation_id = assigned.json()["id"]

    response = client.get(f"/api/v1/users/{user.id}/roles", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "items": [
            {
                "id": relation_id,
                "role_id": role.id,
                "role_code": "operator",
                "role_name": "Operator",
                "scope_type": "tenant",
                "scope_id": admin.tenant_id,
            }
        ]
    }

    removed = client.delete(
        f"/api/v1/users/{user.id}/roles/{relation_id}", headers=auth_headers
    )
    assert removed.status_code == 204
    assert client.get(
        f"/api/v1/users/{user.id}/roles", headers=auth_headers
    ).json() == {"items": []}

    again = client.delete(
        f"/api/v1/users/{user.id}/roles/{relation_id}", headers=auth_headers
    )
    assert again.status_code == 404
    assert again.json()["code"] == "NOT_FOUND_USER_ROLE"


def test_remove_role_relation_must_belong_to_user(client, db, admin, auth_headers):
    user = _create_user(db, admin.tenant_id, "operator")
    other_user = _create_user(db, admin.tenant_id, "operator2")
    role = _create_role(db, admin.tenant_id, "operator", "Operator")
    assigned = client.post(
        f"/api/v1/users/{other_user.id}/roles",
        headers=auth_headers,
        json={"role_id": role.id, "scope_type": "tenant"},
    )
    assert assigned.status_code == 201, assigned.text

    response = client.delete(
        f"/api/v1/users/{user.id}/roles/{assigned.json()['id']}",
        headers=auth_headers,
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_USER_ROLE"


def test_user_roles_rejects_cross_tenant_user(client, db, admin, auth_headers):
    _, other_user, _ = _create_other_tenant(db)

    response = client.get(f"/api/v1/users/{other_user.id}/roles", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_USER"


def test_update_role_name_and_permissions(client, db, admin, auth_headers):
    role = _create_role(
        db, admin.tenant_id, "operator", "Operator", ["device.device.read"]
    )

    response = client.put(
        f"/api/v1/roles/{role.id}",
        headers=auth_headers,
        json={"name": "Ops", "permissions": ["device.*", "iam.user.read"]},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == "operator"
    assert body["name"] == "Ops"
    assert body["permissions"] == ["device.*", "iam.user.read"]


def test_update_role_rejects_invalid_fields(client, db, admin, auth_headers):
    role = _create_role(db, admin.tenant_id, "operator", "Operator")

    for payload in (
        {"name": ""},
        {"name": "x" * 129},
        {"permissions": [""]},
        {"permissions": ["device read"]},
    ):
        response = client.put(
            f"/api/v1/roles/{role.id}", headers=auth_headers, json=payload
        )
        assert response.status_code == 422, (payload, response.text)


def test_role_lifecycle_rejects_cross_tenant(client, db, admin, auth_headers):
    _, _, other_role = _create_other_tenant(db)

    updated = client.put(
        f"/api/v1/roles/{other_role.id}", headers=auth_headers, json={"name": "X"}
    )
    assert updated.status_code == 404
    assert updated.json()["code"] == "NOT_FOUND_ROLE"

    deleted = client.delete(f"/api/v1/roles/{other_role.id}", headers=auth_headers)
    assert deleted.status_code == 404
    assert deleted.json()["code"] == "NOT_FOUND_ROLE"


def test_delete_role_in_use_is_conflict(client, db, admin, auth_headers):
    role = _create_role(db, admin.tenant_id, "operator", "Operator")
    user = _create_user(db, admin.tenant_id, "operator")
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
            scope_id=admin.tenant_id,
        )
    )
    db.commit()

    response = client.delete(f"/api/v1/roles/{role.id}", headers=auth_headers)

    assert response.status_code == 409
    assert response.json()["code"] == "ROLE_IN_USE"
    db.expire_all()
    assert db.get(Role, role.id) is not None


def test_delete_unassigned_role_succeeds(client, db, admin, auth_headers):
    role = _create_role(db, admin.tenant_id, "operator", "Operator")

    response = client.delete(f"/api/v1/roles/{role.id}", headers=auth_headers)

    assert response.status_code == 204
    db.expire_all()
    assert db.get(Role, role.id) is None


def test_delete_tenant_admin_is_rejected(client, db, admin, auth_headers):
    role = _create_role(db, admin.tenant_id, "tenant_admin", "Tenant Admin", ["*"])

    response = client.delete(f"/api/v1/roles/{role.id}", headers=auth_headers)

    assert response.status_code == 400
    assert response.json()["code"] == "ROLE_PROTECTED"
    db.expire_all()
    assert db.get(Role, role.id) is not None
