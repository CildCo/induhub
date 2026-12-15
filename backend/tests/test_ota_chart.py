"""OTA chart wiring tests (P2-2b).

Static checks always run; render checks require helm on PATH.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CHART_DIR = REPO_ROOT / "charts" / "induhub"
VALUES = CHART_DIR / "values.yaml"
EXAMPLE_VALUES = REPO_ROOT / "deploy" / "values" / "example.yaml"
HELM = shutil.which("helm")


def _read(path: Path) -> str:
    assert path.is_file(), f"missing required file: {path}"
    return path.read_text(encoding="utf-8")


def _render(*extra: str) -> list[dict]:
    assert HELM is not None
    result = subprocess.run(
        [HELM, "template", "induhub", str(CHART_DIR), *extra],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return [doc for doc in yaml.safe_load_all(result.stdout) if isinstance(doc, dict)]


def _find(documents: list[dict], kind: str, name: str) -> dict:
    matches = [
        doc
        for doc in documents
        if doc.get("kind") == kind and doc.get("metadata", {}).get("name") == name
    ]
    assert len(matches) == 1, f"expected one {kind}/{name}, got {len(matches)}"
    return matches[0]


def test_ota_values_defaults_match_example():
    values = yaml.safe_load(_read(VALUES))["ota"]
    example = yaml.safe_load(_read(EXAMPLE_VALUES))["ota"]
    assert values == example
    assert values["enabled"] is False
    assert values["maxBytes"] == 536870912


def test_api_deployment_templates_the_ota_enabled_switch():
    template = _read(CHART_DIR / "templates" / "api-deployment.yaml")
    assert "INDUHUB_OTA_ENABLED" in template
    assert ".Values.ota.enabled" in template


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_ota_disabled_renders_no_storage():
    documents = _render()
    assert not any(
        doc.get("kind") == "PersistentVolumeClaim"
        and doc.get("metadata", {}).get("name") == "induhub-ota-storage"
        for doc in documents
    )
    deployment = _find(documents, "Deployment", "induhub-api")
    pod_spec = deployment["spec"]["template"]["spec"]
    container = pod_spec["containers"][0]
    env = {item["name"]: item for item in container["env"]}
    assert env["INDUHUB_OTA_ENABLED"]["value"] == "false"
    assert "INDUHUB_OTA_STORAGE_DIR" not in env
    assert "INDUHUB_OTA_SIGNING_KEY_FILE" not in env
    assert "volumes" not in pod_spec
    assert "volumeMounts" not in container


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_ota_enabled_wires_pvc_and_signing_secret():
    documents = _render(
        "--set",
        "ota.enabled=true",
        "--set",
        "ota.storageSize=5Gi",
        "--set",
        "ota.storageClass=example-sc",
        "--set",
        "x509.enabled=true",
    )
    pvc = _find(documents, "PersistentVolumeClaim", "induhub-ota-storage")
    assert pvc["spec"]["accessModes"] == ["ReadWriteOnce"]
    assert pvc["spec"]["resources"]["requests"]["storage"] == "5Gi"
    assert pvc["spec"]["storageClassName"] == "example-sc"

    deployment = _find(documents, "Deployment", "induhub-api")
    pod_spec = deployment["spec"]["template"]["spec"]
    container = pod_spec["containers"][0]
    env = {item["name"]: item for item in container["env"]}
    assert env["INDUHUB_OTA_ENABLED"]["value"] == "true"
    assert env["INDUHUB_OTA_STORAGE_DIR"]["value"] == "/var/lib/induhub/ota"
    assert (
        env["INDUHUB_OTA_SIGNING_KEY_FILE"]["value"]
        == "/etc/induhub/ota/signing.key"
    )
    assert env["INDUHUB_OTA_MAX_BYTES"]["value"] == "536870912"

    mounts = {item["name"]: item for item in container["volumeMounts"]}
    assert mounts["ota-data"]["mountPath"] == "/var/lib/induhub/ota"
    assert mounts["ota-signing"]["mountPath"] == "/etc/induhub/ota"
    assert mounts["ota-signing"]["readOnly"] is True
    assert mounts["x509-ca"]["mountPath"] == "/etc/induhub/x509"

    volumes = {item["name"]: item for item in pod_spec["volumes"]}
    assert volumes["ota-data"]["persistentVolumeClaim"]["claimName"] == (
        "induhub-ota-storage"
    )
    assert volumes["ota-signing"]["secret"] == {
        "secretName": "induhub-ota",
        "defaultMode": 0o440,
    }
