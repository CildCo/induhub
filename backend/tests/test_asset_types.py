def _site(client, headers, code="S1"):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset_type(client, headers, code, name=None):
    response = client.post(
        "/api/v1/asset-types",
        headers=headers,
        json={"code": code, "name": name or code},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset(client, headers, site_id, code, **extra):
    payload = {"site_id": site_id, "code": code, "name": code}
    payload.update(extra)
    response = client.post("/api/v1/assets", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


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


def test_asset_type_crud(client, auth_headers):
    listed = client.get("/api/v1/asset-types", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()["items"] == []

    created = _asset_type(client, auth_headers, "pump", "Pump")
    assert created["code"] == "pump"
    assert created["name"] == "Pump"
    assert isinstance(created["id"], int)

    listed = client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]
    assert [item["id"] for item in listed] == [created["id"]]

    updated = client.put(
        f"/api/v1/asset-types/{created['id']}",
        headers=auth_headers,
        json={"code": "pump-v2", "name": "Pump V2"},
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "id": created["id"],
        "code": "pump-v2",
        "name": "Pump V2",
    }

    deleted = client.delete(
        f"/api/v1/asset-types/{created['id']}", headers=auth_headers
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}
    assert (
        client.get("/api/v1/asset-types", headers=auth_headers).json()["items"] == []
    )


def test_asset_type_unknown_id_is_not_found(client, auth_headers):
    response = client.put(
        "/api/v1/asset-types/999999",
        headers=auth_headers,
        json={"code": "ghost", "name": "Ghost"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_ASSET_TYPE"
    deleted = client.delete("/api/v1/asset-types/999999", headers=auth_headers)
    assert deleted.status_code == 404


def test_duplicate_asset_type_code_conflicts(client, auth_headers):
    _asset_type(client, auth_headers, "pump")
    response = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "pump", "name": "Other"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ASSET_TYPE_CODE"


def test_duplicate_asset_type_code_on_update_conflicts(client, auth_headers):
    first = _asset_type(client, auth_headers, "pump")
    _asset_type(client, auth_headers, "valve")
    response = client.put(
        f"/api/v1/asset-types/{first['id']}",
        headers=auth_headers,
        json={"code": "valve", "name": "Valve"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ASSET_TYPE_CODE"


def test_delete_asset_type_in_use_conflicts(client, auth_headers):
    site = _site(client, auth_headers)
    asset_type = _asset_type(client, auth_headers, "pump")
    asset = _asset(client, auth_headers, site["id"], "A1", type_id=asset_type["id"])
    assert asset["type_id"] == asset_type["id"]

    response = client.delete(
        f"/api/v1/asset-types/{asset_type['id']}", headers=auth_headers
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ASSET_TYPE_IN_USE"
    listed = client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]
    assert [item["code"] for item in listed] == ["pump"]


def test_asset_types_are_tenant_scoped(client, db, admin, auth_headers):
    token = _tenant_admin(client, db, "AT", "atadmin")
    other_headers = {"Authorization": f"Bearer {token}"}

    owned = _asset_type(client, auth_headers, "pump")
    foreign = _asset_type(client, other_headers, "pump")

    assert owned["id"] != foreign["id"]
    assert [
        item["id"]
        for item in client.get("/api/v1/asset-types", headers=auth_headers).json()[
            "items"
        ]
    ] == [owned["id"]]
    assert [
        item["id"]
        for item in client.get(
            "/api/v1/asset-types", headers=other_headers
        ).json()["items"]
    ] == [foreign["id"]]

    denied = client.put(
        f"/api/v1/asset-types/{foreign['id']}",
        headers=auth_headers,
        json={"code": "pump", "name": "Hijack"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"
    denied = client.delete(
        f"/api/v1/asset-types/{foreign['id']}", headers=auth_headers
    )
    assert denied.status_code == 403


def test_asset_with_foreign_tenant_type_is_rejected(client, db, auth_headers):
    token = _tenant_admin(client, db, "AU", "auadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    foreign = _asset_type(client, other_headers, "foreign")
    site = _site(client, auth_headers, "S-FOREIGN")

    response = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={
            "site_id": site["id"],
            "code": "A-FOREIGN",
            "name": "x",
            "type_id": foreign["id"],
        },
    )
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_asset_type_id_not_found(client, auth_headers):
    site = _site(client, auth_headers)
    response = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={"site_id": site["id"], "code": "A1", "name": "x", "type_id": 999999},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_ASSET_TYPE"


def test_legacy_asset_type_is_found_or_created(client, auth_headers):
    site = _site(client, auth_headers)

    first = _asset(client, auth_headers, site["id"], "A1", type="pump")
    assert isinstance(first["type_id"], int)

    types = client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]
    assert [item["code"] for item in types] == ["pump"]
    assert types[0]["id"] == first["type_id"]

    # The same legacy code must reuse the existing asset type row.
    second = _asset(client, auth_headers, site["id"], "A2", type="pump")
    assert second["type_id"] == first["type_id"]

    # Explicit type_id creation is unaffected by the legacy default.
    third = _asset(client, auth_headers, site["id"], "A3", type_id=types[0]["id"])
    assert third["type_id"] == types[0]["id"]
    assert len(client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]) == 1


def test_asset_type_code_is_normalized_and_validated(client, auth_headers):
    created = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "  pump  ", "name": "Pump"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["code"] == "pump"

    blank = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "   ", "name": "Blank"},
    )
    assert blank.status_code == 422
    assert blank.json()["code"] == "VALID_BAD_INPUT"

    overlong = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "x" * 65, "name": "Long"},
    )
    assert overlong.status_code == 422
    assert overlong.json()["code"] == "VALID_BAD_INPUT"

    listed = client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]
    assert [item["code"] for item in listed] == ["pump"]


def test_asset_type_name_is_validated_and_trimmed(client, auth_headers):
    blank = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "pump", "name": "   "},
    )
    assert blank.status_code == 422, blank.text
    assert blank.json()["code"] == "VALID_BAD_INPUT"

    overlong = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "pump", "name": "n" * 129},
    )
    assert overlong.status_code == 422, overlong.text
    assert overlong.json()["code"] == "VALID_BAD_INPUT"

    extra = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "pump", "name": "Pump", "id": 1},
    )
    assert extra.status_code == 422, extra.text

    created = client.post(
        "/api/v1/asset-types",
        headers=auth_headers,
        json={"code": "pump", "name": "  Pump  "},
    )
    assert created.status_code == 201, created.text
    assert created.json()["name"] == "Pump"


def test_legacy_asset_type_input_is_bounded(client, auth_headers):
    site = _site(client, auth_headers, "S-LEGACY-LONG")

    overlong_create = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={
            "site_id": site["id"],
            "code": "A1",
            "name": "A1",
            "type": "x" * 65,
        },
    )
    assert overlong_create.status_code == 422, overlong_create.text
    assert overlong_create.json()["code"] == "VALID_BAD_INPUT"

    asset = _asset(client, auth_headers, site["id"], "A2")
    overlong_update = client.put(
        f"/api/v1/assets/{asset['id']}",
        headers=auth_headers,
        json={"type": "y" * 65},
    )
    assert overlong_update.status_code == 422, overlong_update.text
    assert overlong_update.json()["code"] == "VALID_BAD_INPUT"


def test_legacy_type_reuses_type_created_via_api(client, auth_headers):
    site = _site(client, auth_headers, "S-REUSE")
    pump = _asset_type(client, auth_headers, "pump", "Pump Display")

    asset = _asset(client, auth_headers, site["id"], "A1", type="pump")
    assert asset["type_id"] == pump["id"]

    listed = client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]
    assert len(listed) == 1
    assert listed[0]["id"] == pump["id"]
    assert listed[0]["name"] == "Pump Display"


def test_asset_update_with_foreign_tenant_type_is_rejected(client, db, auth_headers):
    token = _tenant_admin(client, db, "AV", "avadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    foreign = _asset_type(client, other_headers, "foreign")
    site = _site(client, auth_headers, "S-UPD-FOREIGN")
    asset = _asset(client, auth_headers, site["id"], "A1")

    response = client.put(
        f"/api/v1/assets/{asset['id']}",
        headers=auth_headers,
        json={"type_id": foreign["id"]},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_asset_type_requires_site_permission(client, db, admin, auth_headers):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import Role

    role = db.query(Role).filter_by(code="admin").one()
    role.permissions = ["site.asset.read"]
    db.commit()
    headers = {
        "Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"
    }
    assert client.get("/api/v1/asset-types", headers=headers).status_code == 200
    denied = client.post(
        "/api/v1/asset-types",
        headers=headers,
        json={"code": "pump", "name": "Pump"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"
