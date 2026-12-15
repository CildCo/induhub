"""Package-level validation for the bundled HTTP Pull reference driver."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from induhub.core.driver_manifest import validate_driver_manifest, validate_mapping

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "drivers" / "http-pull"
FLOW_PATH = PACKAGE_DIR / "flow.json"
REQUIRED_FILES = (
    "driver.yaml",
    "flow.json",
    "mapping.json",
    "requirements.lock",
    "README.md",
    "tests/test_mapping.py",
)
PLACEHOLDER_RE = re.compile(r"\$\{[A-Z0-9_]+\}")
SECRET_RE = re.compile(r"password|secret|token|authorization", re.IGNORECASE)
HOST_RE = re.compile(r"(?:https?|mqtt|mqtts|tls)://|(?:\d{1,3}\.){3}\d{1,3}")
ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
TEXT_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(?:password|secret|token|authorization|credential)\b"
    r"\s*[:=]\s*[\"']?([^\s\"'{}<>]+)"
)


def _load_yaml(name: str) -> dict:
    return yaml.safe_load((PACKAGE_DIR / name).read_text(encoding="utf-8"))


def _load_json(name: str):
    return json.loads((PACKAGE_DIR / name).read_text(encoding="utf-8"))


def _flow() -> list[dict]:
    return _load_json("flow.json")


def _function(flow: list[dict], name: str) -> dict:
    return next(
        node for node in flow if node.get("type") == "function" and node.get("name") == name
    )


def _js_const(code: str, name: str):
    """Read a JSON-compatible ``const name = ...;`` declaration from JS."""
    match = re.search(rf"const {re.escape(name)} = (.+?);\n", code, re.DOTALL)
    assert match, f"missing const declaration: {name}"
    return json.loads(match.group(1))


def _scan_for_credentials(value) -> list[str]:
    """Return literal secret-like keys/values, ignoring ``${ENV_VAR}`` placeholders."""
    offenders: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for key, item in node.items():
                if SECRET_RE.search(str(key)):
                    offenders.append(str(key))
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            literal = PLACEHOLDER_RE.sub("", node)
            if SECRET_RE.search(literal) or HOST_RE.search(literal):
                offenders.append(node)

    walk(value)
    return offenders


def _scan_text_for_credentials(text: str) -> list[str]:
    """Scan free-form text for literal hosts or literal credential assignments.

    ``${ENV_VAR}`` placeholders are removed first, so documented placeholders
    such as ``${INDUHUB_INTERNAL_MQTT_PASSWORD}`` do not count as secrets.
    """
    stripped = PLACEHOLDER_RE.sub("", text)
    offenders = HOST_RE.findall(stripped) + TEXT_ASSIGNMENT_RE.findall(stripped)
    return sorted(set(offenders))


def test_driver_manifest_is_valid():
    manifest = _load_yaml("driver.yaml")

    result = validate_driver_manifest(manifest)

    assert result["code"] == "http-pull"
    assert result["name"] == "HTTP Pull"
    assert result["version"] == "1.0.0"
    assert result["protocol"] == "http"
    assert result["capabilities"] == ["poll", "read"]
    assert result["config_schema"]["required"] == ["url"]
    assert result["config_schema"]["properties"]["interval"]["default"] == 60
    assert result["resources"] == {"cpu": "100m", "memory": "128Mi"}


def test_mapping_is_valid():
    mapping = _load_json("mapping.json")

    result = validate_mapping(mapping)

    assert result["points"] == {"temperature": "T01", "humidity": "H01"}
    assert result["device_code_path"] == "deviceId"
    assert result["ts_path"] == "timestamp"
    assert result["quality_path"] == "quality"


def test_flow_parses_and_contains_required_nodes():
    flow = _flow()

    assert isinstance(flow, list)
    nodes = [node for node in flow if isinstance(node, dict)]
    assert all(node.get("id") and node.get("type") for node in nodes)

    types = {node["type"] for node in nodes}
    assert {"inject", "http request", "function", "mqtt out", "mqtt-broker"} <= types

    request = next(node for node in nodes if node["type"] == "http request")
    assert request["method"] == "GET"
    assert "INDUHUB_HTTP_PULL_URL" in request["url"]
    # Headers are set on msg.headers by the preceding function node.
    assert request["headers"] == []

    mqtt_out_nodes = [node for node in nodes if node["type"] == "mqtt out"]
    assert {node["topic"] for node in mqtt_out_nodes} == {
        "iot.internal.readings",
        "iot.internal.driver-health",
    }
    broker_ids = {node["id"] for node in nodes if node["type"] == "mqtt-broker"}
    for mqtt_out in mqtt_out_nodes:
        assert str(mqtt_out["qos"]) == "1"
        assert mqtt_out["broker"] in broker_ids

    readings = next(
        node for node in mqtt_out_nodes if node["topic"] == "iot.internal.readings"
    )
    mapping = next(
        node for node in nodes if node.get("name") == "Map to internal readings"
    )
    assert readings["id"] in mapping["wires"][0]


def test_flow_inject_has_a_real_sixty_second_fallback():
    inject = next(node for node in _flow() if node["type"] == "inject")

    assert inject["repeat"] == 60
    assert isinstance(inject["repeat"], int)
    assert inject["once"] is True


def test_flow_header_function_sets_accept_and_configured_headers():
    code = _function(_flow(), "Configure request headers")["func"]

    assert '"Accept": "application/json"' in code
    assert "INDUHUB_HTTP_PULL_HEADERS" in code
    assert "msg.headers" in code


def test_flow_mapping_function_matches_mapping_json():
    mapping = _load_json("mapping.json")
    code = _function(_flow(), "Map to internal readings")["func"]

    assert "function getPath(" in code
    assert "getPath(data, sourceField)" in code
    assert _js_const(code, "points") == mapping["points"]
    assert _js_const(code, "deviceCodePath") == mapping["device_code_path"]
    assert _js_const(code, "tsPath") == mapping["ts_path"]
    assert _js_const(code, "qualityPath") == mapping["quality_path"]
    for field in ("device_code", "point_code", "ts", "value", "quality", "raw"):
        assert field in code
    for env_name in (
        "INDUHUB_DRIVER_TENANT_ID",
        "INDUHUB_DRIVER_INSTANCE_ID",
    ):
        assert env_name in code


def test_flow_contains_no_credentials():
    assert _scan_for_credentials(_flow()) == []


def test_credential_scan_allows_placeholders_but_rejects_literals():
    assert _scan_for_credentials({"user": "${INDUHUB_INTERNAL_MQTT_PASSWORD}"}) == []
    assert _scan_for_credentials({"error": "token expired"}) == ["token expired"]
    assert _scan_for_credentials({"url": "http://192.168.1.10"}) == ["http://192.168.1.10"]
    assert _scan_for_credentials({"password": "literal"}) == ["password"]


def test_text_credential_scan_allows_placeholders_but_rejects_literals():
    assert (
        _scan_text_for_credentials(
            '"password": "${INDUHUB_INTERNAL_MQTT_PASSWORD}"'
        )
        == []
    )
    assert _scan_text_for_credentials("password = hunter2") == ["hunter2"]
    assert _scan_text_for_credentials("see https://example.test") == ["https://"]


def test_package_data_files_and_readme_contain_no_credentials():
    assert _scan_for_credentials(_load_yaml("driver.yaml")) == []
    assert _scan_for_credentials(_load_json("mapping.json")) == []
    readme = (PACKAGE_DIR / "README.md").read_text(encoding="utf-8")
    assert _scan_text_for_credentials(readme) == []


JS_HARNESS = """
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const env = {
    get: (key) =>
        Object.prototype.hasOwnProperty.call(spec.env, key) ? spec.env[key] : undefined,
};
const node = { warn: (message) => process.stderr.write(String(message) + "\\n") };
const flow = {
    values: Object.assign({}, spec.flow || {}),
    set: function (key, value) { this.values[key] = value; },
    get: function (key) { return this.values[key]; },
};
const msg = {};
if (Object.prototype.hasOwnProperty.call(spec, "payload")) {
    msg.payload = spec.payload;
}
if (Object.prototype.hasOwnProperty.call(spec, "statusCode")) {
    msg.statusCode = spec.statusCode;
}
if (Object.prototype.hasOwnProperty.call(spec, "msgError")) {
    msg.error = { message: spec.msgError };
}
const fn = new Function("msg", "env", "node", "flow", spec.code);
let out = null;
let error = null;
try {
    out = fn(msg, env, node, flow) || null;
} catch (err) {
    error = err && err.message ? String(err.message) : String(err);
}
process.stdout.write(JSON.stringify({ out: out, flow: flow.values, error: error }));
"""


def _run_js_function(
    tmp_path: Path,
    name: str,
    env: dict[str, str],
    payload=None,
    seed_flow: dict | None = None,
    msg_error: str | None = None,
    status_code: int | None = None,
) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not available; shipped JS was not executed")

    spec = {
        "code": _function(_flow(), name)["func"],
        "env": env,
        "flow": seed_flow or {},
    }
    if payload is not None:
        spec["payload"] = payload
    if msg_error is not None:
        spec["msgError"] = msg_error
    if status_code is not None:
        spec["statusCode"] = status_code

    harness_path = tmp_path / "run_function.js"
    spec_path = tmp_path / "spec.json"
    harness_path.write_text(JS_HARNESS, encoding="utf-8")
    spec_path.write_text(json.dumps(spec), encoding="utf-8")

    result = subprocess.run(
        [node, str(harness_path), str(spec_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_js_mapping_executes_and_produces_normalized_readings(tmp_path):
    result_body = _run_js_function(
        tmp_path,
        "Map to internal readings",
        {
            "INDUHUB_DRIVER_TENANT_ID": "7",
            "INDUHUB_DRIVER_INSTANCE_ID": "12",
        },
        payload={
            "deviceId": "D-001",
            "timestamp": 1700000000000,
            "temperature": 23.5,
            "humidity": 45,
        },
    )

    assert result_body["error"] is None
    outputs = result_body["out"]
    readings = [message["payload"] for message in outputs[0]]
    assert outputs[1] == {
        "payload": {
            "driver_instance_id": 12,
            "status": "connected",
            "metrics": {"interval": 60},
        }
    }
    assert result_body["flow"] == {
        "lastPollStatus": "connected",
        "lastPollError": None,
    }
    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert [reading["value"] for reading in readings] == [23.5, 45]
    assert all(reading["device_code"] == "D-001" for reading in readings)
    assert all(reading["quality"] == "GOOD" for reading in readings)
    assert all(ISO_TS_RE.fullmatch(reading["ts"]) for reading in readings)
    assert all(reading["ts"] == "2023-11-14T22:13:20.000Z" for reading in readings)
    assert all(reading["tenant_id"] == 7 for reading in readings)
    assert all(reading["driver_instance_id"] == 12 for reading in readings)
    assert [reading["raw"] for reading in readings] == [
        {"field": "temperature"},
        {"field": "humidity"},
    ]


def test_js_mapping_throws_on_every_reject_path(tmp_path):
    env = {
        "INDUHUB_DRIVER_TENANT_ID": "7",
        "INDUHUB_DRIVER_INSTANCE_ID": "12",
    }
    cases = [
        ("not-an-object", "payload is not an object"),
        (
            {"timestamp": "2026-11-23T08:30:00Z", "temperature": 23.5},
            "missing device code",
        ),
        (
            {"deviceId": "D-001", "timestamp": "2026-11-23T08:30:00Z"},
            "payload has no mapped points",
        ),
    ]
    for payload, expected in cases:
        result = _run_js_function(
            tmp_path, "Map to internal readings", env, payload=payload
        )
        assert result["error"] == expected
        assert result["out"] is None
        assert "lastPollStatus" not in result["flow"]
        assert "lastPollError" not in result["flow"]

    invalid_ids = _run_js_function(
        tmp_path,
        "Map to internal readings",
        {"INDUHUB_DRIVER_TENANT_ID": "not-a-number", "INDUHUB_DRIVER_INSTANCE_ID": "12"},
        payload={"deviceId": "D-001", "temperature": 1},
    )
    assert invalid_ids["error"] == "driver tenant and instance ids must be set"
    assert "lastPollStatus" not in invalid_ids["flow"]


def test_js_mapping_rejects_non_2xx_and_accepts_200(tmp_path):
    env = {
        "INDUHUB_DRIVER_TENANT_ID": "7",
        "INDUHUB_DRIVER_INSTANCE_ID": "12",
    }
    valid_body = {
        "deviceId": "D-001",
        "timestamp": "2026-11-23T08:30:00Z",
        "temperature": 23.5,
    }

    failed = _run_js_function(
        tmp_path,
        "Map to internal readings",
        env,
        payload=valid_body,
        status_code=500,
    )
    assert failed["error"] == "poll failed with HTTP 500"
    assert failed["out"] is None
    assert "lastPollStatus" not in failed["flow"]
    assert "lastPollError" not in failed["flow"]

    accepted = _run_js_function(
        tmp_path,
        "Map to internal readings",
        env,
        payload=valid_body,
        status_code=200,
    )
    assert accepted["error"] is None
    readings = [message["payload"] for message in accepted["out"][0]]
    assert [reading["point_code"] for reading in readings] == ["T01"]
    assert readings[0]["value"] == 23.5
    assert accepted["out"][1]["payload"]["status"] == "connected"
    assert accepted["flow"]["lastPollStatus"] == "connected"


def test_js_health_builders_follow_last_poll_state(tmp_path):
    env = {
        "INDUHUB_DRIVER_INSTANCE_ID": "12",
        "INDUHUB_HTTP_PULL_INTERVAL": "30",
    }

    empty = _run_js_function(tmp_path, "Build health from last poll", env)
    assert empty["error"] is None
    assert empty["out"]["payload"] == {
        "driver_instance_id": 12,
        "status": "connected",
        "metrics": {"interval": 30},
    }
    assert "last_error" not in empty["out"]["payload"]

    connected = _run_js_function(
        tmp_path,
        "Build health from last poll",
        env,
        seed_flow={"lastPollStatus": "connected", "lastPollError": None},
    )
    assert connected["out"]["payload"] == {
        "driver_instance_id": 12,
        "status": "connected",
        "metrics": {"interval": 30},
    }
    assert "last_error" not in connected["out"]["payload"]

    failed_poll = _run_js_function(
        tmp_path,
        "Build health from last poll",
        env,
        seed_flow={"lastPollStatus": "error", "lastPollError": "boom"},
    )
    assert failed_poll["out"]["payload"] == {
        "driver_instance_id": 12,
        "status": "error",
        "last_error": "boom",
        "metrics": {"interval": 30},
    }

    reason = "x" * 600
    failed = _run_js_function(
        tmp_path, "Build error health", env, msg_error=reason
    )
    payload = failed["out"]["payload"]
    assert payload["status"] == "error"
    assert payload["metrics"] == {"interval": 30}
    assert len(payload["last_error"]) == 512
    assert payload["last_error"] == "x" * 512
    assert failed["flow"]["lastPollStatus"] == "error"
    assert failed["flow"]["lastPollError"] == "x" * 512


def test_python_spec_model_maps_sample_payload():
    """The Python helper is an independent spec model, not the runtime JS."""
    mapping = _load_json("mapping.json")
    payload = {
        "deviceId": "D-001",
        "timestamp": "2026-11-20T08:30:00Z",
        "temperature": 23.5,
        "humidity": 45,
    }

    values = {
        point_code: payload[source_field] for source_field, point_code in mapping["points"].items()
    }

    assert values == {"T01": 23.5, "H01": 45}
    assert payload[mapping["device_code_path"]] == "D-001"
    assert payload[mapping["ts_path"]] == "2026-11-20T08:30:00Z"


def test_readme_documents_node_red_credential_mechanism():
    readme = (PACKAGE_DIR / "README.md").read_text(encoding="utf-8")
    lowered = readme.lower()

    assert "0f1e2d3c4b5a6977" in readme
    assert "flows_cred.json" in readme
    assert "${INDUHUB_INTERNAL_MQTT_USERNAME}" in readme
    assert "${INDUHUB_INTERNAL_MQTT_PASSWORD}" in readme
    assert "$(" not in readme
    assert "credentialsecret" in lowered
    assert "admin api" in lowered


def test_package_has_all_required_files():
    missing = [name for name in REQUIRED_FILES if not (PACKAGE_DIR / name).is_file()]

    assert missing == []
