"""Notification channel CRUD, encryption, test sends and delivery worker."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import httpx
import pytest

from induhub.core.config import Settings, settings
from induhub.core.security import create_access_token, hash_password
from induhub.modules.device.models import Device
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.product.models import Product
from induhub.modules.rules import delivery
from induhub.modules.rules.crypto import (
    ChannelCryptoError,
    decrypt_config,
    encrypt_config,
)
from induhub.modules.rules.models import (
    Alarm,
    NotificationChannel,
    NotificationDelivery,
    Rule,
)
from induhub.modules.tenant.models import Tenant


class _WebhookState:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.status = 200
        self.location = ""


class _WebhookHandler(BaseHTTPRequestHandler):
    def _handle(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        self.server.state.requests.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": dict(self.headers),
                "body": json.loads(raw or b"{}"),
            }
        )
        self.send_response(self.server.state.status)
        if self.server.state.location:
            self.send_header("Location", self.server.state.location)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    do_POST = _handle
    do_PUT = _handle
    do_PATCH = _handle

    def log_message(self, *args) -> None:  # pragma: no cover - silence test server
        return


@pytest.fixture
def webhook_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _WebhookHandler)
    server.state = _WebhookState()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.state, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _webhook_body(**config) -> dict:
    return {
        "name": "hook",
        "type": "webhook",
        "config": {"url": "https://example.com/hook", **config},
    }


def _email_body(**config) -> dict:
    return {
        "name": "mail",
        "type": "email",
        "config": {"to": ["ops@example.com"], **config},
    }


def _chain(db, tenant_id: int, code: str = "DEV-N"):
    product = Product(tenant_id=tenant_id, code=f"P-{code}", name="P")
    db.add(product)
    db.flush()
    device = Device(
        tenant_id=tenant_id,
        product_id=product.id,
        code=code,
        name=code,
        lifecycle_status="active",
    )
    db.add(device)
    db.flush()
    rule = Rule(
        tenant_id=tenant_id,
        name="rule",
        enabled=True,
        trigger={"type": "telemetry"},
        condition={"logic": "all", "conditions": []},
        actions=[{"type": "alarm", "message": "hot"}],
        severity="critical",
    )
    db.add(rule)
    db.flush()
    now = datetime.now(UTC)
    alarm = Alarm(
        tenant_id=tenant_id,
        rule_id=rule.id,
        device_id=device.id,
        fingerprint="f" * 64,
        severity="critical",
        status="active",
        message="temperature high",
        labels={},
        first_triggered_at=now,
        last_triggered_at=now,
        count=1,
        created_at=now,
    )
    db.add(alarm)
    db.commit()
    return alarm, device, rule


def _channel(
    db,
    tenant_id: int,
    *,
    channel_type: str = "webhook",
    config: dict | None = None,
    enabled: bool = True,
) -> NotificationChannel:
    if config is None:
        config = {"url": "http://127.0.0.1:1/hook"}
    channel = NotificationChannel(
        tenant_id=tenant_id,
        name="channel",
        type=channel_type,
        config_encrypted=encrypt_config(config),
        enabled=enabled,
    )
    db.add(channel)
    db.commit()
    return channel


def _delivery(
    db,
    alarm: Alarm,
    channel: NotificationChannel,
    *,
    attempts: int = 0,
    status: str | None = None,
    next_attempt_at: datetime | None = None,
) -> NotificationDelivery:
    now = datetime.now(UTC)
    row = NotificationDelivery(
        tenant_id=alarm.tenant_id,
        alarm_id=alarm.id,
        channel_id=channel.id,
        status=status or ("pending" if attempts == 0 else "failed"),
        attempts=attempts,
        next_attempt_at=next_attempt_at or now,
        created_at=now,
    )
    db.add(row)
    db.commit()
    return row


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


# ---------------------------------------------------------------------------
# Channel CRUD, redaction and validation
# ---------------------------------------------------------------------------


def test_channel_crud_and_redaction(client, db, admin, auth_headers):
    body = {
        "name": "hook",
        "type": "webhook",
        "enabled": True,
        "config": {
            "url": "https://example.com/hook?token=supersecret",
            "headers": {"Authorization": "Bearer topsecret"},
            "method": "PUT",
        },
    }
    created = client.post(
        "/api/v1/notification-channels", headers=auth_headers, json=body
    )
    assert created.status_code == 201, created.text
    assert "supersecret" not in created.text
    assert "topsecret" not in created.text
    data = created.json()
    assert data["summary"] == {
        "kind": "webhook",
        "host": "example.com",
        "path_configured": True,
        "method": "PUT",
        "headers_configured": True,
    }
    channel_id = data["id"]

    stored = db.get(NotificationChannel, channel_id)
    assert "supersecret" not in stored.config_encrypted
    assert "topsecret" not in stored.config_encrypted

    listed = client.get(
        "/api/v1/notification-channels", headers=auth_headers
    ).json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == channel_id

    updated = client.put(
        f"/api/v1/notification-channels/{channel_id}",
        headers=auth_headers,
        json=_email_body(subject="Alert"),
    )
    assert updated.status_code == 200
    assert updated.json()["type"] == "email"
    assert updated.json()["summary"]["recipients"] == [
        "o***@example.com"
    ]
    assert updated.json()["summary"]["subject"] == "Alert"
    assert "ops@example.com" not in updated.text

    deleted = client.delete(
        f"/api/v1/notification-channels/{channel_id}", headers=auth_headers
    )
    assert deleted.status_code == 204
    assert (
        client.get(
            f"/api/v1/notification-channels/{channel_id}",
            headers=auth_headers,
        ).status_code
        == 404
    )


@pytest.mark.parametrize(
    "body,field",
    [
        (_webhook_body(url="ftp://example.com/hook"), "config.url"),
        (_webhook_body(url="https://u:p@example.com/hook"), "config.url"),
        (_webhook_body(url="https://"), "config.url"),
        (_webhook_body(unknown=True), "config.unknown"),
        (_webhook_body(method="GET"), "config.method"),
        (_webhook_body(headers=[]), "config.headers"),
        (_webhook_body(headers={"Bad Header": "x"}), "config.headers"),
        (_webhook_body(headers={"X-Test": "bad\nvalue"}), "config.headers.X-Test"),
        (_webhook_body(headers={"X-Test": "温度"}), "config.headers.X-Test"),
        (_webhook_body(headers={"Host": "evil"}), "config.headers.Host"),
        (
            _webhook_body(headers={"Content-Length": "1"}),
            "config.headers.Content-Length",
        ),
        (
            _webhook_body(
                headers={f"X-{i}": "v" for i in range(21)}
            ),
            "config.headers",
        ),
        (
            _webhook_body(url="https://example.com/" + "a" * 2100),
            "config.url",
        ),
    ],
    ids=[
        "scheme",
        "credentials",
        "missing-host",
        "unknown-key",
        "method",
        "headers-type",
        "header-name",
        "header-control",
        "header-non-ascii",
        "header-hop-host",
        "header-hop-length",
        "too-many-headers",
        "url-too-long",
    ],
)
def test_webhook_validation(client, auth_headers, body, field):
    response = client.post(
        "/api/v1/notification-channels", headers=auth_headers, json=body
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_CHANNEL"
    assert response.json()["details"]["field"] == field


@pytest.mark.parametrize(
    "body,field",
    [
        (_email_body(to=[]), "config.to"),
        (_email_body(to=["nope"]), "config.to[0]"),
        (_email_body(to="ops@example.com"), "config.to"),
        (
            _email_body(to=[f"u{i}@example.com" for i in range(21)]),
            "config.to",
        ),
        (_email_body(subject="x" * 201), "config.subject"),
        (_email_body(unknown=1), "config.unknown"),
    ],
    ids=[
        "empty",
        "invalid",
        "not-list",
        "too-many",
        "subject-long",
        "unknown-key",
    ],
)
def test_email_validation(client, auth_headers, body, field):
    response = client.post(
        "/api/v1/notification-channels", headers=auth_headers, json=body
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_CHANNEL"
    assert response.json()["details"]["field"] == field


@pytest.mark.parametrize(
    "body",
    [
        {"name": "", "type": "webhook", "config": {"url": "https://x.y/z"}},
        {
            "name": "x" * 129,
            "type": "webhook",
            "config": {"url": "https://x.y/z"},
        },
        {"name": "x", "type": "sms", "config": {}},
    ],
    ids=["name-empty", "name-long", "type"],
)
def test_channel_identity_validation(client, auth_headers, body):
    response = client.post(
        "/api/v1/notification-channels", headers=auth_headers, json=body
    )
    assert response.status_code == 422


def test_config_size_limit(client, auth_headers):
    body = _webhook_body(
        headers={f"X-{i}": "a" * 1000 for i in range(5)}
    )
    response = client.post(
        "/api/v1/notification-channels", headers=auth_headers, json=body
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_CHANNEL"
    assert response.json()["details"]["field"] == "config"


def test_channel_list_filters(client, db, admin, auth_headers):
    client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json=_webhook_body(),
    )
    client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json={**_email_body(), "enabled": False},
    )
    emails = client.get(
        "/api/v1/notification-channels",
        headers=auth_headers,
        params={"type": "email"},
    ).json()
    assert emails["total"] == 1
    assert emails["items"][0]["type"] == "email"
    enabled = client.get(
        "/api/v1/notification-channels",
        headers=auth_headers,
        params={"enabled": True},
    ).json()
    assert enabled["total"] == 1
    assert enabled["items"][0]["type"] == "webhook"


def test_update_revalidates_config(client, auth_headers):
    created = client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json=_webhook_body(),
    ).json()
    response = client.put(
        f"/api/v1/notification-channels/{created['id']}",
        headers=auth_headers,
        json=_webhook_body(url="ftp://example.com/hook"),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALID_CHANNEL"


def test_patch_rename_and_disable_after_delete_conflict(
    client, db, admin, auth_headers
):
    created = client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json=_webhook_body(),
    ).json()
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    own = db.get(NotificationChannel, created["id"])
    delivery_row = NotificationDelivery(
        tenant_id=admin.tenant_id,
        alarm_id=alarm.id,
        channel_id=own.id,
        status="pending",
        attempts=0,
        next_attempt_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
    )
    db.add(delivery_row)
    db.commit()
    before = own.config_encrypted

    assert (
        client.delete(
            f"/api/v1/notification-channels/{created['id']}",
            headers=auth_headers,
        ).status_code
        == 409
    )

    patched = client.patch(
        f"/api/v1/notification-channels/{created['id']}",
        headers=auth_headers,
        json={"name": "renamed", "enabled": False},
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "renamed"
    assert patched.json()["enabled"] is False
    db.expire_all()
    own = db.get(NotificationChannel, created["id"])
    assert own.config_encrypted == before
    assert own.type == "webhook"

    updated = client.patch(
        f"/api/v1/notification-channels/{created['id']}",
        headers=auth_headers,
        json={"config": {"url": "https://example.org/new"}},
    )
    assert updated.status_code == 200
    assert updated.json()["summary"]["host"] == "example.org"


def test_channel_writes_require_tenant_scope(client, db, admin, auth_headers):
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device"
    relation.scope_id = 7
    db.commit()
    scoped_headers = {
        "Authorization": f"Bearer {create_access_token(admin.id, admin.tenant_id)}"
    }
    denied = client.post(
        "/api/v1/notification-channels",
        headers=scoped_headers,
        json=_webhook_body(),
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "PERM_DENIED"
    # Reads remain tenant-wide.
    assert (
        client.get(
            "/api/v1/notification-channels", headers=scoped_headers
        ).status_code
        == 200
    )


def test_channel_read_requires_permission(client, db, admin):
    role = Role(
        tenant_id=admin.tenant_id,
        code="viewer",
        name="Viewer",
        permissions=["alarm.alarm.read"],
    )
    user = User(
        tenant_id=admin.tenant_id,
        username="viewer",
        password_hash=hash_password("viewer123"),
        status="active",
    )
    db.add_all([role, user])
    db.flush()
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=user.id,
            role_id=role.id,
            scope_type="tenant",
        )
    )
    db.commit()
    headers = {
        "Authorization": f"Bearer {create_access_token(user.id, admin.tenant_id)}"
    }
    response = client.get("/api/v1/notification-channels", headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "PERM_DENIED"


def test_encryption_uses_settings_secret(monkeypatch):
    monkeypatch.setattr(settings, "channel_secret", "settings-secret-1")
    token = encrypt_config({"url": "https://example.com/hook"})
    assert decrypt_config(token) == {"url": "https://example.com/hook"}
    monkeypatch.setattr(settings, "channel_secret", "settings-secret-2")
    with pytest.raises(ChannelCryptoError):
        decrypt_config(token)


def _run_in_backend(code: str, env: dict) -> str:
    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=backend,
        env={**os.environ, "PYTHONPATH": "src", **env},
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return result.stdout.strip()


def test_cross_process_channel_secret_decryption():
    """API and worker processes derive the same key from the shared env."""
    base = {
        "INDUHUB_CHANNEL_SECRET": "shared-channel-secret",
        "INDUHUB_JWT_SECRET": "shared-jwt-secret",
    }
    token = _run_in_backend(
        "from induhub.modules.rules.crypto import encrypt_config; "
        "print(encrypt_config({'url': 'https://example.com/hook'}))",
        base,
    )
    url = _run_in_backend(
        "import os; "
        "from induhub.modules.rules.crypto import decrypt_config; "
        "print(decrypt_config(os.environ['TOKEN'])['url'])",
        {**base, "TOKEN": token},
    )
    assert url == "https://example.com/hook"

    # Fallback derivation from the JWT secret also matches across processes.
    fallback = {"INDUHUB_JWT_SECRET": "shared-jwt-secret"}
    fallback_token = _run_in_backend(
        "from induhub.modules.rules.crypto import encrypt_config; "
        "print(encrypt_config({'url': 'https://example.org/hook'}))",
        fallback,
    )
    fallback_url = _run_in_backend(
        "import os; "
        "from induhub.modules.rules.crypto import decrypt_config; "
        "print(decrypt_config(os.environ['TOKEN'])['url'])",
        {**fallback, "TOKEN": fallback_token},
    )
    assert fallback_url == "https://example.org/hook"


def test_channel_delete_conflicts_with_delivery(client, db, admin, auth_headers):
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id)
    _delivery(db, alarm, channel)
    response = client.delete(
        f"/api/v1/notification-channels/{channel.id}", headers=auth_headers
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT_CHANNEL_IN_USE"


def test_disabling_or_deleting_channel_used_by_enabled_rule_conflicts(
    client, db, admin, auth_headers
):
    channel = _channel(db, admin.tenant_id)
    rule_response = client.post(
        "/api/v1/rules",
        headers=auth_headers,
        json={
            "name": "channel guard",
            "severity": "warning",
            "trigger": {"type": "telemetry"},
            "condition": {
                "logic": "all",
                "conditions": [{"field": "value", "op": "gt", "value": 1}],
            },
            "actions": [
                {"type": "alarm", "message": "x"},
                {"type": "notify", "channel_ids": [channel.id]},
            ],
        },
    )
    assert rule_response.status_code == 201, rule_response.text
    rule = rule_response.json()

    disabled = client.patch(
        f"/api/v1/notification-channels/{channel.id}",
        headers=auth_headers,
        json={"enabled": False},
    )
    assert disabled.status_code == 409
    assert disabled.json()["code"] == "CHANNEL_IN_USE"
    assert disabled.json()["details"]["rules"] == [
        {"id": rule["id"], "name": "channel guard"}
    ]

    deleted = client.delete(
        f"/api/v1/notification-channels/{channel.id}", headers=auth_headers
    )
    assert deleted.status_code == 409
    assert deleted.json()["code"] == "CHANNEL_IN_USE"

    stored = db.get(Rule, rule["id"])
    stored.enabled = False
    db.commit()

    assert (
        client.patch(
            f"/api/v1/notification-channels/{channel.id}",
            headers=auth_headers,
            json={"enabled": False},
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/v1/notification-channels/{channel.id}", headers=auth_headers
        ).status_code
        == 204
    )


def test_testing_a_disabled_channel_is_a_clear_conflict(
    client, db, admin, auth_headers
):
    channel = _channel(db, admin.tenant_id)
    channel.enabled = False
    db.commit()
    response = client.post(
        f"/api/v1/notification-channels/{channel.id}/test",
        headers=auth_headers,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CHANNEL_DISABLED"


def test_permanent_delivery_failure_is_terminal_in_one_attempt(db, admin):
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id, enabled=False)
    row = _delivery(db, alarm, channel)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "failed"
    assert row.attempts == delivery.MAX_ATTEMPTS
    assert "disabled" in row.last_error
    assert delivery.process_due_deliveries(db) == 0


def test_channels_are_tenant_isolated(client, db, admin, auth_headers):
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.flush()
    foreign = _channel(db, other.id)
    listed = client.get(
        "/api/v1/notification-channels", headers=auth_headers
    ).json()
    assert listed["total"] == 0
    denied = client.get(
        f"/api/v1/notification-channels/{foreign.id}",
        headers=auth_headers,
    )
    assert denied.status_code == 403
    assert (
        client.put(
            f"/api/v1/notification-channels/{foreign.id}",
            headers=auth_headers,
            json=_webhook_body(),
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/notification-channels/{foreign.id}",
            headers=auth_headers,
            json={"enabled": False},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/notification-channels/{foreign.id}",
            headers=auth_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/notification-channels/{foreign.id}/test",
            headers=auth_headers,
        ).status_code
        == 403
    )


def test_channel_test_decrypt_failure_is_503(
    client, db, admin, auth_headers
):
    channel = _channel(db, admin.tenant_id)
    channel.config_encrypted = "not-a-fernet-token"
    db.commit()
    response = client.post(
        f"/api/v1/notification-channels/{channel.id}/test",
        headers=auth_headers,
    )
    assert response.status_code == 503
    assert response.json()["code"] == "CHANNEL_CRYPTO_UNAVAILABLE"


def test_encryption_round_trip_and_wrong_secret():
    config = {"url": "https://example.com/hook", "headers": {"A": "b"}}
    token = encrypt_config(config, secret="secret-one")
    assert "example.com" not in token
    assert decrypt_config(token, secret="secret-one") == config
    with pytest.raises(ChannelCryptoError):
        decrypt_config(token, secret="secret-two")


def test_channel_config_defaults(monkeypatch):
    for name in (
        "INDUHUB_CHANNEL_SECRET",
        "INDUHUB_CHANNEL_ALLOW_PRIVATE",
        "INDUHUB_SMTP_HOST",
        "INDUHUB_SMTP_PORT",
        "INDUHUB_SMTP_FROM",
        "INDUHUB_SMTP_STARTTLS",
    ):
        monkeypatch.delenv(name, raising=False)
    configured = Settings(_env_file=None)
    assert configured.channel_secret is None
    assert configured.channel_allow_private is False
    assert configured.smtp_port == 587
    assert configured.smtp_starttls is True


# ---------------------------------------------------------------------------
# Channel test endpoint
# ---------------------------------------------------------------------------


def test_channel_test_webhook(
    client, db, admin, auth_headers, webhook_server, monkeypatch
):
    state, url = webhook_server
    monkeypatch.setattr(settings, "channel_allow_private", True)
    created = client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json=_webhook_body(url=f"{url}/hook"),
    ).json()
    response = client.post(
        f"/api/v1/notification-channels/{created['id']}/test",
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json() == {"sent": True, "error": None}
    assert len(state.requests) == 1
    assert state.requests[0]["path"] == "/hook"
    assert state.requests[0]["body"]["alarm_id"] == 0


def test_channel_test_webhook_ssrf(
    client, db, admin, auth_headers, webhook_server, monkeypatch
):
    state, url = webhook_server
    monkeypatch.setattr(settings, "channel_allow_private", False)
    created = client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json=_webhook_body(url=f"{url}/hook"),
    ).json()
    response = client.post(
        f"/api/v1/notification-channels/{created['id']}/test",
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["sent"] is False
    assert "not allowed" in response.json()["error"]
    assert state.requests == []


def test_channel_test_email_requires_smtp(
    client, db, admin, auth_headers, monkeypatch
):
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "smtp_from", None)
    created = client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json=_email_body(),
    ).json()
    response = client.post(
        f"/api/v1/notification-channels/{created['id']}/test",
        headers=auth_headers,
    )
    assert response.status_code == 503
    assert response.json()["code"] == "CHANNEL_SMTP_UNAVAILABLE"


class _FakeSMTP:
    messages: ClassVar[list] = []
    tls_contexts: ClassVar[list] = []

    def __init__(self, host, port, timeout=5):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.tls = False
        self.logged_in = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        self.tls = True
        _FakeSMTP.tls_contexts.append(context)

    def login(self, username, password):
        self.logged_in = (username, password)

    def send_message(self, message):
        _FakeSMTP.messages.append(message)


def test_channel_test_email_via_fake_smtp(
    client, db, admin, auth_headers, monkeypatch
):
    _FakeSMTP.messages = []
    _FakeSMTP.tls_contexts = []
    context = object()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_from", "alerts@example.com")
    monkeypatch.setattr(settings, "smtp_username", "user")
    monkeypatch.setattr(settings, "smtp_password", "pass")
    monkeypatch.setattr(delivery.smtplib, "SMTP", _FakeSMTP)
    monkeypatch.setattr(
        delivery.ssl, "create_default_context", lambda: context
    )
    created = client.post(
        "/api/v1/notification-channels",
        headers=auth_headers,
        json=_email_body(subject="Alert"),
    ).json()
    response = client.post(
        f"/api/v1/notification-channels/{created['id']}/test",
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json() == {"sent": True, "error": None}
    assert len(_FakeSMTP.messages) == 1
    assert _FakeSMTP.messages[0]["Subject"] == "Alert"
    assert _FakeSMTP.tls_contexts == [context]


def test_email_credentials_require_starttls(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_from", "alerts@example.com")
    monkeypatch.setattr(settings, "smtp_username", "user")
    monkeypatch.setattr(settings, "smtp_starttls", False)
    with pytest.raises(delivery.DeliveryError, match="STARTTLS"):
        delivery.send_email(
            {"to": ["ops@example.com"]},
            {
                "alarm_id": 1,
                "severity": "critical",
                "status": "active",
                "device": "D1",
                "message": "hot",
                "occurred_at": "2026-11-24T00:00:00+00:00",
            },
        )


# ---------------------------------------------------------------------------
# Delivery worker
# ---------------------------------------------------------------------------


def test_webhook_delivery_success(db, admin, webhook_server, monkeypatch):
    state, url = webhook_server
    monkeypatch.setattr(settings, "channel_allow_private", True)
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(
        db,
        admin.tenant_id,
        config={
            "url": f"{url}/hook",
            "method": "PUT",
            "headers": {"X-Test": "yes"},
        },
    )
    row = _delivery(db, alarm, channel)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "sent"
    assert row.attempts == 1
    assert row.sent_at is not None
    assert row.last_error is None
    assert len(state.requests) == 1
    assert state.requests[0]["method"] == "PUT"
    assert state.requests[0]["headers"]["X-Test"] == "yes"
    body = state.requests[0]["body"]
    assert body["alarm_id"] == alarm.id
    assert body["severity"] == "critical"
    assert body["status"] == "active"
    assert body["message"] == "temperature high"
    assert body["device"]["code"] == "DEV-N"


def test_webhook_failure_and_backoff(db, admin, webhook_server, monkeypatch):
    state, url = webhook_server
    state.status = 500
    monkeypatch.setattr(settings, "channel_allow_private", True)
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id, config={"url": f"{url}/hook"})
    row = _delivery(db, alarm, channel)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "failed"
    assert row.attempts == 1
    assert "HTTP 500" in row.last_error
    assert _utc(row.next_attempt_at) >= datetime.now(UTC) + timedelta(
        seconds=25
    )

    # Second attempt uses the second backoff step (60s).
    row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.attempts == 2
    assert _utc(row.next_attempt_at) >= datetime.now(UTC) + timedelta(
        seconds=55
    )


def test_webhook_redirects_are_not_followed(
    db, admin, webhook_server, monkeypatch
):
    state, url = webhook_server
    state.status = 302
    state.location = "/followed"
    monkeypatch.setattr(settings, "channel_allow_private", True)
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(
        db, admin.tenant_id, config={"url": f"{url}/hook"}
    )
    row = _delivery(db, alarm, channel)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "failed"
    assert "HTTP 302" in row.last_error
    assert len(state.requests) == 1


def test_webhook_timeout_is_recorded(db, admin, monkeypatch):
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id)
    row = _delivery(db, alarm, channel)

    class TimeoutClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, *args, **kwargs):
            raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(settings, "channel_allow_private", True)
    monkeypatch.setattr(delivery.httpx, "Client", TimeoutClient)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "failed"
    assert "timed out" in row.last_error


def test_delivery_terminal_failure_and_no_reprocessing(db, admin, monkeypatch):
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id)
    row = _delivery(
        db,
        alarm,
        channel,
        attempts=4,
        status="failed",
        next_attempt_at=datetime.now(UTC) - timedelta(seconds=1),
    )

    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, *args, **kwargs):
            raise httpx.ConnectError("boom")

    monkeypatch.setattr(settings, "channel_allow_private", True)
    monkeypatch.setattr(delivery.httpx, "Client", FailingClient)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "failed"
    assert row.attempts == 5
    assert delivery.process_due_deliveries(db) == 0


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "100.100.100.200",
        "64:ff9b::7f00:1",
        "64:ff9b:1::1",
        "::ffff:10.0.0.1",
        "::7f00:1",
        "::ffff:0:10.0.0.1",
        "2002:7f00:1::",
    ],
)
def test_ssrf_blocked_address_classes(address):
    assert delivery._is_blocked_ip(address) is True


def test_ssrf_public_address_is_allowed():
    assert delivery._is_blocked_ip("93.184.216.34") is False


def test_mixed_resolution_with_one_private_address_is_rejected(monkeypatch):
    def fake_getaddrinfo(host, port, **kwargs):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", port),
            ),
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("10.0.0.1", port),
            ),
        ]

    monkeypatch.setattr(delivery.socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(delivery.DeliveryError, match="not allowed"):
        delivery.validate_webhook_target(
            "http://example.com/hook", allow_private=False
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:9/hook",
        "http://10.0.0.1/hook",
        "http://100.64.0.1/hook",
        "http://100.100.100.200/latest/meta-data",
        "http://169.254.169.254/latest/meta-data",
    ],
    ids=["loopback", "private", "cgnat", "alibaba-metadata", "metadata"],
)
def test_ssrf_guard_blocks_internal_targets(
    db, admin, monkeypatch, url
):
    monkeypatch.setattr(settings, "channel_allow_private", False)
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id, config={"url": url})
    row = _delivery(db, alarm, channel)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "failed"
    assert "not allowed" in row.last_error


def test_email_delivery_and_missing_config(db, admin, monkeypatch):
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(
        db,
        admin.tenant_id,
        channel_type="email",
        config={"to": ["ops@example.com"], "subject": "Alarm"},
    )
    row = _delivery(db, alarm, channel)
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "smtp_from", None)

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "failed"
    assert "SMTP is not configured" in row.last_error

    _FakeSMTP.messages = []
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_from", "alerts@example.com")
    monkeypatch.setattr(delivery.smtplib, "SMTP", _FakeSMTP)
    row.status = "pending"
    row.attempts = 0
    row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    assert delivery.process_due_deliveries(db) == 1
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "sent"
    assert len(_FakeSMTP.messages) == 1
    assert _FakeSMTP.messages[0]["To"] == "ops@example.com"


def test_concurrent_workers_only_send_once(
    db, admin, session_factory, monkeypatch
):
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id)
    row = _delivery(db, alarm, channel)

    started = threading.Event()
    release = threading.Event()
    calls: list[int] = []

    def blocking_send(config, payload):
        calls.append(1)
        started.set()
        assert release.wait(5)

    monkeypatch.setattr(delivery, "send_webhook", blocking_send)
    results: list[int] = []

    def run() -> None:
        with session_factory() as session:
            results.append(delivery.process_due_deliveries(session))

    first = threading.Thread(target=run)
    first.start()
    assert started.wait(5)

    second = threading.Thread(target=run)
    second.start()
    second.join(timeout=5)
    release.set()
    first.join(timeout=5)

    assert sorted(results) == [0, 1]
    assert calls == [1]
    db.expire_all()
    row = db.get(NotificationDelivery, row.id)
    assert row.status == "sent"


def test_delivery_queue_is_empty_returns_zero(db):
    assert delivery.process_due_deliveries(db) == 0


def test_pending_rows_at_attempt_cap_are_not_processed(db, admin):
    alarm, _device, _rule = _chain(db, admin.tenant_id)
    channel = _channel(db, admin.tenant_id)
    _delivery(
        db,
        alarm,
        channel,
        attempts=delivery.MAX_ATTEMPTS,
        status="pending",
        next_attempt_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    assert delivery.process_due_deliveries(db) == 0


def test_worker_process_deliveries_once_uses_bounded_batch(monkeypatch):
    from induhub.worker import main as worker_main

    calls: list[int] = []
    monkeypatch.setattr(
        worker_main,
        "process_due_deliveries",
        lambda db, limit=50: calls.append(limit) or 0,
    )
    assert worker_main.process_deliveries_once(limit=7) == 0
    assert calls == [7]
    assert worker_main.DELIVERY_BATCH == 50
    assert worker_main.DELIVERY_SWEEP_SECONDS > 0
