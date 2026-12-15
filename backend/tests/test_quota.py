"""Tenant quotas: limits, enforcement, usage and platform administration."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa

from induhub.core.errors import AppError
from induhub.core.security import create_access_token, hash_password
from induhub.ingest.normalize import normalize_payload
from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.models import Device
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.quota import service
from induhub.modules.quota.models import TenantQuota, TenantUsageDaily
from induhub.modules.telemetry.models import Reading
from induhub.modules.telemetry.service import write_readings
from induhub.modules.tenant.models import Tenant

BACKEND = Path(__file__).resolve().parents[1]
QUOTA_REVISION = "0021_p2g_quotas"
QUOTA_PERMS_REVISION = "0022_p2g_quota_perms"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _headers(user: User) -> dict:
    return {
        "Authorization": f"Bearer {create_access_token(user.id, user.tenant_id)}"
    }


def _platform_headers(db) -> dict:
    user = User(
        tenant_id=None, username="platform", password_hash="hash", status="active"
    )
    db.add(user)
    db.flush()
    role = Role(
        tenant_id=None,
        code="platform_admin",
        name="Platform",
        permissions=["*"],
    )
    db.add(role)
    db.flush()
    db.add(
        UserRole(
            tenant_id=None,
            user_id=user.id,
            role_id=role.id,
            scope_type="platform",
        )
    )
    db.commit()
    return _headers(user)


def _tenant(db, code: str) -> Tenant:
    tenant = Tenant(code=code, name=code)
    db.add(tenant)
    db.commit()
    return tenant


def _tenant_user(
    db, tenant: Tenant, username: str, permissions=("*",)
) -> User:
    role = Role(
        tenant_id=tenant.id,
        code=f"{username}-role",
        name="Role",
        permissions=list(permissions),
    )
    user = User(
        tenant_id=tenant.id,
        username=username,
        password_hash=hash_password("pass1234"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=tenant.id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
            scope_id=tenant.id,
        )
    )
    db.commit()
    return user


def _product(db, tenant_id: int, code: str = "P1") -> Product:
    product = Product(
        tenant_id=tenant_id, code=code, name=code, thing_model={}
    )
    db.add(product)
    db.commit()
    return product


def _device(
    db, tenant_id: int, code: str = "D1", product_id: int | None = None
) -> Device:
    if product_id is None:
        product_id = _product(db, tenant_id, f"P-{code}").id
    device = Device(
        tenant_id=tenant_id,
        product_id=product_id,
        code=code,
        name=code,
        lifecycle_status="active",
    )
    db.add(device)
    db.commit()
    return device


def _point(db, device: Device, code: str = "T01") -> Point:
    point = Point(
        tenant_id=device.tenant_id,
        device_id=device.id,
        code=code,
        name=code,
        data_type="number",
    )
    db.add(point)
    db.commit()
    return point


def _set_quota(db, tenant_id: int, **values) -> TenantQuota:
    row = db.get(TenantQuota, tenant_id)
    if row is None:
        row = TenantQuota(tenant_id=tenant_id)
        db.add(row)
    for field, value in values.items():
        setattr(row, field, value)
    db.commit()
    return row


def _create_device(client, headers, product_id: int, code: str):
    return client.post(
        "/api/v1/devices",
        headers=headers,
        json={"code": code, "name": code, "product_id": product_id},
    )


def _create_user(client, headers, username: str):
    return client.post(
        "/api/v1/users",
        headers=headers,
        json={"username": username, "password": "pass1234"},
    )


def _create_dashboard(client, headers, code: str):
    return client.post(
        "/api/v1/dashboards",
        headers=headers,
        json={
            "code": code,
            "name": code,
            "layout": {},
            "widgets": [],
            "variables": [],
        },
    )


def _quota(client, headers):
    return client.get("/api/v1/quota", headers=headers)


# ---------------------------------------------------------------------------
# Unlimited default and usage
# ---------------------------------------------------------------------------


def test_no_quota_row_is_unlimited_and_usage_is_accurate(
    client, db, admin, auth_headers
):
    product = _product(db, admin.tenant_id)
    assert _create_device(client, auth_headers, product.id, "D1").status_code == 201
    assert _create_user(client, auth_headers, "member").status_code == 201
    assert _create_dashboard(client, auth_headers, "dash").status_code == 201

    response = _quota(client, auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["limits"] == {
        "max_devices": None,
        "max_users": None,
        "max_dashboards": None,
        "max_readings_per_day": None,
    }
    # The fixture admin is the first user in the tenant.
    assert body["usage"] == {
        "devices": 1,
        "users": 2,
        "dashboards": 1,
        "readings_today": 0,
    }


def test_usage_reports_direct_rows(db):
    tenant = _tenant(db, "usage")
    _device(db, tenant.id, "D1")
    _device(db, tenant.id, "D2")
    _tenant_user(db, tenant, "u1")
    _tenant_user(db, tenant, "u2")
    for code in ("d1", "d2", "d3"):
        db.add(
            Dashboard(
                tenant_id=tenant.id,
                code=code,
                name=code,
                layout={},
                widgets=[],
                variables=[],
            )
        )
    db.commit()
    service.record_readings(db, tenant.id, 5)
    db.commit()

    assert service.usage(db, tenant.id) == {
        "devices": 2,
        "users": 2,
        "dashboards": 3,
        "readings_today": 5,
    }


# ---------------------------------------------------------------------------
# Enforcement
# ---------------------------------------------------------------------------


def test_device_limit_is_enforced_with_details(client, db, admin, auth_headers):
    _set_quota(db, admin.tenant_id, max_devices=1)
    product = _product(db, admin.tenant_id)

    assert _create_device(client, auth_headers, product.id, "D1").status_code == 201
    second = _create_device(client, auth_headers, product.id, "D2")
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "QUOTA_EXCEEDED"
    assert second.json()["details"] == {
        "quota": "max_devices",
        "limit": 1,
        "used": 1,
    }
    assert _quota(client, auth_headers).json()["usage"]["devices"] == 1


def test_user_limit_is_enforced_with_details(client, db, admin, auth_headers):
    # The fixture admin already occupies one user slot.
    _set_quota(db, admin.tenant_id, max_users=2)

    assert _create_user(client, auth_headers, "u2").status_code == 201
    second = _create_user(client, auth_headers, "u3")
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "QUOTA_EXCEEDED"
    assert second.json()["details"] == {
        "quota": "max_users",
        "limit": 2,
        "used": 2,
    }


def test_dashboard_limit_is_enforced_with_details(
    client, db, admin, auth_headers
):
    _set_quota(db, admin.tenant_id, max_dashboards=1)

    assert _create_dashboard(client, auth_headers, "d1").status_code == 201
    second = _create_dashboard(client, auth_headers, "d2")
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "QUOTA_EXCEEDED"
    assert second.json()["details"] == {
        "quota": "max_dashboards",
        "limit": 1,
        "used": 1,
    }


def test_dashboard_import_and_duplicate_respect_limit(
    client, db, admin, auth_headers
):
    _set_quota(db, admin.tenant_id, max_dashboards=1)
    created = _create_dashboard(client, auth_headers, "d1")
    assert created.status_code == 201, created.text
    dashboard_id = created.json()["id"]

    document = {
        "format_version": 1,
        "code": "imported",
        "name": "imported",
        "layout": {},
        "widgets": [],
        "variables": [],
    }
    imported = client.post(
        "/api/v1/dashboards/import", headers=auth_headers, json=document
    )
    assert imported.status_code == 409
    assert imported.json()["code"] == "QUOTA_EXCEEDED"

    duplicated = client.post(
        f"/api/v1/dashboards/{dashboard_id}/duplicate", headers=auth_headers
    )
    assert duplicated.status_code == 409
    assert duplicated.json()["code"] == "QUOTA_EXCEEDED"


def test_null_limit_clears_the_limit(client, db, admin, auth_headers):
    _set_quota(db, admin.tenant_id, max_devices=1)
    product = _product(db, admin.tenant_id)
    assert _create_device(client, auth_headers, product.id, "D1").status_code == 201
    assert _create_device(client, auth_headers, product.id, "D2").status_code == 409

    platform = _platform_headers(db)
    cleared = client.put(
        f"/api/v1/platform/tenants/{admin.tenant_id}/quota",
        headers=platform,
        json={"max_devices": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["max_devices"] is None
    assert service.get_limits(db, admin.tenant_id).max_devices is None

    assert _create_device(client, auth_headers, product.id, "D2").status_code == 201


# ---------------------------------------------------------------------------
# Telemetry daily readings
# ---------------------------------------------------------------------------


def test_readings_batch_is_rejected_whole_and_usage_increments(
    db,
):
    tenant = _tenant(db, "readings")
    product = _product(db, tenant.id)
    device = _device(db, tenant.id, "D1", product.id)
    _point(db, device, "T01")
    _point(db, device, "T02")
    _set_quota(db, tenant.id, max_readings_per_day=3)
    db.add(
        TenantUsageDaily(
            tenant_id=tenant.id, day=datetime.now(UTC).date(), readings=2
        )
    )
    db.commit()

    rejected = normalize_payload(
        {"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1, "T02": 2}}
    )
    with pytest.raises(AppError) as exc:
        write_readings(db, device, rejected)
    assert exc.value.code == "QUOTA_EXCEEDED"
    assert exc.value.status_code == 409
    assert exc.value.details == {
        "quota": "max_readings_per_day",
        "limit": 3,
        "used": 2,
    }
    assert db.query(Reading).count() == 0
    assert service.usage(db, tenant.id)["readings_today"] == 2

    allowed = normalize_payload(
        {"ts": "2026-11-20T09:30:00Z", "points": {"T01": 1}}
    )
    assert write_readings(db, device, allowed) == 1
    assert db.query(Reading).count() == 1
    assert service.usage(db, tenant.id)["readings_today"] == 3


def test_usage_increments_once_for_duplicate_batches(db):
    tenant = _tenant(db, "once")
    product = _product(db, tenant.id)
    device = _device(db, tenant.id, "D1", product.id)
    _point(db, device, "T01")
    _set_quota(db, tenant.id, max_readings_per_day=10)

    readings = normalize_payload(
        {"ts": "2026-11-20T08:30:00Z", "points": {"T01": 1}}
    )
    assert write_readings(db, device, readings) == 1
    assert service.usage(db, tenant.id)["readings_today"] == 1

    # A retried duplicate inserts no rows, so usage must not double count.
    assert write_readings(db, device, readings) == 1
    assert service.usage(db, tenant.id)["readings_today"] == 1


# ---------------------------------------------------------------------------
# Tenant isolation and permissions
# ---------------------------------------------------------------------------


def test_quota_is_tenant_isolated(client, db, admin, auth_headers):
    other_tenant = _tenant(db, "other")
    other_user = _tenant_user(db, other_tenant, "other-admin")
    other_headers = _headers(other_user)

    _set_quota(db, admin.tenant_id, max_devices=1)
    product_a = _product(db, admin.tenant_id, "PA")
    product_b = _product(db, other_tenant.id, "PB")

    assert _create_device(client, auth_headers, product_a.id, "A1").status_code == 201
    assert _create_device(client, auth_headers, product_a.id, "A2").status_code == 409

    # The other tenant has no quota row and is unaffected.
    assert _create_device(client, other_headers, product_b.id, "B1").status_code == 201
    assert _create_device(client, other_headers, product_b.id, "B2").status_code == 201

    usage_a = _quota(client, auth_headers).json()["usage"]
    usage_b = _quota(client, other_headers).json()["usage"]
    assert usage_a["devices"] == 1
    assert usage_b["devices"] == 2
    assert usage_b["users"] == 1


def test_quota_read_requires_permission(client, db):
    tenant = _tenant(db, "perms")
    user = _tenant_user(
        db, tenant, "limited", permissions=["device.device.read"]
    )
    response = _quota(client, _headers(user))
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_new_tenant_admin_can_read_quota(client, db):
    platform = _platform_headers(db)
    created = client.post(
        "/api/v1/tenants",
        headers=platform,
        json={
            "code": "NEW",
            "name": "New",
            "admin_username": "newadmin",
            "admin_password": "newadmin123",
        },
    )
    assert created.status_code == 201, created.text
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "newadmin", "password": "newadmin123"},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    response = _quota(client, headers)
    assert response.status_code == 200, response.text
    assert response.json()["limits"]["max_devices"] is None


# ---------------------------------------------------------------------------
# Platform admin API
# ---------------------------------------------------------------------------


def test_platform_quota_api_is_platform_only(client, db, admin, auth_headers):
    platform = _platform_headers(db)
    url = f"/api/v1/platform/tenants/{admin.tenant_id}/quota"

    assert client.get(url, headers=auth_headers).status_code == 403
    assert (
        client.put(url, headers=auth_headers, json={"max_devices": 1}).status_code
        == 403
    )

    empty = client.get(url, headers=platform)
    assert empty.status_code == 200, empty.text
    assert empty.json() == {
        "max_devices": None,
        "max_users": None,
        "max_dashboards": None,
        "max_readings_per_day": None,
    }

    updated = client.put(
        url,
        headers=platform,
        json={
            "max_devices": 3,
            "max_users": 4,
            "max_dashboards": 5,
            "max_readings_per_day": 6,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json() == {
        "max_devices": 3,
        "max_users": 4,
        "max_dashboards": 5,
        "max_readings_per_day": 6,
    }
    assert client.get(url, headers=platform).json() == updated.json()

    assert client.get(
        "/api/v1/platform/tenants/9999/quota", headers=platform
    ).status_code == 404
    assert (
        client.put(
            "/api/v1/platform/tenants/9999/quota",
            headers=platform,
            json={"max_devices": 1},
        ).status_code
        == 404
    )


def test_platform_quota_rejects_negative_limits(client, db, admin):
    platform = _platform_headers(db)
    url = f"/api/v1/platform/tenants/{admin.tenant_id}/quota"
    response = client.put(url, headers=platform, json={"max_devices": -1})
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_BAD_INPUT"


# ---------------------------------------------------------------------------
# Locking and migrations
# ---------------------------------------------------------------------------


def test_lock_tenant_is_noop_on_sqlite(db, monkeypatch):
    tenant = _tenant(db, "lock")

    def _fail(*args, **kwargs):
        raise AssertionError("lock_tenant must not run SQL on SQLite")

    monkeypatch.setattr(db, "execute", _fail)
    service.lock_tenant(db, tenant.id)


def _alembic(db_url: str, revision: str, *, action: str = "upgrade"):
    env = {**os.environ, "INDUHUB_DATABASE_URL": db_url}
    return subprocess.run(
        [sys.executable, "-m", "alembic", action, revision],
        cwd=BACKEND,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_quota_migrations_create_tables_and_backfill_permission(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'quota.db'}"
    _alembic(db_url, QUOTA_REVISION)

    engine = sa.create_engine(db_url)
    try:
        with engine.connect() as conn:
            names = {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT name FROM sqlite_master")
                )
            }
            assert "tenant_quota" in names
            assert "tenant_usage_daily" in names
            assert "ix_tenant_usage_daily_tenant_id" in names

        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant (id, code, name, status, created_at) "
                    "VALUES (1, 'default', 'Default', 'active', "
                    "'2026-11-25 00:00:00')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO role (id, tenant_id, code, name, permissions) "
                    "VALUES (1, 1, 'tenant_admin', 'Tenant Admin', '[]')"
                )
            )

        _alembic(db_url, QUOTA_PERMS_REVISION)

        with engine.connect() as conn:
            permissions = conn.execute(
                sa.text("SELECT permissions FROM role WHERE id = 1")
            ).scalar()
        assert "quota.quota.read" in json.loads(permissions)
    finally:
        engine.dispose()

    # Downgrade past both quota revisions; permission data is left untouched.
    _alembic(db_url, "0020_p2e_edge_perms", action="downgrade")
    engine = sa.create_engine(db_url)
    try:
        with engine.connect() as conn:
            names = {
                row[0]
                for row in conn.execute(
                    sa.text("SELECT name FROM sqlite_master")
                )
            }
        assert "tenant_quota" not in names
        assert "tenant_usage_daily" not in names
    finally:
        engine.dispose()
