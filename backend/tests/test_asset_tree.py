def _site(client, headers, code="S1"):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset_type(client, headers, code):
    response = client.post(
        "/api/v1/asset-types",
        headers=headers,
        json={"code": code, "name": code},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset(client, headers, site_id, code, **extra):
    payload = {"site_id": site_id, "code": code, "name": code}
    payload.update(extra)
    response = client.post("/api/v1/assets", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _product(client, headers, code):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id, asset_id=None):
    payload = {"code": code, "name": code, "product_id": product_id}
    if asset_id is not None:
        payload["asset_id"] = asset_id
    response = client.post("/api/v1/devices", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_asset_create_with_type_id_exposes_type_id(client, auth_headers):
    site = _site(client, auth_headers)
    asset_type = _asset_type(client, auth_headers, "workshop")

    asset = _asset(
        client, auth_headers, site["id"], "A1", type_id=asset_type["id"]
    )
    assert asset["type_id"] == asset_type["id"]
    assert "type" not in asset


def test_asset_create_with_legacy_type_maps_to_asset_type(client, auth_headers):
    site = _site(client, auth_headers)

    asset = _asset(client, auth_headers, site["id"], "A1", type="workshop")
    assert isinstance(asset["type_id"], int)
    assert "type" not in asset

    types = client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]
    by_code = {item["code"]: item["id"] for item in types}
    assert by_code["workshop"] == asset["type_id"]

    # The legacy code on update resolves to the same type.
    updated = client.put(
        f"/api/v1/assets/{asset['id']}",
        headers=auth_headers,
        json={"type": "workshop"},
    )
    assert updated.status_code == 200
    assert updated.json()["type_id"] == asset["type_id"]


def test_asset_update_with_type_id(client, auth_headers):
    site = _site(client, auth_headers)
    first = _asset_type(client, auth_headers, "workshop")
    second = _asset_type(client, auth_headers, "line")
    asset = _asset(client, auth_headers, site["id"], "A1", type_id=first["id"])

    updated = client.put(
        f"/api/v1/assets/{asset['id']}",
        headers=auth_headers,
        json={"type_id": second["id"], "name": "Renamed"},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["type_id"] == second["id"]
    assert body["name"] == "Renamed"


def test_tree_nodes_include_type_id(client, auth_headers):
    site = _site(client, auth_headers)
    workshop = _asset_type(client, auth_headers, "workshop")
    line = _asset_type(client, auth_headers, "line")
    root = _asset(
        client, auth_headers, site["id"], "A1", type_id=workshop["id"]
    )
    child = _asset(
        client,
        auth_headers,
        site["id"],
        "A1-1",
        parent_id=root["id"],
        type_id=line["id"],
    )

    tree = client.get(
        f"/api/v1/assets/tree?site_id={site['id']}", headers=auth_headers
    )
    assert tree.status_code == 200
    nodes = tree.json()
    assert nodes[0]["id"] == root["id"]
    assert nodes[0]["type_id"] == workshop["id"]
    assert nodes[0]["children"][0]["id"] == child["id"]
    assert nodes[0]["children"][0]["type_id"] == line["id"]
    assert "type" not in nodes[0]


def test_asset_move_prevents_cycle(client, auth_headers):
    site = _site(client, auth_headers)
    parent = _asset(client, auth_headers, site["id"], "P", type="workshop")
    child = _asset(
        client,
        auth_headers,
        site["id"],
        "C",
        parent_id=parent["id"],
        type="line",
    )
    response = client.put(
        f"/api/v1/assets/{parent['id']}",
        headers=auth_headers,
        json={"parent_id": child["id"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ASSET_CYCLE"


def test_asset_parent_must_be_in_same_site(client, auth_headers):
    site_a = _site(client, auth_headers, "XS-A")
    site_b = _site(client, auth_headers, "XS-B")
    parent = _asset(client, auth_headers, site_a["id"], "PARENT")

    response = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={
            "site_id": site_b["id"],
            "parent_id": parent["id"],
            "code": "CHILD",
            "name": "x",
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_ASSET_PARENT_SITE"


def test_delete_asset_with_children_conflicts(client, auth_headers):
    site = _site(client, auth_headers)
    parent = _asset(client, auth_headers, site["id"], "P")
    _asset(
        client, auth_headers, site["id"], "C", parent_id=parent["id"]
    )

    response = client.delete(
        f"/api/v1/assets/{parent['id']}", headers=auth_headers
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ASSET_HAS_CHILDREN"


def test_delete_asset_with_devices_conflicts(client, auth_headers):
    site = _site(client, auth_headers)
    asset = _asset(client, auth_headers, site["id"], "A1")
    product = _product(client, auth_headers, "P1")
    _device(client, auth_headers, "D1", product["id"], asset_id=asset["id"])

    response = client.delete(
        f"/api/v1/assets/{asset['id']}", headers=auth_headers
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ASSET_IN_USE"


def test_delete_asset_succeeds_and_removes_from_tree(client, auth_headers):
    site = _site(client, auth_headers)
    keep = _asset(client, auth_headers, site["id"], "KEEP")
    gone = _asset(client, auth_headers, site["id"], "GONE")

    response = client.delete(
        f"/api/v1/assets/{gone['id']}", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json() == {"deleted": True}

    tree = client.get(
        f"/api/v1/assets/tree?site_id={site['id']}", headers=auth_headers
    ).json()
    assert [node["id"] for node in tree] == [keep["id"]]


def test_update_survives_legacy_type_insert_race(
    client, db, auth_headers, monkeypatch
):
    from induhub.modules.asset import service as asset_service

    site = _site(client, auth_headers)
    root = _asset(client, auth_headers, site["id"], "ROOT")
    target = _asset(client, auth_headers, site["id"], "TARGET", type="line")
    pump = _asset_type(client, auth_headers, "pump")

    original = asset_service._find_asset_type_by_code
    calls = {"count": 0}

    def flaky_lookup(session, tenant_id, code):
        # Simulate a concurrent request winning the insert race: the first
        # lookup misses, then the insert hits the unique constraint.
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return original(session, tenant_id, code)

    monkeypatch.setattr(
        asset_service, "_find_asset_type_by_code", flaky_lookup
    )

    response = client.put(
        f"/api/v1/assets/{target['id']}",
        headers=auth_headers,
        json={
            "parent_id": root["id"],
            "name": "Renamed After Race",
            "type": "pump",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Renamed After Race"
    assert body["parent_id"] == root["id"]
    assert body["type_id"] == pump["id"]
    assert calls["count"] >= 2

    # The changes were persisted, not just returned.
    tree = client.get(
        f"/api/v1/assets/tree?site_id={site['id']}", headers=auth_headers
    ).json()
    target_node = next(node for node in tree[0]["children"])
    assert target_node["name"] == "Renamed After Race"
    assert target_node["type_id"] == pump["id"]

    types = client.get("/api/v1/asset-types", headers=auth_headers).json()["items"]
    codes = [item["code"] for item in types]
    assert codes.count("pump") == 1
    assert set(codes) == {"group", "line", "pump"}


def test_cross_tenant_asset_delete_is_forbidden(client, db, auth_headers):
    from induhub.modules.tenant.schemas import TenantCreate
    from induhub.modules.tenant.service import create_tenant

    create_tenant(
        db,
        TenantCreate(
            code="AZ",
            name="AZ",
            admin_username="azadmin",
            admin_password="azadmin123",
        ),
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"username": "azadmin", "password": "azadmin123"},
    ).json()["access_token"]
    other_headers = {"Authorization": f"Bearer {token}"}
    site = _site(client, other_headers, "AZ-SITE")
    asset = _asset(client, other_headers, site["id"], "AZ-ASSET")

    response = client.delete(
        f"/api/v1/assets/{asset['id']}", headers=auth_headers
    )
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"
