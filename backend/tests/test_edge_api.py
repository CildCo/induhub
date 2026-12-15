"""Edge node admin API and edge agent API behaviour."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from induhub.modules.driver.models import Driver, DriverHealth, DriverInstance
from induhub.modules.edge.models import EdgeLog, EdgeMetric, EdgeNode, EdgeTask
from induhub.modules.tenant.models import Tenant


def _create_node(client, headers, code="edge-1", **overrides):
    payload = {"code": code, "name": code}
    payload.update(overrides)
    response = client.post("/api/v1/edge/nodes", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _agent_headers(code, token):
    return {"X-Edge-Code": code, "Authorization": f"Bearer {token}"}


def _make_driver(db, tenant_id, code="modbus", version="1.0.0", manifest=None):
    driver = Driver(
        tenant_id=tenant_id,
        code=code,
        name=code,
        version=version,
        protocol="modbus",
        manifest=manifest or {},
        checksum="sum",
    )
    db.add(driver)
    db.flush()
    return driver


def _make_instance(
    db,
    tenant_id,
    driver,
    name="inst-1",
    config=None,
    edge_node_id=None,
):
    instance = DriverInstance(
        tenant_id=tenant_id,
        driver_id=driver.id,
        name=name,
        config=config or {},
        edge_node_id=edge_node_id,
    )
    db.add(instance)
    db.commit()
    db.refresh(instance)
    return instance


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


# --- admin node lifecycle ------------------------------------------------


def test_create_node_returns_token_once_and_never_exposes_hash(
    client, db, auth_headers
):
    created = _create_node(
        client, auth_headers, capabilities={"runner": "podman"}
    )
    node = created["node"]
    assert node["code"] == "edge-1"
    assert node["status"] == "offline"
    assert node["desired_revision"] == 1
    assert node["capabilities"] == {"runner": "podman"}
    assert node["last_seen_at"] is None
    assert "token_hash" not in node
    assert "token" not in node

    token = created["token"]
    assert token
    stored = db.query(EdgeNode).filter_by(id=node["id"]).one()
    assert stored.token_hash != token
    assert stored.token_hash.startswith("$argon2")

    listed = client.get("/api/v1/edge/nodes", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    item = listed.json()["items"][0]
    assert "token" not in item
    assert "token_hash" not in item

    fetched = client.get(
        f"/api/v1/edge/nodes/{node['id']}", headers=auth_headers
    )
    assert fetched.status_code == 200
    assert "token" not in fetched.json()

    duplicate = client.post(
        "/api/v1/edge/nodes",
        headers=auth_headers,
        json={"code": "edge-1", "name": "duplicate"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "CONFLICT_EDGE_NODE"


def test_rotate_token_invalidates_old_token(client, auth_headers):
    created = _create_node(client, auth_headers)
    old_token = created["token"]
    code = created["node"]["code"]

    assert (
        client.post(
            "/api/v1/edge/agent/heartbeat",
            headers=_agent_headers(code, old_token),
            json={"version": "1.0.0"},
        ).status_code
        == 200
    )

    rotated = client.post(
        f"/api/v1/edge/nodes/{created['node']['id']}/token/rotate",
        headers=auth_headers,
    )
    assert rotated.status_code == 200
    new_token = rotated.json()["token"]
    assert new_token != old_token

    stale = client.post(
        "/api/v1/edge/agent/heartbeat",
        headers=_agent_headers(code, old_token),
        json={"version": "1.0.0"},
    )
    assert stale.status_code == 401
    assert stale.json()["code"] == "AUTH_EDGE_INVALID"

    assert (
        client.post(
            "/api/v1/edge/agent/heartbeat",
            headers=_agent_headers(code, new_token),
            json={"version": "1.0.0"},
        ).status_code
        == 200
    )


def test_node_status_is_derived_from_last_seen(client, db, auth_headers):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    url = f"/api/v1/edge/nodes/{node_id}"

    row = db.query(EdgeNode).filter_by(id=node_id).one()
    row.status = "online"
    row.last_seen_at = datetime.now(UTC) - timedelta(seconds=100)
    db.commit()

    assert client.get(url, headers=auth_headers).json()["status"] == "offline"
    listed = client.get(
        "/api/v1/edge/nodes?status=offline", headers=auth_headers
    ).json()
    assert [item["id"] for item in listed["items"]] == [node_id]

    row = db.query(EdgeNode).filter_by(id=node_id).one()
    row.last_seen_at = datetime.now(UTC)
    db.commit()
    assert client.get(url, headers=auth_headers).json()["status"] == "online"
    assert (
        client.get(
            "/api/v1/edge/nodes?status=online", headers=auth_headers
        ).json()["total"]
        == 1
    )

    row = db.query(EdgeNode).filter_by(id=node_id).one()
    row.maintenance_mode = True
    row.last_seen_at = datetime.now(UTC)
    db.commit()
    assert client.get(url, headers=auth_headers).json()["status"] == "maintenance"


@pytest.mark.parametrize("code", ["", "bad code", "a" * 65, "slash/code"])
def test_invalid_node_code_is_rejected(client, auth_headers, code):
    response = client.post(
        "/api/v1/edge/nodes",
        headers=auth_headers,
        json={"code": code, "name": "Node"},
    )
    assert response.status_code == 422


# --- assignment, tasks and revision -------------------------------------


def test_assign_and_unassign_bump_revision_once(client, db, admin, auth_headers):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    driver = _make_driver(db, admin.tenant_id)
    instance = _make_instance(db, admin.tenant_id, driver)
    url = f"/api/v1/edge/nodes/{node_id}/instances/{instance.id}"

    assigned = client.put(url, headers=auth_headers)
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["desired_revision"] == 2

    again = client.put(url, headers=auth_headers)
    assert again.status_code == 200
    assert again.json()["desired_revision"] == 2

    tasks = client.get(
        f"/api/v1/edge/nodes/{node_id}/tasks", headers=auth_headers
    ).json()
    assert tasks["total"] == 1
    assert tasks["items"][0]["action"] == "install"
    assert tasks["items"][0]["status"] == "pending"

    unassigned = client.delete(url, headers=auth_headers)
    assert unassigned.status_code == 200
    assert unassigned.json()["desired_revision"] == 3

    tasks = client.get(
        f"/api/v1/edge/nodes/{node_id}/tasks", headers=auth_headers
    ).json()
    assert tasks["total"] == 2
    assert tasks["items"][0]["action"] == "remove"

    repeated = client.delete(url, headers=auth_headers)
    assert repeated.status_code == 409


def test_action_task_bumps_revision_and_updates_status(
    client, db, admin, auth_headers
):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    driver = _make_driver(db, admin.tenant_id)
    instance = _make_instance(
        db, admin.tenant_id, driver, edge_node_id=node_id
    )

    started = client.post(
        f"/api/v1/edge/nodes/{node_id}/tasks",
        headers=auth_headers,
        json={"instance_id": instance.id, "action": "start"},
    )
    assert started.status_code == 201, started.text
    assert started.json()["status"] == "pending"
    assert started.json()["action"] == "start"

    db.refresh(instance)
    assert instance.status == "running"
    node = client.get(
        f"/api/v1/edge/nodes/{node_id}", headers=auth_headers
    ).json()
    assert node["desired_revision"] == 2

    stopped = client.post(
        f"/api/v1/edge/nodes/{node_id}/tasks",
        headers=auth_headers,
        json={"instance_id": instance.id, "action": "stop"},
    )
    assert stopped.status_code == 201
    db.refresh(instance)
    assert instance.status == "stopped"

    invalid = client.post(
        f"/api/v1/edge/nodes/{node_id}/tasks",
        headers=auth_headers,
        json={"instance_id": instance.id, "action": "destroy"},
    )
    assert invalid.status_code == 422


def test_foreign_tenant_node_and_instance_are_denied(
    client, db, admin, auth_headers
):
    other_headers = _tenant_headers(client, db, "edge-other", "edgeother")
    foreign_node = _create_node(client, other_headers, code="edge-foreign")
    own_node = _create_node(client, auth_headers, code="edge-own")

    foreign_url = f"/api/v1/edge/nodes/{foreign_node['node']['id']}"
    assert client.get(foreign_url, headers=auth_headers).status_code == 403
    assert client.delete(foreign_url, headers=auth_headers).status_code == 403
    assert client.get("/api/v1/edge/nodes/9999", headers=auth_headers).status_code == 404

    other_tenant = db.query(Tenant).filter_by(code="edge-other").one()
    foreign_driver = _make_driver(db, other_tenant.id, code="mqtt")
    foreign_instance = _make_instance(db, other_tenant.id, foreign_driver)

    denied = client.put(
        f"/api/v1/edge/nodes/{own_node['node']['id']}/instances/"
        f"{foreign_instance.id}",
        headers=auth_headers,
    )
    assert denied.status_code == 403


# --- agent API -----------------------------------------------------------


def test_heartbeat_marks_online_and_stores_metric(client, db, admin, auth_headers):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    code = created["node"]["code"]

    response = client.post(
        "/api/v1/edge/agent/heartbeat",
        headers=_agent_headers(code, created["token"]),
        json={
            "version": "1.2.3",
            "cpu": 12.5,
            "memory": 40,
            "storage": 55.5,
            "temperature": None,
            "disk_free": 1024,
            "capabilities": {"runner": "podman"},
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"revision": 1, "status": "online"}

    assert (
        client.get(
            f"/api/v1/edge/nodes/{node_id}", headers=auth_headers
        ).json()["status"]
        == "online"
    )
    metric = db.query(EdgeMetric).filter_by(node_id=node_id).one()
    assert metric.cpu == 12.5
    assert metric.memory == 40.0
    assert metric.disk_free == 1024
    assert metric.temperature is None

    points = client.get(
        f"/api/v1/edge/nodes/{node_id}/metrics?hours=24", headers=auth_headers
    ).json()
    assert len(points["items"]) == 1
    assert points["items"][0]["cpu"] == 12.5

    # Heartbeats never bump desired state.
    assert (
        client.get(
            f"/api/v1/edge/nodes/{node_id}", headers=auth_headers
        ).json()["desired_revision"]
        == 1
    )


def test_heartbeat_rejects_non_numeric_metrics(client, auth_headers):
    created = _create_node(client, auth_headers)
    response = client.post(
        "/api/v1/edge/agent/heartbeat",
        headers=_agent_headers(created["node"]["code"], created["token"]),
        json={"version": "1.0.0", "cpu": "high"},
    )
    assert response.status_code == 422

    response = client.post(
        "/api/v1/edge/agent/heartbeat",
        headers=_agent_headers(created["node"]["code"], created["token"]),
        json={"version": "1.0.0", "cpu": True},
    )
    assert response.status_code == 422


def test_heartbeat_keeps_maintenance_status(client, db, auth_headers):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    row = db.query(EdgeNode).filter_by(id=node_id).one()
    row.maintenance_mode = True
    row.status = "maintenance"
    db.commit()

    response = client.post(
        "/api/v1/edge/agent/heartbeat",
        headers=_agent_headers(created["node"]["code"], created["token"]),
        json={"version": "1.0.0", "cpu": 1.0},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "maintenance"
    assert (
        client.get(
            f"/api/v1/edge/nodes/{node_id}", headers=auth_headers
        ).json()["status"]
        == "maintenance"
    )


def test_desired_state_resolves_image_and_env(client, db, admin, auth_headers):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]

    manifest_driver = _make_driver(
        db, admin.tenant_id, code="modbus", manifest={"image": "vendor/modbus:1"}
    )
    plain_driver = _make_driver(db, admin.tenant_id, code="mqtt", manifest={})
    default_driver = _make_driver(db, admin.tenant_id, code="opcua", manifest={})

    _make_instance(
        db, admin.tenant_id, manifest_driver, name="from-manifest",
        edge_node_id=node_id,
    )
    _make_instance(
        db,
        admin.tenant_id,
        plain_driver,
        name="configured",
        config={"image": "custom/img:2", "env": {"LOG_LEVEL": "debug", "PORT": 502}},
        edge_node_id=node_id,
    )
    _make_instance(
        db, admin.tenant_id, default_driver, name="defaulted",
        edge_node_id=node_id,
    )

    response = client.get(
        "/api/v1/edge/agent/desired-state",
        headers=_agent_headers(created["node"]["code"], created["token"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["revision"] == 1
    by_name = {item["name"]: item for item in body["instances"]}

    assert by_name["from-manifest"]["image"] == "vendor/modbus:1"
    assert by_name["configured"]["image"] == "custom/img:2"
    assert by_name["defaulted"]["image"] == "induhub/driver-host:opcua-1.0.0"

    configured = by_name["configured"]
    assert configured["env"]["LOG_LEVEL"] == "debug"
    assert configured["env"]["PORT"] == "502"
    assert configured["env"]["INDUHUB_TENANT_ID"] == str(admin.tenant_id)
    assert configured["env"]["INDUHUB_DRIVER_INSTANCE_ID"] == str(
        configured["instance_id"]
    )
    assert configured["env"]["DRIVER_PACKAGE"] == "mqtt"
    assert configured["env"]["INDUHUB_INTERNAL_MQTT_CLIENT_ID"] == (
        f"induhub-collector-{configured['instance_id']}"
    )
    assert configured["status"] == "stopped"
    assert configured["driver_code"] == "mqtt"
    assert configured["driver_version"] == "1.0.0"

    serialized = str(body)
    assert "token" not in serialized.lower()
    assert "argon2" not in serialized


def test_agent_report_updates_task_instance_and_health(
    client, db, admin, auth_headers
):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    code = created["node"]["code"]
    driver = _make_driver(db, admin.tenant_id)
    instance = _make_instance(
        db, admin.tenant_id, driver, edge_node_id=node_id
    )
    task = EdgeTask(
        tenant_id=admin.tenant_id,
        node_id=node_id,
        instance_id=instance.id,
        action="install",
    )
    db.add(task)
    db.commit()

    response = client.post(
        "/api/v1/edge/agent/report",
        headers=_agent_headers(code, created["token"]),
        json={
            "task_id": task.id,
            "instance_id": instance.id,
            "status": "succeeded",
            "progress": 100,
            "containers": ["induhub-driver-1"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["instance_status"] == "running"

    db.refresh(task)
    assert task.status == "succeeded"
    assert task.progress == 100
    assert task.started_at is not None
    assert task.finished_at is not None

    db.refresh(instance)
    assert instance.status == "running"

    health = db.query(DriverHealth).filter_by(
        driver_instance_id=instance.id
    ).one()
    assert health.status == "running"
    assert health.last_error is None
    assert health.metrics["containers"] == ["induhub-driver-1"]

    failed = client.post(
        "/api/v1/edge/agent/report",
        headers=_agent_headers(code, created["token"]),
        json={
            "instance_id": instance.id,
            "status": "failed",
            "progress": 40,
            "error": "container exited 1",
        },
    )
    assert failed.status_code == 200
    assert failed.json()["instance_status"] == "failed"
    db.refresh(instance)
    assert instance.status == "failed"
    health = db.query(DriverHealth).filter_by(
        driver_instance_id=instance.id
    ).one()
    assert health.status == "failed"
    assert health.last_error == "container exited 1"

    # Reports do not bump desired state.
    assert (
        client.get(
            f"/api/v1/edge/nodes/{node_id}", headers=auth_headers
        ).json()["desired_revision"]
        == 1
    )


def test_logs_are_trimmed_to_500_and_lines_capped(client, db, admin, auth_headers):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    code = created["node"]["code"]
    driver = _make_driver(db, admin.tenant_id)
    instance = _make_instance(
        db, admin.tenant_id, driver, edge_node_id=node_id
    )

    for batch in range(6):
        lines = [f"line-{batch}-{index}" for index in range(100)]
        response = client.post(
            "/api/v1/edge/agent/logs",
            headers=_agent_headers(code, created["token"]),
            json={"instance_id": instance.id, "lines": lines},
        )
        assert response.status_code == 200, response.text
        assert response.json()["stored"] == 100

    long_line = "x" * 2000
    response = client.post(
        "/api/v1/edge/agent/logs",
        headers=_agent_headers(code, created["token"]),
        json={"instance_id": instance.id, "lines": [long_line]},
    )
    assert response.status_code == 200

    logs = client.get(
        f"/api/v1/edge/nodes/{node_id}/logs?limit=500", headers=auth_headers
    ).json()
    assert len(logs["items"]) == 500
    assert logs["items"][0]["line"] == "x" * 1024
    assert (
        db.query(EdgeLog)
        .filter_by(node_id=node_id, instance_id=instance.id)
        .count()
        == 500
    )

    too_many = client.post(
        "/api/v1/edge/agent/logs",
        headers=_agent_headers(code, created["token"]),
        json={"instance_id": instance.id, "lines": ["l"] * 101},
    )
    assert too_many.status_code == 422


def test_report_and_logs_reject_unassigned_instance(
    client, db, admin, auth_headers
):
    created = _create_node(client, auth_headers)
    code = created["node"]["code"]
    driver = _make_driver(db, admin.tenant_id)
    unassigned = _make_instance(db, admin.tenant_id, driver)

    report = client.post(
        "/api/v1/edge/agent/report",
        headers=_agent_headers(code, created["token"]),
        json={"instance_id": unassigned.id, "status": "running", "progress": 10},
    )
    assert report.status_code == 403
    assert report.json()["code"] == "EDGE_INSTANCE_NOT_ASSIGNED"

    logs = client.post(
        "/api/v1/edge/agent/logs",
        headers=_agent_headers(code, created["token"]),
        json={"instance_id": unassigned.id, "lines": ["hello"]},
    )
    assert logs.status_code == 403
    assert logs.json()["code"] == "EDGE_INSTANCE_NOT_ASSIGNED"


def test_remove_task_report_completes_after_unassign(
    client, db, admin, auth_headers
):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    code = created["node"]["code"]
    driver = _make_driver(db, admin.tenant_id)
    instance = _make_instance(db, admin.tenant_id, driver)
    task = EdgeTask(
        tenant_id=admin.tenant_id,
        node_id=node_id,
        instance_id=instance.id,
        action="remove",
    )
    db.add(task)
    db.commit()

    response = client.post(
        "/api/v1/edge/agent/report",
        headers=_agent_headers(code, created["token"]),
        json={
            "task_id": task.id,
            "instance_id": instance.id,
            "status": "succeeded",
            "progress": 100,
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["instance_status"] == "removed"
    db.refresh(task)
    assert task.status == "succeeded"
    db.refresh(instance)
    assert instance.edge_node_id is None

    without_task = client.post(
        "/api/v1/edge/agent/report",
        headers=_agent_headers(code, created["token"]),
        json={"instance_id": instance.id, "status": "running", "progress": 10},
    )
    assert without_task.status_code == 403


def test_agent_tasks_returns_only_open_tasks_newest_first(
    client, db, admin, auth_headers
):
    created = _create_node(client, auth_headers)
    node_id = created["node"]["id"]
    code = created["node"]["code"]
    driver = _make_driver(db, admin.tenant_id)
    instance = _make_instance(
        db, admin.tenant_id, driver, edge_node_id=node_id
    )

    pending = EdgeTask(
        tenant_id=admin.tenant_id,
        node_id=node_id,
        instance_id=instance.id,
        action="install",
    )
    running = EdgeTask(
        tenant_id=admin.tenant_id,
        node_id=node_id,
        instance_id=instance.id,
        action="start",
        status="running",
    )
    finished = EdgeTask(
        tenant_id=admin.tenant_id,
        node_id=node_id,
        instance_id=instance.id,
        action="stop",
        status="succeeded",
    )
    db.add_all([pending, running, finished])
    db.commit()

    # A task owned by another node must never leak into this node's list.
    other = _create_node(client, auth_headers, code="edge-other")
    other_task = EdgeTask(
        tenant_id=admin.tenant_id,
        node_id=other["node"]["id"],
        instance_id=instance.id,
        action="install",
    )
    db.add(other_task)
    db.commit()

    headers = _agent_headers(code, created["token"])

    open_items = client.get("/api/v1/edge/agent/tasks", headers=headers)
    assert open_items.status_code == 200, open_items.text
    assert [item["id"] for item in open_items.json()["items"]] == [
        running.id,
        pending.id,
    ]
    first = open_items.json()["items"][0]
    assert set(first) == {
        "id",
        "instance_id",
        "action",
        "status",
        "created_at",
    }
    assert first["status"] == "running"

    pending_only = client.get(
        "/api/v1/edge/agent/tasks?status=pending", headers=headers
    )
    assert pending_only.status_code == 200
    assert [item["id"] for item in pending_only.json()["items"]] == [
        pending.id
    ]

    invalid = client.get(
        "/api/v1/edge/agent/tasks?status=succeeded", headers=headers
    )
    assert invalid.status_code == 422

    unauthenticated = client.get("/api/v1/edge/agent/tasks")
    assert unauthenticated.status_code == 401


def test_edge_node_list_and_detail_respect_site_scope(
    client, db, admin, auth_headers
):
    from induhub.modules.iam.models import UserRole
    from induhub.modules.site.models import Site

    site_a = Site(tenant_id=admin.tenant_id, code="EDGE-A", name="EDGE-A")
    site_b = Site(tenant_id=admin.tenant_id, code="EDGE-B", name="EDGE-B")
    db.add_all([site_a, site_b])
    db.commit()
    node_a = _create_node(client, auth_headers, code="edge-a", site_id=site_a.id)
    node_b = _create_node(client, auth_headers, code="edge-b", site_id=site_b.id)

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "site"
    relation.scope_id = site_a.id
    db.commit()

    listed = client.get("/api/v1/edge/nodes", headers=auth_headers)
    assert listed.status_code == 200
    assert [item["code"] for item in listed.json()["items"]] == ["edge-a"]

    own = client.get(
        f"/api/v1/edge/nodes/{node_a['node']['id']}", headers=auth_headers
    )
    assert own.status_code == 200
    foreign = client.get(
        f"/api/v1/edge/nodes/{node_b['node']['id']}", headers=auth_headers
    )
    assert foreign.status_code == 403
