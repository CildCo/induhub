import copy

import pytest

CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "host": {"type": "string"},
        "port": {"type": "integer"},
        "timeout": {"type": "number"},
        "enabled": {"type": "boolean"},
        "headers": {"type": "object"},
        "tags": {"type": "array"},
    },
    "required": ["host"],
}

VALID_MANIFEST = {
    "code": "modbus-tcp",
    "name": "Modbus TCP Driver",
    "version": "1.0.0",
    "protocol": "modbus",
    "config_schema": CONFIG_SCHEMA,
    "capabilities": ["read", "write"],
    "resources": {"cpu": "500m", "memory": "256Mi"},
}


def _manifest(**overrides):
    manifest = copy.deepcopy(VALID_MANIFEST)
    manifest.update(overrides)
    return manifest


def _driver_payload(**overrides):
    payload = {"manifest": _manifest(), "checksum": "sha256:abc123"}
    payload.update(overrides)
    return payload


def _create_driver(client, headers, **overrides):
    response = client.post(
        "/api/v1/drivers", headers=headers, json=_driver_payload(**overrides)
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_instance(client, headers, driver_id, **overrides):
    payload = {
        "driver_id": driver_id,
        "name": "inst-1",
        "config": {"host": "10.0.0.1", "port": 502},
    }
    payload.update(overrides)
    return client.post("/api/v1/driver-instances", headers=headers, json=payload)


def _create_site(client, headers, code):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _tenant_headers(client, db, code, username):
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
    token = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": f"{username}123"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _set_scope(db, admin, scope_type, scope_id):
    from induhub.modules.iam.models import UserRole

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


# --- drivers -------------------------------------------------------------


def test_create_list_get_driver(client, auth_headers):
    created = _create_driver(
        client,
        auth_headers,
        package_uri="https://packages.example/driver.tar.gz",
    )
    assert created["code"] == "modbus-tcp"
    assert created["version"] == "1.0.0"
    assert created["protocol"] == "modbus"
    assert created["checksum"] == "sha256:abc123"
    assert created["status"] == "active"
    assert created["manifest"]["code"] == "modbus-tcp"
    assert created["package_uri"].endswith("driver.tar.gz")

    listed = client.get("/api/v1/drivers", headers=auth_headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [created["id"]]

    fetched = client.get(f"/api/v1/drivers/{created['id']}", headers=auth_headers)
    assert fetched.status_code == 200
    assert fetched.json() == created


def test_duplicate_driver_code_and_version_conflicts(client, auth_headers):
    _create_driver(client, auth_headers)
    duplicate = client.post(
        "/api/v1/drivers", headers=auth_headers, json=_driver_payload()
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "CONFLICT_DRIVER"

    # A different version is not a duplicate.
    other = client.post(
        "/api/v1/drivers",
        headers=auth_headers,
        json=_driver_payload(manifest=_manifest(version="2.0.0")),
    )
    assert other.status_code == 201


@pytest.mark.parametrize("checksum", ["", "   "])
def test_blank_checksum_is_rejected(client, auth_headers, checksum):
    response = client.post(
        "/api/v1/drivers", headers=auth_headers, json=_driver_payload(checksum=checksum)
    )
    assert response.status_code == 422


def test_missing_checksum_is_rejected(client, auth_headers):
    payload = _driver_payload()
    del payload["checksum"]
    response = client.post("/api/v1/drivers", headers=auth_headers, json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize("package_uri", ["", "   "])
def test_blank_package_uri_is_rejected(client, auth_headers, package_uri):
    response = client.post(
        "/api/v1/drivers",
        headers=auth_headers,
        json=_driver_payload(package_uri=package_uri),
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "manifest",
    [
        _manifest(name=""),
        _manifest(config_schema={"type": "object", "properties": "host"}),
        _manifest(config_schema={"type": "object", "properties": {"url": "string"}}),
        _manifest(config_schema={"type": "object", "required": "host"}),
        _manifest(config_schema={"type": "object", "required": ["host", 1]}),
    ],
)
def test_invalid_manifest_is_rejected(client, auth_headers, manifest):
    response = client.post(
        "/api/v1/drivers",
        headers=auth_headers,
        json=_driver_payload(manifest=manifest),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_DRIVER_MANIFEST"


def test_driver_cross_tenant_is_forbidden(client, db, admin, auth_headers):
    other_headers = _tenant_headers(client, db, "DRV-TA", "drvtaadmin")
    other_driver = _create_driver(client, other_headers)

    # Same code/version in another tenant is allowed.
    _create_driver(client, auth_headers)
    assert (
        client.get(f"/api/v1/drivers/{other_driver['id']}", headers=auth_headers)
        .status_code
        == 403
    )
    listed = client.get("/api/v1/drivers", headers=auth_headers).json()["items"]
    assert all(item["id"] != other_driver["id"] for item in listed)

    own = _create_driver(client, auth_headers, manifest=_manifest(code="mqtt"))
    denied = _create_instance(client, auth_headers, own["id"])
    assert denied.status_code == 201
    foreign = _create_instance(
        client, auth_headers, other_driver["id"], name="foreign", config={"host": "h"}
    )
    assert foreign.status_code == 403


def test_unknown_driver_and_instance_are_not_found(client, auth_headers):
    assert (
        client.get("/api/v1/drivers/999", headers=auth_headers).status_code == 404
    )
    assert (
        client.get("/api/v1/driver-instances/999", headers=auth_headers).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/driver-instances/999/health", headers=auth_headers
        ).status_code
        == 404
    )


# --- instances -----------------------------------------------------------


def test_create_instance_starts_stopped(client, auth_headers):
    driver = _create_driver(client, auth_headers)
    response = _create_instance(client, auth_headers, driver["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["driver_id"] == driver["id"]
    assert body["status"] == "stopped"
    assert body["config"] == {"host": "10.0.0.1", "port": 502}

    listed = client.get("/api/v1/driver-instances", headers=auth_headers)
    assert [item["id"] for item in listed.json()["items"]] == [body["id"]]
    fetched = client.get(
        f"/api/v1/driver-instances/{body['id']}", headers=auth_headers
    )
    fetched_body = fetched.json()
    assert fetched_body["collector_token"] is None
    assert body["collector_token"].startswith("oc_")
    body.pop("collector_token")
    fetched_body.pop("collector_token")
    assert fetched_body == body


def test_duplicate_instance_name_conflicts(client, auth_headers):
    driver = _create_driver(client, auth_headers)
    assert _create_instance(client, auth_headers, driver["id"]).status_code == 201
    assert _create_instance(client, auth_headers, driver["id"]).status_code == 409


def test_instance_names_are_unique_per_tenant(client, db, auth_headers):
    other_headers = _tenant_headers(client, db, "DRV-DUP-TA", "drvdupadmin")
    own_driver = _create_driver(client, auth_headers)
    other_driver = _create_driver(client, other_headers)
    assert _create_instance(client, auth_headers, own_driver["id"]).status_code == 201
    # The same instance name is allowed in a different tenant.
    assert (
        _create_instance(client, other_headers, other_driver["id"]).status_code
        == 201
    )


def test_instance_list_is_tenant_isolated(client, db, admin, auth_headers):
    other_headers = _tenant_headers(client, db, "DRV-ISO-TA", "drvisoadmin")
    other_driver = _create_driver(client, other_headers)
    other_instance = _create_instance(
        client, other_headers, other_driver["id"], config={"host": "h"}
    ).json()

    own_driver = _create_driver(client, auth_headers)
    own_instance = _create_instance(client, auth_headers, own_driver["id"]).json()

    listed = client.get("/api/v1/driver-instances", headers=auth_headers).json()[
        "items"
    ]
    assert [item["id"] for item in listed] == [own_instance["id"]]
    assert (
        client.get(
            f"/api/v1/driver-instances/{other_instance['id']}", headers=auth_headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/driver-instances/{other_instance['id']}/start",
            headers=auth_headers,
        ).status_code
        == 403
    )

    other_listed = client.get(
        "/api/v1/driver-instances", headers=other_headers
    ).json()["items"]
    assert [item["id"] for item in other_listed] == [other_instance["id"]]


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"host": 123},
        {"host": "h", "port": "abc"},
        {"host": "h", "port": True},
        {"host": "h", "timeout": False},
        {"host": "h", "enabled": "yes"},
        {"host": "h", "headers": []},
        {"host": "h", "tags": {}},
    ],
)
def test_instance_config_validation(client, auth_headers, config):
    driver = _create_driver(client, auth_headers)
    response = _create_instance(
        client, auth_headers, driver["id"], name="bad-config", config=config
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_DRIVER_CONFIG"
    assert response.json()["details"]


def test_instance_config_allows_extra_keys(client, auth_headers):
    driver = _create_driver(client, auth_headers)
    response = _create_instance(
        client,
        auth_headers,
        driver["id"],
        config={"host": "h", "vendor_extension": {"x": 1}},
    )
    assert response.status_code == 201


def test_instance_rejects_site_outside_site_scope(client, db, admin, auth_headers):
    driver = _create_driver(client, auth_headers)
    site_a = _create_site(client, auth_headers, "DRV-SC-A")
    site_b = _create_site(client, auth_headers, "DRV-SC-B")
    outside = _create_instance(
        client,
        auth_headers,
        driver["id"],
        name="outside",
        site_id=site_b["id"],
        config={"host": "h"},
    )
    assert outside.status_code == 201

    _set_scope(db, admin, "site", site_a["id"])

    assert (
        _create_instance(
            client,
            auth_headers,
            driver["id"],
            name="denied-create",
            site_id=site_b["id"],
            config={"host": "h"},
        ).status_code
        == 403
    )
    # A restricted principal must not create a tenant-level orphan.
    no_site = _create_instance(
        client,
        auth_headers,
        driver["id"],
        name="no-site",
        config={"host": "h"},
    )
    assert no_site.status_code == 422
    assert no_site.json()["code"] == "VALID_DRIVER_INSTANCE_SITE_REQUIRED"
    assert (
        client.post(
            f"/api/v1/driver-instances/{outside.json()['id']}/start",
            headers=auth_headers,
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/driver-instances/{outside.json()['id']}", headers=auth_headers
        ).status_code
        == 403
    )
    assert client.get("/api/v1/driver-instances", headers=auth_headers).json()[
        "items"
    ] == []
    inside = _create_instance(
        client,
        auth_headers,
        driver["id"],
        name="inside",
        site_id=site_a["id"],
        config={"host": "h"},
    )
    assert inside.status_code == 201


def test_instance_rejects_foreign_tenant_site(client, db, admin, auth_headers):
    other_headers = _tenant_headers(client, db, "DRV-TB", "drvtbadmin")
    foreign_site = _create_site(client, other_headers, "DRV-TB-SITE")
    driver = _create_driver(client, auth_headers)
    response = _create_instance(
        client,
        auth_headers,
        driver["id"],
        site_id=foreign_site["id"],
        config={"host": "h"},
    )
    assert response.status_code == 403


def test_start_and_stop_update_status_and_health(client, db, auth_headers):
    from induhub.modules.driver.models import DriverHealth

    driver = _create_driver(client, auth_headers)
    instance = _create_instance(client, auth_headers, driver["id"]).json()
    url = f"/api/v1/driver-instances/{instance['id']}"

    assert client.get(f"{url}/health", headers=auth_headers).status_code == 404

    started = client.post(f"{url}/start", headers=auth_headers)
    assert started.status_code == 200
    assert started.json()["status"] == "running"
    health = client.get(f"{url}/health", headers=auth_headers)
    assert health.status_code == 200
    assert health.json()["status"] == "running"
    assert health.json()["last_error"] is None
    assert health.json()["metrics"] == {}

    # Starting again is idempotent and keeps a single health row.
    assert client.post(f"{url}/start", headers=auth_headers).status_code == 200
    assert db.query(DriverHealth).filter_by(driver_instance_id=instance["id"]).count() == 1

    stopped = client.post(f"{url}/stop", headers=auth_headers)
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"
    health = client.get(f"{url}/health", headers=auth_headers)
    assert health.json()["status"] == "stopped"
    assert db.query(DriverHealth).filter_by(driver_instance_id=instance["id"]).count() == 1


def test_start_requires_active_driver(client, db, auth_headers):
    from induhub.modules.driver.models import Driver

    driver = _create_driver(client, auth_headers)
    instance = _create_instance(client, auth_headers, driver["id"]).json()
    row = db.query(Driver).filter_by(id=driver["id"]).one()
    row.status = "inactive"
    db.commit()
    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/start", headers=auth_headers
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_DRIVER_INACTIVE"


def test_instance_config_secrets_are_redacted(client, db, auth_headers):
    from induhub.modules.driver.models import DriverInstance

    driver = _create_driver(client, auth_headers)
    secret_config = {
        "host": "broker.local",
        "password": "p@ss",
        "credential": "c-123",
        "authorization": "Bearer x",
        "nested": {"api_key": "k-123", "secret": "s-123", "region": "cn"},
        "pairs": [{"access_token": "t-123"}, {"name": "X-Trace"}],
        "KeYpad": "case-insensitive-match",
    }
    instance = _create_instance(
        client, auth_headers, driver["id"], config=secret_config
    ).json()
    config = instance["config"]
    assert config["host"] == "broker.local"
    assert config["password"] == "***"
    assert config["credential"] == "***"
    assert config["authorization"] == "***"
    assert config["nested"]["api_key"] == "***"
    assert config["nested"]["secret"] == "***"
    assert config["nested"]["region"] == "cn"
    assert config["pairs"][0]["access_token"] == "***"
    assert config["pairs"][1]["name"] == "X-Trace"
    assert config["KeYpad"] == "***"

    listed = client.get("/api/v1/driver-instances", headers=auth_headers).json()[
        "items"
    ]
    assert listed[0]["config"]["password"] == "***"

    # The stored row keeps the real values.
    stored = db.query(DriverInstance).filter_by(id=instance["id"]).one()
    assert stored.config["password"] == "p@ss"


def test_config_redaction_on_get_start_and_stop(client, auth_headers):
    driver = _create_driver(client, auth_headers)
    instance = _create_instance(
        client,
        auth_headers,
        driver["id"],
        config={"host": "h", "password": "p@ss", "token": "t"},
    ).json()
    url = f"/api/v1/driver-instances/{instance['id']}"

    for response in (
        client.get(url, headers=auth_headers),
        client.post(f"{url}/start", headers=auth_headers),
        client.post(f"{url}/stop", headers=auth_headers),
    ):
        assert response.status_code in (200, 201)
        config = response.json()["config"]
        assert config["host"] == "h"
        assert config["password"] == "***"
        assert config["token"] == "***"


def test_concurrent_first_health_insert_is_retried(
    client, db, auth_headers, monkeypatch
):
    from induhub.modules.driver import service as driver_service
    from induhub.modules.driver.models import DriverHealth, DriverInstance

    driver = _create_driver(client, auth_headers)
    instance = _create_instance(client, auth_headers, driver["id"]).json()
    tenant_id = (
        db.query(DriverInstance).filter_by(id=instance["id"]).one().tenant_id
    )
    # A competing request already inserted the health row.
    db.add(
        DriverHealth(
            tenant_id=tenant_id,
            driver_instance_id=instance["id"],
            status="starting",
            last_error=None,
            metrics={},
        )
    )
    db.commit()

    original = driver_service._upsert_health
    calls = {"n": 0}

    def racing_upsert(db_session, instance, status, *, clear_error=False):
        if calls["n"] == 0:
            # First attempt missed the committed row and queues a duplicate,
            # so the following commit raises IntegrityError.
            calls["n"] = 1
            duplicate = DriverHealth(
                tenant_id=instance.tenant_id,
                driver_instance_id=instance.id,
                status=status,
                last_error=None,
                metrics={},
            )
            db_session.add(duplicate)
            return duplicate
        return original(db_session, instance, status, clear_error=clear_error)

    monkeypatch.setattr(driver_service, "_upsert_health", racing_upsert)
    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/start", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "running"
    rows = db.query(DriverHealth).filter_by(driver_instance_id=instance["id"]).all()
    assert len(rows) == 1
    assert rows[0].status == "running"
