"""Seed an idempotent demo dataset for the local Compose stack.

The script is meant to run after ``scripts/dev_seed.py`` (which creates the
``default`` tenant and its ``admin`` user), but it also works when the tenant
is missing: it creates only what the demo needs by business code.

It creates:

* site ``DEMO-SITE``
* product ``DEMO-TEMP`` with number properties for the ``T01``/``H01`` points
* devices ``DEMO-001`` and ``DEMO-002`` with both points
* about 200 readings across the last 24 hours
* dashboard ``demo-overview`` (timeseries, gauge, stat and alarm-list widgets)

Running it repeatedly does not duplicate anything: every entity is looked up by
its business code and the readings are skipped when the demo devices already
have data. The script prints a short summary and never prints passwords.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from random import Random

import induhub.models  # noqa: F401
from induhub.core.db import SessionLocal, engine
from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.models import Device
from induhub.modules.iam.models import User
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.site.models import Site
from induhub.modules.telemetry.models import Reading, ReadingLatest
from induhub.modules.tenant.models import Tenant
from sqlalchemy import func, select, text

TENANT_CODE = "default"
TENANT_NAME = "Default"
SITE_CODE = "DEMO-SITE"
SITE_NAME = "演示站点"
PRODUCT_CODE = "DEMO-TEMP"
PRODUCT_NAME = "演示温湿度产品"
DEVICE_CODES = (("DEMO-001", "演示设备 1"), ("DEMO-002", "演示设备 2"))
DASHBOARD_CODE = "demo-overview"
DASHBOARD_NAME = "演示总览"

READING_STEP = timedelta(minutes=30)
READING_POINTS = 49  # now - 24h .. now, inclusive: 49 timestamps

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


def _ensure_tenant(db) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.code == TENANT_CODE))
    if tenant is None:
        tenant = Tenant(code=TENANT_CODE, name=TENANT_NAME)
        db.add(tenant)
        db.flush()
        print(f"created tenant {tenant.code}")
    return tenant


def _ensure_site(db, tenant: Tenant) -> Site:
    site = db.scalar(
        select(Site).where(Site.tenant_id == tenant.id, Site.code == SITE_CODE)
    )
    if site is None:
        site = Site(tenant_id=tenant.id, code=SITE_CODE, name=SITE_NAME)
        db.add(site)
        db.flush()
        print(f"created site {site.code}")
    return site


def _ensure_product(db, tenant: Tenant) -> Product:
    product = db.scalar(
        select(Product).where(
            Product.tenant_id == tenant.id, Product.code == PRODUCT_CODE
        )
    )
    if product is None:
        product = Product(
            tenant_id=tenant.id,
            code=PRODUCT_CODE,
            name=PRODUCT_NAME,
            category="sensor",
            thing_model=THING_MODEL,
            profile={},
            auto_activate=True,
        )
        db.add(product)
        db.flush()
        print(f"created product {product.code}")
    return product


def _ensure_device(
    db, tenant: Tenant, site: Site, product: Product, code: str, name: str
) -> Device:
    device = db.scalar(
        select(Device).where(Device.tenant_id == tenant.id, Device.code == code)
    )
    if device is None:
        device = Device(
            tenant_id=tenant.id,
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
        print(f"created device {device.code}")
    return device


def _ensure_point(db, tenant: Tenant, device: Device, definition: dict) -> Point:
    point = db.scalar(
        select(Point).where(
            Point.device_id == device.id, Point.code == definition["code"]
        )
    )
    if point is None:
        point = Point(
            tenant_id=tenant.id,
            device_id=device.id,
            code=definition["code"],
            name=definition["name"],
            data_type="number",
            unit=definition["unit"],
            range_min=definition["range_min"],
            range_max=definition["range_max"],
            sample_interval=int(READING_STEP.total_seconds()),
            status="active",
        )
        db.add(point)
        db.flush()
    return point


def _demo_values(index: int) -> dict[str, float]:
    """Deterministic, plausible temperature and humidity values."""
    rng = Random(20261125 + index)
    return {
        "T01": round(22.0 + 3.0 * math.sin(index / 6.0) + rng.uniform(-0.3, 0.3), 2),
        "H01": round(50.0 + 8.0 * math.sin(index / 8.0 + 1.0) + rng.uniform(-1.0, 1.0), 2),
    }


def _seed_readings(
    db, tenant: Tenant, devices: list[Device], points: dict[int, list[Point]]
) -> int:
    device_ids = [device.id for device in devices]
    existing = db.scalar(
        select(func.count()).select_from(Reading).where(Reading.device_id.in_(device_ids))
    )
    if existing:
        print(f"readings already present ({existing} rows), skipping")
        return 0

    now = datetime.now(UTC).replace(second=0, microsecond=0)
    start = now - timedelta(hours=24)
    received = datetime.now(UTC)
    inserted = 0
    latest_values: dict[tuple[int, int], tuple[float, datetime]] = {}

    for device in devices:
        for offset in range(READING_POINTS):
            timestamp = start + READING_STEP * offset
            values = _demo_values(offset)
            for point in points[device.id]:
                value = values[point.code]
                db.add(
                    Reading(
                        tenant_id=tenant.id,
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
                current = latest_values.get(key)
                if current is None or timestamp >= current[1]:
                    latest_values[key] = (value, timestamp)

    for (device_id, point_id), (value, timestamp) in latest_values.items():
        latest = db.get(ReadingLatest, (device_id, point_id))
        if latest is None:
            db.add(
                ReadingLatest(
                    tenant_id=tenant.id,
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
            latest.value_double = value
            latest.value_text = None
            latest.quality = 0
            latest.device_ts = timestamp
            latest.received_ts = received

    print(f"created {inserted} readings over the last 24 hours")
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


def _ensure_dashboard(db, tenant: Tenant, device: Device) -> Dashboard:
    dashboard = db.scalar(
        select(Dashboard).where(
            Dashboard.tenant_id == tenant.id, Dashboard.code == DASHBOARD_CODE
        )
    )
    if dashboard is not None:
        print(f"dashboard {dashboard.code} already exists")
        return dashboard

    admin = db.scalar(select(User).where(User.username == "admin"))
    dashboard = Dashboard(
        tenant_id=tenant.id,
        code=DASHBOARD_CODE,
        name=DASHBOARD_NAME,
        description="本地评估用的演示看板, 数据均为模拟值。",
        layout={"columns": 12, "rowHeight": 80, "gap": 12},
        widgets=_dashboard_widgets(device.id),
        variables=[],
        created_by=admin.id if admin is not None else None,
    )
    db.add(dashboard)
    db.flush()
    print(f"created dashboard {dashboard.code}")
    return dashboard


def _refresh_aggregates(start: datetime, end: datetime) -> None:
    """Materialize continuous aggregates so a 24h chart is populated at once."""
    if engine.dialect.name != "postgresql":
        return
    try:
        with engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as connection:
            for view in ("reading_1m", "reading_1h", "reading_1d"):
                connection.execute(
                    text(
                        f"CALL refresh_continuous_aggregate('{view}', :start, :end)"
                    ),
                    {"start": start, "end": end},
                )
        print("refreshed telemetry aggregates")
    except Exception as exc:  # noqa: BLE001 - demo seeding must not fail on refresh
        print(f"warning: could not refresh telemetry aggregates: {exc}")


def main() -> int:
    with SessionLocal() as db:
        tenant = _ensure_tenant(db)
        site = _ensure_site(db, tenant)
        product = _ensure_product(db, tenant)

        devices: list[Device] = []
        points: dict[int, list[Point]] = {}
        for code, name in DEVICE_CODES:
            device = _ensure_device(db, tenant, site, product, code, name)
            devices.append(device)
            points[device.id] = [
                _ensure_point(db, tenant, device, definition)
                for definition in POINT_DEFINITIONS
            ]

        inserted = _seed_readings(db, tenant, devices, points)
        _ensure_dashboard(db, tenant, devices[0])
        db.commit()

    _refresh_aggregates(
        datetime.now(UTC) - timedelta(days=2),
        datetime.now(UTC),
    )

    print("demo seed complete")
    print(f"  tenant: {TENANT_CODE}")
    print(f"  site: {SITE_CODE}")
    print(f"  product: {PRODUCT_CODE} (points T01, H01)")
    print(f"  devices: {', '.join(code for code, _ in DEVICE_CODES)}")
    print(f"  dashboard: {DASHBOARD_CODE}")
    if inserted:
        print("  login: admin (password from INDUHUB_ADMIN_PASSWORD)")
    else:
        print("  login: admin (existing data; password from INDUHUB_ADMIN_PASSWORD)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
