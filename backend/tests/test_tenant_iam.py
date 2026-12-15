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


def _create_other_tenant(db, code="T9", username="t9admin"):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    return create_tenant(
        db,
        TenantCreate(
            code=code,
            name=code,
            admin_username=username,
            admin_password=f"{username}123",
        ),
    )


def _tenant_headers(client, username):
    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_user_list_is_tenant_scoped(client, db, admin, auth_headers):
    _create_other_tenant(db)

    response = client.get("/api/v1/users", headers=auth_headers)

    assert response.status_code == 200
    usernames = [item["username"] for item in response.json()["items"]]
    assert "t9admin" not in usernames


def test_create_user_uses_principal_tenant(client, db, admin, auth_headers):
    response = client.post(
        "/api/v1/users",
        headers=auth_headers,
        json={"username": "scoped", "password": "scoped123"},
    )

    assert response.status_code == 201
    from induhub.modules.iam.models import User

    user = db.query(User).filter_by(username="scoped").one()
    assert user.tenant_id == admin.tenant_id


def test_role_list_is_tenant_scoped(client, db, admin, auth_headers):
    _create_other_tenant(db)

    response = client.get("/api/v1/roles", headers=auth_headers)

    assert response.status_code == 200
    codes = [item["code"] for item in response.json()["items"]]
    assert "tenant_admin" not in codes
    assert "admin" in codes


def test_duplicate_role_code_is_conflict(client, auth_headers):
    payload = {"code": "operator", "name": "Operator", "permissions": []}
    assert client.post("/api/v1/roles", headers=auth_headers, json=payload).status_code == 201

    response = client.post("/api/v1/roles", headers=auth_headers, json=payload)

    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ROLE_CODE"


def test_same_role_code_allowed_in_different_tenant(client, db, auth_headers):
    payload = {"code": "operator", "name": "Operator", "permissions": []}
    assert client.post("/api/v1/roles", headers=auth_headers, json=payload).status_code == 201

    _create_other_tenant(db)
    t9_headers = _tenant_headers(client, "t9admin")
    response = client.post("/api/v1/roles", headers=t9_headers, json=payload)

    assert response.status_code == 201
    from induhub.modules.iam.models import Role

    roles = db.query(Role).filter_by(code="operator").all()
    assert len(roles) == 2


def test_assign_role_rejects_cross_tenant_role(client, db, admin, auth_headers):
    other = _create_other_tenant(db)
    from induhub.modules.iam.models import Role

    other_role = db.query(Role).filter_by(tenant_id=other.id, code="tenant_admin").one()

    response = client.post(
        f"/api/v1/users/{admin.id}/roles",
        headers=auth_headers,
        json={"role_id": other_role.id, "scope_type": "tenant"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_ROLE"


def test_assign_role_rejects_cross_tenant_user(client, db, admin, auth_headers):
    other = _create_other_tenant(db)
    from induhub.modules.iam.models import Role, User

    own_role = db.query(Role).filter_by(tenant_id=admin.tenant_id, code="admin").one()
    other_user = db.query(User).filter_by(tenant_id=other.id).one()

    response = client.post(
        f"/api/v1/users/{other_user.id}/roles",
        headers=auth_headers,
        json={"role_id": own_role.id, "scope_type": "tenant"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_USER"


def test_assign_role_rejects_cross_tenant_site_scope(client, db, admin, auth_headers):
    other = _create_other_tenant(db)
    from induhub.modules.iam.models import Role
    from induhub.modules.site.models import Site

    site = Site(tenant_id=other.id, code="T9S", name="T9 Site")
    db.add(site)
    db.commit()
    own_role = db.query(Role).filter_by(tenant_id=admin.tenant_id, code="admin").one()

    response = client.post(
        f"/api/v1/users/{admin.id}/roles",
        headers=auth_headers,
        json={"role_id": own_role.id, "scope_type": "site", "scope_id": site.id},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_assign_role_tenant_scope_defaults_to_tenant(client, db, admin, auth_headers):
    from induhub.modules.iam.models import Role

    own_role = db.query(Role).filter_by(tenant_id=admin.tenant_id, code="admin").one()

    response = client.post(
        f"/api/v1/users/{admin.id}/roles",
        headers=auth_headers,
        json={"role_id": own_role.id, "scope_type": "tenant"},
    )

    assert response.status_code == 201
    from induhub.modules.iam.models import UserRole

    relation = db.get(UserRole, response.json()["id"])
    assert relation.tenant_id == admin.tenant_id
    assert relation.scope_id == admin.tenant_id


def test_assign_role_accepts_same_tenant_site_scope(client, db, admin, auth_headers):
    from induhub.modules.iam.models import Role
    from induhub.modules.site.models import Site

    site = Site(tenant_id=admin.tenant_id, code="S1", name="Site 1")
    db.add(site)
    db.commit()
    own_role = db.query(Role).filter_by(tenant_id=admin.tenant_id, code="admin").one()

    response = client.post(
        f"/api/v1/users/{admin.id}/roles",
        headers=auth_headers,
        json={"role_id": own_role.id, "scope_type": "site", "scope_id": site.id},
    )

    assert response.status_code == 201


def test_assign_role_accepts_same_tenant_device_group_scope(
    client, db, admin, auth_headers
):
    from induhub.modules.device.group_models import DeviceGroup
    from induhub.modules.iam.models import Role, UserRole

    group = DeviceGroup(tenant_id=admin.tenant_id, code="DG", name="DG")
    db.add(group)
    db.commit()
    own_role = db.query(Role).filter_by(tenant_id=admin.tenant_id, code="admin").one()

    response = client.post(
        f"/api/v1/users/{admin.id}/roles",
        headers=auth_headers,
        json={
            "role_id": own_role.id,
            "scope_type": "device_group",
            "scope_id": group.id,
        },
    )

    assert response.status_code == 201, response.text
    relation = db.get(UserRole, response.json()["id"])
    assert relation.tenant_id == admin.tenant_id
    assert relation.scope_type == "device_group"
    assert relation.scope_id == group.id


def test_assign_role_rejects_cross_tenant_device_group_scope(
    client, db, admin, auth_headers
):
    other = _create_other_tenant(db)
    from induhub.modules.device.group_models import DeviceGroup
    from induhub.modules.iam.models import Role

    foreign_group = DeviceGroup(tenant_id=other.id, code="DGX", name="DGX")
    db.add(foreign_group)
    db.commit()
    own_role = db.query(Role).filter_by(tenant_id=admin.tenant_id, code="admin").one()

    response = client.post(
        f"/api/v1/users/{admin.id}/roles",
        headers=auth_headers,
        json={
            "role_id": own_role.id,
            "scope_type": "device_group",
            "scope_id": foreign_group.id,
        },
    )

    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_group_list_is_tenant_scoped(client, db, admin, auth_headers):
    other = _create_other_tenant(db)
    from induhub.modules.iam.models import UserGroup

    db.add(UserGroup(tenant_id=other.id, name="t9group"))
    db.commit()

    response = client.get("/api/v1/groups", headers=auth_headers)

    assert response.status_code == 200
    names = [item["name"] for item in response.json()["items"]]
    assert "t9group" not in names


def test_create_group_uses_principal_tenant(client, db, admin, auth_headers):
    response = client.post("/api/v1/groups", headers=auth_headers, json={"name": "ops"})

    assert response.status_code == 201
    from induhub.modules.iam.models import UserGroup

    group = db.query(UserGroup).filter_by(name="ops").one()
    assert group.tenant_id == admin.tenant_id


def test_add_group_member_uses_principal_tenant(client, db, admin, auth_headers):
    group = client.post("/api/v1/groups", headers=auth_headers, json={"name": "ops"}).json()

    response = client.post(
        f"/api/v1/groups/{group['id']}/members",
        headers=auth_headers,
        json={"user_id": admin.id},
    )

    assert response.status_code == 201
    from induhub.modules.iam.models import UserGroupMember

    member = db.get(UserGroupMember, response.json()["id"])
    assert member.tenant_id == admin.tenant_id


def test_add_group_member_rejects_invalid_user_id(client, auth_headers):
    group = client.post("/api/v1/groups", headers=auth_headers, json={"name": "ops"}).json()

    for payload in ({}, {"user_id": "not-an-int"}, {"user_id": None}):
        response = client.post(
            f"/api/v1/groups/{group['id']}/members",
            headers=auth_headers,
            json=payload,
        )
        assert response.status_code == 422, (payload, response.text)


def test_add_group_member_rejects_cross_tenant_group(client, db, admin, auth_headers):
    other = _create_other_tenant(db)
    from induhub.modules.iam.models import UserGroup

    group = UserGroup(tenant_id=other.id, name="t9group")
    db.add(group)
    db.commit()

    response = client.post(
        f"/api/v1/groups/{group.id}/members",
        headers=auth_headers,
        json={"user_id": admin.id},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_GROUP"


def test_add_group_member_rejects_cross_tenant_user(client, db, admin, auth_headers):
    other = _create_other_tenant(db)
    from induhub.modules.iam.models import User

    own_group = client.post(
        "/api/v1/groups", headers=auth_headers, json={"name": "ops"}
    ).json()
    other_user = db.query(User).filter_by(tenant_id=other.id).one()

    response = client.post(
        f"/api/v1/groups/{own_group['id']}/members",
        headers=auth_headers,
        json={"user_id": other_user.id},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_USER"


def test_platform_admin_cannot_use_tenant_iam_routes(client, db):
    headers = _platform_headers(db)

    for path in ("/api/v1/users", "/api/v1/roles", "/api/v1/groups"):
        response = client.get(path, headers=headers)
        assert response.status_code == 403
        assert response.json()["code"] == "PERM_DENIED"

    write = client.post(
        "/api/v1/users",
        headers=headers,
        json={"username": "sneaky", "password": "sneaky123"},
    )
    assert write.status_code == 403
    assert write.json()["code"] == "PERM_DENIED"
