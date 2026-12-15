"""Write safety, retention, pagination, dashboard entities and key rotation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from induhub.collector.models import TagConfig
from induhub.core.crypto import decrypt_text_with_key, encrypt_text_with_key
from induhub.core.security import create_access_token, hash_password
from induhub.modules.audit.models import AuditEvent
from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.models import Device
from induhub.modules.driver.models import DriverWrite
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.report.models import ReportDefinition, ReportRun
from induhub.modules.rules.models import MaintenanceWindow
from induhub.modules.telemetry.models import Reading, ReadingLatest
from induhub.modules.tenant import retention_service
from induhub.modules.tenant.models import TenantRetention
from induhub.tools.rotate_config_key import rotate


def _instance(client, auth_headers, *, code="WRITE-1"):
    client.post("/api/v1/collector-catalog/ensure", headers=auth_headers)
    drivers = client.get("/api/v1/drivers", headers=auth_headers).json()["items"]
    driver = next(item for item in drivers if item["code"] == "modbus-tcp")
    response = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": f"Instance {code}",
            "device_code": code,
            "runtime": "python",
            "config": {
                "host": "127.0.0.1",
                "port": 502,
                "unit_id": 1,
                "device_code": code,
            },
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _tag(client, auth_headers, instance_id, **overrides):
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


def _approver(db, admin) -> dict:
    role = Role(
        tenant_id=admin.tenant_id,
        code="approver",
        name="Approver",
        permissions=["*"],
    )
    user = User(
        tenant_id=admin.tenant_id,
        username="approver",
        email="approver@example.com",
        password_hash=hash_password("approve123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
            scope_id=admin.tenant_id,
        )
    )
    db.commit()
    return {
        "Authorization": "Bearer "
        + create_access_token(user.id, user.tenant_id)
    }


def test_write_approval_two_person_flow(client, auth_headers, admin, db):
    instance = _instance(client, auth_headers)
    tag = _tag(
        client,
        auth_headers,
        instance["id"],
        requires_approval=True,
    )
    direct = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 10},
    )
    assert direct.status_code == 409
    assert direct.json()["code"] == "APPROVAL_REQUIRED"

    request = client.post(
        "/api/v1/approvals/write",
        headers=auth_headers,
        json={
            "instance_id": instance["id"],
            "tag_id": tag["id"],
            "value": 10,
            "reason": "联锁检修",
        },
    )
    assert request.status_code == 201, request.text
    approval_id = request.json()["id"]

    own = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=auth_headers,
        json={"note": "self"},
    )
    assert own.status_code == 409

    approver = _approver(db, admin)
    approved = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=approver,
        json={"note": "ok"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    executed = client.post(
        f"/api/v1/approvals/{approval_id}/execute",
        headers=auth_headers,
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["status"] == "executed"
    assert executed.json()["result"]["write_id"].startswith("wr_")

    db.expire_all()
    write = db.scalar(
        select(DriverWrite).where(DriverWrite.tag_id == tag["id"])
    )
    assert write is not None
    assert write.approval_id == approval_id


def test_device_maintenance_window_blocks_write(client, auth_headers, db):
    instance = _instance(client, auth_headers, code="WRITE-MW")
    tag = _tag(client, auth_headers, instance["id"])
    device = db.scalar(select(Device).where(Device.code == "WRITE-MW"))
    now = datetime.now(UTC)
    db.add(
        MaintenanceWindow(
            tenant_id=device.tenant_id,
            name="检修",
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=1),
            scope_type="device",
            scope_id=device.id,
            write_policy="block",
            enabled=True,
        )
    )
    db.commit()

    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 10},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "WRITE_MAINTENANCE_BLOCKED"


def test_interlock_blocks_until_source_recovers(client, auth_headers, db):
    instance = _instance(client, auth_headers, code="WRITE-IL")
    tag = _tag(client, auth_headers, instance["id"])
    device = db.scalar(select(Device).where(Device.code == "WRITE-IL"))
    point = Point(
        tenant_id=device.tenant_id,
        device_id=device.id,
        code="SRC",
        name="SRC",
        data_type="number",
    )
    db.add(point)
    db.flush()
    now = datetime.now(UTC)
    latest = ReadingLatest(
        tenant_id=device.tenant_id,
        device_id=device.id,
        point_id=point.id,
        value_double=1.0,
        quality=0,
        device_ts=now,
        received_ts=now,
    )
    db.add(latest)
    db.commit()

    created = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags/{tag['id']}/interlocks",
        headers=auth_headers,
        json={
            "source_point_code": "SRC",
            "operator": "eq",
            "threshold": 1,
            "action": "block",
            "message": "设备运行中",
        },
    )
    assert created.status_code == 201, created.text

    blocked = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 10},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "WRITE_INTERLOCK_BLOCKED"

    latest.value_double = 0.0
    latest.received_ts = datetime.now(UTC)
    db.commit()
    allowed = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag["id"], "value": 10},
    )
    assert allowed.status_code == 201, allowed.text


def test_retention_cleanup_removes_old_rows(client, auth_headers, admin, db):
    product = Product(
        tenant_id=admin.tenant_id, code="RET-P", name="Retention"
    )
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=admin.tenant_id,
        product_id=product.id,
        code="RET-1",
        name="Retention",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    point = Point(
        tenant_id=admin.tenant_id,
        device_id=device.id,
        code="T01",
        name="T01",
        data_type="number",
    )
    db.add(point)
    db.flush()
    now = datetime.now(UTC)
    old = now - timedelta(days=10)
    db.add_all(
        [
            Reading(
                tenant_id=admin.tenant_id,
                device_id=device.id,
                point_id=point.id,
                time=old,
                value_double=1.0,
                quality=0,
                received_ts=old,
            ),
            Reading(
                tenant_id=admin.tenant_id,
                device_id=device.id,
                point_id=point.id,
                time=now,
                value_double=2.0,
                quality=0,
                received_ts=now,
            ),
        ]
    )
    definition = ReportDefinition(
        tenant_id=admin.tenant_id,
        name="ret",
        device_ids=[device.id],
        point_codes=["T01"],
    )
    db.add(definition)
    db.flush()
    db.add_all(
        [
            ReportRun(
                tenant_id=admin.tenant_id,
                definition_id=definition.id,
                status="completed",
                period_start=old,
                period_end=old,
                created_at=old,
            ),
            ReportRun(
                tenant_id=admin.tenant_id,
                definition_id=definition.id,
                status="completed",
                period_start=now,
                period_end=now,
                created_at=now,
            ),
        ]
    )
    db.add_all(
        [
            AuditEvent(tenant_id=admin.tenant_id, time=old, action="old"),
            AuditEvent(tenant_id=admin.tenant_id, time=now, action="new"),
        ]
    )
    db.add(
        TenantRetention(
            tenant_id=admin.tenant_id,
            raw_days=1,
            report_days=1,
            audit_days=1,
            enabled=True,
        )
    )
    db.commit()

    totals = retention_service.cleanup(db, now=now)
    assert totals["readings"] == 1
    assert totals["reports"] == 1
    assert totals["audit"] == 1
    assert db.scalar(select(func_count(Reading))) == 1
    assert db.scalar(select(func_count(ReportRun))) == 1
    assert db.scalar(select(func_count(AuditEvent))) == 1


def func_count(model):
    from sqlalchemy import func

    return func.count(model.id if hasattr(model, "id") else model.time)


def test_device_list_paginates_and_filters(client, auth_headers, admin, db):
    product = Product(
        tenant_id=admin.tenant_id, code="PAGE-P", name="Page"
    )
    db.add(product)
    db.flush()
    for code in ("ALPHA-1", "ALPHA-2", "BETA-1"):
        db.add(
            Device(
                tenant_id=admin.tenant_id,
                product_id=product.id,
                code=code,
                name=code,
                lifecycle_status="active",
            )
        )
    db.commit()

    first = client.get(
        "/api/v1/devices",
        headers=auth_headers,
        params={"q": "ALPHA", "page": 1, "page_size": 1, "sort": "code"},
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["total"] == 2
    assert [item["code"] for item in body["items"]] == ["ALPHA-1"]

    second = client.get(
        "/api/v1/devices",
        headers=auth_headers,
        params={"q": "ALPHA", "page": 2, "page_size": 1, "sort": "code"},
    )
    assert [item["code"] for item in second.json()["items"]] == ["ALPHA-2"]

    everything = client.get("/api/v1/devices", headers=auth_headers)
    assert everything.json()["total"] >= 3


def test_dashboard_entity_alias_resolution_and_public_scope(
    client, auth_headers, admin, db
):
    product = Product(
        tenant_id=admin.tenant_id, code="DASH-P", name="Dash"
    )
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=admin.tenant_id,
        product_id=product.id,
        code="DASH-1",
        name="Dash 1",
        lifecycle_status="active",
    )
    other = Device(
        tenant_id=admin.tenant_id,
        product_id=product.id,
        code="DASH-2",
        name="Dash 2",
        lifecycle_status="active",
    )
    db.add_all([device, other])
    db.commit()

    created = client.post(
        "/api/v1/dashboards",
        headers=auth_headers,
        json={
            "code": "entity-dash",
            "name": "Entity dash",
            "layout": {},
            "widgets": [],
            "variables": [],
            "entities": [
                {
                    "key": "line_a",
                    "name": "A 线",
                    "selector": {"type": "device", "id": device.id},
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    dashboard = created.json()
    assert dashboard["entities"][0]["key"] == "line_a"

    resolved = client.get(
        f"/api/v1/dashboards/{dashboard['id']}/entities",
        headers=auth_headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["items"][0]["device_ids"] == [device.id]

    share = client.post(
        f"/api/v1/dashboards/{dashboard['id']}/share",
        headers=auth_headers,
    )
    token = share.json()["token"]
    public = client.get(f"/api/v1/public/dashboards/{token}/entities")
    assert public.status_code == 200
    assert public.json()["items"][0]["device_ids"] == [device.id]

    denied = client.get(
        f"/api/v1/public/dashboards/{token}/latest",
        params={"device_id": other.id},
    )
    assert denied.status_code == 403


def test_config_key_rotation_reencrypts_rows(db):
    engine = db.get_bind()
    old_key = "old-config-key"
    new_key = "new-config-key"
    ciphertext = encrypt_text_with_key('{"token":"secret"}', old_key)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO driver_channel "
                "(tenant_id, name, protocol, config, created_at) "
                "VALUES (1, 'rot', 'mqtt', :config, :created)"
            ),
            {"config": ciphertext, "created": datetime.now(UTC)},
        )
    stats = rotate(engine, old_key, new_key)
    assert stats.rotated == 1
    with engine.begin() as conn:
        stored = conn.execute(
            text("SELECT config FROM driver_channel WHERE name = 'rot'")
        ).scalar_one()
    assert decrypt_text_with_key(stored, new_key) == '{"token":"secret"}'


def test_dashboard_model_keeps_entities_column():
    assert "entities" in Dashboard.__table__.columns


def test_telemetry_backfill_writes_without_rules(client, auth_headers, admin, db):
    from induhub.modules.telemetry.models import Reading

    product = Product(tenant_id=admin.tenant_id, code="BF-P", name="BF")
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=admin.tenant_id,
        product_id=product.id,
        code="BF-1",
        name="BF",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    point = Point(
        tenant_id=admin.tenant_id,
        device_id=device.id,
        code="T01",
        name="T01",
        data_type="number",
    )
    db.add(point)
    db.commit()

    response = client.post(
        f"/api/v1/devices/{device.id}/readings/backfill",
        headers=auth_headers,
        json={
            "rows": [
                {
                    "point_code": "T01",
                    "time": "2026-12-06T08:00:00Z",
                    "value": 12.5,
                }
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] == 1
    assert db.scalar(select(Reading).where(Reading.device_id == device.id))


def test_platform_health_reports_worker_and_queues(
    client, auth_headers, admin, db
):
    from datetime import UTC, datetime

    from induhub.modules.worker import heartbeat

    heartbeat.beat(
        db,
        "test-worker",
        datetime.now(UTC),
        {"commands": {"ok": True}},
    )
    response = client.get(
        "/api/v1/system/platform-health", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["workers"][0]["worker_id"] == "test-worker"
    assert "active_alarms" in body


def test_notification_template_renders_placeholders():
    from induhub.modules.rules.delivery import _render

    payload = {
        "alarm_id": 7,
        "device": {"code": "DEV-1"},
        "rule": {"name": "高温"},
        "severity": "critical",
        "status": "active",
        "message": "温度过高",
        "occurred_at": "2026-12-07T08:00:00Z",
    }
    assert _render("${device_code}: ${message}", payload) == "DEV-1: 温度过高"


def test_new_protocol_drivers_are_registered():
    from induhub.collector.drivers import (
        EtherNetIpDriver,
        SnmpDriver,
        create_driver,
    )

    assert isinstance(create_driver("snmp", {"host": "127.0.0.1"}), SnmpDriver)
    assert isinstance(
        create_driver("ethernet-ip", {"host": "127.0.0.1"}), EtherNetIpDriver
    )
    assert create_driver(
        "mitsubishi-modbus", {"host": "127.0.0.1"}
    ).protocol == "mitsubishi-modbus"
    from induhub.collector.drivers import BacnetDriver, Iec104Driver

    assert isinstance(
        create_driver("bacnet", {"host": "127.0.0.1"}), BacnetDriver
    )
    assert isinstance(
        create_driver("iec104", {"host": "127.0.0.1"}), Iec104Driver
    )


def test_deploy_approval_two_person_flow(client, auth_headers, admin, db):
    instance = _instance(client, auth_headers, code="DEPLOY-APR")
    _tag(client, auth_headers, instance["id"])
    toggle = client.put(
        f"/api/v1/driver-instances/{instance['id']}/deploy-approval",
        headers=auth_headers,
        json={"enabled": True},
    )
    assert toggle.status_code == 200, toggle.text

    blocked = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
        json={},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "APPROVAL_REQUIRED"

    request = client.post(
        "/api/v1/approvals/deploy",
        headers=auth_headers,
        json={
            "instance_id": instance["id"],
            "action": "deploy",
            "reason": "部署审批",
        },
    )
    assert request.status_code == 201, request.text
    approval_id = request.json()["id"]
    approver = _approver(db, admin)
    approved = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=approver,
        json={"note": "ok"},
    )
    assert approved.status_code == 200, approved.text
    executed = client.post(
        f"/api/v1/approvals/{approval_id}/execute",
        headers=auth_headers,
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["result"]["deployed_revision"] >= 1


def test_snmp_driver_reads_value(monkeypatch):
    import asyncio

    from induhub.collector.drivers import snmp

    class Value:
        def prettyPrint(self):
            return "42"

    async def fake_get(*args, **kwargs):
        return None, None, 0, [(None, Value())]

    monkeypatch.setattr(snmp, "get_cmd", fake_get)
    driver = snmp.SnmpDriver({"host": "127.0.0.1"})
    driver.target = object()
    tag = TagConfig(
        id=1,
        name="T01",
        address="1.3.6.1.2.1.1.3.0",
        data_type="int",
        cycle_ms=1000,
        acquisition_mode="cyclic",
        access="read",
        point_code="T01",
    )
    readings = asyncio.run(driver.read([tag]))
    assert readings[0].value == 42
    assert readings[0].quality == "good"


def test_ethernet_ip_driver_reads_tag():
    from induhub.collector.drivers import ethernet_ip

    class Result:
        error = None
        value = 7

    class FakePlc:
        def read(self, *tags):
            return [Result() for _ in tags]

    driver = ethernet_ip.EtherNetIpDriver({"host": "127.0.0.1"})
    driver._plc = FakePlc()
    tag = TagConfig(
        id=1,
        name="T01",
        address="Motor1.Speed",
        data_type="int",
        cycle_ms=1000,
        acquisition_mode="cyclic",
        access="read",
        point_code="T01",
    )
    readings = driver._read_sync([tag])
    assert readings[0].value == 7
    assert readings[0].quality == "good"


def test_bacnet_and_iec104_address_parsing():
    from induhub.collector.drivers.bacnet import parse_bacnet_address
    from induhub.collector.drivers.iec104 import parse_iec104_address

    assert parse_bacnet_address("analog-input,1:present-value") == (
        "analog-input,1",
        "present-value",
    )
    assert parse_bacnet_address("binary-value,7") == (
        "binary-value,7",
        "present-value",
    )
    assert parse_iec104_address("M_ME_NC_1:1001") == ("M_ME_NC_1", 1001)
    assert parse_iec104_address("1001", "real") == ("M_ME_NC_1", 1001)
