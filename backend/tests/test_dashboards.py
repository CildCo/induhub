"""Dashboard CRUD, optimistic locking, sharing and public read APIs."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from induhub.core.security import create_access_token, hash_password
from induhub.modules.device.models import Device
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.rules.models import Alarm, Rule
from induhub.modules.telemetry.models import Reading, ReadingLatest
from induhub.modules.tenant.models import Tenant

WIDGET_TYPES = [
    "timeseries",
    "gauge",
    "stat",
    "table",
    "text",
    "tank",
    "pump",
    "valve",
    "status",
    "alarm-list",
    "pipe",
    "connector",
    "command-button",
    "alarm-banner",
    "asset-attributes",
]


def _widget(widget_id: str = "w1", widget_type: str = "timeseries", **over) -> dict:
    widget = {
        "id": widget_id,
        "type": widget_type,
        "title": "温度",
        "x": 0,
        "y": 0,
        "w": 6,
        "h": 4,
        "config": {},
    }
    widget.update(over)
    return widget


def _payload(**over) -> dict:
    payload = {
        "code": "dash-1",
        "name": "主看板",
        "description": "演示",
        "layout": {"columns": 12},
        "widgets": [_widget()],
        "variables": [],
    }
    payload.update(over)
    return payload


def _create(client, headers, **over):
    return client.post("/api/v1/dashboards", json=_payload(**over), headers=headers)


def _second_user(db, tenant_code: str = "second") -> tuple[Tenant, User]:
    tenant = Tenant(code=tenant_code, name=tenant_code)
    db.add(tenant)
    db.flush()
    role = Role(
        tenant_id=tenant.id, code="admin", name="Admin", permissions=["*"]
    )
    user = User(
        tenant_id=tenant.id,
        username=f"{tenant_code}-admin",
        email=f"{tenant_code}@example.com",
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
    return tenant, user


def _headers(user: User) -> dict:
    return {
        "Authorization": f"Bearer {create_access_token(user.id, user.tenant_id)}"
    }


def _device(db, tenant_id: int, code: str) -> Device:
    product = db.scalar(
        select(Product).where(
            Product.tenant_id == tenant_id, Product.code == "P1"
        )
    )
    if product is None:
        product = Product(tenant_id=tenant_id, code="P1", name="P1")
        db.add(product)
        db.flush()
    device = Device(
        tenant_id=tenant_id,
        product_id=product.id,
        code=code,
        name=code,
        lifecycle_status="active",
    )
    db.add(device)
    db.commit()
    return device


def _point_with_reading(db, device: Device, code: str = "T01") -> Point:
    point = Point(
        tenant_id=device.tenant_id,
        device_id=device.id,
        code=code,
        name=code,
        data_type="number",
    )
    db.add(point)
    db.flush()
    now = datetime.now(UTC)
    db.add(
        Reading(
            tenant_id=device.tenant_id,
            device_id=device.id,
            point_id=point.id,
            time=now,
            value_double=21.5,
            quality=0,
            received_ts=now,
        )
    )
    db.add(
        ReadingLatest(
            tenant_id=device.tenant_id,
            device_id=device.id,
            point_id=point.id,
            value_double=21.5,
            quality=0,
            device_ts=now,
            received_ts=now,
        )
    )
    db.commit()
    return point


def _alarm(db, device: Device, message: str) -> Alarm:
    rule = Rule(
        tenant_id=device.tenant_id,
        name="r",
        trigger={},
        condition={},
        actions=[],
        severity="critical",
    )
    db.add(rule)
    db.flush()
    now = datetime.now(UTC)
    alarm = Alarm(
        tenant_id=device.tenant_id,
        rule_id=rule.id,
        device_id=device.id,
        fingerprint=f"fp-{device.id}-{message}",
        severity="critical",
        status="active",
        message=message,
        labels={},
        first_triggered_at=now,
        last_triggered_at=now,
    )
    db.add(alarm)
    db.commit()
    return alarm


def _share(client, headers, dashboard_id: int) -> str:
    response = client.post(
        f"/api/v1/dashboards/{dashboard_id}/share", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


# ---------------------------------------------------------------------------
# CRUD, isolation and optimistic locking
# ---------------------------------------------------------------------------


def test_dashboard_crud_and_list_summary(client, admin, auth_headers):
    created = _create(client, auth_headers)
    assert created.status_code == 201, created.text
    body = created.json()
    dashboard_id = body["id"]
    assert body["version"] == 1
    assert body["is_public"] is False
    assert "public_token" not in body
    assert body["widgets"][0]["id"] == "w1"

    listed = client.get("/api/v1/dashboards", headers=auth_headers).json()
    assert listed["total"] == 1
    assert listed["items"][0]["widget_count"] == 1
    assert "widgets" not in listed["items"][0]
    assert "public_token" not in json.dumps(listed)

    fetched = client.get(
        f"/api/v1/dashboards/{dashboard_id}", headers=auth_headers
    ).json()
    assert fetched["code"] == "dash-1"
    assert fetched["layout"] == {"columns": 12}

    updated = client.put(
        f"/api/v1/dashboards/{dashboard_id}",
        json={"version": 1, "name": "新看板"},
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert updated.json()["name"] == "新看板"

    searched = client.get(
        "/api/v1/dashboards", params={"q": "新看"}, headers=auth_headers
    ).json()
    assert searched["total"] == 1

    missing = client.get("/api/v1/dashboards", params={"q": "nope"}, headers=auth_headers)
    assert missing.json()["total"] == 0

    deleted = client.delete(
        f"/api/v1/dashboards/{dashboard_id}", headers=auth_headers
    )
    assert deleted.status_code == 204
    assert (
        client.get(
            f"/api/v1/dashboards/{dashboard_id}", headers=auth_headers
        ).status_code
        == 404
    )


def test_dashboard_tenant_isolation(client, db, admin, auth_headers):
    _tenant, other = _second_user(db)
    other_headers = _headers(other)
    dashboard_id = _create(client, auth_headers).json()["id"]

    assert (
        client.get(
            f"/api/v1/dashboards/{dashboard_id}", headers=other_headers
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/api/v1/dashboards/{dashboard_id}",
            json={"version": 1, "name": "x"},
            headers=other_headers,
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/dashboards/{dashboard_id}", headers=other_headers
        ).status_code
        == 403
    )
    assert client.get("/api/v1/dashboards", headers=other_headers).json()["total"] == 0


def test_dashboard_write_requires_tenant_scope(client, db, admin):
    role = Role(
        tenant_id=admin.tenant_id, code="site", name="Site", permissions=["*"]
    )
    user = User(
        tenant_id=admin.tenant_id,
        username="site-user",
        email="site@example.com",
        password_hash=hash_password("pass1234"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=user.id,
            role_id=role.id,
            scope_type="site",
            scope_id=7,
        )
    )
    db.commit()
    assert _create(client, _headers(user)).status_code == 403


def test_dashboard_version_conflict(client, auth_headers):
    dashboard_id = _create(client, auth_headers).json()["id"]

    conflict = client.put(
        f"/api/v1/dashboards/{dashboard_id}",
        json={"version": 9, "name": "x"},
        headers=auth_headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "DASHBOARD_VERSION_CONFLICT"

    missing_version = client.put(
        f"/api/v1/dashboards/{dashboard_id}",
        json={"name": "x"},
        headers=auth_headers,
    )
    assert missing_version.status_code == 422
    assert missing_version.json()["code"] == "VALID_DASHBOARD_VERSION"

    current = client.get(
        f"/api/v1/dashboards/{dashboard_id}", headers=auth_headers
    ).json()
    assert current["version"] == 1


def test_dashboard_duplicate(client, auth_headers):
    dashboard_id = _create(
        client, auth_headers, widgets=[_widget(device_id=5)]
    ).json()["id"]

    first = client.post(
        f"/api/v1/dashboards/{dashboard_id}/duplicate", headers=auth_headers
    )
    assert first.status_code == 201, first.text
    assert first.json()["code"] == "dash-1-copy"
    assert first.json()["name"] == "主看板 副本"
    assert first.json()["version"] == 1
    assert first.json()["is_public"] is False

    second = client.post(
        f"/api/v1/dashboards/{dashboard_id}/duplicate", headers=auth_headers
    )
    assert second.json()["code"] == "dash-1-copy-2"


def test_dashboard_template_create_list_and_update(client, auth_headers):
    normal = _create(client, auth_headers)
    assert normal.status_code == 201, normal.text
    assert normal.json()["is_template"] is False

    template = _create(client, auth_headers, code="tpl-1", is_template=True)
    assert template.status_code == 201, template.text
    template_body = template.json()
    assert template_body["is_template"] is True
    template_id = template_body["id"]

    templates = client.get(
        "/api/v1/dashboards",
        params={"template": True},
        headers=auth_headers,
    ).json()
    assert templates["total"] == 1
    assert [item["code"] for item in templates["items"]] == ["tpl-1"]
    assert templates["items"][0]["is_template"] is True

    normals = client.get(
        "/api/v1/dashboards",
        params={"template": False},
        headers=auth_headers,
    ).json()
    assert normals["total"] == 1
    assert [item["code"] for item in normals["items"]] == ["dash-1"]
    assert normals["items"][0]["is_template"] is False

    unflagged = client.put(
        f"/api/v1/dashboards/{template_id}",
        json={"version": 1, "is_template": False},
        headers=auth_headers,
    )
    assert unflagged.status_code == 200, unflagged.text
    assert unflagged.json()["is_template"] is False

    reflagged = client.put(
        f"/api/v1/dashboards/{template_id}",
        json={"version": 2, "is_template": True},
        headers=auth_headers,
    )
    assert reflagged.status_code == 200, reflagged.text
    assert reflagged.json()["is_template"] is True


def test_dashboard_template_flag_must_be_bool(client, auth_headers):
    response = _create(client, auth_headers, is_template="yes")
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "VALID_DASHBOARD_IS_TEMPLATE"


def test_duplicate_template_is_normal(client, auth_headers):
    template_id = _create(
        client, auth_headers, is_template=True
    ).json()["id"]

    copy = client.post(
        f"/api/v1/dashboards/{template_id}/duplicate", headers=auth_headers
    )
    assert copy.status_code == 201, copy.text
    assert copy.json()["code"] == "dash-1-copy"
    assert copy.json()["is_template"] is False

    templates = client.get(
        "/api/v1/dashboards",
        params={"template": True},
        headers=auth_headers,
    ).json()
    assert templates["total"] == 1
    assert [item["id"] for item in templates["items"]] == [template_id]


def test_dashboard_template_tenant_isolation(client, db, admin, auth_headers):
    _tenant, other = _second_user(db)
    other_headers = _headers(other)

    assert (
        _create(client, auth_headers, is_template=True).status_code == 201
    )
    assert (
        client.get(
            "/api/v1/dashboards",
            params={"template": True},
            headers=other_headers,
        ).json()["total"]
        == 0
    )

    other_template = _create(
        client, other_headers, code="other-tpl", is_template=True
    )
    assert other_template.status_code == 201, other_template.text

    admin_templates = client.get(
        "/api/v1/dashboards",
        params={"template": True},
        headers=auth_headers,
    ).json()
    assert admin_templates["total"] == 1
    assert admin_templates["items"][0]["code"] == "dash-1"

    other_templates = client.get(
        "/api/v1/dashboards",
        params={"template": True},
        headers=other_headers,
    ).json()
    assert other_templates["total"] == 1
    assert other_templates["items"][0]["code"] == "other-tpl"



# ---------------------------------------------------------------------------
# Sharing and public document
# ---------------------------------------------------------------------------


def test_share_revoke_and_token_hidden(client, auth_headers):
    dashboard_id = _create(client, auth_headers).json()["id"]
    token = _share(client, auth_headers, dashboard_id)
    assert token

    shared = client.get(
        f"/api/v1/dashboards/{dashboard_id}", headers=auth_headers
    ).json()
    assert shared["is_public"] is True
    assert "public_token" not in shared
    assert token not in json.dumps(
        client.get("/api/v1/dashboards", headers=auth_headers).json()
    )

    public = client.get(f"/api/v1/public/dashboards/{token}")
    assert public.status_code == 200
    assert public.json()["code"] == "dash-1"

    revoked = client.post(
        f"/api/v1/dashboards/{dashboard_id}/share/revoke", headers=auth_headers
    )
    assert revoked.status_code == 200
    assert revoked.json()["is_public"] is False

    assert client.get(f"/api/v1/public/dashboards/{token}").status_code == 404
    assert client.get("/api/v1/public/dashboards/unknown").status_code == 404


def test_public_get_returns_document(client, auth_headers):
    dashboard_id = _create(
        client,
        auth_headers,
        variables=[{"key": "v1", "type": "text", "default": "a"}],
    ).json()["id"]
    token = _share(client, auth_headers, dashboard_id)

    body = client.get(f"/api/v1/public/dashboards/{token}").json()
    assert body["widgets"][0]["type"] == "timeseries"
    assert body["variables"][0]["key"] == "v1"
    assert body["version"] == 1
    assert "public_token" not in body
    assert "created_by" not in body


# ---------------------------------------------------------------------------
# Public data API device restriction
# ---------------------------------------------------------------------------


def _public_dashboard(client, auth_headers, allowed_devices: list[int]) -> str:
    widgets = [
        _widget(
            widget_id=f"w{index}",
            widget_type="timeseries",
            device_id=device_id,
            config={"device_id": device_id},
        )
        for index, device_id in enumerate(allowed_devices)
    ]
    dashboard_id = _create(client, auth_headers, widgets=widgets).json()["id"]
    return _share(client, auth_headers, dashboard_id)


def test_public_series_and_latest_only_for_allowed_devices(client, db, admin, auth_headers):
    allowed = _device(db, admin.tenant_id, "DEV-ALLOWED")
    via_variable = _device(db, admin.tenant_id, "DEV-VAR")
    forbidden = _device(db, admin.tenant_id, "DEV-FORBIDDEN")
    _point_with_reading(db, allowed)
    _point_with_reading(db, via_variable)

    widgets = [_widget(device_id=allowed.id, config={"device_id": allowed.id})]
    dashboard_id = _create(
        client,
        auth_headers,
        widgets=widgets,
        variables=[
            {"key": "device", "type": "device", "default": via_variable.id}
        ],
    ).json()["id"]
    token = _share(client, auth_headers, dashboard_id)

    end = datetime.now(UTC)
    start = end - timedelta(hours=1)
    params = {
        "point_code": "T01",
        "start": start.isoformat(),
        "end": end.isoformat(),
    }

    ok = client.get(
        f"/api/v1/public/dashboards/{token}/series",
        params={"device_id": allowed.id, **params},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["items"][0]["value"] == 21.5

    from_variable = client.get(
        f"/api/v1/public/dashboards/{token}/series",
        params={"device_id": via_variable.id, **params},
    )
    assert from_variable.status_code == 200

    denied = client.get(
        f"/api/v1/public/dashboards/{token}/series",
        params={"device_id": forbidden.id, **params},
    )
    assert denied.status_code == 403

    latest = client.get(
        f"/api/v1/public/dashboards/{token}/latest",
        params={"device_id": allowed.id},
    )
    assert latest.status_code == 200
    assert latest.json()["items"][0]["point_code"] == "T01"

    latest_denied = client.get(
        f"/api/v1/public/dashboards/{token}/latest",
        params={"device_id": forbidden.id},
    )
    assert latest_denied.status_code == 403

    assert (
        client.get(
            f"/api/v1/public/dashboards/{token}/series",
            params={"device_id": allowed.id, **params},
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/v1/public/dashboards/not-a-token/series",
            params={"device_id": allowed.id, **params},
        ).status_code
        == 404
    )


def test_public_alarms_scoped_to_allowed_devices(client, db, admin, auth_headers):
    allowed = _device(db, admin.tenant_id, "DEV-ALLOWED")
    forbidden = _device(db, admin.tenant_id, "DEV-FORBIDDEN")
    _alarm(db, allowed, "allowed alarm")
    _alarm(db, forbidden, "forbidden alarm")
    token = _public_dashboard(client, auth_headers, [allowed.id])

    response = client.get(
        f"/api/v1/public/dashboards/{token}/alarms",
        params={"status": "active", "limit": 5},
    )
    assert response.status_code == 200, response.text
    messages = [item["message"] for item in response.json()["items"]]
    assert messages == ["allowed alarm"]


# ---------------------------------------------------------------------------
# Widget and document validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"widgets": [_widget(widget_type="iframe")]}, "VALID_DASHBOARD_WIDGET_TYPE"),
        ({"widgets": [_widget(x=12)]}, "VALID_DASHBOARD_WIDGET_GRID"),
        ({"widgets": [_widget(w=0)]}, "VALID_DASHBOARD_WIDGET_GRID"),
        ({"widgets": [_widget(x=8, w=5)]}, "VALID_DASHBOARD_WIDGET_GRID"),
        ({"widgets": [_widget(y=-1)]}, "VALID_DASHBOARD_WIDGET_GRID"),
        ({"widgets": [_widget(h=13)]}, "VALID_DASHBOARD_WIDGET_GRID"),
        ({"widgets": [_widget(y=1.5)]}, "VALID_DASHBOARD_WIDGET_GRID"),
        (
            {"widgets": [_widget("dup"), _widget("dup")]},
            "VALID_DASHBOARD_WIDGET_ID",
        ),
        ({"widgets": [_widget(title="x" * 129)]}, "VALID_DASHBOARD_WIDGET_TITLE"),
        ({"widgets": [_widget(config=[])]}, "VALID_DASHBOARD_WIDGET_CONFIG"),
        (
            {"widgets": [_widget(widget_type="text", config={"content": "x" * 4001})]},
            "VALID_DASHBOARD_WIDGET_TEXT",
        ),
        (
            {"widgets": [_widget(widget_id=f"w{i}") for i in range(101)]},
            "VALID_DASHBOARD_WIDGETS",
        ),
        (
            {"variables": [{"key": str(i), "type": "text"} for i in range(21)]},
            "VALID_DASHBOARD_VARIABLES",
        ),
        (
            {"widgets": [_widget(config={"blob": "x" * 300000})]},
            "VALID_DASHBOARD_SIZE",
        ),
        ({"code": ""}, "VALID_DASHBOARD_CODE"),
        ({"name": ""}, "VALID_DASHBOARD_NAME"),
        ({"widgets": "nope"}, "VALID_DASHBOARD_WIDGETS"),
    ],
)
def test_dashboard_widget_validation(client, auth_headers, overrides, code):
    response = _create(client, auth_headers, **overrides)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == code


def test_all_widget_types_accepted(client, auth_headers):
    widgets = [_widget(widget_id=f"w{i}", widget_type=t) for i, t in enumerate(WIDGET_TYPES)]
    response = _create(client, auth_headers, widgets=widgets)
    assert response.status_code == 201, response.text


def test_connector_widget_accepted(client, auth_headers):
    response = _create(
        client,
        auth_headers,
        widgets=[
            _widget(
                widget_type="connector",
                config={
                    "variant": "elbow",
                    "orientation": "vertical",
                    "thickness": 8,
                    "color": "#0f766e",
                    "label": "进水",
                },
            )
        ],
    )
    assert response.status_code == 201, response.text
    assert response.json()["widgets"][0]["type"] == "connector"


def test_widget_breakpoints_round_trip(client, auth_headers):
    breakpoints = {
        "sm": {"x": 0, "y": 0, "w": 12, "h": 3},
        "md": {"x": 0, "y": 0, "w": 6, "h": 2},
    }
    created = _create(
        client, auth_headers, widgets=[_widget(breakpoints=breakpoints)]
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["widgets"][0]["breakpoints"] == breakpoints

    updated = client.put(
        f"/api/v1/dashboards/{body['id']}",
        json={
            "version": body["version"],
            "widgets": [
                _widget(
                    breakpoints={"sm": {"x": 1, "y": 2, "w": 10, "h": 4}}
                )
            ],
        },
        headers=auth_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["widgets"][0]["breakpoints"] == {
        "sm": {"x": 1, "y": 2, "w": 10, "h": 4}
    }


@pytest.mark.parametrize(
    "breakpoints",
    [
        [],
        {"lg": {"x": 0, "y": 0, "w": 6, "h": 4}},
        {"sm": []},
        {"sm": {"x": 0, "y": 0, "w": 6}},
        {"sm": {"x": 8, "y": 0, "w": 5, "h": 4}},
        {"sm": {"x": 0, "y": -1, "w": 6, "h": 4}},
        {"sm": {"x": 0, "y": 0, "w": 0, "h": 4}},
        {"sm": {"x": 0, "y": 0, "w": 6, "h": 13}},
        {"sm": {"x": 0, "y": 0, "w": 6, "h": 4.5}},
        {"md": "nope"},
    ],
)
def test_widget_breakpoints_rejected(client, auth_headers, breakpoints):
    response = _create(
        client, auth_headers, widgets=[_widget(breakpoints=breakpoints)]
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] in {
        "VALID_DASHBOARD_WIDGET_GRID",
        "VALID_DASHBOARD_WIDGET_BREAKPOINTS",
    }


# ---------------------------------------------------------------------------
# Import / export
# ---------------------------------------------------------------------------


def test_import_export_round_trip(client, auth_headers):
    dashboard_id = _create(
        client,
        auth_headers,
        widgets=[_widget(device_id=3)],
        variables=[{"key": "v", "type": "device", "default": 3}],
    ).json()["id"]
    _share(client, auth_headers, dashboard_id)

    exported = client.get(
        f"/api/v1/dashboards/{dashboard_id}/export", headers=auth_headers
    )
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    document = exported.json()
    assert document["format_version"] == 1
    assert document["code"] == "dash-1"
    assert "public_token" not in exported.text
    assert "token" not in document

    client.delete(f"/api/v1/dashboards/{dashboard_id}", headers=auth_headers)
    imported = client.post(
        "/api/v1/dashboards/import", json=document, headers=auth_headers
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    assert body["code"] == "dash-1"
    assert body["name"] == "主看板"
    assert body["layout"] == {"columns": 12}
    assert body["widgets"] == document["widgets"]
    assert body["variables"] == document["variables"]
    assert body["version"] == 1

    conflict = client.post(
        "/api/v1/dashboards/import", json=document, headers=auth_headers
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "CONFLICT_DASHBOARD_CODE"


def test_import_rejects_invalid_document(client, auth_headers):
    bad = {
        "format_version": 99,
        "code": "bad",
        "name": "bad",
        "layout": {},
        "widgets": [],
        "variables": [],
    }
    response = client.post(
        "/api/v1/dashboards/import", json=bad, headers=auth_headers
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_DASHBOARD_FORMAT"
