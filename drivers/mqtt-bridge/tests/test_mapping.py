"""Mapping and package tests for the MQTT Bridge driver.

The Python ``map_payload`` helper below is an independent **spec model**; the
shipped runtime mapping is the JavaScript function embedded in ``flow.json``.
The tests therefore also extract that JS function, compare its declared paths
and point map with ``mapping.json``, and (when ``node`` is installed) execute
it against JSON strings, Buffers and malformed payloads.

The bridge subscribes to an external MQTT topic and republishes normalized
readings on ``iot.internal.readings``. Because ``mqtt in`` delivers a string or
Buffer, the shipped function parses the payload before mapping it; malformed,
non-object and empty payloads throw so the flow's catch node reports ``error``
health instead of ``connected``.

    python drivers/mqtt-bridge/tests/test_mapping.py
    python -m pytest drivers/mqtt-bridge/tests/test_mapping.py

``mapping.json`` uses the documented orientation ``raw field -> point code``
inside ``points``.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml
from induhub.core.driver_manifest import validate_driver_manifest, validate_mapping

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
MAPPING_PATH = PACKAGE_DIR / "mapping.json"
FLOW_PATH = PACKAGE_DIR / "flow.json"
MANIFEST_PATH = PACKAGE_DIR / "driver.yaml"
DOCKERFILE_PATH = REPO_ROOT / "deploy" / "driver-host" / "Dockerfile"
ENTRYPOINT_PATH = REPO_ROOT / "deploy" / "driver-host" / "entrypoint.sh"

EXTERNAL_BROKER_NODE_ID = "0f1e2d3c4b5a6988"
INTERNAL_BROKER_NODE_ID = "0f1e2d3c4b5a6977"

NODE = shutil.which("node")
requires_node = pytest.mark.skipif(NODE is None, reason="node is not available")

SAMPLE_PAYLOAD = {
    "deviceId": "D-001",
    "timestamp": "2026-11-20T08:30:00Z",
    "temperature": 23.5,
    "humidity": 45,
}

JS_HARNESS = r"""
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const env = {
    get: (key) =>
        Object.prototype.hasOwnProperty.call(spec.env, key) ? spec.env[key] : undefined,
};
const node = { warn: (message) => process.stderr.write(String(message) + "\n") };
const flow = {
    values: Object.assign({}, spec.initialFlow || {}),
    set: function (key, value) { this.values[key] = value; },
    get: function (key) { return this.values[key]; },
};
const fn = new Function("msg", "env", "node", "flow", spec.code);
let payload = spec.payload;
if (spec.buffer) {
    payload = Buffer.from(payload, "utf8");
}
try {
    const out = fn({ payload: payload }, env, node, flow) || [];
    const rawHealth = out[1];
    const health = rawHealth == null ? [] : (Array.isArray(rawHealth) ? rawHealth : [rawHealth]);
    process.stdout.write(JSON.stringify({
        ok: true,
        readings: out[0] || [],
        health: health,
        status: flow.get("lastPollStatus"),
        lastError: flow.get("lastPollError"),
        flow: flow.values
    }));
} catch (err) {
    process.stdout.write(JSON.stringify({
        ok: false,
        error: String(err && err.message ? err.message : err),
        flow: flow.values
    }));
}
"""


def load_mapping() -> dict:
    return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))


def load_flow() -> list[dict]:
    return json.loads(FLOW_PATH.read_text(encoding="utf-8"))


def flow_function(flow: list[dict], name: str) -> dict:
    return next(
        node for node in flow if node.get("type") == "function" and node.get("name") == name
    )


def node_by_id(flow: list[dict], node_id: str) -> dict:
    return next(node for node in flow if node.get("id") == node_id)


def js_const(code: str, name: str):
    """Read a JSON-compatible ``const name = ...;`` declaration from JS."""
    match = re.search(rf"const {re.escape(name)} = (.+?);\n", code, re.DOTALL)
    assert match, f"missing const declaration: {name}"
    return json.loads(match.group(1))


def override_js_const(code: str, name: str, value) -> str:
    """Replace a ``const name = ...;`` declaration with a new JSON value."""
    replacement = f"const {name} = {json.dumps(value)};\n"
    return re.sub(
        rf"const {re.escape(name)} = .+?;\n",
        lambda _match: replacement,
        code,
        count=1,
        flags=re.DOTALL,
    )


def run_js_mapping(
    payload,
    tenant_id: int = 7,
    instance_id: int = 12,
    mapping: dict | None = None,
    as_buffer: bool = False,
    interval: int = 60,
    initial_flow: dict | None = None,
) -> dict:
    """Execute the shipped JS mapping function with Node.js.

    Returns ``{"ok": True, "readings": [...], "health": [...], ...}`` on success
    or ``{"ok": False, "error": "..."}`` when the function throws.
    ``initial_flow`` seeds the flow context to exercise health transitions.
    """
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node is not available")
    mapper = flow_function(load_flow(), "Map external message")
    code = mapper["func"]
    if mapping is not None:
        code = override_js_const(code, "points", mapping["points"])
        code = override_js_const(code, "deviceCodePath", mapping["device_code_path"])
        code = override_js_const(code, "tsPath", mapping["ts_path"])
        code = override_js_const(code, "qualityPath", mapping.get("quality_path", ""))
    spec = {
        "code": code,
        "env": {
            "INDUHUB_DRIVER_TENANT_ID": str(tenant_id),
            "INDUHUB_DRIVER_INSTANCE_ID": str(instance_id),
            "INDUHUB_POLL_INTERVAL": str(interval),
        },
        "payload": payload,
        "buffer": as_buffer,
        "initialFlow": initial_flow or {},
    }
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        harness_path = tmp_path / "run_function.js"
        spec_path = tmp_path / "spec.json"
        harness_path.write_text(JS_HARNESS, encoding="utf-8")
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        result = subprocess.run(
            [node, str(harness_path), str(spec_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


JS_FUNCTION_HARNESS = r"""
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const env = {
    get: (key) =>
        Object.prototype.hasOwnProperty.call(spec.env, key) ? spec.env[key] : undefined,
};
const node = { warn: (message) => process.stderr.write(String(message) + "\n") };
const flow = {
    values: Object.assign({}, spec.initialFlow || {}),
    set: function (key, value) { this.values[key] = value; },
    get: function (key) { return this.values[key]; },
};
if (spec.now !== undefined && spec.now !== null) {
    Date.now = function () { return spec.now; };
}
const fn = new Function("msg", "env", "node", "flow", spec.code);
const msg = {};
if (Object.prototype.hasOwnProperty.call(spec, "msgError")) {
    msg.error = { message: spec.msgError };
}
try {
    const out = fn(msg, env, node, flow) || null;
    process.stdout.write(JSON.stringify({ ok: true, out: out, flow: flow.values }));
} catch (err) {
    process.stdout.write(JSON.stringify({
        ok: false,
        error: String(err && err.message ? err.message : err),
        flow: flow.values
    }));
}
"""


def run_js_health_function(
    name: str = "Build health from last poll",
    initial_flow: dict | None = None,
    now: int | None = None,
    interval: int = 60,
    instance_id: int = 12,
    msg_error: str | None = None,
) -> dict:
    """Execute a shipped health function with a controlled clock."""
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node is not available")
    code = flow_function(load_flow(), name)["func"]
    spec = {
        "code": code,
        "env": {
            "INDUHUB_DRIVER_INSTANCE_ID": str(instance_id),
            "INDUHUB_POLL_INTERVAL": str(interval),
        },
        "initialFlow": initial_flow or {},
        "now": now,
    }
    if msg_error is not None:
        spec["msgError"] = msg_error
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        harness_path = tmp_path / "run_function.js"
        spec_path = tmp_path / "spec.json"
        harness_path.write_text(JS_FUNCTION_HARNESS, encoding="utf-8")
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        result = subprocess.run(
            [node, str(harness_path), str(spec_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def extract_path(data: dict, path: str):
    """Return a nested value using a dot-separated path, or ``None``."""
    current = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def map_payload(
    payload: dict,
    mapping: dict | None = None,
    tenant_id: int = 1,
    driver_instance_id: int = 1,
) -> list[dict]:
    """Spec model: map a parsed payload to the normalized internal contract.

    This mirrors the intended semantics and also supports nested paths; the
    shipped JS embeds the flat paths currently declared in ``mapping.json``.
    """
    mapping = mapping or load_mapping()
    device_code = extract_path(payload, mapping["device_code_path"])
    ts = extract_path(payload, mapping["ts_path"])
    quality = None
    if mapping.get("quality_path"):
        quality = extract_path(payload, mapping["quality_path"])
    quality = quality or "GOOD"

    readings = []
    for source_field, point_code in mapping["points"].items():
        value = extract_path(payload, source_field)
        if value is None:
            continue
        readings.append(
            {
                "tenant_id": tenant_id,
                "driver_instance_id": driver_instance_id,
                "device_code": device_code,
                "point_code": point_code,
                "ts": ts,
                "value": value,
                "quality": quality,
                "raw": {"field": source_field},
            }
        )
    return readings


def test_sample_payload_maps_to_point_codes():
    readings = map_payload(SAMPLE_PAYLOAD)

    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert readings[0]["value"] == 23.5
    assert readings[1]["value"] == 45
    assert all(reading["device_code"] == "D-001" for reading in readings)
    assert all(reading["ts"] == "2026-11-20T08:30:00Z" for reading in readings)
    assert all(reading["quality"] == "GOOD" for reading in readings)
    assert readings[0]["raw"] == {"field": "temperature"}


def test_quality_path_is_applied_when_present():
    payload = dict(SAMPLE_PAYLOAD, quality="uncertain")

    readings = map_payload(payload)

    assert all(reading["quality"] == "uncertain" for reading in readings)


def test_missing_optional_point_is_skipped():
    payload = {"deviceId": "D-001", "timestamp": "2026-11-20T08:30:00Z", "temperature": 1}

    readings = map_payload(payload)

    assert [reading["point_code"] for reading in readings] == ["T01"]


def test_nested_paths_are_supported():
    mapping = {
        "points": {"metrics.temperature": "T01"},
        "device_code_path": "meta.deviceId",
        "ts_path": "meta.timestamp",
    }
    payload = {
        "meta": {"deviceId": "D-002", "timestamp": "2026-11-20T09:00:00Z"},
        "metrics": {"temperature": 20.5},
    }

    readings = map_payload(payload, mapping)

    assert readings[0]["device_code"] == "D-002"
    assert readings[0]["point_code"] == "T01"
    assert readings[0]["value"] == 20.5


def test_empty_points_map_yields_no_readings_in_spec_model():
    mapping = {
        "points": {},
        "device_code_path": "deviceId",
        "ts_path": "timestamp",
        "quality_path": "quality",
    }

    assert map_payload(SAMPLE_PAYLOAD, mapping) == []


def test_flow_health_timer_uses_sixty_second_fallback():
    flow = load_flow()
    injects = [node for node in flow if node["type"] == "inject"]

    assert len(injects) == 1
    assert injects[0]["name"] == "Health timer"
    assert injects[0]["repeat"] == 60
    assert isinstance(injects[0]["repeat"], int)
    assert injects[0]["once"] is True


def test_shipped_js_mapping_matches_mapping_json():
    mapping = load_mapping()
    code = flow_function(load_flow(), "Map external message")["func"]

    assert "function getPath(" in code
    assert "JSON.parse" in code
    assert js_const(code, "points") == mapping["points"]
    assert js_const(code, "deviceCodePath") == mapping["device_code_path"]
    assert js_const(code, "tsPath") == mapping["ts_path"]
    assert js_const(code, "qualityPath") == mapping["quality_path"]


@requires_node
def test_shipped_js_executes_json_string_payload_when_node_available():
    result = run_js_mapping(
        json.dumps(
            {
                "deviceId": "D-001",
                "timestamp": 1700000000000,
                "temperature": 23.5,
                "humidity": 45,
            }
        )
    )

    assert result["ok"] is True, result
    assert result["status"] == "connected"
    assert result["lastError"] is None
    readings = [message["payload"] for message in result["readings"]]
    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert [reading["value"] for reading in readings] == [23.5, 45]
    assert all(reading["quality"] == "GOOD" for reading in readings)
    assert all(reading["ts"] == "2023-11-14T22:13:20.000Z" for reading in readings)
    assert len(result["health"]) == 1
    assert result["health"][0]["payload"]["status"] == "connected"


@requires_node
def test_shipped_js_parses_buffer_payload_when_node_available():
    result = run_js_mapping(json.dumps(SAMPLE_PAYLOAD), as_buffer=True)

    assert result["ok"] is True, result
    readings = [message["payload"] for message in result["readings"]]
    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]


@requires_node
def test_shipped_js_rejects_malformed_json_when_node_available():
    result = run_js_mapping("{not-json")

    assert result["ok"] is False
    assert "not valid JSON" in result["error"]


@requires_node
def test_shipped_js_rejects_non_object_when_node_available():
    for value in ([], None, 42, "text"):
        result = run_js_mapping(json.dumps(value))
        assert result["ok"] is False, value
        assert "not an object" in result["error"], value


@requires_node
def test_shipped_js_rejects_empty_payloads_when_node_available():
    for kwargs in ({}, {"as_buffer": True}):
        result = run_js_mapping("", **kwargs)
        assert result["ok"] is False, kwargs
        assert "payload is empty" in result["error"], kwargs


@requires_node
def test_shipped_js_publishes_connected_health_only_on_transition_when_node_available():
    # First message (no prior state) publishes an immediate connected health.
    fresh = run_js_mapping(json.dumps(SAMPLE_PAYLOAD))
    assert fresh["ok"] is True
    assert len(fresh["health"]) == 1
    assert fresh["health"][0]["payload"]["status"] == "connected"
    assert fresh["status"] == "connected"

    # Already connected: readings still flow, but no duplicate health message.
    already_connected = run_js_mapping(
        json.dumps(SAMPLE_PAYLOAD),
        initial_flow={"lastPollStatus": "connected", "lastPollError": None},
    )
    assert already_connected["ok"] is True
    assert already_connected["readings"]
    assert already_connected["health"] == []

    # Recovery from error publishes one connected health and clears the error.
    recovered = run_js_mapping(
        json.dumps(SAMPLE_PAYLOAD),
        initial_flow={"lastPollStatus": "error", "lastPollError": "boom"},
    )
    assert recovered["ok"] is True
    assert len(recovered["health"]) == 1
    assert recovered["health"][0]["payload"]["status"] == "connected"
    assert recovered["status"] == "connected"
    assert recovered["lastError"] is None
    assert isinstance(fresh["flow"]["lastMessageAt"], int)


@requires_node
def test_shipped_js_health_reports_stale_when_no_message_after_two_intervals():
    now = 1_800_000_000_000

    result = run_js_health_function(
        initial_flow={"firstHealthAt": now - 121_000},
        now=now,
        interval=60,
    )

    assert result["ok"] is True, result
    payload = result["out"]["payload"]
    assert payload["status"] == "error"
    assert payload["last_error"] == "超过 2 个轮询周期未收到外部 MQTT 消息"
    assert payload["metrics"] == {"interval": 60}
    assert result["flow"]["lastPollStatus"] == "error"
    assert result["flow"]["lastPollError"] == payload["last_error"]


@requires_node
def test_shipped_js_health_stays_connected_for_recent_message():
    now = 1_800_000_000_000

    result = run_js_health_function(
        initial_flow={
            "firstHealthAt": now - 600_000,
            "lastMessageAt": now - 1_000,
            "lastPollStatus": "connected",
        },
        now=now,
        interval=60,
    )

    assert result["ok"] is True, result
    payload = result["out"]["payload"]
    assert payload["status"] == "connected"
    assert "last_error" not in payload
    assert payload["metrics"] == {"interval": 60}


@requires_node
def test_shipped_js_message_resets_stale_health_to_connected():
    now = 1_800_000_000_000

    stale = run_js_health_function(
        initial_flow={"firstHealthAt": now - 600_000},
        now=now,
        interval=60,
    )
    assert stale["out"]["payload"]["status"] == "error"

    # A message arrives: the mapper records lastMessageAt and connected state.
    mapped = run_js_mapping(
        json.dumps(SAMPLE_PAYLOAD),
        initial_flow={"lastPollStatus": "error", "lastPollError": "stale"},
        interval=60,
    )
    assert mapped["ok"] is True
    assert isinstance(mapped["flow"]["lastMessageAt"], int)

    recovered = run_js_health_function(
        initial_flow=dict(mapped["flow"]),
        now=mapped["flow"]["lastMessageAt"] + 1_000,
        interval=60,
    )
    assert recovered["out"]["payload"]["status"] == "connected"
    assert "last_error" not in recovered["out"]["payload"]


@requires_node
def test_shipped_js_rejects_missing_device_id_when_node_available():
    result = run_js_mapping(json.dumps({"temperature": 1, "humidity": 2}))

    assert result["ok"] is False
    assert "missing device code" in result["error"]


@requires_node
def test_shipped_js_rejects_zero_mapped_points_when_node_available():
    mapping = {
        "points": {},
        "device_code_path": "deviceId",
        "ts_path": "timestamp",
        "quality_path": "quality",
    }
    result = run_js_mapping(json.dumps(SAMPLE_PAYLOAD), mapping=mapping)

    assert result["ok"] is False
    assert "no mapped points" in result["error"]


def test_flow_structure_uses_external_and_internal_brokers():
    flow = load_flow()

    external = node_by_id(flow, EXTERNAL_BROKER_NODE_ID)
    assert external["type"] == "mqtt-broker"
    assert external["name"] == "External broker"
    assert external["broker"] == "${INDUHUB_MQTT_BRIDGE_BROKER}"
    assert external["port"] == "${INDUHUB_MQTT_BRIDGE_PORT}"
    assert external["clientid"] == "${INDUHUB_MQTT_BRIDGE_CLIENT_ID}"
    assert external["autoConnect"] is True

    internal = node_by_id(flow, INTERNAL_BROKER_NODE_ID)
    assert internal["type"] == "mqtt-broker"
    assert internal["name"] == "Internal broker"
    assert internal["broker"] == "${INDUHUB_INTERNAL_MQTT_BROKER}"
    assert internal["port"] == "${INDUHUB_INTERNAL_MQTT_PORT}"
    assert internal["clientid"] == "${INDUHUB_INTERNAL_MQTT_CLIENT_ID}"


def test_flow_structure_subscribes_and_publishes_readings():
    flow = load_flow()
    mqtt_in = next(node for node in flow if node["type"] == "mqtt in")
    mapping = flow_function(flow, "Map external message")
    readings_out = next(node for node in flow if node.get("name") == "Publish internal readings")

    assert mqtt_in["topic"] == "${INDUHUB_MQTT_BRIDGE_TOPIC}"
    assert mqtt_in["qos"] == "1"
    assert mqtt_in["datatype"] == "auto"
    assert mqtt_in["broker"] == EXTERNAL_BROKER_NODE_ID
    assert mqtt_in["wires"] == [[mapping["id"]]]

    assert mapping["type"] == "function"
    assert mapping["outputs"] == 2
    assert mapping["wires"][0] == [readings_out["id"]]

    assert readings_out["type"] == "mqtt out"
    assert readings_out["topic"] == "iot.internal.readings"
    assert readings_out["qos"] == "1"
    assert readings_out["retain"] == "false"
    assert readings_out["broker"] == INTERNAL_BROKER_NODE_ID


def test_flow_structure_publishes_connected_and_error_health():
    flow = load_flow()
    health_out = next(node for node in flow if node.get("name") == "Publish driver health")
    mapping = flow_function(flow, "Map external message")
    builder = flow_function(flow, "Build health from last poll")
    error = flow_function(flow, "Build error health")
    catch = next(node for node in flow if node["type"] == "catch")
    timer = next(node for node in flow if node.get("name") == "Health timer")

    assert health_out["type"] == "mqtt out"
    assert health_out["topic"] == "iot.internal.driver-health"
    assert health_out["qos"] == "1"
    assert health_out["broker"] == INTERNAL_BROKER_NODE_ID

    assert timer["type"] == "inject"
    assert timer["repeat"] == 60
    assert timer["wires"] == [[builder["id"]]]

    assert 'flow.set("lastPollStatus", "connected")' in mapping["func"]
    assert 'flow.set("lastPollError", null)' in mapping["func"]
    assert 'flow.set("lastMessageAt", Date.now())' in mapping["func"]
    assert 'const previousStatus = flow.get("lastPollStatus")' in mapping["func"]
    assert 'if (previousStatus !== "connected")' in mapping["func"]
    assert 'Number(env.get("INDUHUB_POLL_INTERVAL")) || 60' in mapping["func"]
    assert 'throw new Error("payload is not an object")' in mapping["func"]
    assert 'throw new Error("payload is not valid JSON")' in mapping["func"]
    assert 'throw new Error("payload is empty")' in mapping["func"]
    assert 'throw new Error("missing device code")' in mapping["func"]
    assert 'throw new Error("payload has no mapped points")' in mapping["func"]
    assert mapping["wires"][1] == [health_out["id"]]

    assert 'flow.get("lastPollStatus")' in builder["func"]
    assert 'flow.get("lastPollError")' in builder["func"]
    for marker in (
        "firstHealthAt",
        "lastMessageAt",
        "超过 2 个轮询周期未收到外部 MQTT 消息",
        'Number(env.get("INDUHUB_POLL_INTERVAL")) || 60',
    ):
        assert marker in builder["func"], marker
    assert builder["wires"] == [[health_out["id"]]]

    assert 'flow.set("lastPollStatus", "error")' in error["func"]
    assert 'flow.set("lastPollError", truncated)' in error["func"]
    assert "last_error: truncated" in error["func"]
    assert 'Number(env.get("INDUHUB_POLL_INTERVAL")) || 60' in error["func"]
    assert error["wires"] == [[health_out["id"]]]

    assert catch["uncaught"] is False
    assert mapping["id"] in catch["scope"]
    assert catch["wires"] == [[error["id"]]]


def test_manifest_shape():
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
    validated = validate_driver_manifest(manifest)

    assert validated["code"] == "mqtt-bridge"
    assert validated["name"] == "MQTT Bridge"
    assert validated["version"] == "1.0.0"
    assert validated["protocol"] == "mqtt"
    assert validated["capabilities"] == ["subscribe", "read"]

    schema = validated["config_schema"]
    assert schema["type"] == "object"
    assert set(schema["required"]) == {"broker", "topic"}
    properties = schema["properties"]
    assert properties["broker"]["type"] == "string"
    assert properties["port"] == {"type": "integer", "default": 1883}
    assert properties["topic"]["type"] == "string"
    assert properties["username"]["type"] == "string"
    assert properties["interval"] == {"type": "integer", "default": 60}
    # mapping.json is compiled into flow.json at build time; it is not
    # per-instance configuration until config-to-flow wiring exists.
    assert "mapping" not in properties

    assert validated["resources"]["cpu"] == "100m"
    assert validated["resources"]["memory"] == "128Mi"

    mapping = load_mapping()
    assert validate_mapping(mapping) == mapping


def test_host_contract_defaults_to_http_pull_and_writes_bridge_credentials():
    dockerfile = DOCKERFILE_PATH.read_text(encoding="utf-8")
    entrypoint = ENTRYPOINT_PATH.read_text(encoding="utf-8")

    assert re.search(r"ARG\s+DRIVER_PACKAGE=http-pull", dockerfile)
    assert "drivers/${DRIVER_PACKAGE}/flow.json" in dockerfile
    assert "ARG EXTRA_NPM_PACKAGES" in dockerfile
    assert "/opt/driver-extra" in dockerfile
    assert "npm install" not in entrypoint

    assert "INDUHUB_MQTT_BRIDGE_USERNAME" in entrypoint
    assert "INDUHUB_MQTT_BRIDGE_PASSWORD" in entrypoint
    assert EXTERNAL_BROKER_NODE_ID in entrypoint
    assert INTERNAL_BROKER_NODE_ID in entrypoint


if __name__ == "__main__":
    test_sample_payload_maps_to_point_codes()
    test_quality_path_is_applied_when_present()
    test_missing_optional_point_is_skipped()
    test_nested_paths_are_supported()
    test_empty_points_map_yields_no_readings_in_spec_model()
    test_flow_health_timer_uses_sixty_second_fallback()
    test_shipped_js_mapping_matches_mapping_json()
    if NODE:
        test_shipped_js_executes_json_string_payload_when_node_available()
        test_shipped_js_parses_buffer_payload_when_node_available()
        test_shipped_js_rejects_malformed_json_when_node_available()
        test_shipped_js_rejects_non_object_when_node_available()
        test_shipped_js_rejects_empty_payloads_when_node_available()
        test_shipped_js_rejects_missing_device_id_when_node_available()
        test_shipped_js_rejects_zero_mapped_points_when_node_available()
        test_shipped_js_publishes_connected_health_only_on_transition_when_node_available()
        test_shipped_js_health_reports_stale_when_no_message_after_two_intervals()
        test_shipped_js_health_stays_connected_for_recent_message()
        test_shipped_js_message_resets_stale_health_to_connected()
    test_flow_structure_uses_external_and_internal_brokers()
    test_flow_structure_subscribes_and_publishes_readings()
    test_flow_structure_publishes_connected_and_error_health()
    test_manifest_shape()
    test_host_contract_defaults_to_http_pull_and_writes_bridge_credentials()
    print(json.dumps(map_payload(SAMPLE_PAYLOAD), indent=2, ensure_ascii=False))
    print("OK")
