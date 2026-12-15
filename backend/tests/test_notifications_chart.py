"""Notification chart wiring: secrets, worker decryption and SMTP env."""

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


def _deployment(documents: list[dict], name: str) -> dict:
    matches = [
        doc
        for doc in documents
        if doc.get("kind") == "Deployment"
        and doc.get("metadata", {}).get("name") == name
    ]
    assert len(matches) == 1
    return matches[0]


def _env_by_name(documents: list[dict], name: str) -> dict:
    container = _deployment(documents, name)["spec"]["template"]["spec"][
        "containers"
    ][0]
    return {item["name"]: item for item in container["env"]}


def test_chart_templates_wire_notification_env():
    api = _read(CHART_DIR / "templates" / "api-deployment.yaml")
    worker = _read(CHART_DIR / "templates" / "worker-deployment.yaml")
    secrets = _read(CHART_DIR / "templates" / "secrets.yaml")
    for template in (api, worker):
        assert "INDUHUB_JWT_SECRET" in template
        assert "INDUHUB_CHANNEL_SECRET" in template
        assert "INDUHUB_SMTP_HOST" in template
        assert "INDUHUB_SMTP_PASSWORD" in template
    assert "channel-secret" in secrets
    assert "smtp-password" in secrets


def test_notification_values_defaults_match_example():
    values = yaml.safe_load(_read(VALUES))
    example = yaml.safe_load(_read(EXAMPLE_VALUES))
    assert values["smtp"] == example["smtp"]
    assert values["smtp"]["port"] == 587
    assert values["smtp"]["starttls"] is True
    for key in ("channelSecret", "smtpPassword"):
        assert values["secrets"][key] == ""
        assert example["secrets"][key] == ""


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
def test_render_worker_and_api_share_notification_secrets():
    documents = _render(
        "--set",
        "smtp.host=smtp.example.com",
        "--set",
        "smtp.port=465",
        "--set",
        "smtp.from=alerts@example.com",
        "--set",
        "smtp.username=mailer",
        "--set",
        "smtp.starttls=true",
        "--set",
        "secrets.channelSecret=channel-value",
        "--set",
        "secrets.smtpPassword=smtp-value",
    )
    for name in ("induhub-api", "induhub-worker"):
        env = _env_by_name(documents, name)
        assert env["INDUHUB_JWT_SECRET"]["valueFrom"]["secretKeyRef"][
            "key"
        ] == "jwt-secret"
        assert env["INDUHUB_CHANNEL_SECRET"]["valueFrom"]["secretKeyRef"][
            "key"
        ] == "channel-secret"
        assert env["INDUHUB_CHANNEL_SECRET"]["valueFrom"]["secretKeyRef"][
            "optional"
        ] is True
        assert env["INDUHUB_SMTP_HOST"]["value"] == "smtp.example.com"
        assert env["INDUHUB_SMTP_PORT"]["value"] == "465"
        assert env["INDUHUB_SMTP_FROM"]["value"] == "alerts@example.com"
        assert env["INDUHUB_SMTP_USERNAME"]["value"] == "mailer"
        assert env["INDUHUB_SMTP_PASSWORD"]["valueFrom"]["secretKeyRef"][
            "key"
        ] == "smtp-password"

    secret = next(
        doc
        for doc in documents
        if doc.get("kind") == "Secret"
        and doc.get("metadata", {}).get("name") == "induhub-secrets"
    )
    assert secret["stringData"]["channel-secret"] == "channel-value"
    assert secret["stringData"]["smtp-password"] == "smtp-value"
