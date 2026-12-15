"""Tenant-scoped demo dataset so a new console has something to show.

The data is inserted directly through the session (readings included) so the
dashboard renders immediately; every entity carries a ``DEMO_`` business code
so ``clear_demo`` can remove exactly what it created.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from random import Random

from sqlalchemy import bindparam, delete, func, select, text
from sqlalchemy.orm import Session

from induhub.core.db import engine
from induhub.core.errors import AppError
from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.site.models import Site
from induhub.modules.telemetry.models import Reading, ReadingLatest

SITE_CODE = "DEMO-SITE"
SITE_NAME = "演示站点"
PRODUCT_CODE = "DEMO-TEMP"
PRODUCT_NAME = "演示温湿度产品"
DEVICE_CODES = (("DEMO-001", "演示设备 1"), ("DEMO-002", "演示设备 2"))
DASHBOARD_CODE = "demo-overview"
DASHBOARD_NAME = "演示总览"

READING_STEP = timedelta(minutes=30)
READING_POINTS = 49  # now - 24h .. now, inclusive

THING_MODEL = {
    "schemaVersion": 2,
    "properties": [
        {
            "key": "t01",
            "name": "温度 T01",
            "type": "number",
            "access": "r",
            "unit": "°C",
            "min": -20,
            "max": 80,
            "precision": 1,
        },
        {
            "key": "h01",
            "name": "湿度 H01",
            "type": "number",
            "access": "r",
            "unit": "%",
            "min": 0,
            "max": 100,
            "precision": 1,
        },
    ],
    "events": [],
    "services": [],
}

POINT_DEFINITIONS = (
    {
        "code": "T01",
        "name": "温度",
        "unit": "°C",
        "range_min": -20.0,
        "range_max": 80.0,
    },
    {
        "code": "H01",
        "name": "湿度",
        "unit": "%",
        "range_min": 0.0,
        "range_max": 100.0,
    },
)

# Child tables that reference a device; the demo only writes points and
# readings, but clearing must not trip over anything ingest created meanwhile.
_DEVICE_CHILDREN = (
    ("device_tag", "device_id"),
    ("device_event", "device_id"),
    ("device_shadow", "device_id"),
    ("device_command", "device_id"),
    ("device_command_interlock", "device_id"),
    ("device_credential", "device_id"),
    ("device_certificate", "device_id"),
    ("device_group_member", "device_id"),
    ("alarm", "device_id"),
    ("ota_target", "device_id"),
    ("rule_execution", "device_id"),
    ("asset_attribute", "device_id"),
    ("asset_attribute_binding", "device_id"),
)


def _existing_devices(db: Session, tenant_id: int) -> list[Device]:
    return list(
        db.scalars(
            select(Device).where(
                Device.tenant_id == tenant_id,
                Device.code.in_([code for code, _ in DEVICE_CODES]),
            )
        )
    )


def demo_present(db: Session, tenant_id: int) -> bool:
    return bool(_existing_devices(db, tenant_id))


def demo_status(db: Session, tenant_id: int) -> dict:
    devices = _existing_devices(db, tenant_id)
    device_ids = [device.id for device in devices]
    readings = 0
    if device_ids:
        readings = int(
            db.scalar(
                select(func.count())
                .select_from(Reading)
                .where(Reading.device_id.in_(device_ids))
            )
            or 0
        )
    dashboard = db.scalar(
        select(Dashboard.id).where(
            Dashboard.tenant_id == tenant_id, Dashboard.code == DASHBOARD_CODE
        )
    )
    return {
        "present": bool(devices),
        "devices": len(devices),
        "readings": readings,
        "dashboard": dashboard is not None,
    }


def _ensure_site(db: Session, tenant_id: int) -> Site:
    site = db.scalar(
        select(Site).where(Site.tenant_id == tenant_id, Site.code == SITE_CODE)
    )
    if site is None:
        site = Site(tenant_id=tenant_id, code=SITE_CODE, name=SITE_NAME)
        db.add(site)
        db.flush()
    return site


def _ensure_product(db: Session, tenant_id: int) -> Product:
    product = db.scalar(
        select(Product).where(
            Product.tenant_id == tenant_id, Product.code == PRODUCT_CODE
        )
    )
    if product is None:
        product = Product(
            tenant_id=tenant_id,
            code=PRODUCT_CODE,
            name=PRODUCT_NAME,
            category="sensor",
            thing_model=THING_MODEL,
            profile={},
            auto_activate=True,
        )
        db.add(product)
        db.flush()
    return product


def _ensure_device(
    db: Session,
    tenant_id: int,
    site: Site,
    product: Product,
    code: str,
    name: str,
) -> Device:
    device = db.scalar(
        select(Device).where(Device.tenant_id == tenant_id, Device.code == code)
    )
    if device is None:
        device = Device(
            tenant_id=tenant_id,
            site_id=site.id,
            product_id=product.id,
            code=code,
            name=name,
            lifecycle_status="active",
            connectivity_status="online",
            last_seen_at=datetime.now(UTC),
        )
        db.add(device)
        db.flush()
    return device


def _ensure_point(db: Session, tenant_id: int, device: Device, spec: dict) -> Point:
    point = db.scalar(
        select(Point).where(
            Point.device_id == device.id, Point.code == spec["code"]
        )
    )
    if point is None:
        point = Point(
            tenant_id=tenant_id,
            device_id=device.id,
            code=spec["code"],
            name=spec["name"],
            data_type="number",
            unit=spec["unit"],
            range_min=spec["range_min"],
            range_max=spec["range_max"],
            sample_interval=int(READING_STEP.total_seconds()),
            status="active",
        )
        db.add(point)
        db.flush()
    return point


def _demo_values(index: int) -> dict[str, float]:
    rng = Random(20261125 + index)
    return {
        "T01": round(22.0 + 3.0 * math.sin(index / 6.0) + rng.uniform(-0.3, 0.3), 2),
        "H01": round(
            50.0 + 8.0 * math.sin(index / 8.0 + 1.0) + rng.uniform(-1.0, 1.0), 2
        ),
    }


def _seed_readings(
    db: Session, tenant_id: int, devices: list[Device], points: dict[int, list[Point]]
) -> int:
    device_ids = [device.id for device in devices]
    existing = db.scalar(
        select(func.count())
        .select_from(Reading)
        .where(Reading.device_id.in_(device_ids))
    )
    if existing:
        return 0

    now = datetime.now(UTC).replace(second=0, microsecond=0)
    start = now - timedelta(hours=24)
    received = datetime.now(UTC)
    inserted = 0
    latest: dict[tuple[int, int], tuple[float, datetime]] = {}

    for device in devices:
        for offset in range(READING_POINTS):
            timestamp = start + READING_STEP * offset
            values = _demo_values(offset)
            for point in points[device.id]:
                value = values[point.code]
                db.add(
                    Reading(
                        tenant_id=tenant_id,
                        device_id=device.id,
                        point_id=point.id,
                        time=timestamp,
                        value_double=value,
                        value_text=None,
                        quality=0,
                        received_ts=received,
                    )
                )
                inserted += 1
                key = (device.id, point.id)
                current = latest.get(key)
                if current is None or timestamp >= current[1]:
                    latest[key] = (value, timestamp)

    for (device_id, point_id), (value, timestamp) in latest.items():
        row = db.get(ReadingLatest, (device_id, point_id))
        if row is None:
            db.add(
                ReadingLatest(
                    tenant_id=tenant_id,
                    device_id=device_id,
                    point_id=point_id,
                    value_double=value,
                    value_text=None,
                    quality=0,
                    device_ts=timestamp,
                    received_ts=received,
                )
            )
        else:
            row.value_double = value
            row.value_text = None
            row.quality = 0
            row.device_ts = timestamp
            row.received_ts = received
    return inserted


def _dashboard_widgets(device_id: int) -> list[dict]:
    return [
        {
            "id": "demo-timeseries",
            "type": "timeseries",
            "title": "温度趋势 (DEMO-001 / T01)",
            "x": 0,
            "y": 0,
            "w": 8,
            "h": 4,
            "config": {
                "device_id": device_id,
                "point_codes": ["T01"],
                "range": "24h",
                "agg": "avg",
                "live": False,
            },
        },
        {
            "id": "demo-gauge",
            "type": "gauge",
            "title": "当前温度 T01",
            "x": 8,
            "y": 0,
            "w": 4,
            "h": 4,
            "config": {
                "device_id": device_id,
                "point_code": "T01",
                "min": 0,
                "max": 50,
                "unit": "°C",
            },
        },
        {
            "id": "demo-stat",
            "type": "stat",
            "title": "当前湿度 H01",
            "x": 0,
            "y": 4,
            "w": 4,
            "h": 2,
            "config": {
                "device_id": device_id,
                "point_code": "H01",
                "unit": "%",
                "precision": 1,
            },
        },
        {
            "id": "demo-alarms",
            "type": "alarm-list",
            "title": "活动告警",
            "x": 4,
            "y": 4,
            "w": 8,
            "h": 4,
            "config": {"status": "active", "limit": 20},
        },
    ]


def _ensure_dashboard(
    db: Session, tenant_id: int, user_id: int | None, device: Device
) -> None:
    existing = db.scalar(
        select(Dashboard.id).where(
            Dashboard.tenant_id == tenant_id, Dashboard.code == DASHBOARD_CODE
        )
    )
    if existing is not None:
        return
    db.add(
        Dashboard(
            tenant_id=tenant_id,
            code=DASHBOARD_CODE,
            name=DASHBOARD_NAME,
            description="演示看板，数据均为模拟值，可随时清除。",  # noqa: RUF001
            layout={"columns": 12, "rowHeight": 80, "gap": 12},
            widgets=_dashboard_widgets(device.id),
            variables=[],
            created_by=user_id,
        )
    )
    db.flush()


def seed_demo(db: Session, *, tenant_id: int, user_id: int | None) -> dict:
    real = db.scalar(
        select(func.count())
        .select_from(Device)
        .where(Device.tenant_id == tenant_id, Device.code.notlike("DEMO-%"))
    )
    if real:
        raise AppError(
            "DEMO_TENANT_IN_USE",
            "当前租户已有真实设备，示例数据只能在空环境载入",  # noqa: RUF001
            status_code=409,
        )

    site = _ensure_site(db, tenant_id)
    product = _ensure_product(db, tenant_id)
    devices: list[Device] = []
    points: dict[int, list[Point]] = {}
    for code, name in DEVICE_CODES:
        device = _ensure_device(db, tenant_id, site, product, code, name)
        devices.append(device)
        points[device.id] = [
            _ensure_point(db, tenant_id, device, spec)
            for spec in POINT_DEFINITIONS
        ]

    inserted = _seed_readings(db, tenant_id, devices, points)
    _ensure_dashboard(db, tenant_id, user_id, devices[0])
    db.commit()
    return demo_status(db, tenant_id) | {"inserted_readings": inserted}


def clear_demo(db: Session, *, tenant_id: int) -> dict:
    devices = _existing_devices(db, tenant_id)
    device_ids = [device.id for device in devices]
    removed = {"devices": len(device_ids), "readings": 0}

    if device_ids:
        point_ids = list(
            db.scalars(
                select(Point.id).where(Point.device_id.in_(device_ids))
            )
        )
        removed["readings"] = int(
            db.scalar(
                select(func.count())
                .select_from(Reading)
                .where(Reading.device_id.in_(device_ids))
            )
            or 0
        )
        db.execute(delete(Reading).where(Reading.device_id.in_(device_ids)))
        db.execute(
            delete(ReadingLatest).where(ReadingLatest.device_id.in_(device_ids))
        )
        if point_ids:
            db.execute(delete(Point).where(Point.id.in_(point_ids)))
        for table, column in _DEVICE_CHILDREN:
            db.execute(
                text(
                    f'DELETE FROM "{table}" WHERE "{column}" IN :ids'
                ).bindparams(bindparam("ids", expanding=True)),
                {"ids": device_ids},
            )
        db.execute(delete(Device).where(Device.id.in_(device_ids)))

    db.execute(
        delete(Dashboard).where(
            Dashboard.tenant_id == tenant_id, Dashboard.code == DASHBOARD_CODE
        )
    )
    db.execute(
        delete(Product).where(
            Product.tenant_id == tenant_id, Product.code == PRODUCT_CODE
        )
    )
    db.execute(
        delete(Site).where(Site.tenant_id == tenant_id, Site.code == SITE_CODE)
    )
    db.commit()
    return removed


def refresh_aggregates() -> None:
    """Materialize the demo window so the 24h chart is populated at once."""
    if engine.dialect.name != "postgresql":
        return
    now = datetime.now(UTC)
    try:
        with engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as connection:
            for view in ("reading_1m", "reading_1h", "reading_1d"):
                connection.execute(
                    text(
                        f"CALL refresh_continuous_aggregate('{view}', :start, :end)"
                    ),
                    {"start": now - timedelta(days=2), "end": now},
                )
    except Exception:  # demo seeding must not fail on refresh
        pass
