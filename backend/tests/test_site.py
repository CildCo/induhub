def test_create_site_and_asset_tree(client, admin, auth_headers):
    site = client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "S1", "name": "一号厂区", "timezone": "Asia/Shanghai"},
    )
    assert site.status_code == 201
    site_id = site.json()["id"]

    root = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={"site_id": site_id, "code": "A1", "name": "一车间", "type": "workshop"},
    ).json()
    child = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={
            "site_id": site_id,
            "parent_id": root["id"],
            "code": "A1-1",
            "name": "一号线",
            "type": "line",
        },
    ).json()
    assert child["parent_id"] == root["id"]

    tree = client.get(f"/api/v1/assets/tree?site_id={site_id}", headers=auth_headers)
    assert tree.status_code == 200
    assert tree.json()[0]["children"][0]["code"] == "A1-1"


def test_asset_move_prevents_cycle(client, admin, auth_headers):
    site = client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "S2", "name": "二号厂区", "timezone": "Asia/Shanghai"},
    ).json()
    parent = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={"site_id": site["id"], "code": "P", "name": "父", "type": "workshop"},
    ).json()
    child = client.post(
        "/api/v1/assets",
        headers=auth_headers,
        json={
            "site_id": site["id"],
            "parent_id": parent["id"],
            "code": "C",
            "name": "子",
            "type": "line",
        },
    ).json()
    response = client.put(
        f"/api/v1/assets/{parent['id']}",
        headers=auth_headers,
        json={"parent_id": child["id"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_ASSET_CYCLE"


def test_site_scope_hides_other_sites(client, db, admin, auth_headers):
    from induhub.core.security import create_access_token
    from induhub.modules.iam.models import UserRole

    first = client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "SCOPE-1", "name": "A", "timezone": "Asia/Shanghai"},
    ).json()
    client.post(
        "/api/v1/sites",
        headers=auth_headers,
        json={"code": "SCOPE-2", "name": "B", "timezone": "Asia/Shanghai"},
    )
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "site"
    relation.scope_id = first["id"]
    db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"}
    response = client.get("/api/v1/sites", headers=headers)
    assert [item["code"] for item in response.json()["items"]] == ["SCOPE-1"]


def test_duplicate_site_code_conflicts(client, admin, auth_headers):
    payload = {"code": "DUP-SITE", "name": "重复", "timezone": "Asia/Shanghai"}
    client.post("/api/v1/sites", headers=auth_headers, json=payload)
    response = client.post("/api/v1/sites", headers=auth_headers, json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_SITE_CODE"
