"""Per-instance collector credentials and encrypted config at rest."""

from __future__ import annotations

import json

from sqlalchemy import text

from induhub.core.config import settings
from induhub.modules.driver import service as driver_service
from induhub.modules.driver.models import DriverInstance
from induhub.modules.edge import service as edge_service
from induhub.modules.edge.models import EdgeNode


def _create_instance(client, auth_headers, *, runtime="python"):
    catalog = client.post(
        "/api/v1/collector-catalog/ensure", headers=auth_headers
    )
    assert catalog.status_code == 200
    drivers = client.get("/api/v1/drivers", headers=auth_headers).json()["items"]
    driver = next(item for item in drivers if item["code"] == "modbus-tcp")
    response = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": "Credential collector",
            "device_code": "CRED-1",
            "runtime": runtime,
            "config": {
                "host": "127.0.0.1",
                "port": 502,
                "unit_id": 1,
                "device_code": "CRED-1",
            },
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_returns_one_time_token_and_stores_cipher(client, auth_headers, db):
    instance = _create_instance(client, auth_headers)
    token = instance["collector_token"]
    assert token.startswith("oc_")
    assert instance["collector_token_prefix"] == token[:11]

    listed = client.get("/api/v1/driver-instances", headers=auth_headers).json()
    item = next(row for row in listed["items"] if row["id"] == instance["id"])
    assert item["collector_token_prefix"] == token[:11]
    assert item.get("collector_token") is None

    stored = db.execute(
        text("SELECT collector_token_cipher FROM driver_instance WHERE id = :id"),
        {"id": instance["id"]},
    ).scalar_one()
    assert stored.startswith("enc:v1:")
    assert token not in stored


def test_config_requires_the_instance_token(client, auth_headers, monkeypatch):
    instance = _create_instance(client, auth_headers)
    token = instance["collector_token"]
    path = f"/api/v1/internal/collector-config?instance_id={instance['id']}"

    assert client.get(path, headers={"X-Collector-Token": token}).status_code == 200
    assert (
        client.get(path, headers={"X-Collector-Token": "wrong"}).status_code == 403
    )

    monkeypatch.setattr(settings, "collector_require_instance_token", True)
    assert (
        client.get(
            path, headers={"X-Collector-Token": settings.collector_token}
        ).status_code
        == 403
    )


def test_config_lease_allows_only_one_active_owner(
    client, auth_headers, db
):
    from datetime import UTC, datetime, timedelta

    instance = _create_instance(client, auth_headers)
    token = instance["collector_token"]
    path = f"/api/v1/internal/collector-config?instance_id={instance['id']}"
    first = client.get(
        path,
        headers={"X-Collector-Token": token, "X-Collector-Owner": "owner-a"},
    )
    assert first.status_code == 200
    second = client.get(
        path,
        headers={"X-Collector-Token": token, "X-Collector-Owner": "owner-b"},
    )
    assert second.status_code == 409

    row = db.get(DriverInstance, instance["id"])
    row.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    third = client.get(
        path,
        headers={"X-Collector-Token": token, "X-Collector-Owner": "owner-b"},
    )
    assert third.status_code == 200


def test_rotation_invalidates_the_previous_token(client, auth_headers):
    instance = _create_instance(client, auth_headers)
    old = instance["collector_token"]
    rotated = client.post(
        f"/api/v1/driver-instances/{instance['id']}/collector-token/rotate",
        headers=auth_headers,
    )
    assert rotated.status_code == 200, rotated.text
    new = rotated.json()["collector_token"]
    assert new != old

    path = f"/api/v1/internal/collector-config?instance_id={instance['id']}"
    assert client.get(path, headers={"X-Collector-Token": old}).status_code == 403
    assert client.get(path, headers={"X-Collector-Token": new}).status_code == 200


def test_config_is_encrypted_at_rest_and_still_served_as_json(
    client, auth_headers, db
):
    instance = _create_instance(client, auth_headers)
    stored = db.execute(
        text("SELECT config FROM driver_instance WHERE id = :id"),
        {"id": instance["id"]},
    ).scalar_one()
    stored = json.loads(stored) if isinstance(stored, str) else stored
    assert stored.startswith("enc:v1:")
    assert "127.0.0.1" not in stored

    detail = client.get(
        f"/api/v1/driver-instances/{instance['id']}", headers=auth_headers
    )
    assert detail.status_code == 200
    assert detail.json()["config"]["host"] == "127.0.0.1"


def test_edge_desired_state_carries_the_instance_token(
    client, auth_headers, admin, db
):
    instance = _create_instance(client, auth_headers)
    node = EdgeNode(
        tenant_id=admin.tenant_id,
        code="edge-cred",
        name="Edge credential",
        token_hash="x",
    )
    db.add(node)
    db.flush()
    row = db.get(DriverInstance, instance["id"])
    row.edge_node_id = node.id
    db.commit()

    state = edge_service.desired_state(db, node)
    item = next(entry for entry in state.instances if entry.instance_id == row.id)
    assert item.env["INDUHUB_COLLECTOR_TOKEN"] == instance["collector_token"]
    assert driver_service.collector_token_for(row) == instance["collector_token"]
