"""Reference mapping helper and package tests for the HTTP Pull driver.

The Python ``map_payload`` helper below is an independent **spec model**; the
shipped runtime mapping is the JavaScript function embedded in ``flow.json``.
The tests therefore also extract that JS function, compare its declared paths
and point map with ``mapping.json``, and (when ``node`` is installed) execute
it against the same sample payload.

    python drivers/http-pull/tests/test_mapping.py
    python -m pytest drivers/http-pull/tests/test_mapping.py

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

PACKAGE_DIR = Path(__file__).resolve().parent.parent
MAPPING_PATH = PACKAGE_DIR / "mapping.json"
FLOW_PATH = PACKAGE_DIR / "flow.json"

SAMPLE_PAYLOAD = {
    "deviceId": "D-001",
    "timestamp": "2026-11-20T08:30:00Z",
    "temperature": 23.5,
    "humidity": 45,
}

JS_HARNESS = """
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const env = {
    get: (key) =>
        Object.prototype.hasOwnProperty.call(spec.env, key) ? spec.env[key] : undefined,
};
const node = { warn: (message) => process.stderr.write(String(message) + "\\n") };
const flow = {
    values: {},
    set: function (key, value) { this.values[key] = value; },
    get: function (key) { return this.values[key]; },
};
const fn = new Function("msg", "env", "node", "flow", spec.code);
const out = fn({ payload: spec.payload }, env, node, flow) || [];
process.stdout.write(JSON.stringify(out[0] || []));
"""


def load_mapping() -> dict:
    return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))


def load_flow() -> list[dict]:
    return json.loads(FLOW_PATH.read_text(encoding="utf-8"))


def flow_function(flow: list[dict], name: str) -> dict:
    return next(
        node for node in flow if node.get("type") == "function" and node.get("name") == name
    )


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
    payload: dict,
    tenant_id: int = 7,
    instance_id: int = 12,
    mapping: dict | None = None,
) -> list[dict]:
    """Execute the shipped JS mapping function with Node.js.

    ``mapping`` optionally overrides the embedded point/path constants so the
    same shipped function can be exercised with nested paths.
    """
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node is not available")
    mapper = flow_function(load_flow(), "Map to internal readings")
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
        },
        "payload": payload,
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
            timeout=30,
            check=False,
        )
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return [message["payload"] for message in json.loads(result.stdout)]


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
    """Spec model: map a raw payload to the normalized internal reading contract.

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


def test_flow_inject_uses_sixty_second_fallback():
    flow = load_flow()
    inject = next(node for node in flow if node["type"] == "inject")

    assert inject["repeat"] == 60
    assert isinstance(inject["repeat"], int)
    assert inject["once"] is True


def test_shipped_js_mapping_matches_mapping_json():
    mapping = load_mapping()
    code = flow_function(load_flow(), "Map to internal readings")["func"]

    assert "function getPath(" in code
    assert js_const(code, "points") == mapping["points"]
    assert js_const(code, "deviceCodePath") == mapping["device_code_path"]
    assert js_const(code, "tsPath") == mapping["ts_path"]
    assert js_const(code, "qualityPath") == mapping["quality_path"]


def test_shipped_js_mapping_executes_when_node_available():
    if shutil.which("node") is None:
        print("SKIP: node is not available; shipped JS mapping was not executed")
        return

    readings = run_js_mapping(
        {
            "deviceId": "D-001",
            "timestamp": 1700000000000,
            "temperature": 23.5,
            "humidity": 45,
        }
    )

    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert [reading["value"] for reading in readings] == [23.5, 45]
    assert all(reading["quality"] == "GOOD" for reading in readings)
    assert all(reading["ts"] == "2023-11-14T22:13:20.000Z" for reading in readings)


def test_shipped_js_mapping_executes_nested_paths_when_node_available():
    if shutil.which("node") is None:
        print("SKIP: node is not available; nested shipped JS mapping was not executed")
        return

    mapping = {
        "points": {"payload.temperature": "T01", "payload.humidity": "H01"},
        "device_code_path": "meta.deviceId",
        "ts_path": "meta.ts",
        "quality_path": "payload.quality",
    }
    readings = run_js_mapping(
        {
            "meta": {"deviceId": "D", "ts": 1700000000000},
            "payload": {
                "temperature": 12.5,
                "humidity": 60,
                "quality": "uncertain",
            },
        },
        mapping=mapping,
    )

    assert [reading["point_code"] for reading in readings] == ["T01", "H01"]
    assert [reading["value"] for reading in readings] == [12.5, 60]
    assert all(reading["device_code"] == "D" for reading in readings)
    assert all(reading["quality"] == "uncertain" for reading in readings)
    assert all(reading["ts"] == "2023-11-14T22:13:20.000Z" for reading in readings)
    assert readings[0]["raw"] == {"field": "payload.temperature"}


if __name__ == "__main__":
    test_sample_payload_maps_to_point_codes()
    test_quality_path_is_applied_when_present()
    test_missing_optional_point_is_skipped()
    test_nested_paths_are_supported()
    test_flow_inject_uses_sixty_second_fallback()
    test_shipped_js_mapping_matches_mapping_json()
    test_shipped_js_mapping_executes_when_node_available()
    test_shipped_js_mapping_executes_nested_paths_when_node_available()
    print(json.dumps(map_payload(SAMPLE_PAYLOAD), indent=2, ensure_ascii=False))
    print("OK")
