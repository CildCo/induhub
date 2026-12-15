"""Collector configuration, S7 flow generation and external collector tests."""

from __future__ import annotations

import pytest

from induhub.modules.driver.acquisition import (
    _flatten_json_points,
    _mqtt_client_kwargs,
)
from induhub.modules.driver.flow_builder import build_runtime, convert_s7_address

S7_MANIFEST = {
    "code": "s7",
    "name": "Siemens S7",
    "version": "1.0.0",
    "protocol": "s7",
    "config_schema": {
        "type": "object",
        "required": ["ip_address", "device_code"],
        "properties": {
            "ip_address": {"type": "string"},
            "rack_number": {"type": "integer"},
            "slot_number": {"type": "integer"},
            "plc_type": {"type": "string"},
            "device_code": {"type": "string"},
        },
    },
    "capabilities": ["read"],
    "resources": {"cpu": "100m", "memory": "128Mi"},
}


@pytest.mark.parametrize(
    ("address", "data_type", "expected"),
    [
        ("DB1.DBX0.0", "bool", "DB1,X0.0"),
        ("DB1.DBB2", "byte", "DB1,B2"),
        ("DB1.DBW4", "int", "DB1,I4"),
        ("DB1.DBW4", "word", "DB1,WORD4"),
        ("DB1.DBD6", "real", "DB1,REAL6"),
        ("DB1.DBD6", "dint", "DB1,DI6"),
        ("DB1.DBD6", "dword", "DB1,DWORD6"),
        ("M0.0", "bool", "M0.0"),
        ("I1.2", "bool", "I1.2"),
        ("Q2.1", "bool", "Q2.1"),
        ("MB3", "byte", "MB3"),
        ("MW4", "int", "MI4"),
        ("MD8", "real", "MR8"),
        ("DB5,X0.1", "bool", "DB5,X0.1"),
    ],
)
def test_s7_address_conversion(address, data_type, expected):
    assert convert_s7_address(address, data_type) == expected


def test_s7_address_rejects_mismatched_type():
    with pytest.raises(ValueError):
        convert_s7_address("DB1.DBX0.0", "real")
    with pytest.raises(ValueError):
        convert_s7_address("DB1.DBD0", "word")


def _create_s7(client, headers, *, name="PLC-1", device_code="PLC-1", runtime="node-red"):
    driver = client.post(
        "/api/v1/drivers",
        headers=headers,
        json={"manifest": S7_MANIFEST, "checksum": "sha256:s7"},
    )
    assert driver.status_code == 201, driver.text
    instance = client.post(
        "/api/v1/driver-instances",
        headers=headers,
        json={
            "driver_id": driver.json()["id"],
            "name": name,
            "device_code": device_code,
            "runtime": runtime,
            "config": {
                "ip_address": "127.0.0.1",
                "rack_number": 0,
                "slot_number": 1,
                "plc_type": "1200/1500",
                "device_code": device_code,
            },
        },
    )
    assert instance.status_code == 201, instance.text
    return instance.json()


def _tag(**overrides):
    payload = {
        "name": "T01",
        "address": "DB1.DBD0",
        "data_type": "real",
        "cycle_ms": 1000,
        "point_code": "T01",
    }
    payload.update(overrides)
    return payload


def test_builtin_catalog_ensure(client, auth_headers):
    catalog = client.get("/api/v1/collector-catalog", headers=auth_headers)
    assert catalog.status_code == 200
    codes = {item["code"] for item in catalog.json()["items"]}
    assert "s7" in codes
    ensured = client.post("/api/v1/collector-catalog/ensure", headers=auth_headers)
    assert ensured.status_code == 200
    assert {item["code"] for item in ensured.json()["items"]} >= {
        "s7",
        "modbus-tcp",
        "opcua",
        "http-pull",
        "mqtt-bridge",
        "custom-node-red",
        "snmp",
        "ethernet-ip",
        "mitsubishi-modbus",
        "omron-modbus",
        "delta-modbus",
        "bacnet",
        "iec104",
    }
    again = client.post("/api/v1/collector-catalog/ensure", headers=auth_headers)
    assert again.status_code == 200
    assert len(again.json()["items"]) == 13


def test_tags_deploy_and_runtime_bundle(client, auth_headers, db):
    from induhub.core.config import settings
    from induhub.modules.driver.models import DriverInstance

    instance = _create_s7(client, auth_headers)
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json=_tag(),
    )
    assert tag.status_code == 201, tag.text

    deploy = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy", headers=auth_headers
    )
    assert deploy.status_code == 200, deploy.text
    body = deploy.json()
    assert body["deploy_revision"] == 1
    assert body["device_created"] is True
    assert body["points_created"] == 1

    diagnostics = client.get(
        f"/api/v1/driver-instances/{instance['id']}/diagnostics",
        headers=auth_headers,
    )
    assert diagnostics.status_code == 200
    assert diagnostics.json()["enabled_tags"] == 1
    assert diagnostics.json()["device_code"] == "PLC-1"

    runtime = client.get(
        "/api/v1/internal/collector-flows",
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert runtime.status_code == 200, runtime.text
    bundle = runtime.json()
    assert bundle["revision"]
    types = {node.get("type") for node in bundle["flows"]}
    assert {"s7 endpoint", "s7 in", "mqtt out", "tab"} <= types
    endpoint = next(node for node in bundle["flows"] if node.get("type") == "s7 endpoint")
    assert endpoint["address"] == "127.0.0.1"
    assert endpoint["vartable"] == [{"name": "T01", "addr": "DB1,REAL0"}]

    unauthorized = client.get("/api/v1/internal/collector-flows")
    assert unauthorized.status_code == 403

    db.expire_all()
    stored = db.get(DriverInstance, instance["id"])
    assert stored is not None and stored.status == "running"


def test_tag_import_and_bulk_update(client, auth_headers):
    instance = _create_s7(client, auth_headers)
    result = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags/import",
        headers=auth_headers,
        json={
            "rows": [
                _tag(
                    name="T01",
                    address="DB1.DBD0",
                    point_code="T01",
                    byte_order="little",
                    word_order="little",
                    deadband=0.5,
                    timestamp_source="source",
                ),
                _tag(name="T02", address="DB1.DBD4", point_code="T02"),
                _tag(name="bad", address="NOT-AN-ADDRESS", point_code="X"),
            ]
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["created"] == 2
    assert len(result.json()["errors"]) == 1

    tags = client.get(
        f"/api/v1/driver-instances/{instance['id']}/tags", headers=auth_headers
    ).json()["items"]
    t01 = next(tag for tag in tags if tag["name"] == "T01")
    assert t01["byte_order"] == "little"
    assert t01["word_order"] == "little"
    assert t01["deadband"] == 0.5
    assert t01["timestamp_source"] == "source"
    ids = [tag["id"] for tag in tags]
    bulk = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags/bulk",
        headers=auth_headers,
        json={"ids": ids, "cycle_ms": 5000},
    )
    assert bulk.status_code == 200
    assert bulk.json()["updated"] == 2


def test_tag_import_accepts_csv_with_mapping(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-csv", device_code="PLC-csv")
    result = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags/import",
        headers=auth_headers,
        json={
            "csv": (
                "名称,地址,类型\n"
                "T01,DB1.DBD0,real\n"
                "T02,DB1.DBD4,real\n"
            ),
            "mapping": {"name": "名称", "address": "地址", "data_type": "类型"},
        },
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["created"] == 2
    assert body["failed"] == 0
    assert len(body["items"]) == 2
    tags = client.get(
        f"/api/v1/driver-instances/{instance['id']}/tags", headers=auth_headers
    ).json()["items"]
    assert {tag["name"] for tag in tags} == {"T01", "T02"}


def test_test_connection_failure_is_recorded(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-bad", device_code="PLC-bad")
    # 203.0.113.1 is TEST-NET-3 and must not be reachable.
    instance["config"]["ip_address"] = "203.0.113.1"
    result = client.post(
        f"/api/v1/driver-instances/{instance['id']}/test", headers=auth_headers
    )
    assert result.status_code == 200, result.text
    assert result.json()["ok"] is False

    diagnostics = client.get(
        f"/api/v1/driver-instances/{instance['id']}/diagnostics",
        headers=auth_headers,
    ).json()
    assert diagnostics["last_test_ok"] is False
    assert diagnostics["last_test_error"]


def test_external_collector_config_and_readings(client, auth_headers, db):
    instance = _create_s7(client, auth_headers, name="PLC-ext", device_code="PLC-ext")
    client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json=_tag(),
    )
    deploy = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy", headers=auth_headers
    )
    assert deploy.status_code == 200, deploy.text

    created = client.post(
        "/api/v1/collectors",
        headers=auth_headers,
        json={"code": "edge-1", "name": "现场采集器"},
    )
    assert created.status_code == 201, created.text
    secret = created.json()["secret"]
    assert secret

    config = client.get(
        "/api/v1/collector-ingest/default/edge-1/config",
        headers={"X-Collector-Secret": secret},
    )
    assert config.status_code == 200, config.text
    devices = config.json()["devices"]
    assert any(device["code"] == "PLC-ext" for device in devices)

    ingest = client.post(
        "/api/v1/collector-ingest/default/edge-1/readings",
        headers={"X-Collector-Secret": secret},
        json={
            "device_code": "PLC-ext",
            "readings": [
                {"point": "T01", "ts": "2026-11-26T10:00:00Z", "value": 42.5}
            ],
        },
    )
    assert ingest.status_code == 200, ingest.text
    assert ingest.json()["accepted"] == 1

    bad = client.post(
        "/api/v1/collector-ingest/default/edge-1/readings",
        headers={"X-Collector-Secret": "wrong"},
        json={"device_code": "PLC-ext", "readings": []},
    )
    assert bad.status_code == 401


def test_build_runtime_revision_changes_with_tags(db, admin):
    from induhub.modules.driver.models import Driver, DriverInstance, DriverTag

    driver = Driver(
        tenant_id=admin.tenant_id,
        code="s7",
        name="S7",
        version="1.0.0",
        protocol="s7",
        manifest=S7_MANIFEST,
        checksum="sha256:s7",
    )
    db.add(driver)
    db.flush()
    instance = DriverInstance(
        tenant_id=admin.tenant_id,
        driver_id=driver.id,
        name="PLC",
        config={"ip_address": "127.0.0.1", "rack_number": 0, "slot_number": 1},
        device_code="PLC",
        status="running",
    )
    db.add(instance)
    db.flush()
    tag = DriverTag(
        tenant_id=admin.tenant_id,
        driver_instance_id=instance.id,
        name="T01",
        address="DB1.DBD0",
        data_type="real",
        cycle_ms=1000,
        acquisition_mode="cyclic",
        access="read",
        point_code="T01",
    )
    db.add(tag)
    db.commit()

    first = build_runtime([(instance, [tag])])
    second = build_runtime([(instance, [tag])])
    assert first["revision"] == second["revision"]

    tag.address = "DB1.DBD4"
    db.commit()
    third = build_runtime([(instance, [tag])])
    assert third["revision"] != first["revision"]
    endpoint = next(node for node in third["flows"] if node.get("type") == "s7 endpoint")
    assert endpoint["vartable"] == [{"name": "T01", "addr": "DB1,REAL4"}]


@pytest.mark.parametrize(
    ("address", "data_type", "node_type", "offset", "quantity"),
    [
        ("HR:0", "uint16", "HoldingRegister", 0, 1),
        ("40001", "int16", "HoldingRegister", 0, 1),
        ("30010", "float32", "InputRegister", 9, 2),
        ("C:3", "bool", "Coil", 3, 1),
        ("DI:2", "bool", "Input", 2, 1),
        ("IR:7", "float64", "InputRegister", 7, 4),
    ],
)
def test_modbus_address_parsing(address, data_type, node_type, offset, quantity):
    from induhub.modules.driver.flow_builder import parse_modbus_address

    assert parse_modbus_address(address, data_type) == (
        node_type,
        offset,
        quantity,
        data_type,
    )


def _protocol_driver(protocol, code, config_schema):
    return {
        "code": code,
        "name": code,
        "version": "1.0.0",
        "protocol": protocol,
        "config_schema": {
            "type": "object",
            "properties": config_schema,
        },
        "capabilities": ["read"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    }


def _create_protocol_instance(client, headers, protocol, config, tag):
    driver = client.post(
        "/api/v1/drivers",
        headers=headers,
        json={
            "manifest": _protocol_driver(
                protocol,
                f"drv-{protocol}",
                {
                    key: {"type": "integer" if isinstance(value, int) else "string"}
                    for key, value in config.items()
                },
            ),
            "checksum": f"sha256:{protocol}",
        },
    )
    assert driver.status_code == 201, driver.text
    instance = client.post(
        "/api/v1/driver-instances",
        headers=headers,
        json={
            "driver_id": driver.json()["id"],
            "name": f"inst-{protocol}",
            "device_code": f"DEV-{protocol}",
            "config": config,
        },
    )
    assert instance.status_code == 201, instance.text
    created = client.post(
        f"/api/v1/driver-instances/{instance.json()['id']}/tags",
        headers=headers,
        json=tag,
    )
    assert created.status_code == 201, created.text
    deploy = client.post(
        f"/api/v1/driver-instances/{instance.json()['id']}/deploy",
        headers=headers,
    )
    assert deploy.status_code == 200, deploy.text
    return instance.json()


def _bundle(client):
    from induhub.core.config import settings

    response = client.get(
        "/api/v1/internal/collector-flows",
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_deploy_modbus_and_runtime_nodes(client, auth_headers):
    _create_protocol_instance(
        client,
        auth_headers,
        "modbus-tcp",
        {"host": "127.0.0.1", "port": 502, "unit_id": 1},
        {
            "name": "T01",
            "address": "HR:0",
            "data_type": "uint16",
            "point_code": "T01",
            "scale": 0.1,
        },
    )
    bundle = _bundle(client)
    types = {node.get("type") for node in bundle["flows"]}
    assert {"modbus-client", "modbus-read", "mqtt out"} <= types
    decoder = next(
        node
        for node in bundle["flows"]
        if node.get("name") == "Decode Modbus value"
    )
    assert "0.1" in decoder["func"]


def test_deploy_opcua_and_runtime_nodes(client, auth_headers):
    _create_protocol_instance(
        client,
        auth_headers,
        "opcua",
        {"endpoint": "opc.tcp://127.0.0.1:4840"},
        {
            "name": "T01",
            "address": "ns=2;s=Demo.Temperature",
            "data_type": "real",
            "point_code": "T01",
        },
    )
    bundle = _bundle(client)
    types = {node.get("type") for node in bundle["flows"]}
    assert {"OpcUa-Endpoint", "OpcUa-Client", "mqtt out"} <= types


def test_deploy_http_pull_and_runtime_nodes(client, auth_headers):
    _create_protocol_instance(
        client,
        auth_headers,
        "http",
        {"url": "http://127.0.0.1:18081/measurements"},
        {
            "name": "T01",
            "address": "data.temperature",
            "data_type": "real",
            "point_code": "T01",
        },
    )
    bundle = _bundle(client)
    types = {node.get("type") for node in bundle["flows"]}
    assert {"http request", "mqtt out"} <= types


def test_deploy_mqtt_bridge_and_runtime_nodes(client, auth_headers):
    _create_protocol_instance(
        client,
        auth_headers,
        "mqtt",
        {"broker": "127.0.0.1", "port": 1883, "topic": "demo/topic"},
        {
            "name": "T01",
            "address": "temperature",
            "data_type": "real",
            "point_code": "T01",
        },
    )
    bundle = _bundle(client)
    types = {node.get("type") for node in bundle["flows"]}
    assert {"mqtt in", "mqtt out"} <= types


def test_instance_flow_endpoint_returns_revision_and_nodes(client, auth_headers):
    instance = _create_s7(client, auth_headers)
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json=_tag(),
    )
    assert tag.status_code == 201, tag.text

    response = client.get(
        f"/api/v1/driver-instances/{instance['id']}/flow", headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["protocol"] == "s7"
    assert body["revision"]
    types = {node.get("type") for node in body["nodes"]}
    assert {"s7 endpoint", "s7 in", "mqtt out"} <= types


MODBUS_MANIFEST = {
    "code": "modbus-tcp",
    "name": "Modbus TCP",
    "version": "1.0.0",
    "protocol": "modbus-tcp",
    "config_schema": {
        "type": "object",
        "required": ["host", "device_code"],
        "properties": {
            "host": {"type": "string"},
            "port": {"type": "integer"},
            "unit_id": {"type": "integer"},
            "device_code": {"type": "string"},
        },
    },
    "capabilities": ["read"],
    "resources": {"cpu": "100m", "memory": "128Mi"},
}


def _create_modbus(client, headers, port, *, name="MB-1", device_code="MB-1"):
    driver = client.post(
        "/api/v1/drivers",
        headers=headers,
        json={"manifest": MODBUS_MANIFEST, "checksum": "sha256:modbus"},
    )
    assert driver.status_code == 201, driver.text
    instance = client.post(
        "/api/v1/driver-instances",
        headers=headers,
        json={
            "driver_id": driver.json()["id"],
            "name": name,
            "device_code": device_code,
            "config": {
                "host": "127.0.0.1",
                "port": port,
                "unit_id": 1,
                "device_code": device_code,
            },
        },
    )
    assert instance.status_code == 201, instance.text
    return instance.json()


def _serve_modbus(values):
    import socket
    import struct
    import threading

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def run():
        conn, _ = server.accept()
        try:
            data = b""
            while len(data) < 12:
                chunk = conn.recv(12 - len(data))
                if not chunk:
                    return
                data += chunk
            transaction, _, _, unit = struct.unpack(">HHHB", data[:7])
            function, start, count = struct.unpack(">BHH", data[7:12])
            payload = b"".join(
                struct.pack(">H", values[offset])
                for offset in range(start, start + count)
            )
            header = struct.pack(">HHHB", transaction, 0, len(payload) + 3, unit)
            conn.sendall(header + bytes([function, len(payload)]) + payload)
        finally:
            conn.close()
            server.close()

    threading.Thread(target=run, daemon=True).start()
    return port


def test_preview_deploy_reports_points_and_duplicate_addresses(
    client, auth_headers
):
    instance = _create_s7(client, auth_headers, name="PLC-preview", device_code="PLC-preview")
    for index, name in enumerate(("T01", "T02"), start=1):
        response = client.post(
            f"/api/v1/driver-instances/{instance['id']}/tags",
            headers=auth_headers,
            json={
                "name": name,
                "address": "DB1.DBD0",
                "data_type": "real",
                "cycle_ms": 1000,
                "point_code": f"P{index}",
            },
        )
        assert response.status_code == 201, response.text

    preview = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy/preview",
        headers=auth_headers,
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["ok"] is True
    assert body["enabled_tags"] == 2
    assert body["points_created"] == 2
    assert body["device_created"] is True
    assert body["duplicate_addresses"] == ["DB1.DBD0"]

    # A preview never creates the device or points.
    diagnostics = client.get(
        f"/api/v1/driver-instances/{instance['id']}/diagnostics",
        headers=auth_headers,
    ).json()
    assert diagnostics["instance"]["deploy_revision"] == 0


def test_preview_deploy_requires_tags(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-empty", device_code="PLC-empty")
    preview = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy/preview",
        headers=auth_headers,
    ).json()
    assert preview["ok"] is False
    assert preview["errors"][0]["message"] == "至少需要一个标签"


def test_bulk_delete_tags(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-bulk", device_code="PLC-bulk")
    ids = []
    for name in ("A1", "A2", "A3"):
        response = client.post(
            f"/api/v1/driver-instances/{instance['id']}/tags",
            headers=auth_headers,
            json={
                "name": name,
                "address": "DB1.DBW0",
                "data_type": "int",
                "cycle_ms": 1000,
                "point_code": name,
            },
        )
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])

    deleted = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags/bulk-delete",
        headers=auth_headers,
        json={"ids": ids[:2]},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == 2
    remaining = client.get(
        f"/api/v1/driver-instances/{instance['id']}/tags", headers=auth_headers
    ).json()["items"]
    assert [tag["name"] for tag in remaining] == ["A3"]


def test_discover_modbus_reads_registers(client, auth_headers):
    port = _serve_modbus([11, 22, 33])
    instance = _create_modbus(client, auth_headers, port)
    discovered = client.post(
        f"/api/v1/driver-instances/{instance['id']}/discover",
        headers=auth_headers,
        json={"start": 0, "count": 3, "area": "HR"},
    )
    assert discovered.status_code == 200, discovered.text
    body = discovered.json()
    assert body["supported"] is True
    assert body["error"] is None
    assert [point["value"] for point in body["points"]] == [11, 22, 33]
    assert body["points"][0]["label"] == "HR:0"


def test_discover_rejects_unsupported_protocol(client, auth_headers):
    manifest = {
        "code": "unknown-protocol",
        "name": "Unknown",
        "version": "1.0.0",
        "protocol": "unknown",
        "config_schema": {"type": "object", "properties": {}},
        "capabilities": ["read"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    }
    driver = client.post(
        "/api/v1/drivers",
        headers=auth_headers,
        json={"manifest": manifest, "checksum": "sha256:unknown"},
    )
    assert driver.status_code == 201, driver.text
    instance = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver.json()["id"],
            "name": "Unknown-discover",
            "device_code": "Unknown-discover",
            "config": {"device_code": "Unknown-discover"},
        },
    )
    assert instance.status_code == 201, instance.text
    discovered = client.post(
        f"/api/v1/driver-instances/{instance.json()['id']}/discover",
        headers=auth_headers,
        json={"start": 0, "count": 1},
    )
    assert discovered.status_code == 200
    assert discovered.json()["supported"] is False


def test_flatten_json_points_handles_arrays_and_objects():
    points = _flatten_json_points(
        {"line": [{"temp": 1}, {"temp": 2}], "ok": True, "text": "x"}
    )
    labels = [point.label for point in points]
    assert labels == ["line[0].temp", "line[1].temp", "ok", "text"]
    assert [point.value for point in points[:2]] == [1, 2]


def test_mqtt_client_kwargs_include_tls_material():
    import ssl

    kwargs = _mqtt_client_kwargs(
        {
            "broker": "mqtt.example",
            "port": 8883,
            "topic": "iot/v1/test",
            "username": "u",
            "password": "p",
            "tls": True,
            "ca_cert": "/certs/ca.pem",
            "client_cert": "/certs/client.pem",
            "client_key": "/certs/client.key",
            "tls_insecure": True,
        }
    )
    assert kwargs["hostname"] == "mqtt.example"
    assert kwargs["port"] == 8883
    assert kwargs["tls_insecure"] is True
    assert kwargs["tls_params"].ca_certs == "/certs/ca.pem"
    assert kwargs["tls_params"].certfile == "/certs/client.pem"
    assert kwargs["tls_params"].cert_reqs == ssl.CERT_NONE


def test_structured_test_checks_record_failure(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-checks", device_code="PLC-checks")
    instance["config"]["ip_address"] = "203.0.113.1"
    result = client.post(
        f"/api/v1/driver-instances/{instance['id']}/test", headers=auth_headers
    ).json()
    assert result["ok"] is False
    assert result["checks"][0]["key"] == "tcp"
    assert result["checks"][0]["status"] == "fail"


def test_deploy_snapshot_diff_reports_changes(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-diff", device_code="PLC-diff")
    first = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T01",
            "address": "DB1.DBW0",
            "data_type": "int",
            "cycle_ms": 1000,
            "point_code": "T01",
        },
    ).json()
    second = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T02",
            "address": "DB1.DBW2",
            "data_type": "int",
            "cycle_ms": 1000,
            "point_code": "T02",
        },
    ).json()
    deploy = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy", headers=auth_headers
    )
    assert deploy.status_code == 200, deploy.text

    clean = client.get(
        f"/api/v1/driver-instances/{instance['id']}/deploy/diff",
        headers=auth_headers,
    ).json()
    assert clean["has_snapshot"] is True
    assert clean["added"] == []
    assert clean["removed"] == []
    assert clean["changed"] == []
    assert clean["config_changes"] == []

    updated = client.put(
        f"/api/v1/driver-instances/{instance['id']}/tags/{first['id']}",
        headers=auth_headers,
        json={"cycle_ms": 5000},
    )
    assert updated.status_code == 200, updated.text
    added = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T03",
            "address": "DB1.DBW4",
            "data_type": "int",
            "cycle_ms": 1000,
            "point_code": "T03",
        },
    )
    assert added.status_code == 201, added.text
    deleted = client.delete(
        f"/api/v1/driver-instances/{instance['id']}/tags/{second['id']}",
        headers=auth_headers,
    )
    assert deleted.status_code == 204, deleted.text

    diff = client.get(
        f"/api/v1/driver-instances/{instance['id']}/deploy/diff",
        headers=auth_headers,
    ).json()
    assert diff["has_snapshot"] is True
    assert diff["baseline_revision"] == 1
    assert [tag["name"] for tag in diff["added"]] == ["T03"]
    assert [tag["name"] for tag in diff["removed"]] == ["T02"]
    assert diff["changed"][0]["name"] == "T01"
    assert diff["changed"][0]["fields"][0] == {
        "field": "cycle_ms",
        "before": 1000,
        "after": 5000,
    }


def test_deploy_diff_without_snapshot(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-nodiff", device_code="PLC-nodiff")
    diff = client.get(
        f"/api/v1/driver-instances/{instance['id']}/deploy/diff",
        headers=auth_headers,
    ).json()
    assert diff["has_snapshot"] is False
    assert diff["current_tags"] == 0


OPCUA_MANIFEST = {
    "code": "opcua",
    "name": "OPC UA",
    "version": "1.0.0",
    "protocol": "opcua",
    "config_schema": {
        "type": "object",
        "required": ["endpoint", "device_code"],
        "properties": {
            "endpoint": {"type": "string"},
            "device_code": {"type": "string"},
        },
    },
    "capabilities": ["read"],
    "resources": {"cpu": "100m", "memory": "128Mi"},
}


def _free_port():
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _serve_opcua(port, started, stop):
    import asyncio

    from asyncua import Server

    async def run():
        server = Server()
        await server.init()
        server.set_endpoint(f"opc.tcp://127.0.0.1:{port}")
        index = await server.register_namespace("http://induhub.test")
        folder = await server.nodes.objects.add_folder(index, "Plant")
        await folder.add_variable(index, "Temperature", 21.5)
        await server.start()
        started.set()
        while not stop.is_set():
            await asyncio.sleep(0.1)
        await server.stop()

    asyncio.run(run())


def test_discover_opcua_browses_nodes(client, auth_headers):
    import threading

    port = _free_port()
    started = threading.Event()
    stop = threading.Event()
    thread = threading.Thread(
        target=_serve_opcua, args=(port, started, stop), daemon=True
    )
    thread.start()
    assert started.wait(10), "OPC UA test server did not start"
    try:
        driver = client.post(
            "/api/v1/drivers",
            headers=auth_headers,
            json={"manifest": OPCUA_MANIFEST, "checksum": "sha256:opcua"},
        )
        assert driver.status_code == 201, driver.text
        instance = client.post(
            "/api/v1/driver-instances",
            headers=auth_headers,
            json={
                "driver_id": driver.json()["id"],
                "name": "OPC-1",
                "device_code": "OPC-1",
                "config": {
                    "endpoint": f"opc.tcp://127.0.0.1:{port}",
                    "device_code": "OPC-1",
                },
            },
        )
        assert instance.status_code == 201, instance.text

        discovered = client.post(
            f"/api/v1/driver-instances/{instance.json()['id']}/discover",
            headers=auth_headers,
            json={"node_id": "ns=0;i=85", "depth": 2},
        )
        assert discovered.status_code == 200, discovered.text
        body = discovered.json()
        assert body["supported"] is True
        assert body["error"] is None
        labels = {point["label"] for point in body["points"]}
        assert {"Plant", "Temperature"} <= labels
        node = next(point for point in body["points"] if point["label"] == "Temperature")
        assert node["node_id"].startswith("ns=")
    finally:
        stop.set()
        thread.join(10)


def test_discover_s7_reads_data_block(client, auth_headers):
    import time

    from snap7.server import Server
    from snap7.type import SrvArea

    port = _free_port()
    server = Server()
    server.create()
    server.register_area(SrvArea.DB, 1, bytearray([0, 11, 0, 22]))
    assert server.start_to("127.0.0.1", port) == 0
    try:
        driver = client.post(
            "/api/v1/drivers",
            headers=auth_headers,
            json={"manifest": S7_MANIFEST, "checksum": "sha256:s7-scan"},
        )
        assert driver.status_code == 201, driver.text
        instance = client.post(
            "/api/v1/driver-instances",
            headers=auth_headers,
            json={
                "driver_id": driver.json()["id"],
                "name": "PLC-scan",
                "device_code": "PLC-scan",
                "config": {
                    "ip_address": "127.0.0.1",
                    "rack_number": 0,
                    "slot_number": 1,
                    "port": port,
                    "device_code": "PLC-scan",
                },
            },
        )
        assert instance.status_code == 201, instance.text
        time.sleep(0.2)
        discovered = client.post(
            f"/api/v1/driver-instances/{instance.json()['id']}/discover",
            headers=auth_headers,
            json={"db_number": 1, "start": 0, "count": 4},
        )
        assert discovered.status_code == 200, discovered.text
        body = discovered.json()
        assert body["supported"] is True, body
        assert [point["value"] for point in body["points"]] == [11, 22]
        assert [point["label"] for point in body["points"]] == [
            "DB1.DBW0",
            "DB1.DBW2",
        ]
    finally:
        server.stop()
        server.destroy()


def _create_driver_only(client, headers, manifest, checksum):
    response = client.post(
        "/api/v1/drivers",
        headers=headers,
        json={"manifest": manifest, "checksum": checksum},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_channel_is_reused_and_delete_is_guarded(client, auth_headers):
    driver = _create_driver_only(client, auth_headers, S7_MANIFEST, "sha256:chan-s7")
    channel = client.post(
        "/api/v1/driver-channels",
        headers=auth_headers,
        json={
            "name": "车间 A 网络",
            "protocol": "s7",
            "config": {
                "ip_address": "10.0.0.5",
                "rack_number": 0,
                "slot_number": 1,
            },
        },
    )
    assert channel.status_code == 201, channel.text
    channel_id = channel.json()["id"]

    instance = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": "PLC-channel",
            "device_code": "PLC-channel",
            "channel_id": channel_id,
            "config": {"device_code": "PLC-channel"},
        },
    )
    assert instance.status_code == 201, instance.text
    body = instance.json()
    assert body["channel_id"] == channel_id
    assert body["config"]["ip_address"] == "10.0.0.5"
    assert body["config"]["device_code"] == "PLC-channel"

    listed = client.get("/api/v1/driver-channels", headers=auth_headers).json()["items"]
    assert listed[0]["instance_count"] == 1

    blocked = client.delete(
        f"/api/v1/driver-channels/{channel_id}", headers=auth_headers
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["code"] == "CONFLICT_CHANNEL_IN_USE"

    unused = client.post(
        "/api/v1/driver-channels",
        headers=auth_headers,
        json={"name": "未使用通道", "protocol": "s7", "config": {"ip_address": "10.0.0.6"}},
    )
    assert unused.status_code == 201, unused.text
    deleted = client.delete(
        f"/api/v1/driver-channels/{unused.json()['id']}", headers=auth_headers
    )
    assert deleted.status_code == 204, deleted.text


def test_channel_protocol_must_match_driver(client, auth_headers):
    driver = _create_driver_only(client, auth_headers, S7_MANIFEST, "sha256:chan-mismatch")
    channel = client.post(
        "/api/v1/driver-channels",
        headers=auth_headers,
        json={
            "name": "Modbus 网络",
            "protocol": "modbus-tcp",
            "config": {"host": "10.0.0.7", "port": 502},
        },
    )
    assert channel.status_code == 201, channel.text
    response = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": "PLC-mismatch",
            "device_code": "PLC-mismatch",
            "channel_id": channel.json()["id"],
            "config": {"device_code": "PLC-mismatch"},
        },
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "VALID_CHANNEL_PROTOCOL"


def test_delete_instance_removes_tags_and_health(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-del", device_code="PLC-del")
    tag = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json={
            "name": "T01",
            "address": "DB1.DBW0",
            "data_type": "int",
            "cycle_ms": 1000,
            "point_code": "T01",
        },
    )
    assert tag.status_code == 201, tag.text
    deploy = client.post(
        f"/api/v1/driver-instances/{instance['id']}/deploy", headers=auth_headers
    )
    assert deploy.status_code == 200, deploy.text

    deleted = client.delete(
        f"/api/v1/driver-instances/{instance['id']}", headers=auth_headers
    )
    assert deleted.status_code == 204, deleted.text
    missing = client.get(
        f"/api/v1/driver-instances/{instance['id']}", headers=auth_headers
    )
    assert missing.status_code == 404
    remaining = [
        item
        for item in client.get(
            "/api/v1/driver-instances", headers=auth_headers
        ).json()["items"]
        if item["id"] == instance["id"]
    ]
    assert remaining == []


def test_channel_edit_updates_instances_and_keeps_overrides(client, auth_headers):
    driver = _create_driver_only(client, auth_headers, S7_MANIFEST, "sha256:chan-edit")
    channel = client.post(
        "/api/v1/driver-channels",
        headers=auth_headers,
        json={
            "name": "Edit-Channel",
            "protocol": "s7",
            "config": {"ip_address": "10.0.0.5", "rack_number": 0, "slot_number": 1},
        },
    )
    assert channel.status_code == 201, channel.text
    channel_id = channel.json()["id"]
    inherited = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": "PLC-inherit",
            "device_code": "PLC-inherit",
            "channel_id": channel_id,
            "config": {"device_code": "PLC-inherit"},
        },
    )
    assert inherited.status_code == 201, inherited.text
    overridden = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": "PLC-override",
            "device_code": "PLC-override",
            "channel_id": channel_id,
            "config": {"device_code": "PLC-override", "ip_address": "10.0.0.9"},
        },
    )
    assert overridden.status_code == 201, overridden.text

    updated = client.put(
        f"/api/v1/driver-channels/{channel_id}",
        headers=auth_headers,
        json={
            "name": "Edit-Channel v2",
            "protocol": "s7",
            "config": {"ip_address": "10.0.0.8", "rack_number": 0, "slot_number": 2},
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["instance_count"] == 2

    inherit = client.get(
        f"/api/v1/driver-instances/{inherited.json()['id']}", headers=auth_headers
    ).json()
    assert inherit["config"]["ip_address"] == "10.0.0.8"
    assert inherit["config"]["slot_number"] == 2
    override = client.get(
        f"/api/v1/driver-instances/{overridden.json()['id']}", headers=auth_headers
    ).json()
    assert override["config"]["ip_address"] == "10.0.0.9"
    assert override["config"]["slot_number"] == 2

    blocked = client.put(
        f"/api/v1/driver-channels/{channel_id}",
        headers=auth_headers,
        json={
            "name": "Edit-Channel v2",
            "protocol": "modbus-tcp",
            "config": {"host": "10.0.0.8", "port": 502},
        },
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["code"] == "CONFLICT_CHANNEL_PROTOCOL"


def test_trace_toggle_read_and_clear(client, auth_headers):
    instance = _create_s7(client, auth_headers, name="PLC-trace", device_code="PLC-trace")
    enabled = client.put(
        f"/api/v1/driver-instances/{instance['id']}/trace",
        headers=auth_headers,
        json={"enabled": True},
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["enabled"] is True

    empty = client.get(
        f"/api/v1/driver-instances/{instance['id']}/trace", headers=auth_headers
    )
    assert empty.status_code == 200, empty.text
    body = empty.json()
    assert body["enabled"] is True
    assert body["retention_minutes"] == 60
    assert body["items"] == []

    cleared = client.delete(
        f"/api/v1/driver-instances/{instance['id']}/trace", headers=auth_headers
    )
    assert cleared.status_code == 204, cleared.text


def test_runtime_bundle_can_be_scoped_to_one_instance(
    client, auth_headers
):
    from induhub.core.config import settings

    first = _create_s7(
        client, auth_headers, name="PLC-A", device_code="PLC-A"
    )
    second_response = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": first["driver_id"],
            "name": "PLC-B",
            "device_code": "PLC-B",
            "config": {
                "ip_address": "127.0.0.2",
                "rack_number": 0,
                "slot_number": 1,
                "plc_type": "1200/1500",
                "device_code": "PLC-B",
            },
        },
    )
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()

    for instance, code in ((first, "PLC-A"), (second, "PLC-B")):
        created = client.post(
            f"/api/v1/driver-instances/{instance['id']}/tags",
            headers=auth_headers,
            json=_tag(name=f"T-{code}", point_code=f"T-{code}"),
        )
        assert created.status_code == 201, created.text
        deployed = client.post(
            f"/api/v1/driver-instances/{instance['id']}/deploy",
            headers=auth_headers,
        )
        assert deployed.status_code == 200, deployed.text

    def bundle(instance_id):
        response = client.get(
            "/api/v1/internal/collector-flows",
            params={"instance_id": instance_id},
            headers={"X-Collector-Token": settings.collector_token},
        )
        assert response.status_code == 200, response.text
        return response.json()

    first_bundle = bundle(first["id"])
    second_bundle = bundle(second["id"])
    first_tabs = {
        node["label"] for node in first_bundle["flows"] if node["type"] == "tab"
    }
    second_tabs = {
        node["label"] for node in second_bundle["flows"] if node["type"] == "tab"
    }
    assert first_tabs == {"PLC-A"}
    assert second_tabs == {"PLC-B"}
    assert first_bundle["revision"] != second_bundle["revision"]

    tag_id = client.get(
        f"/api/v1/driver-instances/{first['id']}/tags",
        headers=auth_headers,
    ).json()["items"][0]["id"]
    updated = client.put(
        f"/api/v1/driver-instances/{first['id']}/tags/{tag_id}",
        headers=auth_headers,
        json={"cycle_ms": 5000},
    )
    assert updated.status_code == 200, updated.text

    assert bundle(first["id"])["revision"] != first_bundle["revision"]
    assert bundle(second["id"])["revision"] == second_bundle["revision"]

    stopped = client.post(
        f"/api/v1/driver-instances/{first['id']}/stop",
        headers=auth_headers,
    )
    assert stopped.status_code == 200, stopped.text
    assert not any(
        node["type"] == "tab" for node in bundle(first["id"])["flows"]
    )

    missing = client.get(
        "/api/v1/internal/collector-flows",
        params={"instance_id": 999999},
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert missing.status_code == 404


def test_runtime_config_returns_one_instance_contract(client, auth_headers):
    from induhub.core.config import settings

    instance = _create_s7(
        client,
        auth_headers,
        name="PLC-runtime",
        device_code="PLC-runtime",
        runtime="python",
    )
    created = client.post(
        f"/api/v1/driver-instances/{instance['id']}/tags",
        headers=auth_headers,
        json=_tag(name="T01", point_code="T01"),
    )
    assert created.status_code == 201, created.text

    response = client.get(
        "/api/v1/internal/collector-config",
        params={"instance_id": instance["id"]},
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["schema_version"] == 1
    assert body["instance"]["id"] == instance["id"]
    assert body["instance"]["protocol"] == "s7"
    assert body["instance"]["device_code"] == "PLC-runtime"
    assert body["tags"][0]["point_code"] == "T01"
    assert body["tags"][0]["cycle_ms"] == 1000
    assert body["revision"]

    unauthorized = client.get(
        "/api/v1/internal/collector-config",
        params={"instance_id": instance["id"]},
    )
    assert unauthorized.status_code == 403


def test_discover_http_flattens_json_paths(client, auth_headers):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(
                {"temperature": 21.5, "nested": {"humidity": 45}}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        driver = client.post(
            "/api/v1/drivers",
            headers=auth_headers,
            json={
                "manifest": {
                    "code": "http-pull",
                    "name": "HTTP Pull",
                    "version": "1.0.0",
                    "protocol": "http",
                    "config_schema": {"type": "object", "properties": {}},
                    "capabilities": ["poll", "read"],
                    "resources": {"cpu": "100m", "memory": "128Mi"},
                },
                "checksum": "sha256:http",
            },
        )
        assert driver.status_code == 201, driver.text
        instance = client.post(
            "/api/v1/driver-instances",
            headers=auth_headers,
            json={
                "driver_id": driver.json()["id"],
                "name": "HTTP-1",
                "device_code": "HTTP-1",
                "config": {
                    "url": f"http://127.0.0.1:{server.server_port}/data",
                    "device_code": "HTTP-1",
                },
            },
        )
        assert instance.status_code == 201, instance.text
        response = client.post(
            f"/api/v1/driver-instances/{instance.json()['id']}/discover",
            headers=auth_headers,
            json={},
        )
        assert response.status_code == 200, response.text
        labels = {item["label"] for item in response.json()["points"]}
        assert labels == {"temperature", "nested.humidity"}
    finally:
        server.shutdown()
        thread.join(timeout=2)
