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


def _product(client, headers, code="TP", auto_activate=True):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "code": code,
            "name": code,
            "auto_activate": auto_activate,
            "thing_model": {"properties": []},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _site(client, headers, code="TS"):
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


def _group(client, headers, code="TG"):
    response = client.post(
        "/api/v1/device-groups", headers=headers, json={"code": code, "name": code}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _add_tag(client, headers, device_id, key, value):
    response = client.post(
        f"/api/v1/devices/{device_id}/tags",
        headers=headers,
        json={"key": key, "value": value},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _set_scope(db, admin, scope_type, scope_id):
    from induhub.modules.iam.models import UserRole

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


def test_device_tag_crud(client, auth_headers):
    product = _product(client, auth_headers)
    device = _device(client, auth_headers, "TAG-D", product["id"])

    listed = client.get(f"/api/v1/devices/{device['id']}/tags", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()["items"] == []

    created = _add_tag(client, auth_headers, device["id"], "line", "A1")
    assert created["key"] == "line"
    assert created["value"] == "A1"
    assert created["created_at"]

    listed = client.get(
        f"/api/v1/devices/{device['id']}/tags", headers=auth_headers
    ).json()["items"]
    assert [(item["key"], item["value"]) for item in listed] == [("line", "A1")]

    updated = client.put(
        f"/api/v1/devices/{device['id']}/tags/line",
        headers=auth_headers,
        json={"key": "line", "value": "B2"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["value"] == "B2"

    deleted = client.delete(
        f"/api/v1/devices/{device['id']}/tags/line", headers=auth_headers
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}
    assert (
        client.get(
            f"/api/v1/devices/{device['id']}/tags", headers=auth_headers
        ).json()["items"]
        == []
    )

    missing = client.delete(
        f"/api/v1/devices/{device['id']}/tags/line", headers=auth_headers
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND_DEVICE_TAG"


def test_device_tag_put_upserts(client, auth_headers):
    product = _product(client, auth_headers)
    device = _device(client, auth_headers, "TAG-UP", product["id"])

    created = client.put(
        f"/api/v1/devices/{device['id']}/tags/site",
        headers=auth_headers,
        json={"key": "site", "value": "north"},
    )
    assert created.status_code == 200, created.text
    assert created.json()["value"] == "north"

    updated = client.put(
        f"/api/v1/devices/{device['id']}/tags/site",
        headers=auth_headers,
        json={"key": "site", "value": "south"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["value"] == "south"

    listed = client.get(
        f"/api/v1/devices/{device['id']}/tags", headers=auth_headers
    ).json()["items"]
    assert [(item["key"], item["value"]) for item in listed] == [("site", "south")]


def test_device_tag_put_race_fallback_commit_failure_is_conflict(
    client, db, auth_headers, monkeypatch
):
    from sqlalchemy.exc import IntegrityError

    product = _product(client, auth_headers, "TAG-RACE-C")
    device = _device(client, auth_headers, "TAG-RACE-C-D", product["id"])
    _add_tag(client, auth_headers, device["id"], "site", "north")

    def fail_commit():
        raise IntegrityError("update", {}, Exception("simulated race"))

    # The initial lookup hits the row, so its commit failing enters the race
    # fallback; the fallback commit failing again must map to 409, not 500.
    monkeypatch.setattr(db, "commit", fail_commit)
    response = client.put(
        f"/api/v1/devices/{device['id']}/tags/site",
        headers=auth_headers,
        json={"key": "site", "value": "south"},
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "CONFLICT_DEVICE_TAG_KEY"


def test_device_tag_put_refresh_failure_is_not_found(
    client, db, auth_headers, monkeypatch
):
    from sqlalchemy.exc import SQLAlchemyError

    product = _product(client, auth_headers, "TAG-RACE-R")
    device = _device(client, auth_headers, "TAG-RACE-R-D", product["id"])
    _add_tag(client, auth_headers, device["id"], "site", "north")

    def fail_refresh(obj):
        raise SQLAlchemyError("simulated refresh failure")

    monkeypatch.setattr(db, "refresh", fail_refresh)
    response = client.put(
        f"/api/v1/devices/{device['id']}/tags/site",
        headers=auth_headers,
        json={"key": "site", "value": "south"},
    )
    assert response.status_code == 404, response.text
    assert response.json()["code"] == "NOT_FOUND_DEVICE_TAG"


def test_device_tag_put_key_mismatch_is_rejected(client, auth_headers):
    product = _product(client, auth_headers)
    device = _device(client, auth_headers, "TAG-MM", product["id"])
    response = client.put(
        f"/api/v1/devices/{device['id']}/tags/line",
        headers=auth_headers,
        json={"key": "other", "value": "x"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"


def test_device_tag_duplicate_key_conflicts(client, auth_headers):
    product = _product(client, auth_headers)
    device = _device(client, auth_headers, "TAG-DUP", product["id"])
    _add_tag(client, auth_headers, device["id"], "line", "A1")

    response = client.post(
        f"/api/v1/devices/{device['id']}/tags",
        headers=auth_headers,
        json={"key": "line", "value": "A2"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DEVICE_TAG_KEY"


def test_device_tag_validation(client, auth_headers):
    product = _product(client, auth_headers)
    device = _device(client, auth_headers, "TAG-VAL", product["id"])

    invalid_keys = ["1line", "bad key", "x" * 65, ""]
    for key in invalid_keys:
        response = client.post(
            f"/api/v1/devices/{device['id']}/tags",
            headers=auth_headers,
            json={"key": key, "value": "v"},
        )
        assert response.status_code == 422, (key, response.text)
        assert response.json()["code"] == "VALID_BAD_INPUT"

    for value in ["", "v" * 257]:
        response = client.post(
            f"/api/v1/devices/{device['id']}/tags",
            headers=auth_headers,
            json={"key": "line", "value": value},
        )
        assert response.status_code == 422, (value, response.text)

    invalid_path = client.put(
        f"/api/v1/devices/{device['id']}/tags/1bad",
        headers=auth_headers,
        json={"key": "1bad", "value": "v"},
    )
    assert invalid_path.status_code == 422


def test_device_tag_tenant_isolation(client, db, auth_headers):
    token = _tenant_admin(client, db, "TT", "ttadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    other_product = _product(client, other_headers, "TT-P")
    foreign = _device(client, other_headers, "TT-D", other_product["id"])
    _add_tag(client, other_headers, foreign["id"], "line", "foreign")

    denied = client.get(f"/api/v1/devices/{foreign['id']}/tags", headers=auth_headers)
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"

    denied = client.post(
        f"/api/v1/devices/{foreign['id']}/tags",
        headers=auth_headers,
        json={"key": "line", "value": "hijack"},
    )
    assert denied.status_code == 403

    denied = client.put(
        f"/api/v1/devices/{foreign['id']}/tags/line",
        headers=auth_headers,
        json={"key": "line", "value": "hijack"},
    )
    assert denied.status_code == 403

    denied = client.delete(
        f"/api/v1/devices/{foreign['id']}/tags/line", headers=auth_headers
    )
    assert denied.status_code == 403


def test_device_tag_scope_is_enforced(client, db, admin, auth_headers):
    site_a = _site(client, auth_headers, "TS-A")
    site_b = _site(client, auth_headers, "TS-B")
    product = _product(client, auth_headers, "TS-P")
    inside = _device(client, auth_headers, "TS-IN", product["id"], site_id=site_a["id"])
    outside = _device(
        client, auth_headers, "TS-OUT", product["id"], site_id=site_b["id"]
    )

    _set_scope(db, admin, "site", site_a["id"])

    allowed = _add_tag(client, auth_headers, inside["id"], "line", "A")
    assert allowed["key"] == "line"

    denied = client.post(
        f"/api/v1/devices/{outside['id']}/tags",
        headers=auth_headers,
        json={"key": "line", "value": "B"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"

    assert (
        client.get(
            f"/api/v1/devices/{outside['id']}/tags", headers=auth_headers
        ).status_code
        == 403
    )


def test_device_list_tag_filters(client, auth_headers):
    product = _product(client, auth_headers, "TF-P")
    line_a = _device(client, auth_headers, "TF-A", product["id"])
    line_b = _device(client, auth_headers, "TF-B", product["id"])
    line_c = _device(client, auth_headers, "TF-C", product["id"])
    _add_tag(client, auth_headers, line_a["id"], "line", "A1")
    _add_tag(client, auth_headers, line_b["id"], "line", "A1")
    _add_tag(client, auth_headers, line_b["id"], "stage", "beta")
    _add_tag(client, auth_headers, line_c["id"], "line", "C3")

    by_key = client.get("/api/v1/devices?tag_key=line", headers=auth_headers)
    assert by_key.status_code == 200
    assert [item["id"] for item in by_key.json()["items"]] == [
        line_a["id"],
        line_b["id"],
        line_c["id"],
    ]

    by_key_value = client.get(
        "/api/v1/devices?tag_key=line&tag_value=A1", headers=auth_headers
    )
    assert [item["id"] for item in by_key_value.json()["items"]] == [
        line_a["id"],
        line_b["id"],
    ]

    # A value alone matches the key regardless of which key carries it.
    by_value = client.get("/api/v1/devices?tag_value=beta", headers=auth_headers)
    assert [item["id"] for item in by_value.json()["items"]] == [line_b["id"]]

    empty = client.get(
        "/api/v1/devices?tag_key=missing&tag_value=x", headers=auth_headers
    )
    assert empty.json()["items"] == []

    group = _group(client, auth_headers, "TF-G")
    client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": line_a["id"]},
    )
    combined = client.get(
        f"/api/v1/devices?tag_key=line&group_id={group['id']}", headers=auth_headers
    )
    assert [item["id"] for item in combined.json()["items"]] == [line_a["id"]]


def test_device_list_tag_filters_preserve_scope(client, db, admin, auth_headers):
    site_a = _site(client, auth_headers, "TFS-A")
    site_b = _site(client, auth_headers, "TFS-B")
    product = _product(client, auth_headers, "TFS-P")
    inside = _device(
        client, auth_headers, "TFS-IN", product["id"], site_id=site_a["id"]
    )
    outside = _device(
        client, auth_headers, "TFS-OUT", product["id"], site_id=site_b["id"]
    )
    _add_tag(client, auth_headers, inside["id"], "line", "A1")
    _add_tag(client, auth_headers, outside["id"], "line", "A1")

    _set_scope(db, admin, "site", site_a["id"])

    filtered = client.get(
        "/api/v1/devices?tag_key=line&tag_value=A1", headers=auth_headers
    )
    assert [item["id"] for item in filtered.json()["items"]] == [inside["id"]]


def test_delete_pre_registered_device_with_tags_and_group(client, db, auth_headers):
    from induhub.modules.device.group_models import DeviceGroupMember
    from induhub.modules.device.models import Device
    from induhub.modules.device.tag_models import DeviceTag

    product = _product(client, auth_headers, "TDEL", auto_activate=False)
    device = _device(client, auth_headers, "TDEL-D", product["id"])
    group = _group(client, auth_headers, "TDEL-G")
    client.post(
        f"/api/v1/device-groups/{group['id']}/members",
        headers=auth_headers,
        json={"device_id": device["id"]},
    )
    _add_tag(client, auth_headers, device["id"], "line", "A1")
    assert db.query(DeviceGroupMember).filter_by(device_id=device["id"]).count() == 1
    assert db.query(DeviceTag).filter_by(device_id=device["id"]).count() == 1

    response = client.delete(
        f"/api/v1/devices/{device['id']}", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": True}

    assert db.get(Device, device["id"]) is None
    assert db.query(DeviceGroupMember).filter_by(device_id=device["id"]).count() == 0
    assert db.query(DeviceTag).filter_by(device_id=device["id"]).count() == 0


def test_device_tag_requires_tag_permissions(client, db, admin, auth_headers):
    from induhub.modules.iam.models import Role

    product = _product(client, auth_headers, "TPERM")
    device = _device(client, auth_headers, "TPERM-D", product["id"])

    role = db.query(Role).filter_by(code="admin").one()
    role.permissions = ["device.tag.read"]
    db.commit()

    assert (
        client.get(
            f"/api/v1/devices/{device['id']}/tags", headers=auth_headers
        ).status_code
        == 200
    )
    denied = client.post(
        f"/api/v1/devices/{device['id']}/tags",
        headers=auth_headers,
        json={"key": "line", "value": "A1"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"
