"""Custom Node-RED driver flow template and contract validation."""

from __future__ import annotations

from induhub.core.config import settings
from induhub.modules.driver import provisioner


def _custom_instance(client, auth_headers):
    client.post("/api/v1/collector-catalog/ensure", headers=auth_headers)
    drivers = client.get("/api/v1/drivers", headers=auth_headers).json()["items"]
    driver = next(item for item in drivers if item["code"] == "custom-node-red")
    response = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": "Custom RED",
            "device_code": "CUSTOM-RED",
            "runtime": "node-red",
            "config": {"device_code": "CUSTOM-RED"},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_custom_flow_template_has_platform_outputs(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    flow = response.json()["flow"]
    names = {node.get("name") for node in flow}
    assert {
        "InduHub 配置",
        "协议读取逻辑",
        "InduHub 读数输出",
        "InduHub 读数发布",
        "InduHub 健康输出",
        "InduHub 写入结果",
    } <= names
    assert any(node.get("type") == "tab" for node in flow)


def test_custom_flow_rejects_missing_contract_nodes(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    ).json()["flow"]
    broken = [node for node in template if node.get("name") != "InduHub 读数输出"]
    response = client.put(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow",
        headers=auth_headers,
        json={"flow": broken},
    )
    assert response.status_code == 422
    assert "InduHub 读数输出" in response.text


def test_custom_flow_deploys_into_node_red_bundle(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    ).json()["flow"]
    assert any(node.get("type") == "tab" for node in template)
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T01",
            "address": "temperature",
            "data_type": "float64",
            "cycle_ms": 1000,
            "point_code": "T01",
            "access": "read",
        },
    )
    assert tag.status_code == 201, tag.text
    deployed = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
    )
    assert deployed.status_code == 200, deployed.text
    bundle = client.get(
        "/api/v1/internal/collector-flows",
        params={"instance_id": instance["id"]},
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert bundle.status_code == 200, bundle.text
    flows = bundle.json()["flows"]
    assert any(node.get("type") == "tab" for node in flows)
    assert any(node.get("name") == "InduHub 读数输出" for node in flows)


def test_custom_template_uses_spool_outputs_and_lease(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    flow = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    ).json()["flow"]
    outputs = {
        node["name"]: node
        for node in flow
        if node.get("type") == "induhub-out"
    }
    assert outputs["InduHub 读数发布"]["kind"] == "readings"
    assert outputs["InduHub 健康发布"]["kind"] == "health"
    readings = next(node for node in flow if node.get("name") == "InduHub 读数输出")
    writes = next(node for node in flow if node.get("name") == "InduHub 写入输入")
    assert 'flow.get("induhub_active") !== true' in readings["func"]
    assert 'flow.get("induhub_active") !== true' in writes["func"]
    request = next(node for node in flow if node.get("name") == "InduHub 配置请求")
    assert "X-Collector-Owner" in request["func"]


def test_custom_driver_config_lease_is_single_active(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    url = "/api/v1/internal/custom-driver-config"
    token = {"X-Collector-Token": settings.collector_token}
    first = client.get(
        url,
        params={"instance_id": instance["id"]},
        headers={**token, "X-Collector-Owner": "host-a"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["lease"]["owner"] == "host-a"
    second = client.get(
        url,
        params={"instance_id": instance["id"]},
        headers={**token, "X-Collector-Owner": "host-b"},
    )
    assert second.status_code == 409
    renewed = client.get(
        url,
        params={"instance_id": instance["id"]},
        headers={**token, "X-Collector-Owner": "host-a"},
    )
    assert renewed.status_code == 200


def test_deploy_upgrades_old_custom_flow_contract_nodes(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    flow = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    ).json()["flow"]
    for node in flow:
        if node.get("name") == "InduHub 读数发布":
            node["type"] = "mqtt out"
            node["topic"] = "iot.internal.readings.batch"
        if node.get("name") == "InduHub 读数输出":
            node["func"] = "return msg;"
    saved = client.put(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow",
        headers=auth_headers,
        json={"flow": flow},
    )
    assert saved.status_code == 200, saved.text
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T01",
            "address": "temperature",
            "data_type": "float64",
            "cycle_ms": 1000,
            "point_code": "T01",
            "access": "read",
        },
    )
    assert tag.status_code == 201, tag.text
    deployed = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
    )
    assert deployed.status_code == 200, deployed.text
    bundle = client.get(
        "/api/v1/internal/collector-flows",
        params={"instance_id": instance["id"]},
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert bundle.status_code == 200, bundle.text
    payload = bundle.json()
    assert payload["custom_instances"][0]["id"] == instance["id"]
    out = next(
        node
        for node in payload["flows"]
        if node.get("name") == "InduHub 读数发布"
    )
    readings = next(
        node for node in payload["flows"] if node.get("name") == "InduHub 读数输出"
    )
    assert out["type"] == "induhub-out"
    assert out["kind"] == "readings"
    assert 'flow.get("induhub_active") !== true' in readings["func"]


def test_custom_runtime_allows_guarded_writes(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    )
    assert template.status_code == 200, template.text
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "W01",
            "address": "setpoint",
            "data_type": "float64",
            "cycle_ms": 1000,
            "point_code": "W01",
            "access": "readwrite",
            "write_min": 0,
            "write_max": 100,
        },
    )
    assert tag.status_code == 201, tag.text
    deployed = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
    )
    assert deployed.status_code == 200, deployed.text
    response = client.post(
        f"/api/v1/driver-instances/{instance['id']}/writes",
        headers=auth_headers,
        json={"tag_id": tag.json()["id"], "value": 42},
    )
    assert response.status_code == 201, response.text
    assert response.json()["value"] == 42


def test_deploy_requests_a_per_instance_host(client, auth_headers, monkeypatch):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    )
    assert template.status_code == 200, template.text
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T01",
            "address": "temperature",
            "data_type": "float64",
            "cycle_ms": 1000,
            "point_code": "T01",
            "access": "read",
        },
    )
    assert tag.status_code == 201, tag.text
    ensured: list[int] = []
    monkeypatch.setattr(
        provisioner,
        "ensure_host",
        lambda instance_id, **kwargs: ensured.append(instance_id) or True,
    )
    deployed = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
    )
    assert deployed.status_code == 200, deployed.text
    assert ensured == [instance["id"]]


def test_per_instance_mode_removes_custom_flow_from_shared_bundle(
    client, auth_headers, monkeypatch
):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    )
    assert template.status_code == 200, template.text
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T01",
            "address": "temperature",
            "data_type": "float64",
            "cycle_ms": 1000,
            "point_code": "T01",
            "access": "read",
        },
    )
    assert tag.status_code == 201, tag.text
    monkeypatch.setattr(provisioner, "ensure_host", lambda *args, **kwargs: True)
    monkeypatch.setattr(settings, "driver_host_per_instance", True)
    deployed = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy",
        headers=auth_headers,
    )
    assert deployed.status_code == 200, deployed.text
    token = {"X-Collector-Token": settings.collector_token}
    shared = client.get("/api/v1/internal/collector-flows", headers=token)
    assert shared.status_code == 200, shared.text
    assert not any(
        node.get("name") == "InduHub 读数输出" for node in shared.json()["flows"]
    )
    scoped = client.get(
        "/api/v1/internal/collector-flows",
        params={"instance_id": instance["id"]},
        headers=token,
    )
    assert scoped.status_code == 200, scoped.text
    assert any(
        node.get("name") == "InduHub 读数输出" for node in scoped.json()["flows"]
    )


def test_delete_custom_instance_removes_related_rows(
    client, auth_headers, monkeypatch
):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    )
    assert template.status_code == 200, template.text
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T01",
            "address": "temperature",
            "data_type": "float64",
            "cycle_ms": 1000,
            "point_code": "T01",
            "access": "read",
        },
    )
    assert tag.status_code == 201, tag.text
    monkeypatch.setattr(provisioner, "ensure_host", lambda *args, **kwargs: True)
    monkeypatch.setattr(provisioner, "remove_host", lambda *args, **kwargs: True)
    assert (
        client.post(
            f"/api/v1/driver-instances/{instance['id']}/deploy",
            headers=auth_headers,
        ).status_code
        == 200
    )
    deleted = client.delete(
        f"/api/v1/driver-instances/{instance['id']}", headers=auth_headers
    )
    assert deleted.status_code == 204, deleted.text
    missing = client.get(
        f"/api/v1/driver-instances/{instance['id']}", headers=auth_headers
    )
    assert missing.status_code == 404


def test_editor_flow_write_back_persists_without_broker(client, auth_headers):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    )
    assert template.status_code == 200, template.text
    flow = client.get(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow",
        headers=auth_headers,
    ).json()["flow"]
    tab = next(node["id"] for node in flow if node.get("type") == "tab")
    flow.append(
        {
            "id": "675a300c5387ef38",
            "type": "mqtt-broker",
            "name": "Internal broker",
        }
    )
    flow.append(
        {
            "id": "external-broker",
            "type": "mqtt-broker",
            "name": "Customer broker",
        }
    )
    flow.append(
        {
            "id": "probe-comment",
            "type": "comment",
            "z": tab,
            "name": "write-back probe",
            "info": "",
        }
    )
    saved = client.put(
        f"/api/v1/internal/driver-instances/{instance['id']}/custom-flow",
        headers={"X-Collector-Token": instance["collector_token"]},
        json={"flow": flow},
    )
    assert saved.status_code == 200, saved.text
    stored = client.get(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow",
        headers=auth_headers,
    ).json()["flow"]
    ids = {node.get("id") for node in stored}
    assert "675a300c5387ef38" not in ids
    assert "external-broker" in ids
    assert any(node.get("name") == "write-back probe" for node in stored)


def test_editor_flow_write_back_rejects_shared_token_and_missing_contract(
    client, auth_headers
):
    instance = _custom_instance(client, auth_headers)
    template = client.post(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow/template",
        headers=auth_headers,
    )
    assert template.status_code == 200, template.text
    flow = client.get(
        f"/api/v1/driver-instances/{instance['id']}/custom-flow",
        headers=auth_headers,
    ).json()["flow"]
    shared = client.put(
        f"/api/v1/internal/driver-instances/{instance['id']}/custom-flow",
        headers={"X-Collector-Token": settings.collector_token},
        json={"flow": flow},
    )
    assert shared.status_code == 403
    broken = [node for node in flow if node.get("name") != "InduHub 读数输出"]
    rejected = client.put(
        f"/api/v1/internal/driver-instances/{instance['id']}/custom-flow",
        headers={"X-Collector-Token": instance["collector_token"]},
        json={"flow": broken},
    )
    assert rejected.status_code == 422
    assert "InduHub 读数输出" in rejected.text


def test_instance_resource_quota_updates_provisioner(
    client, auth_headers, monkeypatch
):
    instance = _custom_instance(client, auth_headers)
    calls: list[dict] = []
    monkeypatch.setattr(
        provisioner,
        "ensure_host",
        lambda instance_id, **kwargs: calls.append(kwargs) or True,
    )
    started = client.post(
        f"/api/v1/driver-instances/{instance['id']}/start", headers=auth_headers
    )
    assert started.status_code == 200, started.text
    response = client.put(
        f"/api/v1/driver-instances/{instance['id']}/resources",
        headers=auth_headers,
        json={
            "cpu_request": "250m",
            "cpu_limit": "1",
            "memory_request": "256Mi",
            "memory_limit": "1Gi",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["resources"]["cpu_limit"] == "1"
    assert calls[-1]["resources"]["memory_limit"] == "1Gi"
