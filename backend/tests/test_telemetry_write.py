import pytest

from induhub.core.errors import AppError
from induhub.ingest.normalize import normalize_payload
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.telemetry.models import Reading
from induhub.modules.telemetry.service import write_readings
from induhub.modules.tenant.models import Tenant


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


def test_normalize_accepts_valid_payload():
    readings = normalize_payload(
        {"ts": "2026-11-20T08:30:00Z", "quality": "GOOD", "points": {"T01": 23.5}}
    )
    assert len(readings) == 1
    assert readings[0].point_code == "T01"
    assert readings[0].value == 23.5


def test_normalize_rejects_missing_timestamp():
    with pytest.raises(AppError) as exc:
        normalize_payload({"points": {"T01": 1}})
    assert exc.value.code == "INGEST_MISSING_TIMESTAMP"


def test_duplicate_reading_is_idempotent(db):
    device, _point = _device_with_point(db)
    readings = normalize_payload(
        {"ts": "2026-11-20T08:30:00Z", "points": {"T01": 23.5}}
    )
    assert write_readings(db, device, readings) == 1
    assert write_readings(db, device, readings) == 1
    assert db.query(Reading).count() == 1


def test_unknown_point_is_rejected_without_partial_write(db):
    device, _point = _device_with_point(db)
    readings = normalize_payload(
        {"ts": "2026-11-20T08:30:00Z", "points": {"T01": 23.5, "NOPE": 1}}
    )
    with pytest.raises(AppError) as exc:
        write_readings(db, device, readings)
    assert exc.value.code == "INGEST_UNKNOWN_POINT"
    assert db.query(Reading).count() == 0


def test_concurrent_duplicate_insert_is_ignored(db, monkeypatch):
    device, _point = _device_with_point(db)
    readings = normalize_payload(
        {"ts": "2026-11-20T08:30:00Z", "points": {"T01": 23.5}}
    )
    assert write_readings(db, device, readings) == 1

    original_get = db.get

    def fake_get(entity, ident, **kwargs):
        if entity is Reading:
            return None
        return original_get(entity, ident, **kwargs)

    monkeypatch.setattr(db, "get", fake_get)
    assert write_readings(db, device, readings) == 1
    assert db.query(Reading).count() == 1
