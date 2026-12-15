"""Internal reading and health ingest tests (P1-C1 Task 3)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.modules.device.models import DeviceCredential, hashed_secret
from induhub.modules.driver.internal_ingest import (
    cleanup_ingest_batches,
    handle_driver_health,
    handle_internal_driver_log,
    handle_internal_reading,
    handle_internal_readings_batch,
    handle_internal_trace,
)
from induhub.modules.driver.models import (
    Driver,
    DriverHealth,
    DriverIngestBatch,
    DriverInstance,
    DriverLog,
    DriverTraceEvent,
)
from induhub.modules.product.models import Product
from induhub.modules.telemetry.models import Reading, ReadingLatest
from induhub.modules.tenant.models import Tenant

TS = "2026-11-20T08:30:00Z"


def _seed(
    db,
    *,
    tenant_code: str = "TA",
    device_code: str = "D-1",
    point_code: str = "T01",
    tenant_status: str = "active",
    device_status: str = "active",
    instance_status: str = "running",
):
    from induhub.modules.device.models import Device
    from induhub.modules.point.models import Point

    tenant = Tenant(code=tenant_code, name=tenant_code, status=tenant_status)
    db.add(tenant)
    db.flush()
    product = Product(
        tenant_id=tenant.id, code=f"P-{tenant_code}", name=tenant_code, thing_model={}
    )
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code=device_code,
        name=device_code,
        lifecycle_status=device_status,
    )
    db.add(device)
    db.flush()
    point = Point(
        tenant_id=tenant.id, device_id=device.id, code=point_code, name=point_code
    )
    db.add(point)
    db.flush()
    driver = Driver(
        tenant_id=tenant.id,
        code=f"drv-{tenant_code}",
        name="driver",
        version="1.0.0",
        protocol="modbus",
        manifest={},
        checksum="sha256:x",
    )
    db.add(driver)
    db.flush()
    instance = DriverInstance(
        tenant_id=tenant.id,
        driver_id=driver.id,
        name=f"inst-{tenant_code}",
        config={},
        status=instance_status,
    )
    db.add(instance)
    db.commit()
    return SimpleNamespace(
        tenant=tenant,
        product=product,
        device=device,
        point=point,
        driver=driver,
        instance=instance,
    )


def _payload(seed, **overrides):
    payload = {
        "tenant_id": seed.tenant.id,
        "driver_instance_id": seed.instance.id,
        "device_code": seed.device.code,
        "point_code": seed.point.code,
        "ts": TS,
        "value": 23.5,
        "quality": "GOOD",
        "raw": {"field": "temperature"},
    }
    payload.update(overrides)
    return payload


def _assert_rejected(db, payload, code: str, status_code: int) -> None:
    with pytest.raises(AppError) as excinfo:
        handle_internal_reading(db, payload)
    assert excinfo.value.code == code
    assert excinfo.value.status_code == status_code
    db.rollback()
    assert db.query(Reading).count() == 0


# --- readings: happy path -------------------------------------------------


def test_valid_reading_writes_tenant_device_and_point(db):
    seed = _seed(db)
    assert handle_internal_reading(db, _payload(seed)) == 1

    reading = db.scalar(select(Reading).where(Reading.device_id == seed.device.id))
    assert reading.tenant_id == seed.tenant.id
    assert reading.point_id == seed.point.id
    assert reading.value_double == 23.5
    assert reading.quality == 0

    latest = db.scalar(
        select(ReadingLatest).where(ReadingLatest.device_id == seed.device.id)
    )
    assert latest.point_id == seed.point.id
    assert latest.value_double == 23.5

    device = db.get(type(seed.device), seed.device.id)
    assert device.connectivity_status == "online"


def test_quality_is_case_insensitive_and_defaults_to_good(db):
    seed = _seed(db)
    assert handle_internal_reading(db, _payload(seed, quality="bad")) == 1
    assert handle_internal_reading(
        db, _payload(seed, ts="2026-11-20T08:31:00Z")
    ) == 1

    rows = db.scalars(
        select(Reading).where(Reading.device_id == seed.device.id).order_by(Reading.time)
    ).all()
    assert [row.quality for row in rows] == [1, 0]


def test_duplicate_reading_returns_zero(db):
    seed = _seed(db)
    assert handle_internal_reading(db, _payload(seed)) == 1
    assert handle_internal_reading(db, _payload(seed)) == 0
    assert db.query(Reading).count() == 1


# --- readings: rejections -------------------------------------------------


def test_unknown_instance_is_not_found(db):
    seed = _seed(db)
    _assert_rejected(
        db,
        _payload(seed, driver_instance_id=9999),
        "INGEST_UNKNOWN_INSTANCE",
        404,
    )


def test_foreign_instance_is_forbidden(db):
    own = _seed(db, tenant_code="TA", device_code="D-A")
    other = _seed(db, tenant_code="TB", device_code="D-B")
    _assert_rejected(
        db,
        _payload(own, driver_instance_id=other.instance.id),
        "PERM_DENIED",
        403,
    )


def test_foreign_device_code_is_unknown(db):
    tenant_a, tenant_b = "TA", "TB"
    own = _seed(db, tenant_code=tenant_a, device_code="D-A")
    _seed(db, tenant_code=tenant_b, device_code="D-B")
    _assert_rejected(
        db, _payload(own, device_code="D-B"), "INGEST_UNKNOWN_DEVICE", 404
    )


def test_unknown_device_is_not_found(db):
    seed = _seed(db)
    _assert_rejected(
        db, _payload(seed, device_code="NOPE"), "INGEST_UNKNOWN_DEVICE", 404
    )


def test_unknown_point_is_unprocessable(db):
    seed = _seed(db)
    _assert_rejected(
        db, _payload(seed, point_code="NOPE"), "INGEST_UNKNOWN_POINT", 422
    )


def test_inactive_device_is_forbidden(db):
    seed = _seed(db, device_status="disabled")
    _assert_rejected(db, _payload(seed), "DEVICE_INACTIVE", 403)


def test_inactive_tenant_is_forbidden(db):
    seed = _seed(db, tenant_status="disabled")
    _assert_rejected(db, _payload(seed), "AUTH_TENANT_INVALID", 403)


def test_unknown_tenant_is_forbidden(db):
    seed = _seed(db)
    _assert_rejected(
        db, _payload(seed, tenant_id=9999), "AUTH_TENANT_INVALID", 403
    )


def test_foreign_tenant_reading_is_rejected(db):
    own = _seed(db, tenant_code="TA", device_code="D-A")
    other = _seed(db, tenant_code="TB", device_code="D-B")
    # A's device/point/instance are presented under B's tenant id.
    _assert_rejected(
        db, _payload(own, tenant_id=other.tenant.id), "PERM_DENIED", 403
    )
    # B's instance is presented under A's tenant id.
    _assert_rejected(
        db,
        _payload(own, driver_instance_id=other.instance.id),
        "PERM_DENIED",
        403,
    )


def test_stopped_instance_rejects_readings(db):
    seed = _seed(db, instance_status="stopped")
    _assert_rejected(
        db, _payload(seed), "INGEST_INSTANCE_NOT_RUNNING", 403
    )


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"ts": "not-a-timestamp"}, "INGEST_BAD_TIMESTAMP"),
        ({"quality": "MAYBE"}, "INGEST_BAD_QUALITY"),
        ({"value": {"nested": 1}}, "INGEST_BAD_VALUE"),
        ({"tenant_id": "1"}, "INGEST_BAD_PAYLOAD"),
        ({"device_code": "  "}, "INGEST_BAD_PAYLOAD"),
    ],
)
def test_bad_reading_payload_is_unprocessable(db, overrides, code):
    seed = _seed(db)
    _assert_rejected(db, _payload(seed, **overrides), code, 422)


def test_missing_timestamp_is_rejected(db):
    seed = _seed(db)
    payload = _payload(seed)
    del payload["ts"]
    _assert_rejected(db, payload, "INGEST_MISSING_TIMESTAMP", 422)


# --- health ---------------------------------------------------------------


def test_health_upsert_updates_health_and_instance(db):
    seed = _seed(db)
    assert (
        handle_driver_health(
            db,
            {
                "driver_instance_id": seed.instance.id,
                "status": "error",
                "last_error": "modbus timeout",
                "metrics": {"messages": 7},
            },
        )
        == 1
    )

    db.expire_all()
    health = db.scalar(
        select(DriverHealth).where(
            DriverHealth.driver_instance_id == seed.instance.id
        )
    )
    assert health.tenant_id == seed.tenant.id
    assert health.status == "error"
    assert health.last_error == "modbus timeout"
    assert health.metrics == {"messages": 7}
    assert db.get(DriverInstance, seed.instance.id).status == "error"

    assert (
        handle_driver_health(
            db,
            {
                "driver_instance_id": seed.instance.id,
                "status": "running",
                "metrics": {"messages": 8},
            },
        )
        == 1
    )
    db.expire_all()
    rows = db.scalars(
        select(DriverHealth).where(
            DriverHealth.driver_instance_id == seed.instance.id
        )
    ).all()
    assert len(rows) == 1
    assert rows[0].status == "running"
    assert rows[0].last_error is None
    assert rows[0].metrics == {"messages": 8}
    assert db.get(DriverInstance, seed.instance.id).status == "running"


def test_health_unknown_instance_is_not_found(db):
    with pytest.raises(AppError) as excinfo:
        handle_driver_health(
            db, {"driver_instance_id": 9999, "status": "running"}
        )
    assert excinfo.value.code == "INGEST_UNKNOWN_INSTANCE"
    assert excinfo.value.status_code == 404


def test_health_does_not_resurrect_stopped_instance(db):
    seed = _seed(db, instance_status="stopped")
    heartbeat = {
        "driver_instance_id": seed.instance.id,
        "status": "connected",
        "metrics": {"messages": 1},
    }

    assert handle_driver_health(db, heartbeat) == 0
    db.expire_all()
    assert db.get(DriverInstance, seed.instance.id).status == "stopped"
    assert (
        db.scalar(
            select(DriverHealth).where(
                DriverHealth.driver_instance_id == seed.instance.id
            )
        )
        is None
    )

    instance = db.get(DriverInstance, seed.instance.id)
    instance.status = "running"
    db.commit()

    assert handle_driver_health(db, heartbeat) == 1
    db.expire_all()
    health = db.scalar(
        select(DriverHealth).where(
            DriverHealth.driver_instance_id == seed.instance.id
        )
    )
    assert health.status == "connected"
    assert db.get(DriverInstance, seed.instance.id).status == "running"


def test_health_invalid_status_is_unprocessable(db):
    seed = _seed(db)
    with pytest.raises(AppError) as excinfo:
        handle_driver_health(
            db, {"driver_instance_id": seed.instance.id, "status": "bogus"}
        )
    assert excinfo.value.code == "INGEST_BAD_STATUS"
    assert excinfo.value.status_code == 422


def test_health_inactive_tenant_is_forbidden(db):
    seed = _seed(db, tenant_status="disabled")
    with pytest.raises(AppError) as excinfo:
        handle_driver_health(
            db, {"driver_instance_id": seed.instance.id, "status": "running"}
        )
    assert excinfo.value.code == "AUTH_TENANT_INVALID"
    assert excinfo.value.status_code == 403


# --- MQTT dispatch --------------------------------------------------------


def test_mqtt_routes_internal_reading(db):
    from induhub.ingest.mqtt import handle_mqtt_message

    seed = _seed(db)
    accepted = handle_mqtt_message(
        db, "iot.internal.readings", json.dumps(_payload(seed)).encode()
    )
    assert accepted == 1
    assert db.query(Reading).count() == 1


def test_mqtt_routes_internal_health(db):
    from induhub.ingest.mqtt import handle_mqtt_message

    seed = _seed(db)
    payload = {"driver_instance_id": seed.instance.id, "status": "running"}
    assert (
        handle_mqtt_message(
            db, "iot.internal.driver-health", json.dumps(payload).encode()
        )
        == 1
    )
    health = db.scalar(
        select(DriverHealth).where(
            DriverHealth.driver_instance_id == seed.instance.id
        )
    )
    assert health is not None
    assert health.status == "running"


def test_mqtt_rejects_invalid_internal_reading(db):
    from induhub.ingest.mqtt import handle_mqtt_message

    seed = _seed(db)
    payload = _payload(seed, driver_instance_id=9999)
    assert (
        handle_mqtt_message(
            db, "iot.internal.readings", json.dumps(payload).encode()
        )
        == 0
    )
    assert db.query(Reading).count() == 0


def test_mqtt_ignores_unknown_internal_topics(db):
    from induhub.ingest.mqtt import handle_mqtt_message

    assert handle_mqtt_message(db, "iot.internal.unknown", b"{}") == 0
    assert handle_mqtt_message(db, "iot.internal", b"{}") == 0


def test_mqtt_internal_topics_are_not_parsed_as_device_topics(db):
    from induhub.ingest.mqtt import handle_mqtt_message

    # A device-shaped body on an internal topic is routed to the internal
    # handler, which rejects it rather than writing telemetry.
    assert (
        handle_mqtt_message(
            db,
            "iot.internal.readings",
            b'{"ts":"2026-11-20T08:30:00Z","points":{"T01":1}}',
        )
        == 0
    )
    assert db.query(Reading).count() == 0


# --- ACL ------------------------------------------------------------------


def _default_device_with_credential(db):
    seed = _seed(db, tenant_code="default", device_code="ACL-D")
    db.add(
        DeviceCredential(
            tenant_id=seed.tenant.id,
            device_id=seed.device.id,
            secret_hash=hashed_secret("s"),
        )
    )
    db.commit()
    return seed


def test_platform_acl_allows_internal_topics(client, db):
    # The platform account may read/write and subscribe to internal topics.
    for topic, acc in (
        ("iot.internal/#", 2),
        ("iot.internal/#", 4),
        ("iot.internal.readings", 2),
        ("iot.internal.driver-health", 2),
    ):
        response = client.post(
            "/api/v1/auth/mqtt/acl",
            json={
                "username": settings.mqtt_platform_username,
                "topic": topic,
                "acc": acc,
            },
        )
        assert response.status_code == 200, (topic, acc, response.text)


def test_device_acl_denies_internal_topics(client, db):
    seed = _default_device_with_credential(db)
    for topic, acc in (
        ("iot.internal/#", 4),
        ("iot.internal/readings", 2),
        ("iot.internal.readings", 2),
        ("iot.internal.driver-health", 2),
    ):
        response = client.post(
            "/api/v1/auth/mqtt/acl",
            json={"username": seed.device.code, "topic": topic, "acc": acc},
        )
        assert response.status_code == 403
        assert response.json()["code"] == "PERM_DENIED"


def test_device_acl_still_allows_own_iot_v1_topics(client, db):
    seed = _default_device_with_credential(db)
    response = client.post(
        "/api/v1/auth/mqtt/acl",
        json={"username": seed.device.code, "topic": "iot/v1/ACL-D/telemetry", "acc": 2},
    )
    assert response.status_code == 200


def test_trace_disabled_records_nothing(db):
    seed = _seed(db)
    assert handle_internal_reading(db, _payload(seed)) == 1
    handle_driver_health(
        db,
        {
            "driver_instance_id": seed.instance.id,
            "status": "connected",
            "metrics": {},
        },
    )
    assert db.query(DriverTraceEvent).count() == 0


def test_trace_records_readings_and_health(db):
    seed = _seed(db)
    seed.instance.trace_enabled = True
    db.commit()

    assert handle_internal_reading(db, _payload(seed)) == 1
    assert handle_internal_reading(db, _payload(seed)) == 0
    handle_driver_health(
        db,
        {
            "driver_instance_id": seed.instance.id,
            "status": "error",
            "last_error": "timeout",
            "metrics": {"interval": 60},
        },
    )

    events = (
        db.query(DriverTraceEvent)
        .order_by(DriverTraceEvent.id)
        .all()
    )
    assert [event.kind for event in events] == ["reading", "reading", "health"]
    assert events[0].direction == "up"
    assert events[0].payload["point_code"] == "T01"
    assert events[0].payload["raw"] == {"field": "temperature"}
    assert events[2].payload["last_error"] == "timeout"


def test_batch_readings_persist_quality_and_timestamp(db):
    seed = _seed(db)
    accepted = handle_internal_readings_batch(
        db,
        {
            "tenant_id": seed.tenant.id,
            "driver_instance_id": seed.instance.id,
            "device_code": seed.device.code,
            "readings": [
                {
                    "point_code": seed.point.code,
                    "value": 24.5,
                    "ts": TS,
                    "quality": "COMM_FAIL",
                }
            ],
        },
    )
    assert accepted == 1
    reading = db.scalar(
        select(Reading).where(
            Reading.device_id == seed.device.id,
            Reading.point_id == seed.point.id,
        )
    )
    assert reading is not None
    assert reading.quality == 4


def test_batch_readings_are_idempotent_by_batch_id(db):
    seed = _seed(db)
    payload = {
        "tenant_id": seed.tenant.id,
        "driver_instance_id": seed.instance.id,
        "device_code": seed.device.code,
        "batch_id": "batch-1",
        "readings": [
            {
                "point_code": seed.point.code,
                "value": 24.5,
                "ts": TS,
                "quality": "GOOD",
            }
        ],
    }
    assert handle_internal_readings_batch(db, payload) == 1
    assert handle_internal_readings_batch(db, payload) == 0
    assert db.query(Reading).count() == 1


def test_future_timestamp_is_rejected(db):
    seed = _seed(db)
    with pytest.raises(AppError) as excinfo:
        handle_internal_readings_batch(
            db,
            {
                "tenant_id": seed.tenant.id,
                "driver_instance_id": seed.instance.id,
                "device_code": seed.device.code,
                "readings": [
                    {
                        "point_code": seed.point.code,
                        "value": 24.5,
                        "ts": "2999-01-01T00:00:00Z",
                        "quality": "GOOD",
                    }
                ],
            },
        )
    assert excinfo.value.code == "INGEST_FUTURE_TIMESTAMP"
    db.rollback()


def test_trace_accepts_raw_frames(db):
    seed = _seed(db)
    seed.instance.trace_enabled = True
    db.commit()
    assert (
        handle_internal_trace(
            db,
            {
                "tenant_id": seed.tenant.id,
                "driver_instance_id": seed.instance.id,
                "direction": "down",
                "kind": "raw",
                "payload": {
                    "protocol": "modbus-tcp",
                    "hex": "00 01 00 00 00 06 01 03 00 00 00 01",
                },
            },
        )
        == 1
    )
    event = db.query(DriverTraceEvent).one()
    assert event.direction == "down"
    assert event.kind == "raw"
    assert "modbus-tcp" == event.payload["protocol"]


def test_driver_log_is_stored_and_trimmed(db):
    seed = _seed(db)
    for index in range(505):
        handle_internal_driver_log(
            db,
            {
                "tenant_id": seed.tenant.id,
                "driver_instance_id": seed.instance.id,
                "level": "info",
                "message": f"event {index}",
            },
        )
    assert db.query(DriverLog).count() == 500


def test_buffer_drop_creates_and_resolves_alarm(db):
    from induhub.modules.rules.models import Alarm

    seed = _seed(db)
    seed.instance.device_code = seed.device.code
    db.commit()
    payload = {
        "driver_instance_id": seed.instance.id,
        "status": "connected",
        "last_error": None,
        "metrics": {"buffer": {"depth": 2, "dropped": 3}},
    }
    assert handle_driver_health(db, payload) == 1
    alarm = db.query(Alarm).one()
    assert alarm.status == "active"
    assert alarm.severity == "warning"
    assert "丢弃 3" in alarm.message
    from induhub.modules.rules import service as rule_service

    rules, _total = rule_service.list_rules(db, seed.tenant.id)
    assert rules == []

    payload["metrics"] = {"buffer": {"depth": 1, "dropped": 3}}
    handle_driver_health(db, payload)
    assert db.query(Alarm).count() == 1

    payload["metrics"] = {"buffer": {"depth": 0, "dropped": 0}}
    handle_driver_health(db, payload)
    alarm = db.query(Alarm).one()
    assert alarm.status == "resolved"


def test_driver_log_uses_instance_retention(db):
    seed = _seed(db)
    seed.instance.log_retention_rows = 2
    db.commit()
    for index in range(4):
        handle_internal_driver_log(
            db,
            {
                "tenant_id": seed.tenant.id,
                "driver_instance_id": seed.instance.id,
                "level": "info",
                "message": f"event {index}",
            },
        )
    assert db.query(DriverLog).count() == 2


def test_ingest_batch_cleanup_removes_old_keys(db):
    seed = _seed(db)
    old = DriverIngestBatch(
        batch_id="old",
        tenant_id=seed.tenant.id,
        driver_instance_id=seed.instance.id,
        received_at=datetime.now(UTC) - timedelta(days=30),
    )
    fresh = DriverIngestBatch(
        batch_id="fresh",
        tenant_id=seed.tenant.id,
        driver_instance_id=seed.instance.id,
        received_at=datetime.now(UTC),
    )
    db.add_all([old, fresh])
    db.commit()
    assert cleanup_ingest_batches(db, days=7) == 1
    assert [row.batch_id for row in db.query(DriverIngestBatch).all()] == [
        "fresh"
    ]
