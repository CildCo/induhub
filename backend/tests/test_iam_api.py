def test_admin_creates_user_and_assigns_role(client, db, admin, auth_headers):
    from induhub.modules.site.models import Site

    site = Site(tenant_id=admin.tenant_id, code="S1", name="Site 1")
    db.add(site)
    db.commit()
    role = client.get("/api/v1/roles", headers=auth_headers).json()["items"][0]
    response = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={
            "username": "operator",
            "password": "operator123",
            "email": "operator@example.com",
        },
    )
    assert response.status_code == 201
    user_id = response.json()["id"]

    assigned = client.post(
        f"/api/v1/users/{user_id}/roles",
        headers=auth_headers,
        json={"role_id": role["id"], "scope_type": "site", "scope_id": site.id},
    )
    assert assigned.status_code == 201


def test_duplicate_username_is_conflict(client, admin, auth_headers):
    payload = {"username": "admin", "password": "another123"}
    response = client.post("/api/v1/users", headers=auth_headers, json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_USERNAME"


def test_user_without_permission_cannot_list_users(client, db, admin):
    from induhub.core.security import create_access_token, hash_password
    from induhub.modules.iam.models import Role, User, UserRole
    from induhub.modules.tenant.models import Tenant

    tenant = db.query(Tenant).first()
    role = Role(
        tenant_id=tenant.id,
        code="viewer",
        name="Viewer",
        permissions=["device.device.read"],
    )
    user = User(
        tenant_id=tenant.id,
        username="viewer",
        password_hash=hash_password("viewer123"),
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
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.tenant_id)}"}
    response = client.get("/api/v1/users", headers=headers)
    assert response.status_code == 403
