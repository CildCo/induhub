PRODUCTS = "/api/v1/products"
VERSIONS = "/api/v1/products/{product_id}/model-versions"


def _product(client, headers, code="CRUD", **extra):
    payload = {
        "code": code,
        "name": "产品",
        "thing_model": {"properties": []},
        **extra,
    }
    response = client.post(PRODUCTS, headers=headers, json=payload)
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


def test_create_product_defaults_profile_and_auto_activate(client, auth_headers):
    product = _product(client, auth_headers)

    assert product["profile"] == {}
    assert product["auto_activate"] is True
    assert product["current_model_version_id"] is not None
    assert product["thing_model"]["schemaVersion"] == 2


def test_create_product_accepts_profile_and_auto_activate(client, auth_headers):
    product = _product(
        client,
        auth_headers,
        code="CRUD-CREATE",
        profile={"protocol": "mqtt"},
        auto_activate=False,
    )

    assert product["profile"] == {"protocol": "mqtt"}
    assert product["auto_activate"] is False


def test_update_product_profile_and_auto_activate(client, auth_headers):
    product = _product(client, auth_headers, code="PROFILE")

    response = client.put(
        f"{PRODUCTS}/{product['id']}",
        headers=auth_headers,
        json={"profile": {"protocol": "mqtt"}, "auto_activate": False},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["auto_activate"] is False
    assert body["profile"]["protocol"] == "mqtt"
    # Updating metadata does not disturb the model snapshot or pointers.
    assert body["thing_model"] == product["thing_model"]
    assert body["current_model_version_id"] == product["current_model_version_id"]


def test_update_product_name_and_category(client, auth_headers):
    product = _product(client, auth_headers, code="IMMUTABLE", category="old")

    response = client.put(
        f"{PRODUCTS}/{product['id']}",
        headers=auth_headers,
        json={"name": "新名称", "category": "sensor"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == "IMMUTABLE"
    assert body["name"] == "新名称"
    assert body["category"] == "sensor"


def test_update_product_rejects_immutable_or_unknown_fields(client, auth_headers):
    product = _product(client, auth_headers, code="IMM-EXTRA")

    for payload in (
        {"code": "CHANGED"},
        {"thing_model": {"properties": []}},
    ):
        response = client.put(
            f"{PRODUCTS}/{product['id']}",
            headers=auth_headers,
            json=payload,
        )
        assert response.status_code == 422
        assert response.json()["code"] == "VALID_BAD_INPUT"

    fetched = client.get(f"{PRODUCTS}/{product['id']}", headers=auth_headers)
    assert fetched.json()["code"] == "IMM-EXTRA"


def test_update_product_category_null_clears_and_omission_preserves(
    client, auth_headers
):
    product = _product(client, auth_headers, code="CATNULL", category="sensor")

    renamed = client.put(
        f"{PRODUCTS}/{product['id']}",
        headers=auth_headers,
        json={"name": "renamed"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["category"] == "sensor"

    cleared = client.put(
        f"{PRODUCTS}/{product['id']}",
        headers=auth_headers,
        json={"category": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["category"] is None

    fetched = client.get(f"{PRODUCTS}/{product['id']}", headers=auth_headers)
    assert fetched.json()["category"] is None


def test_update_missing_product_returns_404(client, auth_headers):
    response = client.put(
        f"{PRODUCTS}/9999",
        headers=auth_headers,
        json={"name": "无"},
    )

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_PRODUCT"


def test_delete_product_with_device_conflicts(client, auth_headers):
    product = _product(client, auth_headers, code="USED")
    response = client.post(
        "/api/v1/devices",
        headers=auth_headers,
        json={"code": "USED-D", "name": "D", "product_id": product["id"]},
    )
    assert response.status_code == 201, response.text

    response = client.delete(f"{PRODUCTS}/{product['id']}", headers=auth_headers)

    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_PRODUCT_IN_USE"
    # The product and its history survive a rejected delete.
    assert client.get(f"{PRODUCTS}/{product['id']}", headers=auth_headers).status_code == 200


def test_delete_product_with_versions_removes_versions(client, auth_headers, db):
    from induhub.modules.product.models import Product, ThingModelVersion

    product = _product(client, auth_headers, code="WITH-VERSIONS")
    draft = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": [{"key": "t", "name": "温度", "type": "number"}]}},
    )
    assert draft.status_code == 201, draft.text
    assert db.query(ThingModelVersion).filter_by(product_id=product["id"]).count() == 2

    response = client.delete(f"{PRODUCTS}/{product['id']}", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.json()["deleted"] is True
    assert client.get(f"{PRODUCTS}/{product['id']}", headers=auth_headers).status_code == 404
    assert db.query(ThingModelVersion).filter_by(product_id=product["id"]).count() == 0
    assert db.get(Product, product["id"]) is None


def test_delete_missing_product_returns_404(client, auth_headers):
    response = client.delete(f"{PRODUCTS}/9999", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_PRODUCT"


def test_cross_tenant_update_and_delete_are_forbidden(client, db, auth_headers):
    token = _tenant_admin(client, db, "PX", "pxadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    product = _product(client, other_headers, code="PX-PRODUCT")

    update = client.put(
        f"{PRODUCTS}/{product['id']}",
        headers=auth_headers,
        json={"name": "劫持"},
    )
    delete = client.delete(f"{PRODUCTS}/{product['id']}", headers=auth_headers)

    assert update.status_code == 403
    assert update.json()["code"] == "PERM_DENIED"
    assert delete.status_code == 403
    assert delete.json()["code"] == "PERM_DENIED"
    # The owning tenant still sees and can update the row.
    still_there = client.get(f"{PRODUCTS}/{product['id']}", headers=other_headers)
    assert still_there.status_code == 200
    assert still_there.json()["name"] == "产品"
