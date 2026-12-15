"""Asset attribute templates, values, bindings and asset-aware reads."""

from __future__ import annotations

from datetime import UTC, datetime

from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.rules.models import Alarm, Rule
from induhub.modules.telemetry.models import ReadingLatest


def _site(client, headers, code="S1"):
    response = client.post(
        "/api/v1/sites",
        headers=headers,
        json={"code": code, "name": code, "timezone": "Asia/Shanghai"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _type(client, headers, code="pump"):
    response = client.post(
        "/api/v1/asset-types",
        headers=headers,
        json={"code": code, "name": code},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset(client, headers, site_id, code, type_id):
    response = client.post(
        "/api/v1/assets",
        headers=headers,
        json={
            "site_id": site_id,
            "code": code,
            "name": code,
            "type_id": type_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _product(client, headers, code="P1"):
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": code, "thing_model": {"properties": []}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _device(client, headers, code, product_id, asset_id=None):
    payload = {"code": code, "name": code, "product_id": product_id}
    if asset_id is not None:
        payload["asset_id"] = asset_id
    response = client.post("/api/v1/devices", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _definition(client, headers, type_id, code="rated_power", **extra):
    payload = {
        "code": code,
        "name": code,
        "data_type": "number",
        "source": "static",
    }
    payload.update(extra)
    response = client.post(
        f"/api/v1/asset-types/{type_id}/attributes",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _point(db, tenant_id: int, device_id: int, code="T01") -> Point:
    point = Point(
        tenant_id=tenant_id,
        device_id=device_id,
        code=code,
        name=code,
        data_type="number",
    )
    db.add(point)
    db.commit()
    return point


def _latest(db, tenant_id: int, device_id: int, point_id: int, value=23.5) -> None:
    now = datetime.now(UTC)
    db.add(
        ReadingLatest(
            tenant_id=tenant_id,
            device_id=device_id,
            point_id=point_id,
            value_double=value,
            quality=0,
            device_ts=now,
            received_ts=now,
        )
    )
    db.commit()


def test_attribute_definition_crud_and_duplicate(client, auth_headers):
    asset_type = _type(client, auth_headers)
    definition = _definition(
        client,
        auth_headers,
        asset_type["id"],
        code="rated_power",
        name="额定功率",
        unit="kW",
        sort_order=2,
    )
    assert definition["unit"] == "kW"
    assert definition["source"] == "static"
    assert definition["sort_order"] == 2

    duplicate = client.post(
        f"/api/v1/asset-types/{asset_type['id']}/attributes",
        headers=auth_headers,
        json={"code": "rated_power", "name": "重复"},
    )
    assert duplicate.status_code == 409

    listed = client.get(
        f"/api/v1/asset-types/{asset_type['id']}/attributes",
        headers=auth_headers,
    )
    assert listed.status_code == 200
    assert [item["code"] for item in listed.json()["items"]] == ["rated_power"]

    updated = client.put(
        f"/api/v1/asset-types/{asset_type['id']}/attributes/{definition['id']}",
        headers=auth_headers,
        json={
            "code": "rated_power",
            "name": "额定功率改",
            "data_type": "number",
            "source": "static",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "额定功率改"

    removed = client.delete(
        f"/api/v1/asset-types/{asset_type['id']}/attributes/{definition['id']}",
        headers=auth_headers,
    )
    assert removed.status_code == 200
    assert (
        client.get(
            f"/api/v1/asset-types/{asset_type['id']}/attributes",
            headers=auth_headers,
        ).json()["items"]
        == []
    )


def test_static_attribute_values_and_required(client, auth_headers):
    site = _site(client, auth_headers)
    asset_type = _type(client, auth_headers)
    asset = _asset(client, auth_headers, site["id"], "A1", asset_type["id"])
    definition = _definition(
        client,
        auth_headers,
        asset_type["id"],
        code="model",
        name="型号",
        data_type="string",
        required=True,
    )

    missing = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={"items": [{"definition_id": definition["id"]}]},
    )
    assert missing.status_code == 422
    assert "必填" in missing.json()["message"]

    saved = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {
                    "definition_id": definition["id"],
                    "value_text": "XG-200",
                }
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    item = saved.json()["items"][0]
    assert item["value_text"] == "XG-200"
    assert item["source"] == "static"
    assert item["latest_value"] is None

    listed = client.get(
        f"/api/v1/assets/{asset['id']}/attributes", headers=auth_headers
    )
    assert listed.json()["items"][0]["value_text"] == "XG-200"


def test_telemetry_attribute_binding_and_latest_value(client, auth_headers, db):
    site = _site(client, auth_headers)
    asset_type = _type(client, auth_headers)
    asset = _asset(client, auth_headers, site["id"], "A1", asset_type["id"])
    other_asset = _asset(client, auth_headers, site["id"], "A2", asset_type["id"])
    product = _product(client, auth_headers)
    device = _device(
        client, auth_headers, "D1", product["id"], asset_id=asset["id"]
    )
    other_device = _device(
        client, auth_headers, "D2", product["id"], asset_id=other_asset["id"]
    )
    point = _point(db, 1, device["id"])
    _point(db, 1, other_device["id"])
    _latest(db, 1, device["id"], point.id)

    definition = _definition(
        client,
        auth_headers,
        asset_type["id"],
        code="flow",
        name="流量",
        unit="m3/h",
        source="telemetry",
    )

    foreign = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {
                    "definition_id": definition["id"],
                    "device_id": other_device["id"],
                    "point_code": "T01",
                }
            ]
        },
    )
    assert foreign.status_code == 422
    assert "当前资产" in foreign.json()["message"]

    unknown_point = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {
                    "definition_id": definition["id"],
                    "device_id": device["id"],
                    "point_code": "NOPE",
                }
            ]
        },
    )
    assert unknown_point.status_code == 404

    saved = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {
                    "definition_id": definition["id"],
                    "device_id": device["id"],
                    "point_code": "T01",
                }
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    item = saved.json()["items"][0]
    assert item["device_code"] == "D1"
    assert item["point_name"] == "T01"
    assert item["latest_value"] == 23.5
    assert item["received_ts"] is not None

    # Rebinding an attribute to a device that belongs elsewhere is rejected.
    rebound = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {
                    "definition_id": definition["id"],
                    "device_id": other_device["id"],
                    "point_code": "T01",
                }
            ]
        },
    )
    assert rebound.status_code == 422


def test_asset_type_change_clears_attribute_values(client, auth_headers):
    site = _site(client, auth_headers)
    first = _type(client, auth_headers, "pump")
    second = _type(client, auth_headers, "valve")
    asset = _asset(client, auth_headers, site["id"], "A1", first["id"])
    definition = _definition(
        client, auth_headers, first["id"], code="model", name="型号"
    )
    saved = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {"definition_id": definition["id"], "value_text": "XG-200"}
            ]
        },
    )
    assert saved.status_code == 200

    moved = client.put(
        f"/api/v1/assets/{asset['id']}",
        headers=auth_headers,
        json={"type_id": second["id"]},
    )
    assert moved.status_code == 200

    new_type_attributes = client.get(
        f"/api/v1/assets/{asset['id']}/attributes", headers=auth_headers
    )
    assert new_type_attributes.json()["items"] == []
    # The old template's value row is gone, not merely hidden.
    unchanged_type = client.put(
        f"/api/v1/assets/{asset['id']}",
        headers=auth_headers,
        json={"type_id": first["id"]},
    )
    assert unchanged_type.status_code == 200
    restored = client.get(
        f"/api/v1/assets/{asset['id']}/attributes", headers=auth_headers
    )
    assert restored.json()["items"][0]["value_text"] is None


def test_asset_tree_and_flat_list_report_devices(client, auth_headers):
    site = _site(client, auth_headers)
    asset_type = _type(client, auth_headers)
    root = _asset(client, auth_headers, site["id"], "A1", asset_type["id"])
    _asset(client, auth_headers, site["id"], "A2", asset_type["id"])
    product = _product(client, auth_headers)
    _device(client, auth_headers, "D1", product["id"], asset_id=root["id"])
    _device(client, auth_headers, "D2", product["id"], asset_id=root["id"])

    tree = client.get(
        f"/api/v1/assets/tree?site_id={site['id']}", headers=auth_headers
    )
    by_code = {node["code"]: node for node in tree.json()}
    assert by_code["A1"]["device_count"] == 2
    assert by_code["A2"]["device_count"] == 0

    flat = client.get("/api/v1/assets", headers=auth_headers)
    assert flat.status_code == 200
    assert {item["code"] for item in flat.json()["items"]} == {"A1", "A2"}
    filtered = client.get(
        f"/api/v1/devices?asset_id={root['id']}", headers=auth_headers
    )
    assert {item["code"] for item in filtered.json()["items"]} == {"D1", "D2"}


def test_alarm_list_exposes_asset_and_filters(client, auth_headers, db):
    site = _site(client, auth_headers)
    asset_type = _type(client, auth_headers)
    asset = _asset(client, auth_headers, site["id"], "A1", asset_type["id"])
    product = _product(client, auth_headers)
    device = _device(
        client, auth_headers, "D1", product["id"], asset_id=asset["id"]
    )
    rule = Rule(
        tenant_id=1,
        name="温度过高",
        trigger={"type": "telemetry"},
        condition={},
        actions=[],
        severity="major",
    )
    db.add(rule)
    db.flush()
    now = datetime.now(UTC)
    db.add(
        Alarm(
            tenant_id=1,
            rule_id=rule.id,
            device_id=device["id"],
            fingerprint="fp-1",
            severity="major",
            status="active",
            message="温度过高",
            labels={},
            first_triggered_at=now,
            last_triggered_at=now,
            count=1,
        )
    )
    db.commit()

    listed = client.get("/api/v1/alarms", headers=auth_headers)
    assert listed.status_code == 200
    item = listed.json()["items"][0]
    assert item["asset_id"] == asset["id"]
    assert item["asset_name"] == "A1"

    filtered = client.get(
        f"/api/v1/alarms?asset_id={asset['id']}", headers=auth_headers
    )
    assert filtered.json()["total"] == 1
    other = client.get("/api/v1/alarms?asset_id=999", headers=auth_headers)
    assert other.json()["total"] == 0


def test_public_dashboard_asset_attributes_are_scoped(
    client, auth_headers, db
):
    site = _site(client, auth_headers)
    asset_type = _type(client, auth_headers)
    asset = _asset(client, auth_headers, site["id"], "A1", asset_type["id"])
    other = _asset(client, auth_headers, site["id"], "A2", asset_type["id"])
    definition = _definition(
        client, auth_headers, asset_type["id"], code="model", name="型号"
    )
    client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {"definition_id": definition["id"], "value_text": "XG-200"}
            ]
        },
    )

    dashboard = client.post(
        "/api/v1/dashboards",
        headers=auth_headers,
        json={
            "code": "dash-assets",
            "name": "资产看板",
            "layout": {"columns": 12},
            "widgets": [
                {
                    "id": "w1",
                    "type": "asset-attributes",
                    "title": "资产属性",
                    "x": 0,
                    "y": 0,
                    "w": 6,
                    "h": 4,
                    "config": {"asset_id": asset["id"]},
                }
            ],
            "variables": [],
        },
    )
    assert dashboard.status_code == 201, dashboard.text
    token = client.post(
        f"/api/v1/dashboards/{dashboard.json()['id']}/share",
        headers=auth_headers,
    ).json()["token"]

    shared = client.get(
        f"/api/v1/public/dashboards/{token}/assets/{asset['id']}/attributes"
    )
    assert shared.status_code == 200, shared.text
    assert shared.json()["items"][0]["value_text"] == "XG-200"

    denied = client.get(
        f"/api/v1/public/dashboards/{token}/assets/{other['id']}/attributes"
    )
    assert denied.status_code == 403


def test_asset_attribute_requires_asset_scope(client, auth_headers):
    site = _site(client, auth_headers)
    asset_type = _type(client, auth_headers)
    asset = _asset(client, auth_headers, site["id"], "A1", asset_type["id"])
    missing = client.get("/api/v1/assets/999999/attributes", headers=auth_headers)
    assert missing.status_code == 404
    ok = client.get(f"/api/v1/assets/{asset['id']}/attributes", headers=auth_headers)
    assert ok.status_code == 200


def test_asset_and_device_delete_clear_attribute_values(
    client, auth_headers, db
):
    site = _site(client, auth_headers)
    asset_type = _type(client, auth_headers)
    asset = _asset(client, auth_headers, site["id"], "A1", asset_type["id"])
    product = _product(client, auth_headers)
    device = Device(
        tenant_id=1,
        product_id=product["id"],
        asset_id=asset["id"],
        code="D1",
        name="D1",
        lifecycle_status="pre_registered",
    )
    db.add(device)
    db.commit()
    _point(db, 1, device.id)
    static = _definition(
        client, auth_headers, asset_type["id"], code="model", name="型号"
    )
    telemetry = _definition(
        client,
        auth_headers,
        asset_type["id"],
        code="flow",
        name="流量",
        source="telemetry",
    )
    client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {"definition_id": static["id"], "value_text": "XG-200"},
                {
                    "definition_id": telemetry["id"],
                    "device_id": device.id,
                    "point_code": "T01",
                },
            ]
        },
    )

    removed_device = client.delete(
        f"/api/v1/devices/{device.id}", headers=auth_headers
    )
    assert removed_device.status_code == 200, removed_device.text
    after_device = client.get(
        f"/api/v1/assets/{asset['id']}/attributes", headers=auth_headers
    )
    flow = next(
        item for item in after_device.json()["items"] if item["code"] == "flow"
    )
    assert flow["device_id"] is None
    assert flow["point_code"] is None

    removed_asset = client.delete(
        f"/api/v1/assets/{asset['id']}", headers=auth_headers
    )
    assert removed_asset.status_code == 200, removed_asset.text
    assert (
        client.get(
            f"/api/v1/assets/{asset['id']}/attributes", headers=auth_headers
        ).status_code
        == 404
    )


def test_asset_computed_formula_and_cross_device_aggregate(
    client, auth_headers, db, admin
):
    project = _type(client, auth_headers, code="computed")
    site = _site(client, auth_headers, code="S-CALC")
    asset = _asset(client, auth_headers, site["id"], "A-CALC", project["id"])
    product = _product(client, auth_headers, code="P-CALC")
    first = _device(client, auth_headers, "CALC-1", product["id"], asset["id"])
    second = _device(client, auth_headers, "CALC-2", product["id"], asset["id"])
    point_first = _point(db, admin.tenant_id, first["id"], "T01")
    point_second = _point(db, admin.tenant_id, second["id"], "T01")
    _latest(db, admin.tenant_id, first["id"], point_first.id, 10.0)
    _latest(db, admin.tenant_id, second["id"], point_second.id, 20.0)

    a = _definition(
        client, auth_headers, project["id"], code="a", source="telemetry"
    )
    b = _definition(
        client, auth_headers, project["id"], code="b", source="telemetry"
    )
    c = _definition(client, auth_headers, project["id"], code="c")
    response = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {
                    "definition_id": a["id"],
                    "device_id": first["id"],
                    "point_code": "T01",
                },
                {
                    "definition_id": b["id"],
                    "bindings": [
                        {"device_id": first["id"], "point_code": "T01"},
                        {"device_id": second["id"], "point_code": "T01"},
                    ],
                    "aggregate": "avg",
                },
                {
                    "definition_id": c["id"],
                    "formula": "a + b",
                },
            ]
        },
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    by_code = {item["code"]: item for item in items}
    assert by_code["a"]["latest_value"] == 10.0
    assert by_code["b"]["latest_value"] == 15.0
    assert by_code["c"]["latest_value"] == 25.0
    assert len(by_code["b"]["bindings"]) == 2


def test_asset_formula_rejects_unknown_reference(client, auth_headers):
    project = _type(client, auth_headers, code="bad-formula")
    site = _site(client, auth_headers, code="S-BAD")
    asset = _asset(client, auth_headers, site["id"], "A-BAD", project["id"])
    definition = _definition(client, auth_headers, project["id"], code="a")
    response = client.put(
        f"/api/v1/assets/{asset['id']}/attributes",
        headers=auth_headers,
        json={
            "items": [
                {"definition_id": definition["id"], "formula": "missing + 1"}
            ]
        },
    )
    assert response.status_code == 422
