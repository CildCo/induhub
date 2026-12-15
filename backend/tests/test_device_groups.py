def _tenant_admin(client, db, code, username):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    create_tenant(
        db,
        TenantCreate(
            code=code,
            name=code,
            admin_username=username,
            admin_password=f"{username}123",
        ),
    )
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    ).json()["access_token"]


def _product(client, headers, code="P1"):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _site(client, headers, code="S1"):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id, site_id=None):
    payload = {"code": code, "name": code, "product_id": product_id}
    if site_id is not None:
        payload["site_id"] = site_id
    response = client.post("/api/v1/devices", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _group(client, headers, code="G1", name=None, description=None):
    payload = {"code": code, "name": name or code}
    if description is not None:
        payload["description"] = description
    response = client.post("/api/v1/device-groups", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _set_scope(db, admin, scope_type, scope_id):
    from induhub.modules.iam.models import UserRole

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


def test_device_group_crud(client, auth_headers):
    listed = client.get("/api/v1/device-groups", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()["items"] == []

    created = _group(client, auth_headers, "LINE-A", "A Line", "first line")
    assert created["code"] == "LINE-A"
    assert created["name"] == "A Line"
    assert created["description"] == "first line"
    assert isinstance(created["id"], int)
    assert created["created_at"]

    listed = client.get("/api/v1/device-groups", headers=auth_headers).json()["items"]
    assert [item["id"] for item in listed] == [created["id"]]

    updated = client.put(
        f"/api/v1/device-groups/{created['id']}",
        headers=auth_headers,
        json={"code": "LINE-B", "name": "B Line", "description": None},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["code"] == "LINE-B"
    assert body["name"] == "B Line"
    assert body["description"] is None
    assert body["id"] == created["id"]

    deleted = client.delete(
        f"/api/v1/device-groups/{created['id']}", headers=auth_headers
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}
    assert (
        client.get("/api/v1/device-groups", headers=auth_headers).json()["items"] == []
    )


def test_device_group_unknown_id_is_not_found(client, auth_headers):
    response = client.put(
        "/api/v1/device-groups/999999",
        headers=auth_headers,
        json={"name": "Ghost"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_DEVICE_GROUP"

    deleted = client.delete("/api/v1/device-groups/999999", headers=auth_headers)
    assert deleted.status_code == 404
    assert deleted.json()["code"] == "NOT_FOUND_DEVICE_GROUP"


def test_duplicate_device_group_code_conflicts(client, auth_headers):
    _group(client, auth_headers, "DUP")
    response = client.post(
        "/api/v1/device-groups",
        headers=auth_headers,
        json={"code": "DUP", "name": "Again"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_GROUP_CODE"


def test_duplicate_device_group_code_on_update_conflicts(client, auth_headers):
    first = _group(client, auth_headers, "FIRST")
    _group(client, auth_headers, "SECOND")
    response = client.put(
        f"/api/v1/device-groups/{first['id']}",
        headers=auth_headers,
        json={"code": "SECOND"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_GROUP_CODE"


def test_device_group_validation(client, auth_headers):
    blank = client.post(
        "/api/v1/device-groups",
        headers=auth_headers,
        json={"code": "   ", "name": "Blank"},
    )
    assert blank.status_code == 422

    overlong = client.post(
        "/api/v1/device-groups",
        headers=auth_headers,
        json={"code": "x" * 65, "name": "Long"},
    )
    assert overlong.status_code == 422


def test_device_group_tenant_isolation(client, db, auth_headers):
    token = _tenant_admin(client, db, "GT", "gtadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    foreign = _group(client, other_headers, "FOREIGN")

    listed = client.get("/api/v1/device-groups", headers=auth_headers).json()["items"]
    assert all(item["id"] != foreign["id"] for item in listed)

    denied = client.put(
        f"/api/v1/device-groups/{foreign['id']}",
        headers=auth_headers,
        json={"name": "Hijack"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"

    denied = client.delete(
        f"/api/v1/device-groups/{foreign['id']}", headers=auth_headers
    )
    assert denied.status_code == 403

    denied = client.get(
        f"/api/v1/device-groups/{foreign['id']}/members", headers=auth_headers
    )
    assert denied.status_code == 403

    denied = client.post(
        f"/api/v1/device-groups/{foreign['id']}/members",
        headers=auth_headers,
        json={"device_id": 1},
    )
    assert denied.status_code == 403


def test_member_add_list_and_remove(client, auth_headers):
    product = _product(client, auth_headers)
    device = _device(client, auth_headers, "D1", product["id"])
    group = _group(client, auth_headers, "MEMBERS")

    added = client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": device["id"]},
    )
    assert added.status_code == 201, added.text
    assert added.json()["device_id"] == device["id"]

    members = client.get(
        f"/api/v1/device-groups/{group['id']}/members", headers=auth_headers
    )
    assert members.status_code == 200
    assert [item["id"] for item in members.json()["items"]] == [device["id"]]

    duplicate = client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": device["id"]},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "CONFLICT_DEVICE_GROUP_MEMBER"

    removed = client.delete(
        f"/api/v1/device-groups/{group['id']}/members/{device['id']}",
        headers=auth_headers,
    )
    assert removed.status_code == 200
    assert removed.json() == {"removed": True}
    assert (
        client.get(
            f"/api/v1/device-groups/{group['id']}/members", headers=auth_headers
        ).json()["items"]
        == []
    )

    missing = client.delete(
        f"/api/v1/device-groups/{group['id']}/members/{device['id']}",
        headers=auth_headers,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND_DEVICE_GROUP_MEMBER"


def test_member_add_cross_tenant_device_is_denied(client, db, auth_headers):
    token = _tenant_admin(client, db, "GX", "gxadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    foreign_product = _product(client, other_headers, "GP")
    foreign_device = _device(client, other_headers, "GD", foreign_product["id"])
    group = _group(client, auth_headers, "OWN")

    response = client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": foreign_device["id"]},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_member_add_out_of_scope_device_is_denied(client, db, admin, auth_headers):
    site_a = _site(client, auth_headers, "GS-A")
    site_b = _site(client, auth_headers, "GS-B")
    product = _product(client, auth_headers, "GS-P")
    inside = _device(client, auth_headers, "GS-IN", product["id"], site_id=site_a["id"])
    outside = _device(
        client, auth_headers, "GS-OUT", product["id"], site_id=site_b["id"]
    )
    group = _group(client, auth_headers, "SCOPED")

    _set_scope(db, admin, "site", site_a["id"])

    denied = client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": outside["id"]},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"

    allowed = client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": inside["id"]},
    )
    assert allowed.status_code == 201, allowed.text

    # Member listing preserves device scope.
    members = client.get(
        f"/api/v1/device-groups/{group['id']}/members", headers=auth_headers
    ).json()["items"]
    assert [item["id"] for item in members] == [inside["id"]]


def test_group_delete_removes_members(client, db, auth_headers):
    from induhub.modules.device.group_models import DeviceGroupMember

    product = _product(client, auth_headers)
    device = _device(client, auth_headers, "DEL-D", product["id"])
    group = _group(client, auth_headers, "DEL-G")
    client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": device["id"]},
    )
    assert db.query(DeviceGroupMember).filter_by(group_id=group["id"]).count() == 1

    response = client.delete(
        f"/api/v1/device-groups/{group['id']}", headers=auth_headers
    )
    assert response.status_code == 200
    assert db.query(DeviceGroupMember).filter_by(group_id=group["id"]).count() == 0


def test_device_list_filters_by_group(client, auth_headers):
    product = _product(client, auth_headers, "FLT-P")
    device_a = _device(client, auth_headers, "FLT-A", product["id"])
    _device(client, auth_headers, "FLT-B", product["id"])
    group = _group(client, auth_headers, "FLT-G")
    client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": device_a["id"]},
    )

    filtered = client.get(
        f"/api/v1/devices?group_id={group['id']}", headers=auth_headers
    )
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["items"]] == [device_a["id"]]

    empty_group = _group(client, auth_headers, "FLT-EMPTY")
    empty = client.get(
        f"/api/v1/devices?group_id={empty_group['id']}", headers=auth_headers
    )
    assert empty.status_code == 200
    assert empty.json()["items"] == []


def test_device_list_group_filter_is_tenant_and_scope_safe(
    client, db, admin, auth_headers
):
    token = _tenant_admin(client, db, "GF", "gfadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    foreign = _group(client, other_headers, "GF-FOREIGN")

    denied = client.get(
        f"/api/v1/devices?group_id={foreign['id']}", headers=auth_headers
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"

    missing = client.get("/api/v1/devices?group_id=999999", headers=auth_headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND_DEVICE_GROUP"

    site_a = _site(client, auth_headers, "GF-A")
    site_b = _site(client, auth_headers, "GF-B")
    product = _product(client, auth_headers, "GF-P")
    inside = _device(
        client, auth_headers, "GF-IN", product["id"], site_id=site_a["id"]
    )
    outside = _device(
        client, auth_headers, "GF-OUT", product["id"], site_id=site_b["id"]
    )
    group = _group(client, auth_headers, "GF-G")
    for device in (inside, outside):
        client.post(
            f"/api/v1/device-groups/{group['id']}/members",
            headers=auth_headers,
            json={"device_id": device["id"]},
        )
    _set_scope(db, admin, "site", site_a["id"])

    filtered = client.get(
        f"/api/v1/devices?group_id={group['id']}", headers=auth_headers
    )
    assert [item["id"] for item in filtered.json()["items"]] == [inside["id"]]


def test_device_group_requires_group_permissions(client, db, admin, auth_headers):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import Role

    role = db.query(Role).filter_by(code="admin").one()
    role.permissions = ["device.group.read"]
    db.commit()
    headers = {
        "Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"
    }

    assert client.get("/api/v1/device-groups", headers=headers).status_code == 200
    denied = client.post(
        "/api/v1/device-groups",
        headers=headers,
        json={"code": "DENIED", "name": "Denied"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"


def test_group_list_hides_groups_without_visible_devices(
    client, db, admin, auth_headers
):
    product = _product(client, auth_headers)
    site_a = _site(client, auth_headers, "SCOPE-A")
    site_b = _site(client, auth_headers, "SCOPE-B")
    device_a = _device(
        client, auth_headers, "SCOPE-D-A", product["id"], site_a["id"]
    )
    device_b = _device(
        client, auth_headers, "SCOPE-D-B", product["id"], site_b["id"]
    )
    group_a = _group(client, auth_headers, "SCOPE-G-A")
    group_b = _group(client, auth_headers, "SCOPE-G-B")
    for group, device in ((group_a, device_a), (group_b, device_b)):
        added = client.post(
            f"/api/v1/device-groups/{group['id']}/members",
            headers=auth_headers,
            json={"device_id": device["id"]},
        )
        assert added.status_code == 201, added.text

    _set_scope(db, admin, "site", site_a["id"])
    listed = client.get("/api/v1/device-groups", headers=auth_headers)

    assert listed.status_code == 200
    assert [item["code"] for item in listed.json()["items"]] == ["SCOPE-G-A"]
