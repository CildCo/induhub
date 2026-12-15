"""Contract tests for the headless Node-RED driver host (P1-C2 Task 1/2).

Most checks are static and read the image recipe, settings and entrypoint, so
Docker is not required at test time. The behavioural checks run the POSIX
entrypoint against temporary package/data directories and a stubbed Node-RED
executable; they never touch ``/data`` or start a real broker.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
HOST_DIR = REPO_ROOT / "deploy" / "driver-host"
DOCKERFILE = HOST_DIR / "Dockerfile"
SETTINGS = HOST_DIR / "settings.js"
ENTRYPOINT = HOST_DIR / "entrypoint.sh"
README = HOST_DIR / "README.md"
FLOW_PATH = REPO_ROOT / "drivers" / "http-pull" / "flow.json"
BRIDGE_FLOW_PATH = REPO_ROOT / "drivers" / "mqtt-bridge" / "flow.json"
MODBUS_FLOW_PATH = REPO_ROOT / "drivers" / "modbus-tcp" / "flow.json"
OPCUA_FLOW_PATH = REPO_ROOT / "drivers" / "opcua" / "flow.json"
GITATTRIBUTES = REPO_ROOT / ".gitattributes"
CHART_DIR = REPO_ROOT / "charts" / "induhub"
DRIVER_HOST_TEMPLATE = CHART_DIR / "templates" / "driver-host-deployment.yaml"
CHART_VALUES = CHART_DIR / "values.yaml"

BROKER_NODE_ID = "0f1e2d3c4b5a6977"
EXTERNAL_BROKER_NODE_ID = "0f1e2d3c4b5a6988"
MODBUS_CLIENT_NODE_ID = "0f1e2d3c4b5a6990"
OPCUA_ENDPOINT_NODE_ID = "0f1e2d3c4b5a6991"
OPCUA_CLIENT_NODE_ID = "0f1e2d3c4b5a6992"
OPCUA_NODE_IDS = json.dumps(
    [
        {"point": "temperature", "nodeId": "ns=3;s=Temperature", "datatype": "Double"},
        {"point": "humidity", "nodeId": "ns=3;s=Humidity", "datatype": "Double"},
    ]
)
REQUIRED_ENV = (
    "INDUHUB_TENANT_ID",
    "INDUHUB_DRIVER_INSTANCE_ID",
    "INDUHUB_HTTP_PULL_URL",
    "INDUHUB_INTERNAL_MQTT_BROKER",
    "INDUHUB_INTERNAL_MQTT_USERNAME",
    "INDUHUB_INTERNAL_MQTT_PASSWORD",
)
VALID_ENV = {
    "INDUHUB_TENANT_ID": "1",
    "INDUHUB_DRIVER_INSTANCE_ID": "2",
    "INDUHUB_HTTP_PULL_URL": "http://127.0.0.1:18080/measurements",
    "INDUHUB_INTERNAL_MQTT_BROKER": "broker.example.invalid",
    "INDUHUB_INTERNAL_MQTT_USERNAME": "driver-user",
    "INDUHUB_INTERNAL_MQTT_PASSWORD": "driver-pass",
}

PLACEHOLDER_RE = re.compile(r"\$\{[A-Z0-9_]+\}")
# A secret-like key assigned a literal value. ``${ENV}`` placeholders,
# ``process.env`` references and printf ``%s`` format specifiers are references,
# not literal credentials.
LITERAL_SECRET_RE = re.compile(
    r"(?i)\b(?:password|passwd|secret|token|authorization|credential)\b"
    r"\s*[:=]\s*[\"']?(?!\$\{|%s|\$|process\.env)([^\s\"'&}]+)"
)
# Environment-style assignments such as ``INDUHUB_X_PASSWORD=literal`` or
# ``MQTT_PASSWORD = "literal"``. ``${ENV_VAR}`` and ``<placeholder>`` values are
# references, not literals.
ENV_LITERAL_SECRET_RE = re.compile(
    r"(?i)\b(?:[A-Z0-9]+_)*(?:PASSWORD|PASSWD|SECRET|TOKEN|AUTHORIZATION|CREDENTIAL)"
    r"\s*=\s*[\"']?(?!\$\{|<|\$)([^\s\"'`]+)"
)
PRIVATE_HOST_RE = re.compile(
    r"(?:^|[\s\"'(])"
    r"(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})"
    r"(?::\d+)?"
)
# Match internal hostname suffixes but not topic names such as iot.internal.readings.
INTERNAL_DOMAIN_RE = re.compile(
    r"(?<![\w.-])(?:[A-Za-z0-9-]+\.)+(?:internal|local|svc)(?![\w.-])"
)
DATABASE_TOKENS = ("sequelize", "knex", "postgres", "mysql", "sqlite", "mongodb")


def _read(path: Path) -> str:
    assert path.is_file(), f"missing required file: {path}"
    return path.read_text(encoding="utf-8")


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _entrypoint_env(**overrides: str | None) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("INDUHUB_", "DRIVER_HOST_"))
    }
    env.update(VALID_ENV)
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def _host_env(package: Path, host: Path, data: Path, **overrides: str | None) -> dict[str, str]:
    base = {
        "DRIVER_HOST_PACKAGE_DIR": package.as_posix(),
        "DRIVER_HOST_SETTINGS_DIR": host.as_posix(),
        "DRIVER_HOST_DATA_DIR": data.as_posix(),
        "DRIVER_HOST_NODE_RED_BIN": "true",
    }
    base.update(overrides)
    return _entrypoint_env(**base)


def _run_entrypoint(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", ENTRYPOINT.as_posix()],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env=env,
    )


def _make_host_layout(
    tmp_path: Path, flow_path: Path = FLOW_PATH
) -> tuple[Path, Path, Path]:
    package = tmp_path / "package"
    host = tmp_path / "host"
    data = tmp_path / "data"
    package.mkdir()
    host.mkdir()
    shutil.copyfile(flow_path, package / "flow.json")
    shutil.copyfile(SETTINGS, host / "settings.js")
    return package, host, data


def _literal_offenders(text: str) -> list[str]:
    stripped = PLACEHOLDER_RE.sub("", text)
    offenders = LITERAL_SECRET_RE.findall(stripped)
    offenders += ENV_LITERAL_SECRET_RE.findall(stripped)
    offenders += [match.group(0).strip() for match in PRIVATE_HOST_RE.finditer(stripped)]
    offenders += INTERNAL_DOMAIN_RE.findall(stripped)
    return sorted(set(offenders))


def test_driver_host_files_exist():
    for path in (DOCKERFILE, SETTINGS, ENTRYPOINT, README):
        assert path.is_file(), f"missing required file: {path}"


def test_dockerfile_pins_node_red_base_without_latest():
    dockerfile = _read(DOCKERFILE)
    from_lines = [line for line in _lines(dockerfile) if line.upper().startswith("FROM ")]
    assert from_lines, "Dockerfile has no FROM instruction"

    # The base image is selectable so protocol packages can pick a newer Node
    # runtime while the default stays the pinned Node 20 build of 4.0.9.
    assert re.search(
        r"^ARG\s+NODE_RED_IMAGE=nodered/node-red:4\.0\.9$", dockerfile, re.MULTILINE
    )
    assert re.search(r"^FROM\s+\$\{NODE_RED_IMAGE\}$", dockerfile, re.MULTILINE)
    assert from_lines[0].split()[1] == "${NODE_RED_IMAGE}"
    assert ":latest" not in dockerfile.lower()


def test_dockerfile_copies_package_settings_and_entrypoint():
    dockerfile = _read(DOCKERFILE)

    # The host is generalized, but the default remains the HTTP Pull package.
    assert re.search(r"ARG\s+DRIVER_PACKAGE=http-pull", dockerfile)
    assert re.search(
        r"COPY\s+drivers/\$\{DRIVER_PACKAGE\}/flow\.json\s+/opt/driver-package/flow\.json",
        dockerfile,
    )
    assert re.search(r"COPY\s+deploy/driver-host/settings\.js\s+\S*settings\.js", dockerfile)
    assert re.search(r"COPY\s+deploy/driver-host/entrypoint\.sh\s+\S*entrypoint\.sh", dockerfile)
    assert re.search(r"^ENTRYPOINT\s+\[.*entrypoint\.sh.*\]", dockerfile, re.MULTILINE)
    # The child Dockerfile adds no new EXPOSE; the base image metadata may
    # still declare 1880. No Service/Ingress or containerPort is created.
    assert "EXPOSE" not in dockerfile.upper()


def test_dockerfile_supports_build_time_extra_node_packages():
    dockerfile = _read(DOCKERFILE)

    assert re.search(r"ARG\s+EXTRA_NPM_PACKAGES", dockerfile)
    assert "/opt/driver-extra" in dockerfile
    assert "--omit=dev" in dockerfile
    assert "--prefix /opt/driver-extra" in dockerfile
    # Engine mismatches (for example Node 20 vs a Node >= 22 node package)
    # must fail the image build instead of only warning.
    assert "--engine-strict" in dockerfile
    # Node packages are installed only in the image build.
    assert "npm install" not in _read(ENTRYPOINT)
    assert "nodesDir" in _read(SETTINGS)
    assert 'nodesDir: "/opt/driver-extra/node_modules"' in _read(SETTINGS)


def test_dockerfile_normalizes_line_endings_and_disables_healthcheck():
    dockerfile = _read(DOCKERFILE)

    assert "HEALTHCHECK NONE" in dockerfile
    assert "s/\\r$//" in dockerfile


def test_dockerfile_runs_as_non_root_node_red_user():
    users = [
        line.split()[1] for line in _lines(_read(DOCKERFILE)) if line.upper().startswith("USER ")
    ]

    assert users, "Dockerfile does not set USER"
    assert users[-1] == "node-red"
    assert "root" not in users[-1:]


def test_dockerfile_installs_no_database_driver():
    lowered = _read(DOCKERFILE).lower()

    for token in DATABASE_TOKENS:
        assert token not in lowered


def test_settings_disable_editor_admin_node_and_function_externals():
    settings = _read(SETTINGS)

    for expected in (
        'flowFile: "/data/flows.json"',
        "credentialSecret: false",
        'disableEditor: process.env.INDUHUB_RED_EDITOR !== "1"',
        'httpAdminRoot: process.env.INDUHUB_RED_EDITOR === "1" ? EDITOR_BASE : false',
        'adminAuth: process.env.INDUHUB_RED_EDITOR === "1"',
        "httpNodeRoot: false",
        "functionExternalModules: false",
        'nodesDir: EXTRA_NODES_DIR',
        '["/opt/driver-extra/node_modules", EXTRA_NODES_DIR]',
    ):
        assert expected in settings, expected
    assert "logging" in settings
    assert "console" in settings
    # Default headless mode does not start an HTTP admin listener.
    assert "uiPort" not in settings
    assert "uiHost" not in settings


def test_settings_editor_authenticates_against_platform():
    settings = _read(SETTINGS)

    for expected in (
        '"/api/v1/auth/login"',
        '"/api/v1/me"',
        'REQUIRED_PERMISSION = "driver.driver.write"',
        'INDUHUB_RED_EDITOR_LOCAL_FALLBACK === "1"',
        'INDUHUB_RED_EDITOR_BASE || "/red"',
        "sessionExpiryTime: 8 * 60 * 60",
        "Promise.resolve({ username: username, permissions: \"*\" })",
    ):
        assert expected in settings, expected


def test_settings_use_no_database_storage():
    lowered = _read(SETTINGS).lower()

    for token in DATABASE_TOKENS:
        assert token not in lowered


def test_host_artifacts_use_lf_line_endings():
    bridge_dir = REPO_ROOT / "drivers" / "mqtt-bridge"
    http_dir = REPO_ROOT / "drivers" / "http-pull"
    modbus_dir = REPO_ROOT / "drivers" / "modbus-tcp"
    opcua_dir = REPO_ROOT / "drivers" / "opcua"
    paths = (
        GITATTRIBUTES,
        DOCKERFILE,
        SETTINGS,
        ENTRYPOINT,
        README,
        FLOW_PATH,
        http_dir / "driver.yaml",
        http_dir / "mapping.json",
        http_dir / "requirements.lock",
        http_dir / "tests" / "test_mapping.py",
        bridge_dir / "driver.yaml",
        bridge_dir / "flow.json",
        bridge_dir / "mapping.json",
        bridge_dir / "requirements.lock",
        bridge_dir / "README.md",
        bridge_dir / "tests" / "test_mapping.py",
        modbus_dir / "driver.yaml",
        modbus_dir / "flow.json",
        modbus_dir / "mapping.json",
        modbus_dir / "registers.json",
        modbus_dir / "requirements.lock",
        modbus_dir / "README.md",
        modbus_dir / "tests" / "test_mapping.py",
        opcua_dir / "driver.yaml",
        opcua_dir / "flow.json",
        opcua_dir / "mapping.json",
        opcua_dir / "nodes.json",
        opcua_dir / "requirements.lock",
        opcua_dir / "README.md",
        opcua_dir / "tests" / "test_mapping.py",
        REPO_ROOT / "scripts" / "mock_modbus_server.py",
        DRIVER_HOST_TEMPLATE,
        CHART_VALUES,
        Path(__file__),
    )
    for path in paths:
        assert b"\r" not in path.read_bytes(), path


def test_gitattributes_pins_lf_for_host_and_driver_artifacts():
    attributes = _read(GITATTRIBUTES)

    assert ".gitattributes text eol=lf" in attributes
    assert "deploy/driver-host/* text eol=lf" in attributes
    # One recursive glob covers every driver package and its nested tests.
    assert "drivers/** text eol=lf" in attributes
    assert "scripts/mock_modbus_server.py text eol=lf" in attributes
    assert "charts/induhub/values.yaml text eol=lf" in attributes
    assert (
        "charts/induhub/templates/driver-host-deployment.yaml text eol=lf" in attributes
    )


def test_entrypoint_is_posix_and_fails_fast():
    entrypoint = _read(ENTRYPOINT)

    assert entrypoint.splitlines()[0].strip() == "#!/bin/sh"
    assert re.search(r"^set -eu$", entrypoint, re.MULTILINE)


def test_entrypoint_requires_all_environment_variables():
    entrypoint = _read(ENTRYPOINT)

    for name in REQUIRED_ENV:
        assert name in entrypoint, name
    # The packaged flow reads the tenant id under its historical name.
    assert "INDUHUB_DRIVER_TENANT_ID" in entrypoint
    assert "INDUHUB_DRIVER_TENANT_ID:-${INDUHUB_TENANT_ID}" in entrypoint


def test_entrypoint_applies_canonical_interval_validation():
    entrypoint = _read(ENTRYPOINT)

    assert "INDUHUB_HTTP_PULL_INTERVAL:-60" in entrypoint
    assert "is_canonical_positive_int" in entrypoint
    assert "0*|*[!0-9]*" in entrypoint
    assert "repeat" in entrypoint
    assert "flows.json" in entrypoint


def test_entrypoint_writes_protected_credentials_for_broker_node():
    entrypoint = _read(ENTRYPOINT)

    assert BROKER_NODE_ID in entrypoint
    assert EXTERNAL_BROKER_NODE_ID in entrypoint
    assert "INDUHUB_MQTT_BRIDGE_USERNAME" in entrypoint
    assert "INDUHUB_MQTT_BRIDGE_PASSWORD" in entrypoint
    assert "DRIVER_HOST_DATA_DIR:-/data" in entrypoint
    assert "flows_cred.json" in entrypoint
    assert "umask 077" in entrypoint
    assert re.search(r"chmod\s+600", entrypoint)
    assert "INDUHUB_INTERNAL_MQTT_PORT:-1883" in entrypoint
    assert "INDUHUB_INTERNAL_MQTT_CLIENT_ID:-" in entrypoint


def test_entrypoint_execs_node_red_with_settings_and_data_dir():
    entrypoint = _read(ENTRYPOINT)

    assert re.search(r"^exec\s+", entrypoint, re.MULTILINE)
    assert "--settings" in entrypoint
    assert "--userDir" in entrypoint
    assert "DRIVER_HOST_DATA_DIR:-/data" in entrypoint
    assert "settings.js" in entrypoint
    assert "DRIVER_HOST_NODE_RED_BIN" in entrypoint


def test_entrypoint_never_echoes_the_password():
    entrypoint = _read(ENTRYPOINT)

    assert "set -x" not in entrypoint
    password_lines = [
        line for line in entrypoint.splitlines() if "INDUHUB_INTERNAL_MQTT_PASSWORD" in line
    ]
    assert password_lines, "the entrypoint must consume the password variable"
    for line in password_lines:
        assert not re.search(r"\b(?:echo|printf|log)\b", line), line


def test_driver_host_artifacts_contain_no_credentials_or_private_hosts():
    for path in (DOCKERFILE, SETTINGS, ENTRYPOINT, README):
        assert _literal_offenders(_read(path)) == [], path


def test_packaged_flow_publishes_connected_and_error_health():
    flow = json.loads(FLOW_PATH.read_text(encoding="utf-8"))
    nodes = {node["id"]: node for node in flow}

    timer = nodes["0f1e2d3c4b5a6981"]
    assert timer["type"] == "inject"
    assert timer["name"] == "Health timer"
    assert timer["repeat"] == 60
    assert timer["wires"] == [["0f1e2d3c4b5a6982"]]

    connected = nodes["0f1e2d3c4b5a6982"]
    assert connected["type"] == "function"
    assert connected["name"] == "Build health from last poll"
    assert 'flow.get("lastPollStatus")' in connected["func"]
    assert 'flow.get("lastPollError")' in connected["func"]
    assert connected["wires"] == [["0f1e2d3c4b5a6983"]]

    error = nodes["0f1e2d3c4b5a6985"]
    assert error["type"] == "function"
    assert error["name"] == "Build error health"
    assert 'flow.set("lastPollStatus", "error")' in error["func"]
    assert 'flow.set("lastPollError", truncated)' in error["func"]
    assert "last_error: truncated" in error["func"]
    assert (
        'metrics: { interval: Number(env.get("INDUHUB_HTTP_PULL_INTERVAL")) || 60 }'
        in error["func"]
    )
    assert error["wires"] == [["0f1e2d3c4b5a6983"]]

    mapping = nodes["0f1e2d3c4b5a6975"]
    assert mapping["type"] == "function"
    assert mapping["outputs"] == 2
    assert mapping["wires"] == [
        ["0f1e2d3c4b5a6976"],
        ["0f1e2d3c4b5a6983"],
    ]
    assert 'flow.set("lastPollStatus", "connected")' in mapping["func"]
    assert 'flow.set("lastPollError", null)' in mapping["func"]
    assert 'throw new Error("payload is not an object")' in mapping["func"]
    assert 'throw new Error("missing device code")' in mapping["func"]
    assert 'throw new Error("payload has no mapped points")' in mapping["func"]
    assert (
        'throw new Error("poll failed with HTTP " + msg.statusCode)'
        in mapping["func"]
    )

    health_out = nodes["0f1e2d3c4b5a6983"]
    assert health_out["type"] == "mqtt out"
    assert health_out["topic"] == "iot.internal.driver-health"
    assert health_out["qos"] == "1"
    assert health_out["retain"] == "false"
    assert health_out["broker"] == "0f1e2d3c4b5a6977"

    catch = nodes["0f1e2d3c4b5a6984"]
    assert catch["type"] == "catch"
    assert catch["scope"] == ["0f1e2d3c4b5a6974", "0f1e2d3c4b5a6975"]
    assert catch["uncaught"] is False
    assert catch["wires"] == [["0f1e2d3c4b5a6985"]]

    request = nodes["0f1e2d3c4b5a6974"]
    assert request["type"] == "http request"
    assert request["senderr"] is True

    injects = [node for node in flow if node["type"] == "inject"]
    assert len(injects) == 2
    assert [node["repeat"] for node in injects] == [60, 60]
    assert [node["name"] for node in injects] == ["Poll timer", "Health timer"]


def test_packaged_flow_broker_uses_environment_placeholders():
    flow = json.loads(FLOW_PATH.read_text(encoding="utf-8"))
    broker = next(node for node in flow if node["type"] == "mqtt-broker")

    assert broker["broker"] == "${INDUHUB_INTERNAL_MQTT_BROKER}"
    assert broker["port"] == "${INDUHUB_INTERNAL_MQTT_PORT}"
    assert broker["clientid"] == "${INDUHUB_INTERNAL_MQTT_CLIENT_ID}"


def test_driver_host_chart_uses_recreate_and_disables_service_account_token():
    template = _read(DRIVER_HOST_TEMPLATE)

    assert "strategy:" in template
    assert "type: Recreate" in template
    assert "automountServiceAccountToken: false" in template
    # Node-RED needs writable /data and /tmp in this static reference host.
    assert "readOnlyRootFilesystem" not in template


def test_driver_host_chart_wires_optional_http_pull_headers():
    template = _read(DRIVER_HOST_TEMPLATE)
    values = yaml.safe_load(_read(CHART_VALUES))["driverHost"]

    assert ".Values.driverHost.httpPullHeaders" in template
    assert "INDUHUB_HTTP_PULL_HEADERS" in template
    assert values["httpPullHeaders"] == ""


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(shutil.which("node") is None, reason="node is required by the entrypoint")
@pytest.mark.skipif(os.name == "nt", reason="POSIX executable permissions are required")
def test_entrypoint_derives_default_client_id(tmp_path):
    package, host, data = _make_host_layout(tmp_path)
    stub = tmp_path / "node-red-stub"
    stub.write_text(
        "#!/bin/sh\nprintf '%s' \"$INDUHUB_INTERNAL_MQTT_CLIENT_ID\"\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = _host_env(package, host, data, DRIVER_HOST_NODE_RED_BIN=stub.as_posix())

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "induhub-driver-1-2"


def test_secret_scan_flags_env_style_literals_but_allows_placeholders():
    assert _literal_offenders("INDUHUB_INTERNAL_MQTT_PASSWORD=hunter2") == ["hunter2"]
    assert _literal_offenders('MQTT_PASSWORD = "hunter2"') == ["hunter2"]
    assert (
        _literal_offenders(
            "INDUHUB_INTERNAL_MQTT_PASSWORD=${INDUHUB_INTERNAL_MQTT_PASSWORD}"
        )
        == []
    )
    assert _literal_offenders("INDUHUB_INTERNAL_MQTT_PASSWORD=<mqtt-password>") == []
    assert _literal_offenders("INDUHUB_HTTP_PULL_URL=http://127.0.0.1:18080/x") == []


def test_readme_documents_build_env_and_c2_boundary():
    readme = _read(README)
    lowered = readme.lower()

    assert "docker build" in lowered
    assert "docker run" in lowered
    assert "flows_cred.json" in readme
    assert BROKER_NODE_ID in readme
    assert "18080" in readme
    assert "c2" in lowered
    assert "healthcheck none" in lowered
    for name in REQUIRED_ENV:
        assert name in readme, name


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
def test_entrypoint_rejects_missing_required_env():
    result = _run_entrypoint(_entrypoint_env(INDUHUB_HTTP_PULL_URL=None))
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "INDUHUB_HTTP_PULL_URL" in output


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
def test_entrypoint_rejects_non_numeric_interval_without_leaking_password():
    sentinel = "sentinel-password-do-not-print"
    result = _run_entrypoint(
        _entrypoint_env(
            INDUHUB_HTTP_PULL_INTERVAL="not-a-number",
            INDUHUB_INTERNAL_MQTT_PASSWORD=sentinel,
        )
    )
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "INDUHUB_HTTP_PULL_INTERVAL" in output
    assert sentinel not in output


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.parametrize("interval", ["0", "00", "060", "08", "-1", "1.5", " 5", "5 "])
def test_entrypoint_rejects_non_canonical_interval(tmp_path, interval):
    package, host, data = _make_host_layout(tmp_path)
    env = _host_env(package, host, data, INDUHUB_HTTP_PULL_INTERVAL=interval)

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "INDUHUB_HTTP_PULL_INTERVAL" in output
    assert not data.exists()


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.parametrize("port", ["0", "01883", "65536", "abc"])
def test_entrypoint_rejects_invalid_mqtt_port(tmp_path, port):
    package, host, data = _make_host_layout(tmp_path)
    env = _host_env(package, host, data, INDUHUB_INTERNAL_MQTT_PORT=port)

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "INDUHUB_INTERNAL_MQTT_PORT" in output
    assert not data.exists()


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint credential writer"
)
def test_entrypoint_materializes_valid_flow_and_protected_credentials(tmp_path):
    package, host, data = _make_host_layout(tmp_path)
    sentinel = 'p"a\\ss$word-9f3c'
    env = _host_env(
        package,
        host,
        data,
        INDUHUB_HTTP_PULL_INTERVAL="7",
        INDUHUB_INTERNAL_MQTT_PASSWORD=sentinel,
    )

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert sentinel not in output

    flow_text = (data / "flows.json").read_text(encoding="utf-8")
    flow = json.loads(flow_text)
    repeats = [node["repeat"] for node in flow if node.get("type") == "inject"]
    # Both the poll timer and the health timer use the configured interval;
    # the entrypoint rewrites every repeat line.
    assert repeats == [7, 7]
    assert isinstance(repeats[0], int)

    node = shutil.which("node")
    if node is not None:
        parse_script = (
            "const fs=require('fs');"
            "const flow=JSON.parse(fs.readFileSync(process.argv[1],'utf8'));"
            "const inject=flow.find((n)=>n.type==='inject');"
            "process.stdout.write(JSON.stringify({"
            "repeat:inject.repeat,kind:typeof inject.repeat}));"
        )
        parsed = subprocess.run(
            [node, "-e", parse_script, str(data / "flows.json")],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert parsed.returncode == 0, parsed.stderr
        assert json.loads(parsed.stdout) == {"repeat": 7, "kind": "number"}

    credentials = json.loads((data / "flows_cred.json").read_text(encoding="utf-8"))
    assert credentials == {BROKER_NODE_ID: {"user": "driver-user", "password": sentinel}}
    assert (data / "settings.js").read_text(encoding="utf-8") == _read(SETTINGS)

    # Windows does not expose POSIX permission bits through os.stat/chmod.
    if os.name != "nt":
        assert stat.S_IMODE((data / "flows.json").stat().st_mode) == 0o600
        assert stat.S_IMODE((data / "flows_cred.json").stat().st_mode) == 0o600


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint credential writer"
)
def test_entrypoint_writes_optional_bridge_credentials_and_unsets_them(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=BRIDGE_FLOW_PATH)
    stub = tmp_path / "node-red-stub"
    stub.write_text(
        "#!/bin/sh\n"
        'if [ -n "${INDUHUB_MQTT_BRIDGE_PASSWORD:-}" ] '
        '|| [ -n "${INDUHUB_INTERNAL_MQTT_PASSWORD:-}" ]; then\n'
        "  printf 'leaked'\n"
        "else\n"
        "  printf 'clean'\n"
        "fi\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = _host_env(
        package,
        host,
        data,
        DRIVER_HOST_NODE_RED_BIN=stub.as_posix(),
        DRIVER_HOST_PACKAGE="mqtt-bridge",
        INDUHUB_HTTP_PULL_URL=None,
        INDUHUB_MQTT_BRIDGE_BROKER="bridge.example.invalid",
        INDUHUB_MQTT_BRIDGE_TOPIC="sensors/#",
        INDUHUB_MQTT_BRIDGE_USERNAME="bridge-user",
        INDUHUB_MQTT_BRIDGE_PASSWORD="bridge-pass",
    )

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    # Both password pairs are removed from the environment before Node-RED runs.
    assert result.stdout == "clean"
    credentials = json.loads((data / "flows_cred.json").read_text(encoding="utf-8"))
    assert credentials == {
        BROKER_NODE_ID: {"user": "driver-user", "password": "driver-pass"},
        EXTERNAL_BROKER_NODE_ID: {"user": "bridge-user", "password": "bridge-pass"},
    }


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
def test_entrypoint_mqtt_bridge_uses_poll_interval_without_http_var(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=BRIDGE_FLOW_PATH)
    stub = tmp_path / "node-red-stub"
    stub.write_text("#!/bin/sh\nprintf 'ok'\n", encoding="utf-8")
    stub.chmod(0o755)
    env = _host_env(
        package,
        host,
        data,
        DRIVER_HOST_NODE_RED_BIN=stub.as_posix(),
        DRIVER_HOST_PACKAGE="mqtt-bridge",
        INDUHUB_HTTP_PULL_URL=None,
        INDUHUB_POLL_INTERVAL="15",
        INDUHUB_MQTT_BRIDGE_BROKER="bridge.example.invalid",
        INDUHUB_MQTT_BRIDGE_TOPIC="sensors/#",
    )

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    assert "interval 15s" in result.stderr
    repeats = [
        node["repeat"]
        for node in json.loads((data / "flows.json").read_text(encoding="utf-8"))
        if node.get("type") == "inject"
    ]
    assert repeats == [15]


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint credential writer"
)
@pytest.mark.parametrize(
    ("package_name", "flow_path", "extra_env"),
    [
        ("http-pull", FLOW_PATH, {}),
        (
            "modbus-tcp",
            MODBUS_FLOW_PATH,
            {
                "INDUHUB_MODBUS_HOST": "plc.example.invalid",
                "INDUHUB_MODBUS_DEVICE_CODE": "PLC-001",
            },
        ),
        (
            "opcua",
            OPCUA_FLOW_PATH,
            {
                "INDUHUB_OPCUA_ENDPOINT": "opc.tcp://opcua.example.invalid:4840",
                "INDUHUB_OPCUA_DEVICE_CODE": "OPC-001",
                "INDUHUB_OPCUA_NODE_IDS": OPCUA_NODE_IDS,
            },
        ),
    ],
)
def test_entrypoint_non_bridge_packages_ignore_stray_bridge_credentials(
    tmp_path, package_name, flow_path, extra_env
):
    package, host, data = _make_host_layout(tmp_path, flow_path=flow_path)
    overrides = {
        "DRIVER_HOST_PACKAGE": package_name,
        "INDUHUB_MQTT_BRIDGE_USERNAME": "stray-bridge-user",
        "INDUHUB_MQTT_BRIDGE_PASSWORD": "stray-bridge-pass",
    }
    if package_name != "http-pull":
        overrides["INDUHUB_HTTP_PULL_URL"] = None
    overrides.update(extra_env)
    env = _host_env(package, host, data, **overrides)

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    credentials = json.loads((data / "flows_cred.json").read_text(encoding="utf-8"))
    assert credentials == {BROKER_NODE_ID: {"user": "driver-user", "password": "driver-pass"}}


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint credential writer"
)
def test_entrypoint_mqtt_bridge_package_needs_bridge_env_not_http_url(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=BRIDGE_FLOW_PATH)
    stub = tmp_path / "node-red-stub"
    stub.write_text(
        "#!/bin/sh\n"
        "printf '%s|%s' \"$INDUHUB_MQTT_BRIDGE_PORT\" "
        "\"$INDUHUB_MQTT_BRIDGE_CLIENT_ID\"\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = _host_env(
        package,
        host,
        data,
        DRIVER_HOST_NODE_RED_BIN=stub.as_posix(),
        DRIVER_HOST_PACKAGE="mqtt-bridge",
        INDUHUB_HTTP_PULL_URL=None,
        INDUHUB_MQTT_BRIDGE_BROKER="bridge.example.invalid",
        INDUHUB_MQTT_BRIDGE_TOPIC="sensors/#",
    )

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    # The bridge port and client id defaults are exported even when unset.
    assert result.stdout == "1883|induhub-driver-1-2-mqtt"
    credentials = json.loads((data / "flows_cred.json").read_text(encoding="utf-8"))
    assert set(credentials) == {BROKER_NODE_ID}
    repeats = [
        node["repeat"]
        for node in json.loads((data / "flows.json").read_text(encoding="utf-8"))
        if node.get("type") == "inject"
    ]
    assert repeats == [60]


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.parametrize(
    "overrides",
    [
        {"INDUHUB_MQTT_BRIDGE_USERNAME": "bridge-user"},
        {"INDUHUB_MQTT_BRIDGE_PASSWORD": "sentinel-bridge-password"},
    ],
)
def test_entrypoint_mqtt_bridge_rejects_one_sided_credentials(tmp_path, overrides):
    package, host, data = _make_host_layout(tmp_path, flow_path=BRIDGE_FLOW_PATH)
    env = _host_env(
        package,
        host,
        data,
        DRIVER_HOST_PACKAGE="mqtt-bridge",
        INDUHUB_HTTP_PULL_URL=None,
        INDUHUB_MQTT_BRIDGE_BROKER="bridge.example.invalid",
        INDUHUB_MQTT_BRIDGE_TOPIC="sensors/#",
        **overrides,
    )

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert (
        "INDUHUB_MQTT_BRIDGE_USERNAME and INDUHUB_MQTT_BRIDGE_PASSWORD must be set together"
        in output
    )
    assert "sentinel-bridge-password" not in output
    assert not data.exists()


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint credential writer"
)
def test_entrypoint_http_pull_ignores_stray_bridge_env(tmp_path):
    package, host, data = _make_host_layout(tmp_path)
    env = _host_env(
        package,
        host,
        data,
        INDUHUB_MQTT_BRIDGE_USERNAME="stray-bridge-user",
    )

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    credentials = json.loads((data / "flows_cred.json").read_text(encoding="utf-8"))
    assert credentials == {BROKER_NODE_ID: {"user": "driver-user", "password": "driver-pass"}}


def _modbus_env(package: Path, host: Path, data: Path, **overrides: str | None) -> dict[str, str]:
    base = {
        "DRIVER_HOST_PACKAGE": "modbus-tcp",
        "INDUHUB_HTTP_PULL_URL": None,
        "INDUHUB_MODBUS_HOST": "plc.example.invalid",
        "INDUHUB_MODBUS_DEVICE_CODE": "PLC-001",
    }
    base.update(overrides)
    return _host_env(package, host, data, **base)


def _materialized_modbus_flow(data: Path) -> tuple[dict, dict, list[int]]:
    flow = json.loads((data / "flows.json").read_text(encoding="utf-8"))
    client = next(node for node in flow if node["id"] == MODBUS_CLIENT_NODE_ID)
    read = next(node for node in flow if node["type"] == "modbus-read")
    repeats = [node["repeat"] for node in flow if node.get("type") == "inject"]
    return client, read, repeats


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
def test_entrypoint_materializes_modbus_flow_with_numeric_substitutions(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=MODBUS_FLOW_PATH)
    env = _modbus_env(
        package,
        host,
        data,
        INDUHUB_MODBUS_PORT="15020",
        INDUHUB_MODBUS_UNIT="3",
        INDUHUB_MODBUS_START="10",
        INDUHUB_MODBUS_QUANTITY="4",
        INDUHUB_POLL_INTERVAL="15",
    )

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output

    client, read, repeats = _materialized_modbus_flow(data)
    assert client["type"] == "modbus-client"
    assert client["clienttype"] == "tcp"
    assert client["tcpHost"] == "plc.example.invalid"
    assert client["tcpPort"] == 15020
    assert isinstance(client["tcpPort"], int)
    assert client["unit_id"] == 3

    assert read["dataType"] == "HoldingRegister"
    assert read["showErrors"] is True
    assert read["unitid"] == 3
    assert read["adr"] == 10
    assert read["quantity"] == 4
    assert read["rate"] == 15
    assert isinstance(read["rate"], int)
    assert read["rateUnit"] == "s"
    assert "keepMsgProperties" not in read

    assert repeats == [15]

    flow = json.loads((data / "flows.json").read_text(encoding="utf-8"))
    catch = next(node for node in flow if node["type"] == "catch")
    assert MODBUS_CLIENT_NODE_ID not in catch["scope"]
    assert read["id"] in catch["scope"]
    assert "0f1e2d3c4b5a69c3" in catch["scope"]

    builder = next(
        node for node in flow if node.get("name") == "Build health from last poll"
    )
    mapper = next(node for node in flow if node.get("name") == "Map registers")
    for marker in (
        "firstHealthAt",
        "lastSuccessfulReadAt",
        "超过 2 个轮询周期未成功读取寄存器",
    ):
        assert marker in builder["func"]
    assert 'flow.set("lastSuccessfulReadAt", Date.now())' in mapper["func"]

    credentials = json.loads((data / "flows_cred.json").read_text(encoding="utf-8"))
    assert credentials == {
        BROKER_NODE_ID: {"user": "driver-user", "password": "driver-pass"}
    }


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
def test_entrypoint_modbus_poll_interval_falls_back_to_http_interval(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=MODBUS_FLOW_PATH)
    env = _modbus_env(
        package,
        host,
        data,
        INDUHUB_HTTP_PULL_INTERVAL="7",
    )

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    _, read, repeats = _materialized_modbus_flow(data)
    assert read["rate"] == 7
    assert repeats == [7]


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
def test_entrypoint_modbus_accepts_zero_unit_and_start(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=MODBUS_FLOW_PATH)
    env = _modbus_env(
        package,
        host,
        data,
        INDUHUB_MODBUS_UNIT="0",
        INDUHUB_MODBUS_START="0",
    )

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    client, read, _ = _materialized_modbus_flow(data)
    assert client["unit_id"] == 0
    assert read["unitid"] == 0
    assert read["adr"] == 0


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.parametrize(
    "missing", ["INDUHUB_MODBUS_HOST", "INDUHUB_MODBUS_DEVICE_CODE"]
)
def test_entrypoint_modbus_requires_endpoint_and_device_code(tmp_path, missing):
    package, host, data = _make_host_layout(tmp_path, flow_path=MODBUS_FLOW_PATH)
    env = _modbus_env(package, host, data, **{missing: None})

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert missing in output
    assert not data.exists()


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("INDUHUB_MODBUS_PORT", "0"),
        ("INDUHUB_MODBUS_PORT", "0502"),
        ("INDUHUB_MODBUS_PORT", "65536"),
        ("INDUHUB_MODBUS_PORT", "abc"),
        ("INDUHUB_MODBUS_UNIT", "01"),
        ("INDUHUB_MODBUS_UNIT", "248"),
        ("INDUHUB_MODBUS_UNIT", "-1"),
        ("INDUHUB_MODBUS_START", "010"),
        ("INDUHUB_MODBUS_START", "-1"),
        ("INDUHUB_MODBUS_START", "65536"),
        ("INDUHUB_MODBUS_QUANTITY", "0"),
        ("INDUHUB_MODBUS_QUANTITY", "02"),
        ("INDUHUB_MODBUS_QUANTITY", "126"),
        ("INDUHUB_POLL_INTERVAL", "0"),
        ("INDUHUB_POLL_INTERVAL", "1.5"),
        ("INDUHUB_MODBUS_BYTE_ORDER", "middle"),
    ],
)
def test_entrypoint_modbus_rejects_invalid_numeric_values(tmp_path, name, value):
    package, host, data = _make_host_layout(tmp_path, flow_path=MODBUS_FLOW_PATH)
    env = _modbus_env(package, host, data, **{name: value})

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert name in output
    assert not data.exists()


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
def test_entrypoint_modbus_accepts_little_byte_order_and_max_start(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=MODBUS_FLOW_PATH)
    env = _modbus_env(
        package,
        host,
        data,
        INDUHUB_MODBUS_BYTE_ORDER="little",
        INDUHUB_MODBUS_START="65535",
        INDUHUB_MODBUS_QUANTITY="1",
    )

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    _, read, _ = _materialized_modbus_flow(data)
    assert read["adr"] == 65535


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
def test_entrypoint_modbus_rejects_register_window_beyond_address_space(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=MODBUS_FLOW_PATH)
    env = _modbus_env(
        package,
        host,
        data,
        INDUHUB_MODBUS_START="65535",
        INDUHUB_MODBUS_QUANTITY="2",
    )

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "must not exceed 65536" in output
    assert not data.exists()


def test_readme_documents_modbus_build_and_package_env():
    readme = _read(README)

    assert "--build-arg DRIVER_PACKAGE=modbus-tcp" in readme
    assert "--build-arg NODE_RED_IMAGE=nodered/node-red:4.0.9-22" in readme
    assert "node-red-contrib-modbus@5.20.0" in readme
    assert "INDUHUB_MODBUS_HOST" in readme
    assert "INDUHUB_MODBUS_DEVICE_CODE" in readme
    assert "INDUHUB_POLL_INTERVAL" in readme
    assert "mock_modbus_server.py" in readme
    # Driver-only combined pytest runs need the backend config explicitly.
    assert "pytest -c backend/pyproject.toml" in readme


def _opcua_env(
    package: Path, host: Path, data: Path, **overrides: str | None
) -> dict[str, str]:
    base = {
        "DRIVER_HOST_PACKAGE": "opcua",
        "INDUHUB_HTTP_PULL_URL": None,
        "INDUHUB_OPCUA_ENDPOINT": "opc.tcp://opcua.example.invalid:4840",
        "INDUHUB_OPCUA_DEVICE_CODE": "OPC-001",
        "INDUHUB_OPCUA_NODE_IDS": OPCUA_NODE_IDS,
    }
    base.update(overrides)
    return _host_env(package, host, data, **base)


def _materialized_opcua_flow(
    data: Path,
) -> tuple[list[dict], dict, dict, list[int]]:
    flow = json.loads((data / "flows.json").read_text(encoding="utf-8"))
    endpoint = next(node for node in flow if node["id"] == OPCUA_ENDPOINT_NODE_ID)
    client = next(node for node in flow if node["id"] == OPCUA_CLIENT_NODE_ID)
    repeats = [node["repeat"] for node in flow if node.get("type") == "inject"]
    return flow, endpoint, client, repeats


def test_entrypoint_documents_opcua_package_branch():
    entrypoint = _read(ENTRYPOINT)

    assert "OPCUA_ENDPOINT_NODE_ID=0f1e2d3c4b5a6991" in entrypoint
    for name in (
        "INDUHUB_OPCUA_ENDPOINT",
        "INDUHUB_OPCUA_DEVICE_CODE",
        "INDUHUB_OPCUA_NODE_IDS",
    ):
        assert name in entrypoint, name


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
def test_entrypoint_materializes_opcua_flow_with_endpoint_and_interval(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=OPCUA_FLOW_PATH)
    env = _opcua_env(package, host, data, INDUHUB_POLL_INTERVAL="15")

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output

    flow, endpoint, client, repeats = _materialized_opcua_flow(data)
    assert endpoint["type"] == "OpcUa-Endpoint"
    assert endpoint["endpoint"] == "opc.tcp://opcua.example.invalid:4840"
    assert endpoint["secpol"] == "None"
    assert endpoint["secmode"] == "None"
    assert endpoint["none"] is True
    assert endpoint["login"] is False
    assert client["type"] == "OpcUa-Client"
    assert client["action"] == "readmultiple"
    assert client["keepsessionalive"] is True
    assert client["setstatusandtime"] is False

    # Both inject nodes (poll timer and health timer) take the interval.
    assert repeats == [15, 15]
    assert all(isinstance(value, int) for value in repeats)

    catch = next(node for node in flow if node["type"] == "catch")
    assert OPCUA_CLIENT_NODE_ID not in catch["scope"]
    assert "0f1e2d3c4b5a69d3" in catch["scope"]  # Build OPC UA request
    assert "0f1e2d3c4b5a69d4" in catch["scope"]  # Map OPC UA values

    credentials = json.loads((data / "flows_cred.json").read_text(encoding="utf-8"))
    assert credentials == {
        BROKER_NODE_ID: {"user": "driver-user", "password": "driver-pass"}
    }


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
def test_entrypoint_opcua_poll_interval_falls_back_to_http_interval(tmp_path):
    package, host, data = _make_host_layout(tmp_path, flow_path=OPCUA_FLOW_PATH)
    env = _opcua_env(package, host, data, INDUHUB_HTTP_PULL_INTERVAL="7")

    result = _run_entrypoint(env)

    assert result.returncode == 0, result.stderr
    _, _, _, repeats = _materialized_opcua_flow(data)
    assert repeats == [7, 7]


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.parametrize(
    "missing",
    [
        "INDUHUB_OPCUA_ENDPOINT",
        "INDUHUB_OPCUA_DEVICE_CODE",
        "INDUHUB_OPCUA_NODE_IDS",
    ],
)
def test_entrypoint_opcua_requires_endpoint_device_and_node_ids(tmp_path, missing):
    package, host, data = _make_host_layout(tmp_path, flow_path=OPCUA_FLOW_PATH)
    env = _opcua_env(package, host, data, **{missing: None})

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert missing in output
    assert not data.exists()


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
@pytest.mark.parametrize(
    ("node_ids", "message"),
    [
        ("not json", "not valid JSON"),
        ("[]", "non-empty JSON array"),
        ('{"point": "temperature"}', "non-empty JSON array"),
        ('[{"nodeId": "ns=3;s=X", "datatype": "Double"}]', "missing point"),
        ('[{"point": "temperature", "datatype": "Double"}]', "missing nodeId"),
        ('[{"point": "temperature", "nodeId": "ns=3;s=X"}]', "missing datatype"),
        ("[23]", "must be an object"),
        (
            '[{"point": "temperature", "nodeId": "a", "datatype": "Double"},'
            '{"point": "temperature", "nodeId": "b", "datatype": "Double"}]',
            "duplicate OPC UA point",
        ),
    ],
)
def test_entrypoint_opcua_rejects_invalid_node_ids(tmp_path, node_ids, message):
    package, host, data = _make_host_layout(tmp_path, flow_path=OPCUA_FLOW_PATH)
    env = _opcua_env(package, host, data, INDUHUB_OPCUA_NODE_IDS=node_ids)

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert message in output


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.parametrize(
    "endpoint",
    [
        "",
        "http://opcua.example.invalid:4840",
        "opc.tcp://",
        "opc.tcp://:4840",
        "opc.tcp:///objects",
        "opc.tcp://   ",
        "opc.tcp://\thost:4840",
        "opcua.example.invalid:4840",
    ],
)
def test_entrypoint_opcua_rejects_invalid_endpoint(tmp_path, endpoint):
    package, host, data = _make_host_layout(tmp_path, flow_path=OPCUA_FLOW_PATH)
    env = _opcua_env(package, host, data, INDUHUB_OPCUA_ENDPOINT=endpoint)

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0, endpoint
    assert "INDUHUB_OPCUA_ENDPOINT" in output, endpoint
    assert not data.exists(), endpoint


@pytest.mark.skipif(shutil.which("sh") is None, reason="POSIX sh is not available")
@pytest.mark.skipif(
    shutil.which("node") is None, reason="node is required by the entrypoint flow writer"
)
@pytest.mark.parametrize(
    "node_ids",
    [
        # Missing a configured point (humidity).
        [{"point": "temperature", "nodeId": "ns=3;s=Temperature", "datatype": "Double"}],
        # Extra point not known to the compiled mapping.
        [
            {"point": "temperature", "nodeId": "ns=3;s=Temperature", "datatype": "Double"},
            {"point": "humidity", "nodeId": "ns=3;s=Humidity", "datatype": "Double"},
            {"point": "pressure", "nodeId": "ns=3;s=Pressure", "datatype": "Double"},
        ],
        # Renamed point.
        [
            {"point": "temp", "nodeId": "ns=3;s=Temperature", "datatype": "Double"},
            {"point": "humidity", "nodeId": "ns=3;s=Humidity", "datatype": "Double"},
        ],
    ],
)
def test_entrypoint_opcua_rejects_node_points_not_in_compiled_mapping(tmp_path, node_ids):
    package, host, data = _make_host_layout(tmp_path, flow_path=OPCUA_FLOW_PATH)
    env = _opcua_env(package, host, data, INDUHUB_OPCUA_NODE_IDS=json.dumps(node_ids))

    result = _run_entrypoint(env)
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "must match the compiled mapping" in output


def test_readme_documents_opcua_build_and_package_env():
    readme = _read(README)

    assert "--build-arg DRIVER_PACKAGE=opcua" in readme
    assert "--build-arg NODE_RED_IMAGE=nodered/node-red:4.0.9-22" in readme
    assert "node-red-contrib-opcua@0.2.355" in readme
    assert "INDUHUB_OPCUA_ENDPOINT" in readme
    assert "INDUHUB_OPCUA_DEVICE_CODE" in readme
    assert "INDUHUB_OPCUA_NODE_IDS" in readme
    assert "INDUHUB_POLL_INTERVAL" in readme
    assert "drivers/opcua/README.md" in readme


def test_entrypoint_passes_shellcheck_when_available():
    shellcheck = shutil.which("shellcheck")
    if shellcheck is None:
        pytest.skip("shellcheck is not installed")

    result = subprocess.run(
        [shellcheck, "-s", "sh", str(ENTRYPOINT)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_driver_host_chart_template_is_guarded_by_enabled_flag():
    template = _read(DRIVER_HOST_TEMPLATE)

    assert "{{- if .Values.driverHost.enabled }}" in template
    assert template.rstrip().endswith("{{- end }}")
    assert "kind: Deployment" in template
    assert "name: induhub-driver-host" in template
    assert "replicas: 1" in template
    assert ".Values.driverHost.image" in template


def test_driver_host_chart_adds_no_service_ingress_or_host_ports():
    template = _read(DRIVER_HOST_TEMPLATE)

    assert "kind: Service" not in template
    assert "kind: Ingress" not in template
    assert "containerPort" not in template
    assert "hostPort" not in template
    assert not re.search(r"^\s*ports\s*:", template, re.MULTILINE)


def test_driver_host_chart_runs_non_root_without_capabilities():
    template = _read(DRIVER_HOST_TEMPLATE)

    for expected in (
        "runAsNonRoot: true",
        "runAsUser: 1000",
        "fsGroup: 1000",
        "allowPrivilegeEscalation: false",
        "drop:",
        "- ALL",
    ):
        assert expected in template, expected


def test_driver_host_chart_requests_and_limits_resources():
    template = _read(DRIVER_HOST_TEMPLATE)
    resources = yaml.safe_load(_read(CHART_VALUES))["driverHost"]["resources"]

    assert ".Values.driverHost.resources" in template
    assert "resources:" in template
    assert resources["requests"]
    assert resources["limits"]


def test_driver_host_chart_mounts_data_as_empty_dir():
    template = _read(DRIVER_HOST_TEMPLATE)

    assert re.search(r"mountPath:\s*/data\b", template)
    assert "emptyDir: {}" in template


def test_driver_host_chart_wires_environment_and_secret():
    template = _read(DRIVER_HOST_TEMPLATE)

    for name in (
        "INDUHUB_TENANT_ID",
        "INDUHUB_DRIVER_INSTANCE_ID",
        "INDUHUB_HTTP_PULL_URL",
        "INDUHUB_HTTP_PULL_INTERVAL",
        "INDUHUB_INTERNAL_MQTT_BROKER",
        "INDUHUB_INTERNAL_MQTT_PORT",
        "INDUHUB_INTERNAL_MQTT_CLIENT_ID",
        "INDUHUB_INTERNAL_MQTT_USERNAME",
        "INDUHUB_INTERNAL_MQTT_PASSWORD",
    ):
        assert name in template, name

    for ref in (
        ".Values.driverHost.tenantId",
        ".Values.driverHost.instanceId",
        ".Values.driverHost.httpPullUrl",
        ".Values.driverHost.interval",
        ".Values.driverHost.mqttBroker",
        ".Values.driverHost.mqttPort",
    ):
        assert ref in template, ref

    # The username mirrors the API/worker platform account; the password comes
    # from the shared Secret and never from values.
    assert re.search(
        r"name: INDUHUB_INTERNAL_MQTT_USERNAME\s*\n\s*value: induhub-platform",
        template,
    )
    assert re.search(
        r"name: INDUHUB_INTERNAL_MQTT_PASSWORD\s*\n\s*valueFrom:\s*\n\s*secretKeyRef:\s*\n"
        r"\s*name: induhub-secrets\s*\n\s*key: mqtt-password",
        template,
    )


def test_driver_host_chart_client_id_is_per_instance_or_omitted():
    template = _read(DRIVER_HOST_TEMPLATE)

    # A fixed client id would make multiple hosts on one broker disconnect
    # each other; either derive it per instance or omit it for the entrypoint.
    assert 'default "induhub-driver-host"' not in template
    assert "value: induhub-driver-host" not in template
    per_instance = re.search(
        r'\.Values\.driverHost\.mqttClientId\s*\|\s*default\s*'
        r'\(printf\s+"induhub-(?:driver|collector)-%v',
        template,
    )
    omitted = re.search(
        r"\{\{-\s*with\s+\.Values\.driverHost\.mqttClientId\s*\}\}.*?"
        r"INDUHUB_INTERNAL_MQTT_CLIENT_ID.*?\{\{-\s*end\s*\}\}",
        template,
        re.DOTALL,
    )
    assert per_instance or omitted


def test_driver_host_chart_requires_identity_values_when_enabled():
    template = _read(DRIVER_HOST_TEMPLATE)

    for key in ("tenantId", "instanceId"):
        assert re.search(
            rf'required\s+"driverHost\.{key} is required"\s+'
            rf"\.Values\.driverHost\.{key}",
            template,
        ), key

    # httpPullUrl is required only for the default http-pull package and must
    # sit inside the package guard, so protocol packages render without it.
    guard = re.search(
        r'\{\{-\s*if\s+eq\s+\(default\s+"http-pull"\s+'
        r"\.Values\.driverHost\.package\)\s+\"http-pull\"\s*\}\}"
        r".*?"
        r'required\s+"driverHost\.httpPullUrl is required for the http-pull package"\s+'
        r"\.Values\.driverHost\.httpPullUrl"
        r".*?\{\{-\s*end\s*\}\}",
        template,
        re.DOTALL,
    )
    assert guard, "httpPullUrl requirement must be inside the http-pull package guard"


def test_driver_host_chart_uses_restricted_seccomp_profile():
    template = _read(DRIVER_HOST_TEMPLATE)

    assert "seccompProfile:" in template
    assert "type: RuntimeDefault" in template


def test_driver_host_chart_passes_through_optional_scheduling():
    template = _read(DRIVER_HOST_TEMPLATE)
    values = yaml.safe_load(_read(CHART_VALUES))["driverHost"]

    assert ".Values.driverHost.nodeSelector" in template
    assert ".Values.driverHost.tolerations" in template
    assert values["nodeSelector"] == {}
    assert values["tolerations"] == []


def test_driver_host_chart_values_defaults_are_secret_free():
    values = yaml.safe_load(_read(CHART_VALUES))
    driver = values["driverHost"]

    assert driver["enabled"] is False
    assert driver["image"]
    assert driver["mqttBroker"] == "induhub-mosquitto"
    assert driver["mqttPort"] == 1883
    assert isinstance(driver["interval"], int) and driver["interval"] > 0
    assert driver["resources"]["requests"]
    assert driver["resources"]["limits"]
    assert "password" not in {key.lower() for key in driver}

    for path in (DRIVER_HOST_TEMPLATE, CHART_VALUES):
        assert _literal_offenders(_read(path)) == [], path


HELM = shutil.which("helm")


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_renders_driver_host_when_enabled():
    result = subprocess.run(
        [
            HELM,
            "template",
            "induhub",
            str(CHART_DIR),
            "--set",
            "driverHost.enabled=true",
            "--set",
            "driverHost.tenantId=1",
            "--set",
            "driverHost.instanceId=2",
            "--set",
            "driverHost.httpPullUrl=http://driver-host-mock:18080/measurements",
            "--set",
            "driverHost.image=registry.example.com/induhub/driver-host:test",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    driver_manifests = [
        document for document in result.stdout.split("\n---\n") if "induhub-driver-host" in document
    ]
    assert len(driver_manifests) == 1
    manifest_text = driver_manifests[0]
    deployment = yaml.safe_load(manifest_text)
    assert deployment["kind"] == "Deployment"
    assert deployment["spec"]["strategy"]["type"] == "Recreate"
    pod_spec = deployment["spec"]["template"]["spec"]
    assert pod_spec["automountServiceAccountToken"] is False
    container = pod_spec["containers"][0]
    env = {item["name"]: item for item in container["env"]}
    assert env["INDUHUB_INTERNAL_MQTT_CLIENT_ID"]["value"] == "induhub-driver-1-2"
    secret_ref = env["INDUHUB_INTERNAL_MQTT_PASSWORD"]["valueFrom"]["secretKeyRef"]
    assert secret_ref == {"name": "induhub-secrets", "key": "mqtt-password"}
    assert "INDUHUB_HTTP_PULL_HEADERS" not in env
    assert "ports" not in container
    assert "containerPort" not in manifest_text
    assert "hostPort" not in manifest_text
    assert "kind: Service" not in manifest_text
    assert "kind: Ingress" not in manifest_text


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_renders_protocol_package_without_http_url():
    result = subprocess.run(
        [
            HELM,
            "template",
            "induhub",
            str(CHART_DIR),
            "--set",
            "driverHost.enabled=true",
            "--set",
            "driverHost.package=modbus-tcp",
            "--set",
            "driverHost.tenantId=1",
            "--set",
            "driverHost.instanceId=2",
            "--set",
            "driverHost.pollInterval=30",
            "--set",
            "driverHost.extraEnv[0].name=INDUHUB_MODBUS_HOST",
            "--set",
            "driverHost.extraEnv[0].value=plc.example.com",
            "--set",
            "driverHost.extraEnv[1].name=INDUHUB_MODBUS_DEVICE_CODE",
            "--set",
            "driverHost.extraEnv[1].value=DEV-001",
            "--set",
            "driverHost.image=registry.example.com/induhub/driver-host:modbus",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    deployment = yaml.safe_load(
        next(
            document
            for document in result.stdout.split("\n---\n")
            if "induhub-driver-host" in document
        )
    )
    env = {
        item["name"]: item
        for item in deployment["spec"]["template"]["spec"]["containers"][0]["env"]
    }
    assert "INDUHUB_HTTP_PULL_URL" not in env
    assert "INDUHUB_HTTP_PULL_INTERVAL" not in env
    assert env["INDUHUB_POLL_INTERVAL"]["value"] == "30"
    assert env["INDUHUB_MODBUS_HOST"]["value"] == "plc.example.com"
    assert env["INDUHUB_MODBUS_DEVICE_CODE"]["value"] == "DEV-001"
    assert env["INDUHUB_INTERNAL_MQTT_CLIENT_ID"]["value"] == "induhub-driver-1-2"


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_omits_driver_host_by_default():
    result = subprocess.run(
        [HELM, "template", "induhub", str(CHART_DIR)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "induhub-driver-host" not in result.stdout


MOCK_SCRIPT = REPO_ROOT / "scripts" / "mock_http_pull.py"


def _load_mock_module():
    spec = importlib.util.spec_from_file_location("mock_http_pull", MOCK_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_mock_http_pull_serves_json_contract_and_rejects_post():
    mock = _load_mock_module()
    server = mock.build_server("127.0.0.1", 0)
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Bypass any proxy configured in the environment; the mock is loopback-only.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f"http://{host}:{port}/measurements"
    started = datetime.now(UTC)
    try:
        with opener.open(url, timeout=5) as response:
            assert response.status == 200
            assert response.headers["Content-Type"] == "application/json"
            body = json.loads(response.read().decode("utf-8"))

        with opener.open(url, timeout=5) as response:
            second = json.loads(response.read().decode("utf-8"))

        assert set(body) == {"deviceId", "timestamp", "temperature", "humidity"}
        assert body["deviceId"] == "DEV-001"
        assert body["temperature"] == 23.5
        assert body["humidity"] == 45

        timestamp = datetime.fromisoformat(body["timestamp"].replace("Z", "+00:00"))
        assert timestamp.utcoffset() == timedelta(0)
        assert started - timedelta(seconds=5) <= timestamp <= datetime.now(UTC)
        second_timestamp = datetime.fromisoformat(
            second["timestamp"].replace("Z", "+00:00")
        )
        assert second_timestamp >= timestamp

        request = urllib.request.Request(url, data=b"{}", method="POST")
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            opener.open(request, timeout=5)
        excinfo.value.close()
        assert excinfo.value.code == 405
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert not thread.is_alive()


def test_mock_http_pull_cli_defaults_to_loopback_18080():
    source = _read(MOCK_SCRIPT)

    assert 'default="127.0.0.1"' in source
    assert "default=18080" in source

