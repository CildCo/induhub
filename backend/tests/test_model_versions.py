VERSIONS = "/api/v1/products/{product_id}/model-versions"


def _product(client, headers, code="TM"):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": "物模型", "thing_model": {"properties": []}},
    )
    assert response.status_code == 201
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


def test_create_publish_and_rollback_model_version(client, auth_headers):
    # Shift row ids ahead of version numbers so id and version differ.
    _product(client, auth_headers, code="TM-SEED")
    product = _product(client, auth_headers)
    v1 = client.get(
        VERSIONS.format(product_id=product["id"]), headers=auth_headers
    ).json()["items"][0]
    assert v1["version"] == 1
    assert v1["id"] != v1["version"]
    assert product["current_model_version_id"] == v1["id"]

    version = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": [{"key": "t", "name": "温度", "type": "number"}]}},
    )
    assert version.status_code == 201
    body = version.json()
    assert body["status"] == "draft"
    assert body["id"] != body["version"]

    published = client.post(
        f"{VERSIONS.format(product_id=product['id'])}/{body['version']}/publish",
        headers=auth_headers,
    )
    assert published.status_code == 200
    published_body = published.json()
    assert published_body["current_model_version_id"] == body["id"]
    assert published_body["thing_model"] == body["model"]

    listed = client.get(
        VERSIONS.format(product_id=product["id"]), headers=auth_headers
    ).json()["items"]
    statuses = {item["version"]: item["status"] for item in listed}
    assert statuses == {1: "archived", 2: "published"}
    v2_published = next(item for item in listed if item["version"] == 2)
    assert v2_published["model"] == body["model"]

    rolled = client.post(
        f"{VERSIONS.format(product_id=product['id'])}/1/rollback",
        headers=auth_headers,
    )
    assert rolled.status_code == 200
    rolled_body = rolled.json()
    assert rolled_body["current_model_version_id"] == v1["id"]
    assert rolled_body["thing_model"] == v1["model"]

    listed = client.get(
        VERSIONS.format(product_id=product["id"]), headers=auth_headers
    ).json()["items"]
    statuses = {item["version"]: item["status"] for item in listed}
    assert statuses == {1: "published", 2: "archived"}
    v2_after_rollback = next(item for item in listed if item["version"] == 2)
    assert v2_after_rollback["model"] == body["model"]


def test_sequential_publishes_leave_single_published_version(client, auth_headers):
    # The product-row lock serializes this on PostgreSQL; SQLite makes it a
    # no-op, so this test exercises the archive-before-publish ordering.
    product = _product(client, auth_headers)
    first = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": [{"key": "a", "name": "A", "type": "number"}]}},
    ).json()
    second = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": [{"key": "b", "name": "B", "type": "number"}]}},
    ).json()

    for body in (first, second):
        response = client.post(
            f"{VERSIONS.format(product_id=product['id'])}/{body['version']}/publish",
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert response.json()["current_model_version_id"] == body["id"]

    listed = client.get(
        VERSIONS.format(product_id=product["id"]), headers=auth_headers
    ).json()["items"]
    published = [item for item in listed if item["status"] == "published"]
    assert [item["version"] for item in published] == [second["version"]]
    assert published[0]["model"] == second["model"]


def test_invalid_model_does_not_create_version(client, auth_headers):
    product = _product(client, auth_headers)
    response = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": [{"key": "bad key", "name": "X", "type": "number"}]}},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_THING_MODEL"
    listed = client.get(
        VERSIONS.format(product_id=product["id"]), headers=auth_headers
    ).json()["items"]
    assert [v["version"] for v in listed] == [1]


def test_product_creation_publishes_version_one(client, auth_headers):
    product = _product(client, auth_headers)
    assert product["current_model_version_id"] is not None
    versions = client.get(
        VERSIONS.format(product_id=product["id"]), headers=auth_headers
    ).json()["items"]
    assert len(versions) == 1
    assert versions[0]["version"] == 1
    assert versions[0]["status"] == "published"
    assert versions[0]["model"]["schemaVersion"] == 2


def test_publish_rejects_non_draft_version(client, auth_headers):
    product = _product(client, auth_headers)
    response = client.post(
        f"{VERSIONS.format(product_id=product['id'])}/1/publish",
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_MODEL_VERSION_STATE"


def test_invalid_publish_leaves_pointer_snapshot_and_statuses_unchanged(
    client, auth_headers
):
    product = _product(client, auth_headers, code="TM-STABLE")
    draft = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": [{"key": "b", "name": "B", "type": "number"}]}},
    ).json()
    assert (
        client.post(
            f"{VERSIONS.format(product_id=product['id'])}/{draft['version']}/publish",
            headers=auth_headers,
        ).status_code
        == 200
    )

    before = client.get(
        f"/api/v1/products/{product['id']}", headers=auth_headers
    ).json()
    before_statuses = {
        item["version"]: item["status"]
        for item in client.get(
            VERSIONS.format(product_id=product["id"]), headers=auth_headers
        ).json()["items"]
    }
    assert before_statuses == {1: "archived", draft["version"]: "published"}

    # 1 is archived; the newest version is already published. Neither may be
    # re-published, and a rejected publish must not disturb anything.
    for target in (1, draft["version"]):
        response = client.post(
            f"{VERSIONS.format(product_id=product['id'])}/{target}/publish",
            headers=auth_headers,
        )
        assert response.status_code == 409
        assert response.json()["code"] == "CONFLICT_MODEL_VERSION_STATE"

        after = client.get(
            f"/api/v1/products/{product['id']}", headers=auth_headers
        ).json()
        after_statuses = {
            item["version"]: item["status"]
            for item in client.get(
                VERSIONS.format(product_id=product["id"]), headers=auth_headers
            ).json()["items"]
        }
        assert after["current_model_version_id"] == before["current_model_version_id"]
        assert after["thing_model"] == before["thing_model"]
        assert after_statuses == before_statuses


def test_rollback_rejects_draft_version(client, auth_headers):
    product = _product(client, auth_headers)
    draft = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": []}},
    ).json()
    response = client.post(
        f"{VERSIONS.format(product_id=product['id'])}/{draft['version']}/rollback",
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_MODEL_VERSION_STATE"


def test_unknown_model_version_returns_404(client, auth_headers):
    product = _product(client, auth_headers)
    for action in ("publish", "rollback"):
        response = client.post(
            f"{VERSIONS.format(product_id=product['id'])}/99/{action}",
            headers=auth_headers,
        )
        assert response.status_code == 404
        assert response.json()["code"] == "NOT_FOUND_MODEL_VERSION"


def test_model_versions_are_tenant_scoped(client, db, auth_headers):
    token = _tenant_admin(client, db, "TV", "tvadmin")
    other_headers = {"Authorization": f"Bearer {token}"}
    product = _product(client, other_headers, code="TV-P")

    for response in (
        client.get(VERSIONS.format(product_id=product["id"]), headers=auth_headers),
        client.post(
            VERSIONS.format(product_id=product["id"]),
            headers=auth_headers,
            json={"model": {"properties": []}},
        ),
        client.post(
            f"{VERSIONS.format(product_id=product['id'])}/1/publish",
            headers=auth_headers,
        ),
        client.post(
            f"{VERSIONS.format(product_id=product['id'])}/1/rollback",
            headers=auth_headers,
        ),
    ):
        assert response.status_code == 403
        assert response.json()["code"] == "PERM_DENIED"


def test_unique_version_constraint_returns_409(client, auth_headers, monkeypatch):
    from induhub.modules.product import model_service

    product = _product(client, auth_headers)
    # Exercise the unique-constraint path a real race hits: the computed next
    # version collides with the version created alongside the product.
    monkeypatch.setattr(model_service, "_next_version", lambda db, product_id: 1)
    response = client.post(
        VERSIONS.format(product_id=product["id"]),
        headers=auth_headers,
        json={"model": {"properties": []}},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_MODEL_VERSION"
    listed = client.get(
        VERSIONS.format(product_id=product["id"]), headers=auth_headers
    ).json()["items"]
    assert [v["version"] for v in listed] == [1]
