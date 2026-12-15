"""Prometheus metrics endpoint and instrumentation."""

from datetime import UTC, datetime

import pytest
from prometheus_client import CONTENT_TYPE_LATEST

import induhub.main as main
from induhub.core import metrics
from induhub.ingest.normalize import normalize_payload
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.rules import delivery
from induhub.modules.rules.crypto import encrypt_config
from induhub.modules.rules.models import (
    Alarm,
    NotificationChannel,
    NotificationDelivery,
    Rule,
)
from induhub.modules.telemetry.service import write_readings
from induhub.modules.tenant.models import Tenant


@pytest.fixture(autouse=True)
def metrics_sessions(session_factory, monkeypatch):
    """Point the /metrics scrape at the test database."""
    monkeypatch.setattr(main, "SessionLocal", session_factory)


def _sample(name: str, labels: dict | None = None) -> float:
    return metrics.registry.get_sample_value(name, labels) or 0.0


def test_metrics_endpoint_returns_prometheus_text(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"] == CONTENT_TYPE_LATEST
    assert "induhub_db_up 1.0" in response.text
    assert "induhub_alarms_active" in response.text


def test_metrics_disabled_returns_404(client, monkeypatch):
    monkeypatch.setattr(main.settings, "metrics_enabled", False)
    assert client.get("/metrics").status_code == 404


def test_route_label_uses_path_template(client):
    client.get("/api/v1/devices/424242")
    text = client.get("/metrics").text
    assert 'route="/api/v1/devices/{device_id}"' in text
    assert 'route="/api/v1/devices/424242"' not in text


def test_metrics_endpoint_is_not_counted(client):
    client.get("/metrics")
    text = client.get("/metrics").text
    assert 'route="/metrics"' not in text


def _device_with_point(db):
    tenant = Tenant(code="default", name="Default")
    db.add(tenant)
    db.flush()
    product = Product(tenant_id=tenant.id, code="P", name="P", thing_model={})
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant.id,
        product_id=product.id,
        code="D",
        name="D",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    point = Point(tenant_id=tenant.id, device_id=device.id, code="T01", name="T")
    db.add(point)
    db.commit()
    return device, point


def test_readings_counter_counts_only_new_rows(db):
    device, _point = _device_with_point(db)
    payload = {"ts": "2026-11-20T08:30:00Z", "points": {"T01": 23.5}}
    before = _sample("induhub_readings_ingested_total")

    write_readings(db, device, normalize_payload(payload))
    assert _sample("induhub_readings_ingested_total") - before == 1

    # A replay of the same reading inserts nothing and is not counted.
    write_readings(db, device, normalize_payload(payload))
    assert _sample("induhub_readings_ingested_total") - before == 1


def _queued_delivery(db, tenant_id: int) -> NotificationDelivery:
    now = datetime.now(UTC)
    product = Product(tenant_id=tenant_id, code="P-N", name="P")
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant_id,
        product_id=product.id,
        code="DEV-N",
        name="DEV-N",
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    rule = Rule(
        tenant_id=tenant_id,
        name="rule",
        enabled=True,
        trigger={"type": "telemetry"},
        condition={"logic": "all", "conditions": []},
        actions=[{"type": "alarm", "message": "hot"}],
        severity="critical",
    )
    db.add(rule)
    db.flush()
    alarm = Alarm(
        tenant_id=tenant_id,
        rule_id=rule.id,
        device_id=device.id,
        fingerprint="f" * 64,
        severity="critical",
        status="active",
        message="temperature high",
        labels={},
        first_triggered_at=now,
        last_triggered_at=now,
        count=1,
        created_at=now,
    )
    db.add(alarm)
    db.flush()
    channel = NotificationChannel(
        tenant_id=tenant_id,
        name="hook",
        type="webhook",
        config_encrypted=encrypt_config({"url": "http://127.0.0.1:1/hook"}),
        enabled=True,
    )
    db.add(channel)
    db.flush()
    row = NotificationDelivery(
        tenant_id=tenant_id,
        alarm_id=alarm.id,
        channel_id=channel.id,
        status="pending",
        attempts=0,
        next_attempt_at=now,
        created_at=now,
    )
    db.add(row)
    db.commit()
    return row


def test_delivery_counter_records_sent(db, admin, monkeypatch):
    _queued_delivery(db, admin.tenant_id)
    monkeypatch.setattr(delivery, "send_channel", lambda *args, **kwargs: None)
    before = _sample(
        "induhub_notification_deliveries_total", {"status": "sent"}
    )

    assert delivery.process_due_deliveries(db) == 1
    assert (
        _sample("induhub_notification_deliveries_total", {"status": "sent"})
        - before
        == 1
    )


def test_delivery_counter_records_retry(db, admin, monkeypatch):
    _queued_delivery(db, admin.tenant_id)

    def fail(*args, **kwargs):
        raise delivery.DeliveryError("temporary failure")

    monkeypatch.setattr(delivery, "send_channel", fail)
    retry_before = _sample(
        "induhub_notification_deliveries_total", {"status": "retry"}
    )
    failed_before = _sample(
        "induhub_notification_deliveries_total", {"status": "failed"}
    )

    assert delivery.process_due_deliveries(db) == 1
    assert (
        _sample("induhub_notification_deliveries_total", {"status": "retry"})
        - retry_before
        == 1
    )
    assert (
        _sample("induhub_notification_deliveries_total", {"status": "failed"})
        - failed_before
        == 0
    )


def test_delivery_counter_records_terminal_failure(db, admin, monkeypatch):
    _queued_delivery(db, admin.tenant_id)

    def fail(*args, **kwargs):
        raise delivery.PermanentDeliveryError("bad channel config")

    monkeypatch.setattr(delivery, "send_channel", fail)
    failed_before = _sample(
        "induhub_notification_deliveries_total", {"status": "failed"}
    )
    retry_before = _sample(
        "induhub_notification_deliveries_total", {"status": "retry"}
    )

    assert delivery.process_due_deliveries(db) == 1
    assert (
        _sample("induhub_notification_deliveries_total", {"status": "failed"})
        - failed_before
        == 1
    )
    assert (
        _sample("induhub_notification_deliveries_total", {"status": "retry"})
        - retry_before
        == 0
    )
