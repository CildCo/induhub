"""Read-only per-device data-flow timeline (Phase C task 2)."""

from datetime import UTC, datetime, timedelta

from induhub.modules.command.models import DeviceCommand
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.models import Device
from induhub.modules.event.models import DeviceEvent
from induhub.modules.iam.models import UserRole
from induhub.modules.ota.models import OtaJob, OtaPackage, OtaTarget
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.rules.models import (
    Alarm,
    NotificationChannel,
    NotificationDelivery,
    Rule,
    RuleExecution,
)
from induhub.modules.shadow.models import DeviceShadow
from induhub.modules.telemetry.models import Reading
from induhub.modules.tenant.models import Tenant

BASE = datetime(2026, 11, 25, 8, 0, tzinfo=UTC)


def _default_tenant(db) -> Tenant:
    return db.query(Tenant).filter_by(code="default").one()


def _seed_device(db, *, tenant: Tenant | None = None, code: str = "DEV-1"):
    tenant = tenant or _default_tenant(db)
    product = Product(tenant_id=tenant.id, code=f"P-{code}", name=code)
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=code,
        name=code,
        lifecycle_status="active",
    )
    db.add(device)
    db.commit()
    return tenant, device


def _seed_point(db, device: Device, code: str = "T01") -> Point:
    point = Point(
        tenant_id=device.tenant_id,
        device_id=device.id,
        code=code,
        name=code,
    )
    db.add(point)
    db.commit()
    return point


def _seed_rule(db, tenant_id: int) -> Rule:
    rule = Rule(
        tenant_id=tenant_id,
        name="高温规则",
        trigger={},
        condition={},
        actions=[],
        severity="critical",
    )
    db.add(rule)
    db.commit()
    return rule


def _get_timeline(client, device: Device, headers, query: str = ""):
    return client.get(f"/api/v1/devices/{device.id}/timeline{query}", headers=headers)


def test_timeline_merges_core_sources_in_desc_order(client, db, auth_headers):
    tenant, device = _seed_device(db)
    point = _seed_point(db, device)

    db.add(
        Reading(
            tenant_id=tenant.id,
            device_id=device.id,
            point_id=point.id,
            time=BASE + timedelta(hours=1),
            value_double=23.5,
            quality=0,
            received_ts=BASE + timedelta(hours=1),
        )
    )
    db.add(
        DeviceEvent(
            tenant_id=tenant.id,
            device_id=device.id,
            event_key="overheat",
            level="warning",
            params={"temperature": 30},
            device_ts=BASE + timedelta(hours=2),
        )
    )
    db.add(
        DeviceCommand(
            command_id="cmd-1",
            tenant_id=tenant.id,
            device_id=device.id,
            service="reboot",
            params={},
            status="success",
            requested_at=BASE + timedelta(hours=3),
            expires_at=BASE + timedelta(hours=4),
        )
    )
    rule = _seed_rule(db, tenant.id)
    db.add(
        Alarm(
            tenant_id=tenant.id,
            rule_id=rule.id,
            device_id=device.id,
            fingerprint="fp-1",
            severity="critical",
            status="active",
            message="温度过高",
            labels={},
            first_triggered_at=BASE + timedelta(hours=4),
            last_triggered_at=BASE + timedelta(hours=4),
        )
    )
    db.commit()

    response = _get_timeline(client, device, auth_headers)
    assert response.status_code == 200, response.text
    items = response.json()["items"]

    assert [item["kind"] for item in items] == [
        "alarm",
        "command",
        "event",
        "telemetry",
    ]
    times = [item["time"] for item in items]
    assert times == sorted(times, reverse=True)
    assert all(item["time"].endswith("Z") or item["time"].endswith("+00:00") for item in items)

    alarm, command, event, telemetry = items
    assert alarm["title"] == "温度过高"
    assert alarm["detail"] == "critical/active"
    assert alarm["status"] == "active"

    assert command["title"] == "命令 reboot"
    assert command["detail"] == "success"
    assert command["status"] == "success"

    assert event["title"] == "overheat (warning)"
    assert '"temperature": 30' in event["detail"]
    assert event["status"] == "warning"

    assert telemetry["title"] == "T01 = 23.5"
    assert telemetry["detail"].startswith("2026-11-25T09:00:00")
    assert telemetry["status"] == "ok"


def test_timeline_includes_secondary_sources(client, db, auth_headers):
    tenant, device = _seed_device(db, code="DEV-2")
    rule = _seed_rule(db, tenant.id)

    db.add(
        DeviceShadow(
            tenant_id=tenant.id,
            device_id=device.id,
            reported={"power": "on"},
            desired={},
            version=3,
            updated_at=BASE + timedelta(hours=1),
        )
    )
    db.add(
        RuleExecution(
            tenant_id=tenant.id,
            rule_id=rule.id,
            device_id=device.id,
            matched=True,
            error=None,
            summary={},
            created_at=BASE + timedelta(hours=2),
        )
    )
    alarm = Alarm(
        tenant_id=tenant.id,
        rule_id=rule.id,
        device_id=device.id,
        fingerprint="fp-2",
        severity="warning",
        status="acknowledged",
        message="压力偏高",
        labels={},
        first_triggered_at=BASE,
        last_triggered_at=BASE,
    )
    channel = NotificationChannel(
        tenant_id=tenant.id,
        name="hook",
        type="webhook",
        config_encrypted="{}",
    )
    db.add_all([alarm, channel])
    db.flush()
    db.add(
        NotificationDelivery(
            tenant_id=tenant.id,
            alarm_id=alarm.id,
            channel_id=channel.id,
            status="sent",
            attempts=1,
            created_at=BASE + timedelta(hours=3),
            next_attempt_at=BASE + timedelta(hours=3),
        )
    )
    package = OtaPackage(
        tenant_id=tenant.id,
        name="fw",
        version="1.0.0",
        file_name="fw.bin",
        size_bytes=10,
        sha256="a" * 64,
        signature="sig",
        storage_path="fw/fw.bin",
    )
    db.add(package)
    db.flush()
    job = OtaJob(tenant_id=tenant.id, package_id=package.id, name="rollout")
    db.add(job)
    db.flush()
    db.add(
        OtaTarget(
            tenant_id=tenant.id,
            job_id=job.id,
            device_id=device.id,
            status="success",
            progress=100,
            updated_at=BASE + timedelta(hours=4),
        )
    )
    db.add(
        DeviceCertificate(
            tenant_id=tenant.id,
            device_id=device.id,
            serial="SERIAL-1",
            subject_cn="dev-2",
            fingerprint_sha256="b" * 64,
            not_before=BASE,
            not_after=BASE + timedelta(days=365),
            status="active",
            created_at=BASE + timedelta(hours=5),
        )
    )
    db.commit()

    response = _get_timeline(client, device, auth_headers)
    assert response.status_code == 200, response.text
    items = response.json()["items"]

    assert [item["kind"] for item in items] == [
        "certificate",
        "ota",
        "delivery",
        "rule",
        "shadow",
        "alarm",
    ]
    certificate, ota, delivery, rule_item, shadow, alarm_item = items

    assert certificate["title"] == "证书 SERIAL-1"
    assert "有效期至" in certificate["detail"]
    assert certificate["status"] == "active"

    assert ota["title"] == f"OTA 任务 #{job.id}"
    assert ota["detail"] == "success 100%"
    assert ota["status"] == "success"

    assert delivery["title"] == "通知 hook"
    assert delivery["detail"] == "sent, attempts 1"
    assert delivery["status"] == "sent"

    assert rule_item["title"] == "规则求值"
    assert rule_item["detail"] == "matched"
    assert rule_item["status"] == "matched"

    assert shadow["title"] == "影子更新"
    assert shadow["detail"] == "版本 v3"
    assert shadow["status"] == "ok"

    assert alarm_item["title"] == "压力偏高"
    assert alarm_item["detail"] == "warning/acknowledged"


def test_timeline_is_tenant_isolated(client, db, auth_headers):
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.commit()
    _, other_device = _seed_device(db, tenant=other, code="DEV-OTHER")

    response = _get_timeline(client, other_device, auth_headers)
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_timeline_denies_out_of_scope_device(client, db, admin, auth_headers):
    _, allowed = _seed_device(db, code="DEV-A")
    _, denied = _seed_device(db, code="DEV-B")
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device"
    relation.scope_id = allowed.id
    db.commit()

    allowed_response = _get_timeline(client, allowed, auth_headers)
    assert allowed_response.status_code == 200

    denied_response = _get_timeline(client, denied, auth_headers)
    assert denied_response.status_code == 403
    assert denied_response.json()["code"] == "PERM_DENIED"


def test_timeline_respects_limit(client, db, auth_headers):
    tenant, device = _seed_device(db, code="DEV-LIMIT")
    point = _seed_point(db, device)
    for index in range(5):
        db.add(
            Reading(
                tenant_id=tenant.id,
                device_id=device.id,
                point_id=point.id,
                time=BASE + timedelta(minutes=index),
                value_double=index,
                quality=0,
                received_ts=BASE + timedelta(minutes=index),
            )
        )
    db.commit()

    response = _get_timeline(client, device, auth_headers, "?limit=2")
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 2
    assert [item["title"] for item in items] == ["T01 = 4", "T01 = 3"]

    for bad in ("0", "101"):
        rejected = _get_timeline(client, device, auth_headers, f"?limit={bad}")
        assert rejected.status_code == 422


def test_timeline_empty_device_returns_empty_list(client, db, auth_headers):
    _, device = _seed_device(db, code="DEV-EMPTY")

    response = _get_timeline(client, device, auth_headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"items": []}
