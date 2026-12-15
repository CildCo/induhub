"""Driver writes, deploy history and rollback."""

from __future__ import annotations

from sqlalchemy import select

from induhub.modules.driver import write_service
from induhub.modules.driver.models import (
    DriverDeploy,
    DriverInstance,
    DriverTraceEvent,
    DriverWrite,
)
from induhub.modules.outbox.models import MqttOutbox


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
            "name": "Write collector",
            "device_code": "WRITE-1",
            "runtime": runtime,
            "config": {
                "host": "127.0.0.1",
                "port": 502,
                "unit_id": 1,
                "device_code": "WRITE-1",
            },
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _add_tag(client, auth_headers, instance_id, **overrides):
    payload = {
        "name": "T01",
        "address": "HR:0",
        "data_type": "uint16",
        "cycle_ms": 1000,
        "point_code": "T01",
        "access": "readwrite",
        "write_min": 0,
        "write_max": 100,
    }
    payload.update(overrides)
    response = client.post(
        f"/api/v1/driver-instances/{instance_id}/tags",
        headers=auth_headers,
        json=payload,
    )
    assert response.status_code == 201, response.text
    tag = response.json()
    deployed = client.post(
        f"/api/v1/driver-instances/{instance_id}/deploy",
        headers=auth_headers,
    )
    assert deployed.status_code == 200, deployed.text
    return tag


def test_write_requires_writable_access_and_confirm(client, auth_headers, db):
    instance = _create_instance(client, auth_headers)
    tag = _add_tag(
        client, auth_headers, instance["id"], access="read", name="READONLY"
    )
    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 10},
    )
    assert response.status_code == 422
    assert "未开放写入" in response.text

    tag = _add_tag(
        client,
        auth_headers,
        instance["id"],
        access="readwrite",
        write_confirm=True,
        name="CONFIRM",
        point_code="CONFIRM",
    )
    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 10},
    )
    assert response.status_code == 422
    assert "二次确认" in response.text


def test_write_validates_range_and_creates_outbox(client, auth_headers, db):
    instance = _create_instance(client, auth_headers)
    tag = _add_tag(client, auth_headers, instance["id"])
    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 200},
    )
    assert response.status_code == 422
    assert "高于上限" in response.text

    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"point_code": "T01", "value": 42},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["value"] == 42

    outbox = db.scalar(
        select(MqttOutbox).where(
            MqttOutbox.reference_type == "driver_write",
            MqttOutbox.reference_id == body["id"],
        )
    )
    assert outbox is not None
    assert outbox.topic == write_service.WRITE_TOPIC
    assert outbox.payload["write_id"] == body["write_id"]


def test_write_result_updates_readback(client, auth_headers, db):
    instance = _create_instance(client, auth_headers)
    tag = _add_tag(client, auth_headers, instance["id"])
    body = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 42},
    ).json()
    row = db.scalar(
        select(DriverWrite).where(DriverWrite.write_id == body["write_id"])
    )
    accepted = write_service.handle_result(
        db,
        {
            "write_id": body["write_id"],
            "tenant_id": row.tenant_id,
            "driver_instance_id": instance["id"],
            "status": "verified",
            "readback": 42,
        },
    )
    assert accepted == 1
    db.refresh(row)
    assert row.status == "verified"
    assert row.readback == 42


def test_write_rate_limit_is_enforced(client, auth_headers, monkeypatch):
    from induhub.core.config import settings

    instance = _create_instance(client, auth_headers)
    tag = _add_tag(client, auth_headers, instance["id"])
    monkeypatch.setattr(settings, "driver_write_rate_limit", 1)
    first = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 10},
    )
    assert first.status_code == 201, first.text
    second = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 11},
    )
    assert second.status_code == 429


def test_diagnostics_include_live_values_and_logs(client, auth_headers):
    instance = _create_instance(client, auth_headers)
    _add_tag(client, auth_headers, instance["id"])
    response = client.get(
        f"/api/v1/driver-instances/{instance['id']}/diagnostics",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["live"] == []
    assert body["logs"] == []


def test_trace_pcap_export_for_modbus(client, auth_headers, db):
    instance = _create_instance(client, auth_headers)
    _add_tag(client, auth_headers, instance["id"])
    row = db.get(DriverInstance, instance["id"])
    row.trace_enabled = True
    db.add(
        DriverTraceEvent(
            tenant_id=row.tenant_id,
            driver_instance_id=row.id,
            direction="down",
            kind="raw",
            payload={
                "protocol": "modbus-tcp",
                "hex": "00 01 00 00 00 06 01 03 00 00 00 01",
            },
        )
    )
    db.add(
        DriverTraceEvent(
            tenant_id=row.tenant_id,
            driver_instance_id=row.id,
            direction="up",
            kind="raw",
            payload={
                "protocol": "modbus-tcp",
                "hex": "00 01 00 00 00 05 01 03 02 00 2A",
            },
        )
    )
    db.commit()
    response = client.get(
        f"/api/v1/driver-instances/{instance['id']}/trace/export.pcap",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/vnd.tcpdump.pcap"
    assert response.content[:4] == b"\xd4\xc3\xb2\xa1"
    assert bytes.fromhex("000100000006010300000001") in response.content


def test_switch_runtime_stops_instance(client, auth_headers):
    instance = _create_instance(client, auth_headers, runtime="node-red")
    response = client.put(
        f"/api/v1/driver-instances/{instance['id']}/runtime",
        headers=auth_headers,
        json={"runtime": "python"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["runtime"] == "python"
    assert body["status"] == "stopped"


def test_log_retention_can_be_configured_per_instance(client, auth_headers):
    instance = _create_instance(client, auth_headers)
    response = client.put(
        f"/api/v1/driver-instances/{instance['id']}/log-retention",
        headers=auth_headers,
        json={"rows": 100, "days": 3},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"rows": 100, "days": 3}
    detail = client.get(
        f"/api/v1/driver-instances/{instance['id']}", headers=auth_headers
    ).json()
    assert detail["log_retention_rows"] == 100
    assert detail["log_retention_days"] == 3
    invalid = client.put(
        f"/api/v1/driver-instances/{instance['id']}/log-retention",
        headers=auth_headers,
        json={"rows": 10, "days": 0},
    )
    assert invalid.status_code == 422


def test_deploy_history_and_rollback(client, auth_headers, db):
    instance = _create_instance(client, auth_headers)
    tag = _add_tag(client, auth_headers, instance["id"])
    deployed = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
    )
    assert deployed.status_code == 200, deployed.text
    first_revision = deployed.json()["deploy_revision"]

    client.put(
        f"/api/v1/driver-instances/{instance['id']}/tags/{tag['id']}",
        headers=auth_headers,
        json={"cycle_ms": 5000},
    )
    second = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
    )
    assert second.status_code == 200, second.text

    history = client.get(
        f"/api/v1/driver-instances/{instance['id']}/deploy/history",
        headers=auth_headers,
    )
    assert history.status_code == 200
    assert [item["revision"] for item in history.json()["items"]][:2] == [
        first_revision + 1,
        first_revision,
    ]

    rolled = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy/rollback",
        headers=auth_headers,
        json={"revision": first_revision},
    )
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["deploy_revision"] == first_revision + 2
    restored = client.get(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
    ).json()["items"][0]
    assert restored["cycle_ms"] == 1000
    row = db.scalar(
        select(DriverDeploy).where(
            DriverDeploy.driver_instance_id == instance["id"],
            DriverDeploy.revision == first_revision + 2,
        )
    )
    assert row is not None and row.rolled_back_from == first_revision
