"""Opt-in Mosquitto mTLS chart contract tests (P2-2a Task 3).

Static checks always run. The render checks require ``helm`` on PATH and are
skipped otherwise; they never contain real key material, only assertions on
generated manifests.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CHART_DIR = REPO_ROOT / "charts" / "induhub"
TEMPLATES = CHART_DIR / "templates"
CONFIG_TEMPLATE = TEMPLATES / "mosquitto-config.yaml"
DEPLOYMENT_TEMPLATE = TEMPLATES / "mosquitto-deployment.yaml"
SERVICES_TEMPLATE = TEMPLATES / "services.yaml"
NETWORK_POLICY_TEMPLATE = TEMPLATES / "mosquitto-networkpolicy.yaml"
VALUES = CHART_DIR / "values.yaml"
EXAMPLE_VALUES = REPO_ROOT / "deploy" / "values" / "example.yaml"
RUNBOOK = REPO_ROOT / "docs" / "runbooks" / "p2a-x509-mtls.md"

HELM = shutil.which("helm")
MTLS_PORT = 8883
PASSWORD_PORT = 1883
PLATFORM_APPS = {
    "induhub-api",
    "induhub-worker",
    "induhub-mqtt-worker",
    "induhub-driver-host",
}
SECRET_MARKERS = ("BEGIN CERTIFICATE", "BEGIN PRIVATE KEY", "BEGIN EC PRIVATE KEY")


def _read(path: Path) -> str:
    assert path.is_file(), f"missing required file: {path}"
    return path.read_text(encoding="utf-8")


def _render(*extra: str) -> tuple[str, list[dict]]:
    assert HELM is not None
    result = subprocess.run(
        [HELM, "template", "induhub", str(CHART_DIR), *extra],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    documents = [doc for doc in yaml.safe_load_all(result.stdout) if isinstance(doc, dict)]
    return result.stdout, documents


def _find(documents: list[dict], kind: str, name: str) -> dict:
    matches = [
        doc
        for doc in documents
        if doc.get("kind") == kind and doc.get("metadata", {}).get("name") == name
    ]
    assert len(matches) == 1, f"expected one {kind}/{name}, got {len(matches)}"
    return matches[0]


def _mosquitto_config(documents: list[dict]) -> str:
    return _find(documents, "ConfigMap", "induhub-mosquitto-config")["data"]["mosquitto.conf"]


def _mosquitto_container(documents: list[dict]) -> dict:
    deployment = _find(documents, "Deployment", "induhub-mosquitto")
    containers = deployment["spec"]["template"]["spec"]["containers"]
    return next(container for container in containers if container["name"] == "mosquitto")


def _config_lines(config: str) -> list[str]:
    return [line.strip() for line in config.splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# Static template / values checks (no helm required)
# ---------------------------------------------------------------------------


def test_values_default_is_disabled_and_matches_example():
    values = yaml.safe_load(_read(VALUES))["mtls"]
    example = yaml.safe_load(_read(EXAMPLE_VALUES))["mtls"]

    assert values == example
    assert values["enabled"] is False
    assert values["secretName"] == "induhub-mtls"
    assert values["caKey"] == "ca.crt"
    assert values["certKey"] == "server.crt"
    assert values["keyKey"] == "server.key"
    assert values["port"] == MTLS_PORT
    assert values["serviceType"] == "ClusterIP"
    assert values["networkPolicy"]["enabled"] is True


def test_config_template_keeps_password_listener_and_guards_tls_block():
    template = _read(CONFIG_TEMPLATE)

    assert "listener 1883" in template
    for option in (
        "allow_anonymous false",
        "auth_plugin /mosquitto/auth-plug.so",
        "auth_opt_backends http",
        "auth_opt_http_host induhub-api",
        "auth_opt_http_port 8000",
    ):
        assert option in template, option

    assert "{{- if .Values.mtls.enabled }}" in template
    for option in (
        "listener {{ .Values.mtls.port }}",
        "cafile /mosquitto/certs/{{ .Values.mtls.caKey }}",
        "certfile /mosquitto/certs/{{ .Values.mtls.certKey }}",
        "keyfile /mosquitto/certs/{{ .Values.mtls.keyKey }}",
        "require_certificate true",
        "use_identity_as_username true",
        "tls_version tlsv1.2",
    ):
        assert option in template, option

    # The auth plugin must apply to both listeners; the TLS block may not
    # switch Mosquitto to per-listener settings.
    assert "per_listener_settings must stay false" in template
    assert "mtls.enabled requires x509.enabled" in template


def test_templates_embed_no_certificate_or_private_key_material():
    for path in (
        CONFIG_TEMPLATE,
        DEPLOYMENT_TEMPLATE,
        SERVICES_TEMPLATE,
        NETWORK_POLICY_TEMPLATE,
        VALUES,
        EXAMPLE_VALUES,
    ):
        text = _read(path)
        for marker in SECRET_MARKERS:
            assert marker not in text, path


def test_deployment_template_mounts_secret_read_only_when_enabled():
    template = _read(DEPLOYMENT_TEMPLATE)

    assert "containerPort: 1883" in template
    assert "{{- if .Values.mtls.enabled }}" in template
    assert "containerPort: {{ .Values.mtls.port }}" in template
    assert "mountPath: /mosquitto/certs" in template
    assert "secretName: {{ .Values.mtls.secretName }}" in template
    assert "readOnly: true" in template
    # The existing config mount and the 1883 readiness probe must survive.
    assert "mountPath: /mosquitto/config" in template
    # Secret files are group-readable and the broker is non-root; the pod
    # must supply a compatible fsGroup.
    assert "defaultMode: 0440" in template
    assert "fsGroup" in template
    # Readiness keeps checking the password listener in every mode.
    assert "readinessProbe:" in template
    assert "livenessProbe:" in template


def test_services_keep_1883_internal_and_add_conditional_mtls_service():
    template = _read(SERVICES_TEMPLATE)

    password_service = template.split("name: induhub-mosquitto\n", 1)[1].split(
        "{{- if .Values.mtls.enabled }}", 1
    )[0]
    assert "port: 1883" in password_service
    assert "targetPort: 1883" in password_service
    assert "type:" not in password_service

    assert "name: induhub-mosquitto-mtls" in template
    assert "type: {{ .Values.mtls.serviceType }}" in template
    assert "port: {{ .Values.mtls.port }}" in template
    # The mTLS Service never carries the password port.
    mtls_service = template.split("name: induhub-mosquitto-mtls", 1)[1]
    assert "1883" not in mtls_service


def test_network_policy_template_guards_and_scopes_both_listeners():
    template = _read(NETWORK_POLICY_TEMPLATE)

    assert "{{- if and .Values.mtls.enabled .Values.mtls.networkPolicy.enabled }}" in template
    assert "policyTypes:" in template
    assert "- Ingress" in template
    assert "app: induhub-mosquitto" in template
    for app in PLATFORM_APPS:
        assert f"app: {app}" in template, app
    assert "port: 1883" in template
    assert "port: {{ .Values.mtls.port }}" in template
    # Only the password rule has a `from` clause; the mTLS rule is open to all.
    assert template.count("from:") == 1
    assert "- ports:\n        - protocol: TCP\n          port: {{ .Values.mtls.port }}" in template


# ---------------------------------------------------------------------------
# Helm-gated render checks
# ---------------------------------------------------------------------------


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_lint_succeeds_with_mtls_disabled_and_enabled():
    for extra in (
        (),
        ("--set", "mtls.enabled=true", "--set", "x509.enabled=true"),
    ):
        result = subprocess.run(
            [HELM, "lint", str(CHART_DIR), *extra],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_disabled_renders_no_mtls_surface():
    text, documents = _render()

    assert str(MTLS_PORT) not in text
    assert "NetworkPolicy" not in text
    assert "/mosquitto/certs" not in text

    lines = _config_lines(_mosquitto_config(documents))
    assert lines.count("listener 1883") == 1
    assert not any(line.startswith("listener 8883") for line in lines)

    container = _mosquitto_container(documents)
    assert [port["containerPort"] for port in container["ports"]] == [PASSWORD_PORT]
    assert all(mount["mountPath"] != "/mosquitto/certs" for mount in container["volumeMounts"])
    volumes = _find(documents, "Deployment", "induhub-mosquitto")["spec"]["template"]["spec"][
        "volumes"
    ]
    assert [volume["name"] for volume in volumes] == ["config"]

    service = _find(documents, "Service", "induhub-mosquitto")
    assert service.get("type", "ClusterIP") == "ClusterIP"
    assert [port["port"] for port in service["spec"]["ports"]] == [PASSWORD_PORT]
    assert not any(
        doc.get("kind") == "Service"
        and doc.get("metadata", {}).get("name") == "induhub-mosquitto-mtls"
        for doc in documents
    )


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_enabled_renders_listener_mount_and_service():
    text, documents = _render(
        "--set",
        "mtls.enabled=true",
        "--set",
        "x509.enabled=true",
        "--set",
        "mtls.serviceType=LoadBalancer",
    )

    lines = _config_lines(_mosquitto_config(documents))
    for expected in (
        "listener 1883",
        f"listener {MTLS_PORT}",
        "cafile /mosquitto/certs/ca.crt",
        "certfile /mosquitto/certs/server.crt",
        "keyfile /mosquitto/certs/server.key",
        "require_certificate true",
        "use_identity_as_username true",
        "tls_version tlsv1.2",
    ):
        assert expected in lines, expected

    container = _mosquitto_container(documents)
    assert {port["containerPort"] for port in container["ports"]} == {
        PASSWORD_PORT,
        MTLS_PORT,
    }
    cert_mount = next(
        mount for mount in container["volumeMounts"] if mount["mountPath"] == "/mosquitto/certs"
    )
    assert cert_mount["readOnly"] is True
    assert cert_mount["name"] == "mtls-certs"

    pod_spec = _find(documents, "Deployment", "induhub-mosquitto")["spec"]["template"]["spec"]
    cert_volume = next(volume for volume in pod_spec["volumes"] if volume["name"] == "mtls-certs")
    assert cert_volume["secret"]["secretName"] == "induhub-mtls"
    assert cert_volume["secret"]["defaultMode"] == 0o440
    # The 1883 readiness check survives mTLS; 8883 is only additional.
    assert container["readinessProbe"]["tcpSocket"]["port"] == PASSWORD_PORT
    assert container["livenessProbe"]["tcpSocket"]["port"] == MTLS_PORT
    assert any(
        line.startswith("# per_listener_settings must stay false")
        for line in lines
    )

    service = _find(documents, "Service", "induhub-mosquitto-mtls")
    assert service["spec"]["type"] == "LoadBalancer"
    assert service["spec"]["selector"] == {"app": "induhub-mosquitto"}
    assert service["spec"]["ports"] == [
        {"name": "mqtts", "port": MTLS_PORT, "targetPort": MTLS_PORT}
    ]

    for marker in SECRET_MARKERS:
        assert marker not in text


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_enabled_keeps_password_service_cluster_internal():
    _, documents = _render(
        "--set",
        "mtls.enabled=true",
        "--set",
        "x509.enabled=true",
        "--set",
        "mtls.serviceType=LoadBalancer",
    )

    service = _find(documents, "Service", "induhub-mosquitto")
    assert service.get("type", "ClusterIP") == "ClusterIP"
    assert service["spec"]["ports"] == [
        {"name": "mqtt", "port": PASSWORD_PORT, "targetPort": PASSWORD_PORT}
    ]


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_enabled_scopes_network_policy():
    _, documents = _render(
        "--set",
        "mtls.enabled=true",
        "--set",
        "x509.enabled=true",
    )

    policy = _find(documents, "NetworkPolicy", "induhub-mosquitto")
    assert policy["spec"]["podSelector"] == {"matchLabels": {"app": "induhub-mosquitto"}}
    assert policy["spec"]["policyTypes"] == ["Ingress"]

    password_rule, mtls_rule = policy["spec"]["ingress"]
    allowed = {peer["podSelector"]["matchLabels"]["app"] for peer in password_rule["from"]}
    assert allowed == PLATFORM_APPS
    assert password_rule["ports"] == [{"protocol": "TCP", "port": PASSWORD_PORT}]

    # No `from` means every source may reach the mTLS port; the broker still
    # verifies the client certificate.
    assert "from" not in mtls_rule
    assert mtls_rule["ports"] == [{"protocol": "TCP", "port": MTLS_PORT}]
    # No egress restriction: the broker must keep reaching the auth API.
    assert "egress" not in policy["spec"]


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_template_network_policy_can_be_disabled():
    _, documents = _render(
        "--set",
        "mtls.enabled=true",
        "--set",
        "x509.enabled=true",
        "--set",
        "mtls.networkPolicy.enabled=false",
    )

    assert not any(doc.get("kind") == "NetworkPolicy" for doc in documents)
    # The TLS listener still renders; only the policy is optional.
    assert f"listener {MTLS_PORT}" in _config_lines(_mosquitto_config(documents))


def test_runbook_documents_boundary_and_operations():
    text = _read(RUNBOOK)
    lowered = text.lower()

    for expected in (
        "1883",
        "8883",
        "Secret",
        "吊销",
        "轮换",
        "指纹",
        "审计",
        "回滚",
        "NetworkPolicy",
        "集群内",
        "fsGroup",
        "0440",
    ):
        assert expected in text, expected

    # The exposure rule must be explicit in both directions.
    assert "即使" in text
    assert "不得" in text
    assert "mtls" in lowered
    for marker in SECRET_MARKERS:
        assert marker not in text


def test_x509_values_defaults_match_example():
    values = yaml.safe_load(_read(VALUES))["x509"]
    example = yaml.safe_load(_read(EXAMPLE_VALUES))["x509"]
    assert values == example
    assert values["enabled"] is False
    assert values["defaultDays"] == 365
    assert values["passwordKey"] == ""


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_wires_api_ca_files_when_x509_enabled():
    _, documents = _render(
        "--set",
        "x509.enabled=true",
        "--set",
        "x509.secretName=example-ca",
        "--set",
        "x509.passwordKey=ca-password",
        "--set",
        "x509.defaultDays=30",
    )
    deployment = _find(documents, "Deployment", "induhub-api")
    pod_spec = deployment["spec"]["template"]["spec"]
    container = pod_spec["containers"][0]
    env = {item["name"]: item for item in container["env"]}

    assert env["INDUHUB_CA_CERT_FILE"]["value"] == "/etc/induhub/x509/ca.crt"
    assert env["INDUHUB_CA_KEY_FILE"]["value"] == "/etc/induhub/x509/ca.key"
    assert env["INDUHUB_CERT_DEFAULT_DAYS"]["value"] == "30"
    assert env["INDUHUB_CA_KEY_PASSWORD"]["valueFrom"]["secretKeyRef"] == {
        "name": "example-ca",
        "key": "ca-password",
    }
    mount = next(
        item for item in container["volumeMounts"] if item["name"] == "x509-ca"
    )
    assert mount["mountPath"] == "/etc/induhub/x509"
    assert mount["readOnly"] is True
    volume = next(item for item in pod_spec["volumes"] if item["name"] == "x509-ca")
    assert volume["secret"] == {"secretName": "example-ca", "defaultMode": 0o440}


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_omits_api_ca_wiring_when_x509_disabled():
    _, documents = _render()
    deployment = _find(documents, "Deployment", "induhub-api")
    pod_spec = deployment["spec"]["template"]["spec"]
    container = pod_spec["containers"][0]
    env = {item["name"] for item in container["env"]}

    assert "INDUHUB_CA_CERT_FILE" not in env
    assert "INDUHUB_CA_KEY_FILE" not in env
    assert "volumes" not in pod_spec
    assert "volumeMounts" not in container


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_rejects_mtls_without_x509():
    result = subprocess.run(
        [
            HELM,
            "template",
            "induhub",
            str(CHART_DIR),
            "--set",
            "mtls.enabled=true",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode != 0
    assert "mtls.enabled requires x509.enabled" in result.stderr


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_helm_rejects_mtls_port_colliding_with_password_listener():
    result = subprocess.run(
        [
            HELM,
            "template",
            "induhub",
            str(CHART_DIR),
            "--set",
            "mtls.enabled=true",
            "--set",
            "x509.enabled=true",
            "--set",
            "mtls.port=1883",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode != 0
    assert "mtls.port must differ from 1883" in result.stderr
