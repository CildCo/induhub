"""Mapping, flow and mock-server tests for the Modbus TCP driver.

The Python helpers are an independent **spec model**; the shipped runtime
mapping is the JavaScript function embedded in ``flow.json``. The tests extract
that JS, compare its mapping/register constants with ``mapping.json`` and
``registers.json``, and (when ``node`` is installed) execute it against the real
``modbus-read`` output shape: ``msg.payload`` is the register array and
``msg.responseBuffer`` carries ``{data, buffer}``.

The mock server test uses a real loopback socket against
``scripts/mock_modbus_server.py`` and a standard-library Modbus TCP client. It
verifies function 3 responses and the exception paths only; it is not a
hardware or full-protocol conformance test.

    python drivers/modbus-tcp/tests/test_mapping.py
    python -m pytest drivers/modbus-tcp/tests/test_mapping.py
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pytest
import yaml
from induhub.core.driver_manifest import validate_driver_manifest, validate_mapping

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
MAPPING_PATH = PACKAGE_DIR / "mapping.json"
REGISTERS_PATH = PACKAGE_DIR / "registers.json"
FLOW_PATH = PACKAGE_DIR / "flow.json"
MANIFEST_PATH = PACKAGE_DIR / "driver.yaml"
LOCK_PATH = PACKAGE_DIR / "requirements.lock"
MOCK_SCRIPT = REPO_ROOT / "scripts" / "mock_modbus_server.py"

CLIENT_NODE_ID = "0f1e2d3c4b5a6990"
INTERNAL_BROKER_NODE_ID = "0f1e2d3c4b5a6977"
READINGS_TOPIC = "iot.internal.readings"
HEALTH_TOPIC = "iot.internal.driver-health"

# modbus-read emits the register array on msg.payload:
# 23.5 °C at scale 0.1 -> 235; 45.0 % -> 450.
BIG_ENDIAN_PAYLOAD = [235, 450]
# The same device registers when the server transmits little-endian bytes;
# @openp4nr/modbus-serial has already combined each pair as UInt16BE.
LITTLE_ENDIAN_PAYLOAD = [0xEB00, 0xC201]

JS_MAPPING_HARNESS = r"""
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
// Mirror the real node-red-contrib-modbus output: payload is the register
// array, responseBuffer is the original {data, buffer} response. The harness
// can give responseBuffer.data a distinct sentinel to prove which array is
// decoded.
const msg = {
    payload: spec.payload,
    responseBuffer: {
        data: spec.responseData || spec.payload,
        buffer: Buffer.from(spec.responseBuffer || [])
    }
};
try {
    const out = fn(msg, env, node, flow) || [];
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
        error: String(err && err.message ? err.message : err)
    }));
}
"""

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
const msg = {};
if (Object.prototype.hasOwnProperty.call(spec, "error")) {
    msg.error = { message: spec.error };
}
const fn = new Function("msg", "env", "node", "flow", spec.code);
try {
    const out = fn(msg, env, node, flow);
    process.stdout.write(JSON.stringify({
        ok: true,
        out: out === undefined ? null : out,
        status: flow.get("lastPollStatus"),
        lastError: flow.get("lastPollError"),
        flow: flow.values
    }));
} catch (err) {
    process.stdout.write(JSON.stringify({
        ok: false,
        error: String(err && err.message ? err.message : err)
    }));
}
"""


def load_mapping() -> dict:
    return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))


def load_registers() -> dict:
    return json.loads(REGISTERS_PATH.read_text(encoding="utf-8"))


def load_flow() -> list[dict]:
    return json.loads(FLOW_PATH.read_text(encoding="utf-8"))


def flow_function(flow: list[dict], name: str) -> dict:
    return next(
        node
        for node in flow
        if node.get("type") == "function" and node.get("name") == name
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


def _default_env(**overrides: str) -> dict[str, str]:
    env = {
        "INDUHUB_DRIVER_TENANT_ID": "7",
        "INDUHUB_DRIVER_INSTANCE_ID": "12",
        "INDUHUB_MODBUS_DEVICE_CODE": "PLC-001",
        "INDUHUB_MODBUS_START": "0",
        "INDUHUB_POLL_INTERVAL": "60",
    }
    env.update(overrides)
    return env


def _run_js(harness: str, code: str, spec: dict) -> dict:
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node is not available")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        harness_path = tmp_path / "run_function.js"
        spec_path = tmp_path / "spec.json"
        harness_path.write_text(harness, encoding="utf-8")
        spec_path.write_text(json.dumps({"code": code, **spec}), encoding="utf-8")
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


def run_js_mapping(
    payload,
    env: dict[str, str] | None = None,
    mapping: dict | None = None,
    registers: dict | None = None,
    initial_flow: dict | None = None,
    response_buffer: list[int] | None = None,
    response_data=None,
) -> dict:
    """Execute the shipped ``Map registers`` function with Node.js."""
    code = flow_function(load_flow(), "Map registers")["func"]
    if registers is not None:
        code = override_js_const(code, "registerPoints", registers["points"])
    if mapping is not None:
        code = override_js_const(code, "points", mapping["points"])
        code = override_js_const(code, "deviceCodePath", mapping["device_code_path"])
        code = override_js_const(code, "tsPath", mapping["ts_path"])
    return _run_js(
        JS_MAPPING_HARNESS,
        code,
        {
            "env": env or _default_env(),
            "payload": payload,
            "responseData": response_data,
            "responseBuffer": response_buffer or [],
            "initialFlow": initial_flow or {},
        },
    )


def run_js_node_function(
    name: str,
    env: dict[str, str] | None = None,
    initial_flow: dict | None = None,
    error: str | None = None,
) -> dict:
    spec = {"env": env or _default_env(), "initialFlow": initial_flow or {}}
    if error is not None:
        spec["error"] = error
    return _run_js(JS_FUNCTION_HARNESS, flow_function(load_flow(), name)["func"], spec)


def _readings(result: dict) -> list[dict]:
    return [message["payload"] for message in result["readings"]]


requires_node = pytest.mark.skipif(
    shutil.which("node") is None,
    reason="node is required to execute the shipped JS mapping",
)


# --------------------------------------------------------------------------- #
# Mapping semantics (executed JS)
# --------------------------------------------------------------------------- #


@requires_node
def test_big_endian_default_maps_scaled_values():
    result = run_js_mapping(BIG_ENDIAN_PAYLOAD)

    assert result["ok"] is True, result
    readings = _readings(result)
    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert [reading["value"] for reading in readings] == [23.5, 45]
    assert all(reading["device_code"] == "PLC-001" for reading in readings)
    assert all(reading["tenant_id"] == 7 for reading in readings)
    assert all(reading["driver_instance_id"] == 12 for reading in readings)
    assert all(reading["quality"] == "GOOD" for reading in readings)
    assert all(isinstance(reading["value"], (int, float)) for reading in readings)
    assert all(isinstance(reading["value"], bool) is False for reading in readings)
    assert [reading["raw"] for reading in readings] == [
        {"register": 0, "unit": "°C"},
        {"register": 1, "unit": "%"},
    ]
    timestamp = readings[0]["ts"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", timestamp)


@requires_node
def test_payload_array_is_decoded_not_response_buffer():
    # Both arrays are two registers long but carry different values, so a
    # decoder that read responseBuffer.data would produce a different result.
    result = run_js_mapping(
        BIG_ENDIAN_PAYLOAD,
        response_data=[100, 200],
        response_buffer=[0x00, 0x64, 0x00, 0xC8],
    )

    assert result["ok"] is True, result
    assert [reading["value"] for reading in _readings(result)] == [23.5, 45]


@requires_node
def test_register_address_in_raw_includes_start_address():
    result = run_js_mapping(
        BIG_ENDIAN_PAYLOAD, env=_default_env(INDUHUB_MODBUS_START="100")
    )

    assert [reading["raw"]["register"] for reading in _readings(result)] == [100, 101]


@requires_node
def test_little_endian_byte_order_swaps_each_register():
    result = run_js_mapping(
        LITTLE_ENDIAN_PAYLOAD, env=_default_env(INDUHUB_MODBUS_BYTE_ORDER="little")
    )

    assert result["ok"] is True, result
    assert [reading["value"] for reading in _readings(result)] == [23.5, 45]


@requires_node
def test_scale_is_applied_and_rounded_to_three_decimals():
    registers = {
        "points": {"temperature": {"offset": 0, "scale": 0.001, "unit": "°C"}},
        "register_type": "holding",
        "start_offset": 0,
    }
    mapping = {
        "points": {"temperature": "T01"},
        "device_code_path": "device_code",
        "ts_path": "ts",
    }
    result = run_js_mapping([1], registers=registers, mapping=mapping)

    assert result["ok"] is True, result
    assert _readings(result)[0]["value"] == 0.001

    rounded_registers = {
        "points": {"temperature": {"offset": 0, "scale": 0.1, "unit": "°C"}},
        "register_type": "holding",
        "start_offset": 0,
    }
    rounded = run_js_mapping([236], registers=rounded_registers, mapping=mapping)
    assert _readings(rounded)[0]["value"] == 23.6


@requires_node
def test_short_register_array_throws():
    result = run_js_mapping([235])  # one register, humidity needs two

    assert result["ok"] is False
    assert "register offset out of range" in result["error"]


@requires_node
def test_empty_register_array_throws():
    result = run_js_mapping([])

    assert result["ok"] is False
    assert "register payload is empty" in result["error"]


@requires_node
def test_non_array_payload_throws():
    for payload in ("235,450", 235, None, {"0": 235}):
        result = run_js_mapping(payload)
        assert result["ok"] is False, payload
        assert "register payload is not an array" in result["error"], payload


@requires_node
@pytest.mark.parametrize("value", [None, "", False, True, "235", 1.5, -1, 70000])
def test_non_uint16_register_value_throws(value):
    result = run_js_mapping([value])

    assert result["ok"] is False, value
    assert "register value is not a UInt16" in result["error"], value


@requires_node
def test_missing_device_code_throws():
    result = run_js_mapping(
        BIG_ENDIAN_PAYLOAD, env=_default_env(INDUHUB_MODBUS_DEVICE_CODE="")
    )

    assert result["ok"] is False
    assert "missing device code" in result["error"]


@requires_node
def test_zero_mapped_points_throws():
    mapping = {
        "points": {},
        "device_code_path": "device_code",
        "ts_path": "ts",
    }
    result = run_js_mapping(BIG_ENDIAN_PAYLOAD, mapping=mapping)

    assert result["ok"] is False
    assert "mapping has no points" in result["error"]


@requires_node
def test_zero_register_points_throws():
    registers = {"points": {}, "register_type": "holding", "start_offset": 0}
    result = run_js_mapping(BIG_ENDIAN_PAYLOAD, registers=registers)

    assert result["ok"] is False
    assert "mapping has no points" in result["error"]


@requires_node
def test_missing_tenant_or_instance_throws():
    result = run_js_mapping(
        BIG_ENDIAN_PAYLOAD, env=_default_env(INDUHUB_DRIVER_INSTANCE_ID="not-a-number")
    )

    assert result["ok"] is False
    assert "tenant and instance ids must be set" in result["error"]


@requires_node
def test_success_publishes_connected_health_only_on_transition():
    fresh = run_js_mapping(BIG_ENDIAN_PAYLOAD)
    assert fresh["ok"] is True
    assert len(fresh["health"]) == 1
    assert fresh["health"][0]["payload"] == {
        "driver_instance_id": 12,
        "status": "connected",
        "metrics": {"interval": 60},
    }
    assert fresh["status"] == "connected"
    assert fresh["lastError"] is None
    assert fresh["readings"]

    already_connected = run_js_mapping(
        BIG_ENDIAN_PAYLOAD,
        initial_flow={"lastPollStatus": "connected", "lastPollError": None},
    )
    assert already_connected["ok"] is True
    assert already_connected["readings"]
    assert already_connected["health"] == []

    recovered = run_js_mapping(
        BIG_ENDIAN_PAYLOAD,
        initial_flow={"lastPollStatus": "error", "lastPollError": "boom"},
    )
    assert recovered["ok"] is True
    assert len(recovered["health"]) == 1
    assert recovered["health"][0]["payload"]["status"] == "connected"
    assert recovered["status"] == "connected"
    assert recovered["lastError"] is None


@requires_node
def test_health_builders_report_last_state_and_truncate_errors():
    builder = run_js_node_function(
        "Build health from last poll",
        env=_default_env(INDUHUB_POLL_INTERVAL="30"),
    )
    assert builder["ok"] is True
    assert builder["out"]["payload"] == {
        "driver_instance_id": 12,
        "status": "connected",
        "metrics": {"interval": 30},
    }

    failing = run_js_node_function(
        "Build error health",
        env=_default_env(INDUHUB_POLL_INTERVAL="30"),
        error="x" * 600,
    )
    payload = failing["out"]["payload"]
    assert payload["status"] == "error"
    assert payload["metrics"] == {"interval": 30}
    assert len(payload["last_error"]) == 512
    assert payload["last_error"] == "x" * 512
    assert failing["status"] == "error"
    assert failing["lastError"] == "x" * 512


STALE_ERROR = "超过 2 个轮询周期未成功读取寄存器"


@requires_node
def test_watchdog_errors_when_no_success_within_two_intervals():
    now_ms = int(time.time() * 1000)
    first_health_at = now_ms - (2 * 60 * 1000) - 5000
    result = run_js_node_function(
        "Build health from last poll",
        env=_default_env(INDUHUB_POLL_INTERVAL="60"),
        initial_flow={"firstHealthAt": first_health_at},
    )

    assert result["ok"] is True
    payload = result["out"]["payload"]
    assert payload["status"] == "error"
    assert payload["last_error"] == STALE_ERROR
    assert payload["metrics"] == {"interval": 60}
    assert result["status"] == "error"
    assert result["lastError"] == STALE_ERROR
    # The first heartbeat timestamp is recorded once and not moved forward.
    assert result["flow"]["firstHealthAt"] == first_health_at


@requires_node
def test_watchdog_stays_connected_within_two_intervals_before_first_success():
    now_ms = int(time.time() * 1000)
    result = run_js_node_function(
        "Build health from last poll",
        env=_default_env(INDUHUB_POLL_INTERVAL="60"),
        initial_flow={"firstHealthAt": now_ms - 60 * 1000},
    )

    assert result["out"]["payload"]["status"] == "connected"
    assert "last_error" not in result["out"]["payload"]


@requires_node
def test_watchdog_connected_with_recent_success():
    now_ms = int(time.time() * 1000)
    result = run_js_node_function(
        "Build health from last poll",
        env=_default_env(INDUHUB_POLL_INTERVAL="60"),
        initial_flow={
            "firstHealthAt": now_ms - 10 * 60 * 1000,
            "lastSuccessfulReadAt": now_ms - 1000,
        },
    )

    assert result["out"]["payload"]["status"] == "connected"
    assert "last_error" not in result["out"]["payload"]


@requires_node
def test_watchdog_errors_when_last_success_is_older_than_two_intervals():
    now_ms = int(time.time() * 1000)
    result = run_js_node_function(
        "Build health from last poll",
        env=_default_env(INDUHUB_POLL_INTERVAL="60"),
        initial_flow={
            "firstHealthAt": now_ms - 1000,
            "lastSuccessfulReadAt": now_ms - (2 * 60 * 1000) - 5000,
        },
    )

    payload = result["out"]["payload"]
    assert payload["status"] == "error"
    assert payload["last_error"] == STALE_ERROR
    assert result["status"] == "error"


@requires_node
def test_watchdog_returns_to_connected_after_a_successful_read():
    now_ms = int(time.time() * 1000)
    stale = run_js_node_function(
        "Build health from last poll",
        env=_default_env(INDUHUB_POLL_INTERVAL="60"),
        initial_flow={
            "firstHealthAt": now_ms - (2 * 60 * 1000) - 5000,
            "lastPollStatus": "error",
            "lastPollError": STALE_ERROR,
        },
    )
    assert stale["out"]["payload"]["status"] == "error"

    success = run_js_mapping(BIG_ENDIAN_PAYLOAD, initial_flow=stale["flow"])
    assert success["ok"] is True
    assert success["status"] == "connected"
    assert success["lastError"] is None
    assert success["flow"]["lastSuccessfulReadAt"] >= now_ms - 1000

    recovered = run_js_node_function(
        "Build health from last poll",
        env=_default_env(INDUHUB_POLL_INTERVAL="60"),
        initial_flow=success["flow"],
    )
    assert recovered["out"]["payload"]["status"] == "connected"
    assert "last_error" not in recovered["out"]["payload"]


# --------------------------------------------------------------------------- #
# Flow, manifest, mapping and register metadata
# --------------------------------------------------------------------------- #


def test_flow_mapping_constants_match_platform_files():
    mapping = load_mapping()
    registers = load_registers()
    code = flow_function(load_flow(), "Map registers")["func"]

    assert js_const(code, "points") == mapping["points"]
    assert js_const(code, "deviceCodePath") == mapping["device_code_path"]
    assert js_const(code, "tsPath") == mapping["ts_path"]
    assert js_const(code, "registerPoints") == registers["points"]
    assert registers["register_type"] == "holding"
    assert registers["start_offset"] == 0
    assert registers["points"]["temperature"] == {
        "offset": 0,
        "scale": 0.1,
        "unit": "°C",
    }
    assert registers["points"]["humidity"] == {"offset": 1, "scale": 0.1, "unit": "%"}


def test_flow_structure_reads_holding_registers_into_readings():
    flow = load_flow()
    client = node_by_id(flow, CLIENT_NODE_ID)
    read = next(node for node in flow if node["type"] == "modbus-read")
    mapper = flow_function(flow, "Map registers")
    readings_out = node_by_id(flow, "0f1e2d3c4b5a69c4")

    assert client["type"] == "modbus-client"
    assert client["clienttype"] == "tcp"
    assert client["tcpHost"] == "${INDUHUB_MODBUS_HOST}"
    assert client["tcpPort"] == "${INDUHUB_MODBUS_PORT}"
    assert client["unit_id"] == "${INDUHUB_MODBUS_UNIT}"

    assert read["dataType"] == "HoldingRegister"
    assert read["showErrors"] is True
    assert "keepMsgProperties" not in read
    assert read["unitid"] == "${INDUHUB_MODBUS_UNIT}"
    assert read["adr"] == "${INDUHUB_MODBUS_START}"
    assert read["quantity"] == "${INDUHUB_MODBUS_QUANTITY}"
    assert read["rate"] == "${INDUHUB_POLL_INTERVAL}"
    assert read["rateUnit"] == "s"
    assert read["server"] == CLIENT_NODE_ID
    assert read["wires"][0] == [mapper["id"]]

    assert mapper["type"] == "function"
    assert mapper["outputs"] == 2
    assert mapper["wires"][0] == [readings_out["id"]]

    assert readings_out["type"] == "mqtt out"
    assert readings_out["topic"] == READINGS_TOPIC
    assert readings_out["qos"] == "1"
    assert readings_out["retain"] == "false"
    assert readings_out["broker"] == INTERNAL_BROKER_NODE_ID


def test_flow_structure_publishes_health_and_scopes_catch_to_read_and_map():
    flow = load_flow()
    mapper = flow_function(flow, "Map registers")
    read = next(node for node in flow if node["type"] == "modbus-read")
    health_out = next(
        node for node in flow if node.get("name") == "Publish driver health"
    )
    builder = flow_function(flow, "Build health from last poll")
    error = flow_function(flow, "Build error health")
    catch = next(node for node in flow if node["type"] == "catch")
    injects = [node for node in flow if node["type"] == "inject"]

    assert health_out["type"] == "mqtt out"
    assert health_out["topic"] == HEALTH_TOPIC
    assert health_out["qos"] == "1"
    assert health_out["broker"] == INTERNAL_BROKER_NODE_ID
    assert mapper["wires"][1] == [health_out["id"]]

    assert len(injects) == 1
    assert injects[0]["name"] == "Health timer"
    assert injects[0]["repeat"] == 60
    assert isinstance(injects[0]["repeat"], int)
    assert injects[0]["once"] is True
    assert injects[0]["onceDelay"] == "5"
    assert injects[0]["wires"] == [[builder["id"]]]

    assert 'flow.get("lastPollStatus")' in builder["func"]
    assert 'Number(env.get("INDUHUB_POLL_INTERVAL")) || 60' in builder["func"]
    assert builder["wires"] == [[health_out["id"]]]

    assert 'flow.set("lastPollStatus", "error")' in error["func"]
    assert 'flow.set("lastPollError", truncated)' in error["func"]
    assert "reason.slice(0, 512)" in error["func"]
    assert error["wires"] == [[health_out["id"]]]

    # The config node's connection errors are not catchable: it calls error
    # without a message and does not populate users. The heartbeat watchdog
    # below detects staleness instead, so the catch scope stays on read + map.
    assert catch["uncaught"] is False
    assert catch["scope"] == [read["id"], mapper["id"]]
    assert CLIENT_NODE_ID not in catch["scope"]
    assert catch["wires"] == [[error["id"]]]

    # Watchdog fields and stale-read message are compiled into the builder.
    assert 'flow.get("firstHealthAt")' in builder["func"]
    assert 'flow.set("firstHealthAt", firstHealthAt)' in builder["func"]
    assert 'flow.get("lastSuccessfulReadAt")' in builder["func"]
    assert "2 * intervalSeconds * 1000" in builder["func"]
    assert "超过 2 个轮询周期未成功读取寄存器" in builder["func"]
    assert 'flow.set("lastSuccessfulReadAt", Date.now())' in mapper["func"]

    broker = node_by_id(flow, INTERNAL_BROKER_NODE_ID)
    assert broker["type"] == "mqtt-broker"
    assert broker["broker"] == "${INDUHUB_INTERNAL_MQTT_BROKER}"


def test_manifest_shape_passes_backend_validator():
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
    validated = validate_driver_manifest(manifest)

    assert validated["code"] == "modbus-tcp"
    assert validated["name"] == "Modbus TCP"
    assert validated["version"] == "1.0.0"
    assert validated["protocol"] == "modbus-tcp"
    assert validated["capabilities"] == ["poll", "read"]

    schema = validated["config_schema"]
    assert schema["type"] == "object"
    assert set(schema["required"]) == {"host", "device_code"}
    properties = schema["properties"]
    assert properties["host"]["type"] == "string"
    assert properties["port"] == {
        "type": "integer",
        "default": 502,
        "minimum": 1,
        "maximum": 65535,
    }
    assert properties["unit_id"] == {
        "type": "integer",
        "default": 1,
        "minimum": 0,
        "maximum": 247,
    }
    assert properties["start_address"] == {
        "type": "integer",
        "default": 0,
        "minimum": 0,
        "maximum": 65535,
        "description": (
            "Start register address; start_address + quantity must not exceed 65536."
        ),
    }
    assert properties["quantity"] == {
        "type": "integer",
        "default": 2,
        "minimum": 1,
        "maximum": 125,
        "description": (
            "Register count; start_address + quantity must not exceed 65536."
        ),
    }
    assert properties["interval"] == {"type": "integer", "default": 60, "minimum": 1}
    assert properties["device_code"]["type"] == "string"
    assert properties["byte_order"] == {
        "type": "string",
        "default": "big",
        "enum": ["big", "little"],
    }

    assert validated["resources"] == {"cpu": "100m", "memory": "128Mi"}


def test_real_mapping_satisfies_backend_mapping_contract():
    mapping = load_mapping()

    assert validate_mapping(mapping) == mapping
    assert mapping == {
        "points": {"temperature": "T01", "humidity": "H01"},
        "device_code_path": "device_code",
        "ts_path": "ts",
    }


def test_requirements_lock_pins_contrib_package_license_and_node_variant():
    text = LOCK_PATH.read_text(encoding="utf-8")

    assert "node-red-contrib-modbus 5.20.0" in text
    assert "BSD-3-Clause" in text
    assert "node-red 4.0.9" in text
    assert "NODE_RED_IMAGE" in text
    assert "4.0.9-22" in text
    assert "no runtime" in text.lower()


# --------------------------------------------------------------------------- #
# Mock server (stdlib client over a real loopback socket)
# --------------------------------------------------------------------------- #


def _load_mock_module():
    spec = importlib.util.spec_from_file_location("mock_modbus_server", MOCK_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _recv_exact(sock, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("mock server closed the connection")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _send_pdu(host, port, transaction_id, unit_id, pdu):
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.sendall(
            struct.pack(">HHHB", transaction_id, 0, 1 + len(pdu), unit_id) + pdu
        )
        header = _recv_exact(sock, 7)
        txn_id, protocol_id, length, response_unit = struct.unpack(">HHHB", header)
        body = _recv_exact(sock, length - 1)
        return txn_id, protocol_id, response_unit, body


def _exchange(host, port, transaction_id, unit_id, function, start, quantity):
    pdu = struct.pack(">BHH", function, start, quantity)
    return _send_pdu(host, port, transaction_id, unit_id, pdu)


@pytest.fixture()
def mock_server():
    module = _load_mock_module()
    server = module.build_server("127.0.0.1", 0, temperature=23.5, humidity=45.0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_mock_server_returns_big_endian_registers(mock_server):
    host, port = mock_server

    txn_id, protocol_id, unit_id, body = _exchange(host, port, 7, 1, 3, 0, 2)

    assert (txn_id, protocol_id, unit_id) == (7, 0, 1)
    assert body[0] == 3
    assert body[1] == 4  # byte count for two registers
    assert body[2:] == struct.pack(">HH", 235, 450)


def test_mock_server_rejects_unsupported_function_with_exception_one(mock_server):
    host, port = mock_server

    _, _, unit_id, body = _exchange(host, port, 9, 1, 4, 0, 2)

    assert unit_id == 1
    assert body == struct.pack(">BB", 0x84, 1)


def test_mock_server_rejects_out_of_range_register(mock_server):
    host, port = mock_server

    _, _, _, body = _exchange(host, port, 11, 1, 3, 10, 2)

    assert body == struct.pack(">BB", 0x83, 2)


@pytest.mark.parametrize("quantity", [0, 126])
def test_mock_server_rejects_invalid_quantity_with_exception_three(
    mock_server, quantity
):
    host, port = mock_server

    _, _, _, body = _exchange(host, port, 13, 1, 3, 0, quantity)

    assert body == struct.pack(">BB", 0x83, 3)


def test_mock_server_rejects_malformed_read_length_with_exception_three(mock_server):
    host, port = mock_server

    _, _, _, body = _send_pdu(host, port, 15, 1, struct.pack(">BB", 3, 0))

    assert body == struct.pack(">BB", 0x83, 3)


def test_mock_server_cli_defaults_to_loopback_15020():
    source = MOCK_SCRIPT.read_text(encoding="utf-8")

    assert 'DEFAULT_HOST = "127.0.0.1"' in source
    assert "DEFAULT_PORT = 15020" in source
    assert '"--port"' in source
    assert '"--temperature"' in source
    assert '"--humidity"' in source
