"""Mapping, flow and JS-execution tests for the OPC UA driver.

The Python helpers are an independent **spec model**; the shipped runtime
mapping is the JavaScript functions embedded in ``flow.json``. The tests
extract that JS, compare its compiled constants with ``mapping.json`` and
``nodes.json``, and (when ``node`` is installed) execute it against the real
``OpcUa-Client`` ``readmultiple`` output shape.

``readmultiple`` with an array ``msg.payload`` emits one message per item on
output 1 and the requested DataValue array on output 3 (in request order); the
flow wires output 3 into ``Map OPC UA values``. The harness therefore feeds the
mapper a DataValue array, which is what the aggregate output carries.

There is no live OPC UA server in these tests: the shipped mapping is exercised
directly, and the flow structure is checked statically. A mock or real server
is a later environment gate (see README).

    python drivers/opcua/tests/test_mapping.py
    python -m pytest drivers/opcua/tests/test_mapping.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
import yaml
from induhub.core.driver_manifest import validate_driver_manifest, validate_mapping

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
MAPPING_PATH = PACKAGE_DIR / "mapping.json"
NODES_PATH = PACKAGE_DIR / "nodes.json"
FLOW_PATH = PACKAGE_DIR / "flow.json"
MANIFEST_PATH = PACKAGE_DIR / "driver.yaml"
LOCK_PATH = PACKAGE_DIR / "requirements.lock"

ENDPOINT_NODE_ID = "0f1e2d3c4b5a6991"
CLIENT_NODE_ID = "0f1e2d3c4b5a6992"
READINGS_TOPIC = "iot.internal.readings"
HEALTH_TOPIC = "iot.internal.driver-health"
INTERNAL_BROKER_NODE_ID = "0f1e2d3c4b5a6977"
STALE_ERROR = "超过 2 个轮询周期未成功读取 OPC UA 节点"

# Matches nodes.json: point -> nodeId/datatype, in request order.
DEFAULT_NODE_IDS = [
    {"point": "temperature", "nodeId": "ns=3;s=Temperature", "datatype": "Double"},
    {"point": "humidity", "nodeId": "ns=3;s=Humidity", "datatype": "Double"},
]

JS_MAP_HARNESS = r"""
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const env = {
    get: (key) =>
        Object.prototype.hasOwnProperty.call(spec.env, key) ? spec.env[key] : undefined,
};
const warnings = [];
const node = { warn: (message) => warnings.push(String(message)) };
const flow = {
    values: Object.assign({}, spec.initialFlow || {}),
    set: function (key, value) { this.values[key] = value; },
    get: function (key) { return this.values[key]; },
};
const msg = { payload: spec.payload };
if (Object.prototype.hasOwnProperty.call(spec, "pointOrder")) {
    msg.pointOrder = spec.pointOrder;
}
if (Object.prototype.hasOwnProperty.call(spec, "nodeMap")) {
    msg.nodeMap = spec.nodeMap;
}
const fn = new Function("msg", "env", "node", "flow", spec.code);
try {
    const out = fn(msg, env, node, flow) || [];
    const rawHealth = out[1];
    const health = rawHealth == null ? [] : (Array.isArray(rawHealth) ? rawHealth : [rawHealth]);
    process.stdout.write(JSON.stringify({
        ok: true,
        readings: out[0] || [],
        health: health,
        warnings: warnings,
        status: flow.get("lastPollStatus"),
        lastError: flow.get("lastPollError"),
        flow: flow.values
    }));
} catch (err) {
    process.stdout.write(JSON.stringify({
        ok: false,
        error: String(err && err.message ? err.message : err),
        warnings: warnings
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


def load_nodes() -> dict:
    return json.loads(NODES_PATH.read_text(encoding="utf-8"))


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
        "INDUHUB_OPCUA_DEVICE_CODE": "OPC-001",
        "INDUHUB_OPCUA_NODE_IDS": json.dumps(DEFAULT_NODE_IDS),
        "INDUHUB_POLL_INTERVAL": "60",
    }
    env.update(overrides)
    return env


def parse_opcua_node_id(value: str) -> dict:
    """Minimal model of node-opcua's NodeId string parsing.

    ``node-opcua`` parses ``ns=<n>;s=<identifier>`` with a greedy ``s=(.*)``,
    so any text appended after the identifier (for example ``;datatype=Double``)
    becomes part of the identifier. This helper reproduces that behaviour to
    prove the request payload is a bare, valid NodeId string.
    """
    if not isinstance(value, str):
        raise TypeError("node id must be a string")
    text = value
    namespace = 0
    if text.startswith("ns="):
        head, sep, rest = text.partition(";")
        if not sep or not head[3:].isdigit():
            raise ValueError("invalid namespace segment")
        namespace = int(head[3:])
        text = rest
    if text.startswith("s="):
        return {"namespace": namespace, "type": "string", "value": text[2:]}
    if text.startswith("i="):
        return {"namespace": namespace, "type": "numeric", "value": text[2:]}
    raise ValueError("unsupported node id form")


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


def run_js_map(
    payload,
    env: dict[str, str] | None = None,
    point_order=None,
    node_map=None,
    mapping: dict | None = None,
    nodes: dict | None = None,
    initial_flow: dict | None = None,
) -> dict:
    """Execute the shipped ``Map OPC UA values`` function with Node.js."""
    code = flow_function(load_flow(), "Map OPC UA values")["func"]
    if nodes is not None:
        code = override_js_const(code, "nodePoints", nodes["points"])
    if mapping is not None:
        code = override_js_const(code, "points", mapping["points"])
        code = override_js_const(code, "deviceCodePath", mapping["device_code_path"])
        code = override_js_const(code, "tsPath", mapping["ts_path"])
    spec = {
        "env": env or _default_env(),
        "payload": payload,
        "initialFlow": initial_flow or {},
    }
    if point_order is not None:
        spec["pointOrder"] = point_order
    if node_map is not None:
        spec["nodeMap"] = node_map
    return _run_js(JS_MAP_HARNESS, code, spec)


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
def test_valid_array_maps_numeric_values():
    result = run_js_map([23.5, 45])

    assert result["ok"] is True, result
    readings = _readings(result)
    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert [reading["value"] for reading in readings] == [23.5, 45]
    assert all(reading["device_code"] == "OPC-001" for reading in readings)
    assert all(reading["tenant_id"] == 7 for reading in readings)
    assert all(reading["driver_instance_id"] == 12 for reading in readings)
    assert all(reading["quality"] == "GOOD" for reading in readings)
    assert all(isinstance(reading["value"], (int, float)) for reading in readings)
    assert all(isinstance(reading["value"], bool) is False for reading in readings)
    assert readings[0]["raw"] == {"nodeId": "ns=3;s=Temperature", "datatype": "Double"}
    assert readings[1]["raw"] == {"nodeId": "ns=3;s=Humidity", "datatype": "Double"}
    timestamp = readings[0]["ts"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", timestamp)


@requires_node
def test_datavalue_wrapped_values_are_unwrapped():
    # The aggregate output carries node-opcua DataValue envelopes:
    # {value: {value: <scalar>, dataType}, statusCode, ...}.
    payload = [
        {"value": {"value": 23.5}, "statusCode": {"value": 0}},
        {"value": 45},
    ]
    result = run_js_map(payload)

    assert result["ok"] is True, result
    assert [reading["value"] for reading in _readings(result)] == [23.5, 45]


@requires_node
def test_point_order_reorders_values_into_mapping():
    result = run_js_map(
        [45, 23.5], point_order=["humidity", "temperature"]
    )

    assert result["ok"] is True, result
    by_code = {reading["point_code"]: reading["value"] for reading in _readings(result)}
    assert by_code == {"T01": 23.5, "H01": 45}


@requires_node
def test_mapper_uses_per_instance_node_map_for_raw():
    node_map = {
        "temperature": {"nodeId": "ns=7;s=PlantTemperature", "datatype": "Float"},
        "humidity": {"nodeId": "ns=7;s=PlantHumidity", "datatype": "Float"},
    }
    result = run_js_map(
        [23.5, 45],
        node_map=node_map,
        point_order=["temperature", "humidity"],
    )

    assert result["ok"] is True, result
    readings = _readings(result)
    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert readings[0]["raw"] == {"nodeId": "ns=7;s=PlantTemperature", "datatype": "Float"}
    assert readings[1]["raw"] == {"nodeId": "ns=7;s=PlantHumidity", "datatype": "Float"}


@requires_node
def test_length_mismatch_throws():
    result = run_js_map([23.5])

    assert result["ok"] is False
    assert "payload length does not match" in result["error"]


@requires_node
def test_point_order_length_mismatch_throws():
    result = run_js_map([23.5, 45], point_order=["temperature"])

    assert result["ok"] is False
    assert "point order does not match" in result["error"]


@requires_node
def test_non_array_payload_throws():
    for payload in ("23.5,45", 23.5, None, {"0": 23.5}):
        result = run_js_map(payload)
        assert result["ok"] is False, payload
        assert "payload is not an array" in result["error"], payload


@requires_node
def test_empty_payload_throws():
    result = run_js_map([])

    assert result["ok"] is False
    assert "payload is empty" in result["error"]


@requires_node
@pytest.mark.parametrize("bad_value", [None, "", False, True, "45", {"value": "x"}])
def test_non_numeric_value_is_skipped(bad_value):
    result = run_js_map([23.5, bad_value])

    assert result["ok"] is True, result
    readings = _readings(result)
    assert [reading["point_code"] for reading in readings] == ["T01"]
    assert readings[0]["value"] == 23.5
    assert any("non-numeric" in warning for warning in result["warnings"])


@requires_node
def test_all_non_numeric_values_throw():
    result = run_js_map(["a", "b"])

    assert result["ok"] is False
    assert "no valid OPC UA values" in result["error"]


@requires_node
def test_bad_status_is_skipped():
    # 0x80000000 is the OPC UA "Bad" status-code high bit.
    payload = [
        {"value": {"value": 23.5}, "statusCode": {"value": 0}},
        {"value": {"value": 45}, "statusCode": {"value": 0x80000000}},
    ]
    result = run_js_map(payload)

    assert result["ok"] is True, result
    assert [reading["point_code"] for reading in _readings(result)] == ["T01"]
    assert any("status is bad" in warning for warning in result["warnings"])


@requires_node
def test_missing_device_code_throws():
    result = run_js_map([23.5, 45], env=_default_env(INDUHUB_OPCUA_DEVICE_CODE=""))

    assert result["ok"] is False
    assert "missing device code" in result["error"]


@requires_node
def test_missing_tenant_or_instance_throws():
    result = run_js_map(
        [23.5, 45], env=_default_env(INDUHUB_DRIVER_INSTANCE_ID="not-a-number")
    )

    assert result["ok"] is False
    assert "tenant and instance ids must be set" in result["error"]


@requires_node
def test_success_publishes_connected_health_only_on_transition():
    fresh = run_js_map([23.5, 45])
    assert fresh["ok"] is True
    assert len(fresh["health"]) == 1
    assert fresh["health"][0]["payload"] == {
        "driver_instance_id": 12,
        "status": "connected",
        "metrics": {"interval": 60},
    }
    assert fresh["status"] == "connected"
    assert fresh["lastError"] is None
    assert fresh["flow"]["lastSuccessfulReadAt"]

    already_connected = run_js_map(
        [23.5, 45],
        initial_flow={"lastPollStatus": "connected", "lastPollError": None},
    )
    assert already_connected["ok"] is True
    assert already_connected["readings"]
    assert already_connected["health"] == []

    recovered = run_js_map(
        [23.5, 45],
        initial_flow={"lastPollStatus": "error", "lastPollError": "boom"},
    )
    assert recovered["ok"] is True
    assert len(recovered["health"]) == 1
    assert recovered["health"][0]["payload"]["status"] == "connected"
    assert recovered["status"] == "connected"
    assert recovered["lastError"] is None


# --------------------------------------------------------------------------- #
# Build OPC UA request (executed JS)
# --------------------------------------------------------------------------- #


@requires_node
def test_build_request_parses_node_ids_into_payload():
    result = run_js_node_function("Build OPC UA request")

    assert result["ok"] is True, result
    request = result["out"]
    assert request["action"] == "readmultiple"
    assert request["topic"] == "readmultiple"
    # readmultiple passes array payload items straight to session.read as the
    # NodeId, so the payload must be bare node ids with no ;datatype= suffix.
    assert request["payload"] == ["ns=3;s=Temperature", "ns=3;s=Humidity"]
    assert ";datatype=" not in json.dumps(request["payload"])
    assert request["pointOrder"] == ["temperature", "humidity"]
    assert request["nodeMap"] == {
        "temperature": {"nodeId": "ns=3;s=Temperature", "datatype": "Double"},
        "humidity": {"nodeId": "ns=3;s=Humidity", "datatype": "Double"},
    }


@requires_node
def test_build_request_payload_is_a_valid_node_id_string():
    result = run_js_node_function("Build OPC UA request")
    payload = result["out"]["payload"]

    parsed = [parse_opcua_node_id(value) for value in payload]
    assert [entry["type"] for entry in parsed] == ["string", "string"]
    assert [entry["namespace"] for entry in parsed] == [3, 3]
    assert [entry["value"] for entry in parsed] == ["Temperature", "Humidity"]
    # Document the corruption this avoids: a ;datatype= suffix is swallowed by
    # the greedy s=(.*) parse and would yield BadNodeIdUnknown on the server.
    corrupted = parse_opcua_node_id("ns=3;s=Temperature;datatype=Double")
    assert corrupted["value"] == "Temperature;datatype=Double"
    assert corrupted["value"] != "Temperature"
    # Live verification against a real server remains an environment gate.


@requires_node
@pytest.mark.parametrize(
    ("node_ids", "message"),
    [
        ("not json", "not valid JSON"),
        ("[]", "non-empty JSON array"),
        ('{"point":"temperature"}', "non-empty JSON array"),
        ('[{"nodeId":"ns=3;s=X","datatype":"Double"}]', "missing point"),
        ('[{"point":"temperature","datatype":"Double"}]', "missing nodeId"),
        ('[{"point":"temperature","nodeId":"ns=3;s=X"}]', "missing datatype"),
        ('[23]', "must be an object"),
        (
            (
                '[{"point":"temperature","nodeId":"a","datatype":"Double"},'
                '{"point":"temperature","nodeId":"b","datatype":"Double"}]'
            ),
            "duplicate OPC UA point",
        ),
    ],
)
def test_build_request_rejects_invalid_node_config(node_ids, message):
    result = run_js_node_function(
        "Build OPC UA request",
        env=_default_env(INDUHUB_OPCUA_NODE_IDS=node_ids),
    )

    assert result["ok"] is False, node_ids
    assert message in result["error"], node_ids


# --------------------------------------------------------------------------- #
# Health builders and stale-read watchdog (executed JS)
# --------------------------------------------------------------------------- #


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

    success = run_js_map([23.5, 45], initial_flow=stale["flow"])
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
# Flow, manifest, mapping and node metadata
# --------------------------------------------------------------------------- #


def test_flow_mapping_constants_match_platform_files():
    mapping = load_mapping()
    nodes = load_nodes()
    code = flow_function(load_flow(), "Map OPC UA values")["func"]

    assert js_const(code, "points") == mapping["points"]
    assert js_const(code, "deviceCodePath") == mapping["device_code_path"]
    assert js_const(code, "tsPath") == mapping["ts_path"]
    assert js_const(code, "nodePoints") == nodes["points"]


def test_flow_structure_configures_endpoint_and_client():
    flow = load_flow()
    endpoint = node_by_id(flow, ENDPOINT_NODE_ID)
    client = node_by_id(flow, CLIENT_NODE_ID)
    mapper = flow_function(flow, "Map OPC UA values")

    assert endpoint["type"] == "OpcUa-Endpoint"
    assert endpoint["endpoint"] == "${INDUHUB_OPCUA_ENDPOINT}"
    assert endpoint["secpol"] == "None"
    assert endpoint["secmode"] == "None"
    assert endpoint["none"] is True
    assert endpoint["login"] is False

    assert client["type"] == "OpcUa-Client"
    assert client["endpoint"] == ENDPOINT_NODE_ID
    assert client["action"] == "readmultiple"
    assert client["time"] == 60
    assert client["timeUnit"] == "s"
    assert client["keepsessionalive"] is True
    assert client["setstatusandtime"] is False
    # readmultiple with an array payload emits the aggregate DataValue array on
    # output 3 (index 2); outputs 1 and 2 are unwired.
    assert client["wires"][0] == []
    assert client["wires"][1] == []
    assert client["wires"][2] == [mapper["id"]]

    assert mapper["type"] == "function"
    assert mapper["outputs"] == 2


def test_flow_structure_reads_into_readings_and_health():
    flow = load_flow()
    mapper = flow_function(flow, "Map OPC UA values")
    readings_out = next(
        node for node in flow if node.get("name") == "Publish internal readings"
    )
    health_out = next(
        node for node in flow if node.get("name") == "Publish driver health"
    )

    assert readings_out["type"] == "mqtt out"
    assert readings_out["topic"] == READINGS_TOPIC
    assert readings_out["qos"] == "1"
    assert readings_out["retain"] == "false"
    assert readings_out["broker"] == INTERNAL_BROKER_NODE_ID
    assert mapper["wires"][0] == [readings_out["id"]]

    assert health_out["type"] == "mqtt out"
    assert health_out["topic"] == HEALTH_TOPIC
    assert health_out["qos"] == "1"
    assert health_out["broker"] == INTERNAL_BROKER_NODE_ID
    assert mapper["wires"][1] == [health_out["id"]]


def test_flow_structure_watchdog_and_catch_scope():
    flow = load_flow()
    mapper = flow_function(flow, "Map OPC UA values")
    request = flow_function(flow, "Build OPC UA request")
    builder = flow_function(flow, "Build health from last poll")
    error = flow_function(flow, "Build error health")
    catch = next(node for node in flow if node["type"] == "catch")
    health_out = next(
        node for node in flow if node.get("name") == "Publish driver health"
    )
    injects = [node for node in flow if node["type"] == "inject"]

    assert len(injects) == 2
    assert [node["name"] for node in injects] == ["Poll timer", "Health timer"]
    assert [node["repeat"] for node in injects] == [60, 60]
    assert all(isinstance(node["repeat"], int) for node in injects)
    assert all(node["once"] is True for node in injects)
    assert all(node["onceDelay"] == "5" for node in injects)

    assert 'flow.get("lastPollStatus")' in builder["func"]
    assert 'Number(env.get("INDUHUB_POLL_INTERVAL")) || 60' in builder["func"]
    assert 'flow.get("firstHealthAt")' in builder["func"]
    assert 'flow.set("firstHealthAt", firstHealthAt)' in builder["func"]
    assert 'flow.get("lastSuccessfulReadAt")' in builder["func"]
    assert "2 * intervalSeconds * 1000" in builder["func"]
    assert STALE_ERROR in builder["func"]
    assert builder["wires"] == [[health_out["id"]]]

    assert 'flow.set("lastPollStatus", "error")' in error["func"]
    assert 'flow.set("lastPollError", truncated)' in error["func"]
    assert "reason.slice(0, 512)" in error["func"]
    assert error["wires"] == [[health_out["id"]]]

    assert 'flow.set("lastSuccessfulReadAt", Date.now())' in mapper["func"]

    # Connection failures are not catchable on the client config node; the
    # heartbeat watchdog detects staleness instead, so the catch stays scoped to
    # the request builder and the mapper (not the client).
    assert catch["uncaught"] is False
    assert catch["scope"] == [request["id"], mapper["id"]]
    assert CLIENT_NODE_ID not in catch["scope"]
    assert catch["wires"] == [[error["id"]]]

    broker = node_by_id(flow, INTERNAL_BROKER_NODE_ID)
    assert broker["type"] == "mqtt-broker"
    assert broker["broker"] == "${INDUHUB_INTERNAL_MQTT_BROKER}"


def test_manifest_shape_passes_backend_validator():
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
    validated = validate_driver_manifest(manifest)

    assert validated["code"] == "opcua"
    assert validated["name"] == "OPC UA"
    assert validated["version"] == "1.0.0"
    assert validated["protocol"] == "opcua"
    assert validated["capabilities"] == ["poll", "read"]

    schema = validated["config_schema"]
    assert schema["type"] == "object"
    assert set(schema["required"]) == {"endpoint", "device_code", "node_ids"}
    properties = schema["properties"]
    assert properties["endpoint"]["type"] == "string"
    assert properties["security_policy"]["enum"] == ["None"]
    assert properties["security_mode"]["enum"] == ["None"]
    assert properties["interval"] == {"type": "integer", "default": 60, "minimum": 1}
    assert properties["device_code"]["type"] == "string"
    assert properties["node_ids"]["type"] == "array"
    assert properties["node_ids"]["items"]["required"] == ["point", "nodeId", "datatype"]

    assert validated["resources"] == {"cpu": "100m", "memory": "128Mi"}


def test_real_mapping_satisfies_backend_mapping_contract():
    mapping = load_mapping()

    assert validate_mapping(mapping) == mapping
    assert mapping == {
        "points": {"temperature": "T01", "humidity": "H01"},
        "device_code_path": "device_code",
        "ts_path": "ts",
    }


def test_nodes_json_matches_mapping_and_compiled_flow():
    mapping = load_mapping()
    nodes = load_nodes()

    assert set(nodes["points"]) == set(mapping["points"])
    for definition in nodes["points"].values():
        assert isinstance(definition["nodeId"], str) and definition["nodeId"].strip()
        assert isinstance(definition["datatype"], str) and definition["datatype"].strip()
    assert nodes["points"]["temperature"] == {
        "nodeId": "ns=3;s=Temperature",
        "datatype": "Double",
    }
    assert nodes["points"]["humidity"] == {
        "nodeId": "ns=3;s=Humidity",
        "datatype": "Double",
    }

    # The runtime builds the readmultiple payload from the same point order.
    code = flow_function(load_flow(), "Map OPC UA values")["func"]
    assert js_const(code, "nodePoints") == nodes["points"]


def test_requirements_lock_pins_contrib_package_license_and_node_variant():
    text = LOCK_PATH.read_text(encoding="utf-8")

    assert "node-red-contrib-opcua 0.2.355" in text
    assert "Apache-2.0" in text
    assert "node-red 4.0.9" in text
    assert "NODE_RED_IMAGE" in text
    assert "4.0.9-22" in text
    assert "no runtime" in text.lower()
    assert "anonymous" in text.lower()
