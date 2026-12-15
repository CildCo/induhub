"""Device packages: manifest validation, CRUD and installation."""

from __future__ import annotations

import copy

import pytest

from induhub.modules.dashboard.models import Dashboard
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.quota.models import TenantQuota
from induhub.modules.rules.models import Rule


def _widget() -> dict:
    return {
        "id": "w1",
        "type": "timeseries",
        "title": "温度",
        "x": 0,
        "y": 0,
        "w": 6,
        "h": 4,
        "config": {},
    }


def _manifest() -> dict:
    return {
        "product": {"code": "P1", "name": "产品"},
        "devices": [
            {"code": "D1", "name": "设备1"},
            {"code": "D2", "name": "设备2"},
        ],
        "points": [
            {"code": "T01", "name": "温度", "data_type": "number", "unit": "C"}
        ],
        "dashboard": {
            "code": "dash-1",
            "name": "看板",
            "widgets": [_widget()],
            "layout": {"columns": 12},
            "variables": [],
        },
        "rules": [
            {
                "name": "高温",
                "severity": "critical",
                "enabled": True,
                "trigger": {"type": "telemetry", "point_code": "T01"},
                "condition": {
                    "logic": "all",
                    "conditions": [
                        {"field": "value", "op": "gt", "value": 80}
                    ],
                },
                "actions": [
                    {"type": "alarm", "message": "温度过高 {value}"}
                ],
            }
        ],
    }


def _body(**over) -> dict:
    body = {
        "code": "PKG-1",
        "name": "接入包",
        "description": "演示设备包",
        "manifest": _manifest(),
    }
    body.update(over)
    return body


def _create(client, headers, **over):
    return client.post(
        "/api/v1/device-packages", headers=headers, json=_body(**over)
    )


def _install(client, headers, package_id, **body):
    return client.post(
        f"/api/v1/device-packages/{package_id}/install",
        headers=headers,
        json=body,
    )


def _site(client, headers, code):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _other_tenant_headers(client, db, code, username):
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


def _set_scope(db, admin, scope_type, scope_id):
    from induhub.modules.iam.models import UserRole

    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = scope_type
    relation.scope_id = scope_id
    db.commit()


# ---------------------------------------------------------------------------
# CRUD and validation
# ---------------------------------------------------------------------------


def test_create_and_list_device_package(client, auth_headers):
    created = _create(client, auth_headers)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["code"] == "PKG-1"
    assert body["description"] == "演示设备包"
    assert body["device_count"] == 2
    assert body["point_count"] == 1
    assert body["has_dashboard"] is True
    assert body["rule_count"] == 1
    assert body["manifest"]["product"]["code"] == "P1"

    listed = client.get(
        "/api/v1/device-packages", headers=auth_headers
    )
    assert listed.status_code == 200, listed.text
    listing = listed.json()
    assert listing["total"] == 1
    assert listing["page"] == 1
    assert listing["limit"] == 20
    item = listing["items"][0]
    assert item["code"] == "PKG-1"
    assert item["device_count"] == 2
    assert "manifest" not in item

    fetched = client.get(
        f"/api/v1/device-packages/{body['id']}", headers=auth_headers
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["manifest"]["devices"][0]["code"] == "D1"


def test_duplicate_package_code_conflicts(client, auth_headers):
    assert _create(client, auth_headers).status_code == 201
    duplicate = _create(client, auth_headers)
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "CONFLICT_DEVICE_PACKAGE_CODE"


def test_manifest_requires_product(client, auth_headers):
    manifest = _manifest()
    del manifest["product"]
    response = _create(client, auth_headers, manifest=manifest)
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "VALID_DEVICE_PACKAGE_MANIFEST"
    assert body["details"]["field"] == "product"


def test_manifest_rejects_too_many_devices(client, auth_headers):
    manifest = _manifest()
    manifest["devices"] = [
        {"code": f"D{index}", "name": f"设备{index}"}
        for index in range(51)
    ]
    response = _create(client, auth_headers, manifest=manifest)
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "VALID_DEVICE_PACKAGE_MANIFEST"
    assert body["details"]["field"] == "devices"


def test_manifest_rejects_unknown_keys_and_bad_rules(client, auth_headers):
    manifest = _manifest()
    manifest["unexpected"] = True
    response = _create(client, auth_headers, manifest=manifest)
    assert response.status_code == 422
    assert response.json()["details"]["field"] == "unexpected"

    bad_rule = copy.deepcopy(_manifest())
    bad_rule["rules"][0]["condition"]["conditions"][0]["op"] = "bogus"
    response = _create(client, auth_headers, manifest=bad_rule)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALID_RULE"
    assert body["details"]["field"].startswith("rules[0].condition")


# ---------------------------------------------------------------------------
# Installation
# ---------------------------------------------------------------------------


def test_install_creates_product_devices_points_dashboard_and_rules(
    client, db, admin, auth_headers
):
    package = _create(client, auth_headers).json()

    response = _install(client, auth_headers, package["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    created = body["created"]
    assert body["errors"] == []
    assert created["product_id"] is not None
    assert len(created["device_ids"]) == 2
    assert created["point_count"] == 2
    assert created["dashboard_id"] is not None
    assert len(created["rule_ids"]) == 1

    product = db.get(Product, created["product_id"])
    assert product.code == "P1"
    assert product.thing_model == {"properties": []}

    devices = (
        db.query(Device).filter(Device.tenant_id == admin.tenant_id).all()
    )
    assert {device.code for device in devices} == {"D1", "D2"}
    assert all(device.product_id == product.id for device in devices)
    assert all(device.lifecycle_status == "active" for device in devices)
    assert (
        db.query(Point).filter(Point.tenant_id == admin.tenant_id).count()
        == 2
    )

    dashboard = db.get(Dashboard, created["dashboard_id"])
    assert dashboard.code == "dash-1"
    assert dashboard.created_by == admin.id

    rule = db.get(Rule, created["rule_ids"][0])
    assert rule.name == "高温"
    assert rule.created_by == admin.id


def test_second_install_skips_existing_entities(
    client, db, admin, auth_headers
):
    package = _create(client, auth_headers).json()
    first = _install(client, auth_headers, package["id"]).json()
    assert len(first["created"]["device_ids"]) == 2

    second_response = _install(client, auth_headers, package["id"])
    assert second_response.status_code == 200, second_response.text
    second = second_response.json()
    assert second["errors"] == []
    assert second["created"]["product_id"] == first["created"]["product_id"]
    assert second["created"]["device_ids"] == []
    assert second["created"]["point_count"] == 0
    assert second["created"]["dashboard_id"] is None
    assert second["created"]["rule_ids"] == []
    assert {(item["type"], item.get("code") or item.get("name")) for item in second["skipped"]} >= {
        ("product", "P1"),
        ("device", "D1"),
        ("device", "D2"),
        ("dashboard", "dash-1"),
        ("rule", "高温"),
    }
    assert (
        db.query(Device).filter(Device.tenant_id == admin.tenant_id).count()
        == 2
    )
    assert (
        db.query(Point).filter(Point.tenant_id == admin.tenant_id).count()
        == 2
    )
    assert (
        db.query(Dashboard).filter(Dashboard.tenant_id == admin.tenant_id).count()
        == 1
    )
    assert (
        db.query(Rule).filter(Rule.tenant_id == admin.tenant_id).count() == 1
    )


def test_request_site_overrides_manifest_site_code(
    client, db, admin, auth_headers
):
    site_a = _site(client, auth_headers, "S1")
    site_b = _site(client, auth_headers, "S2")
    package = _create(client, auth_headers).json()

    response = _install(
        client, auth_headers, package["id"], site_id=site_b["id"]
    )
    assert response.status_code == 200, response.text
    devices = (
        db.query(Device).filter(Device.tenant_id == admin.tenant_id).all()
    )
    assert {device.site_id for device in devices} == {site_b["id"]}
    assert site_a["id"] != site_b["id"]

    manifest = copy.deepcopy(_manifest())
    manifest["product"]["code"] = "P2"
    manifest["devices"] = [{"code": "D3", "name": "设备3", "site_code": "S1"}]
    second = _create(
        client, auth_headers, code="PKG-2", name="接入包2", manifest=manifest
    ).json()
    response = _install(client, auth_headers, second["id"])
    assert response.status_code == 200, response.text
    created = response.json()["created"]
    device = db.get(Device, created["device_ids"][0])
    assert device.site_id == site_a["id"]


def test_install_quota_rejects_whole_package_before_writing(
    client, db, admin, auth_headers
):
    package = _create(client, auth_headers).json()
    db.add(TenantQuota(tenant_id=admin.tenant_id, max_devices=1))
    db.commit()

    response = _install(client, auth_headers, package["id"])
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "QUOTA_EXCEEDED"
    assert body["details"]["quota"] == "max_devices"
    assert db.query(Device).filter(Device.tenant_id == admin.tenant_id).count() == 0
    assert db.query(Product).filter(Product.tenant_id == admin.tenant_id).count() == 0


def test_install_dashboard_quota_rejects_whole_package(
    client, db, admin, auth_headers
):
    package = _create(client, auth_headers).json()
    db.add(TenantQuota(tenant_id=admin.tenant_id, max_dashboards=0))
    db.commit()

    response = _install(client, auth_headers, package["id"])
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "QUOTA_EXCEEDED"
    assert body["details"]["quota"] == "max_dashboards"
    assert db.query(Device).filter(Device.tenant_id == admin.tenant_id).count() == 0
    assert db.query(Dashboard).filter(Dashboard.tenant_id == admin.tenant_id).count() == 0


# ---------------------------------------------------------------------------
# Tenant isolation and scope
# ---------------------------------------------------------------------------


def test_package_is_tenant_isolated(client, db, admin, auth_headers):
    other_headers = _other_tenant_headers(client, db, "PKGT", "pkgtadmin")
    package = _create(client, auth_headers).json()

    assert (
        client.get(
            f"/api/v1/device-packages/{package['id']}",
            headers=other_headers,
        ).status_code
        == 403
    )
    assert (
        _install(client, other_headers, package["id"]).status_code == 403
    )
    assert (
        client.delete(
            f"/api/v1/device-packages/{package['id']}",
            headers=other_headers,
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/device-packages", headers=other_headers).json()[
            "total"
        ]
        == 0
    )


def test_package_writes_require_tenant_level_scope(
    client, db, admin, auth_headers
):
    package = _create(client, auth_headers).json()
    site = _site(client, auth_headers, "SCOPE")
    _set_scope(db, admin, "site", site["id"])

    assert _create(client, auth_headers).status_code == 403
    assert _install(client, auth_headers, package["id"]).status_code == 403
    assert (
        client.delete(
            f"/api/v1/device-packages/{package['id']}", headers=auth_headers
        ).status_code
        == 403
    )


def test_delete_removes_only_the_package(client, db, admin, auth_headers):
    package = _create(client, auth_headers).json()
    installed = _install(client, auth_headers, package["id"]).json()
    product_id = installed["created"]["product_id"]

    response = client.delete(
        f"/api/v1/device-packages/{package['id']}", headers=auth_headers
    )
    assert response.status_code == 204
    assert (
        client.get(
            f"/api/v1/device-packages/{package['id']}", headers=auth_headers
        ).status_code
        == 404
    )
    assert db.get(Product, product_id) is not None
    assert (
        db.query(Device).filter(Device.tenant_id == admin.tenant_id).count()
        == 2
    )


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"code": ""}, "code"),
        ({"name": ""}, "name"),
    ],
)
def test_package_identity_validation(client, auth_headers, override, field):
    response = _create(client, auth_headers, **override)
    assert response.status_code == 422
    assert response.json()["details"]["field"] == field
