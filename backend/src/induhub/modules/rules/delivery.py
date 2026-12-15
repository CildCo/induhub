"""Notification delivery queue: claiming, webhook/email sending and retries."""

from __future__ import annotations

import ipaddress
import smtplib
import socket
import ssl
import threading
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from string import Template
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from induhub.core import metrics
from induhub.core.config import settings
from induhub.modules.device.models import Device
from induhub.modules.rules.crypto import ChannelCryptoError, decrypt_config
from induhub.modules.rules.models import (
    Alarm,
    NotificationChannel,
    NotificationDelivery,
    Rule,
)

MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 30
BACKOFF_MAX_SECONDS = 3600
CLAIM_LEASE_SECONDS = 300
SEND_TIMEOUT_SECONDS = 5.0
DNS_TIMEOUT_SECONDS = 3.0

_BLOCKED_V4 = (
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT
    ipaddress.ip_network("100.100.100.200/32"),  # Alibaba metadata
)
_BLOCKED_V6 = (
    ipaddress.ip_network("64:ff9b::/96"),  # NAT64 well-known prefix
    ipaddress.ip_network("64:ff9b:1::/48"),  # NAT64 local-use prefix
    ipaddress.ip_network("::ffff:0:0/96"),  # IPv4-mapped IPv6
    ipaddress.ip_network("::/96"),  # IPv4-compatible IPv6
    ipaddress.ip_network("::ffff:0:0:0/96"),  # IPv4-translated IPv6
    ipaddress.ip_network("2002::/16"),  # 6to4 can embed private addresses
)


class DeliveryError(Exception):
    """A delivery attempt failed; the message is safe to persist."""


class SMTPUnavailableError(DeliveryError):
    """SMTP is not configured for sending."""


class PermanentDeliveryError(DeliveryError):
    """A configuration error that retries cannot fix."""


def _error_text(exc: Exception) -> str:
    if isinstance(exc, DeliveryError):
        text = str(exc) or exc.__class__.__name__
    else:
        text = f"{exc.__class__.__name__}: delivery failed"
    return text.replace("\x00", "")[:512]


def _query_dt(db: Session, value: datetime) -> datetime:
    if db.get_bind().dialect.name == "sqlite":
        return value.replace(tzinfo=None)
    return value


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _is_blocked_ip(raw: str) -> bool:
    address = ipaddress.ip_address(raw)
    if isinstance(address, ipaddress.IPv6Address) and (
        address.ipv4_mapped is not None
    ):
        return True
    if not address.is_global:
        return True
    networks = _BLOCKED_V4 if address.version == 4 else _BLOCKED_V6
    return any(address in network for network in networks)


def _resolve_addresses(host: str, port: int) -> list[tuple]:
    result: dict[str, Any] = {}

    def lookup() -> None:
        try:
            result["value"] = socket.getaddrinfo(
                host, port, type=socket.SOCK_STREAM
            )
        except Exception as exc:
            result["error"] = exc

    thread = threading.Thread(target=lookup, daemon=True)
    thread.start()
    thread.join(timeout=DNS_TIMEOUT_SECONDS)
    if thread.is_alive():
        raise DeliveryError("webhook host resolution timed out")
    error = result.get("error")
    if error is not None:
        if isinstance(error, socket.gaierror):
            raise DeliveryError("webhook host cannot be resolved") from error
        raise DeliveryError("webhook host cannot be resolved") from error
    return result["value"]


def validate_webhook_target(url: str, *, allow_private: bool | None = None) -> None:
    """Resolve a webhook host and reject internal/metadata destinations.

    Only global unicast addresses are allowed, with explicit blocks for CGNAT,
    cloud metadata and NAT64/IPv4-mapped forms.  Residual risk: the host is
    resolved here and again by httpx when the request is made, so a rebinding
    DNS server could change the address between the two lookups.  Pinning the
    validated IP would require a custom transport.
    """
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise DeliveryError("webhook URL is invalid") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise DeliveryError("webhook URL must be http(s)")
    if parsed.username or parsed.password:
        raise DeliveryError("webhook URL must not contain credentials")
    if allow_private is None:
        allow_private = settings.channel_allow_private
    if allow_private:
        return
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise DeliveryError("webhook URL port is invalid") from exc
    for family, _type, _proto, _canon, sockaddr in _resolve_addresses(
        parsed.hostname, port
    ):
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        if _is_blocked_ip(sockaddr[0]):
            raise DeliveryError("webhook target address is not allowed")


def _template_context(payload: dict) -> dict[str, str]:
    device = payload.get("device") or {}
    rule = payload.get("rule") or {}
    return {
        "alarm_id": str(payload.get("alarm_id", "")),
        "rule_name": str(rule.get("name") or ""),
        "device_code": str(device.get("code") or ""),
        "severity": str(payload.get("severity", "")),
        "status": str(payload.get("status", "")),
        "message": str(payload.get("message", "")),
        "occurred_at": str(payload.get("occurred_at") or ""),
    }


def _render(text: str | None, payload: dict) -> str | None:
    if not text:
        return None
    return Template(text).safe_substitute(_template_context(payload))


def send_webhook(
    config: dict, payload: dict, template: dict | None = None
) -> None:
    body = _render((template or {}).get("body"), payload)
    if body is not None:
        payload = {**payload, "text": body}
    url = config.get("url")
    if not isinstance(url, str):
        raise DeliveryError("webhook URL is missing")
    validate_webhook_target(url)
    headers = config.get("headers") or {}
    method = config.get("method") or "POST"
    try:
        with httpx.Client(
            timeout=SEND_TIMEOUT_SECONDS,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = client.request(
                method, url, json=payload, headers=headers
            )
    except httpx.TimeoutException as exc:
        raise DeliveryError("webhook request timed out") from exc
    except (httpx.HTTPError, UnicodeError) as exc:
        raise DeliveryError("webhook request failed") from exc
    if response.status_code < 200 or response.status_code >= 300:
        raise DeliveryError(f"webhook returned HTTP {response.status_code}")


def send_email(
    config: dict, payload: dict, template: dict | None = None
) -> None:
    host = settings.smtp_host
    sender = settings.smtp_from
    if not host or not sender:
        raise SMTPUnavailableError("SMTP is not configured")
    recipients = config.get("to") or []
    if not recipients:
        raise DeliveryError("email recipients are missing")
    subject = config.get("subject") or f"InduHub alarm: {payload['severity']}"
    body = (
        f"Alarm {payload['alarm_id']} ({payload['severity']}/{payload['status']})\n"
        f"Device: {payload['device']}\n"
        f"Message: {payload['message']}\n"
        f"Occurred: {payload['occurred_at']}\n"
    )
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    if settings.smtp_username and not settings.smtp_starttls:
        raise DeliveryError(
            "SMTP credentials require STARTTLS; refusing plaintext login"
        )
    try:
        with smtplib.SMTP(host, settings.smtp_port, timeout=5) as smtp:
            if settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                smtp.login(
                    settings.smtp_username, settings.smtp_password or ""
                )
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise DeliveryError("email delivery failed") from exc


def send_channel(
    config: dict,
    channel_type: str,
    payload: dict,
    template: dict | None = None,
) -> None:
    if channel_type == "webhook":
        send_webhook(config, payload, template)
    elif channel_type == "email":
        send_email(config, payload, template)
    else:
        raise DeliveryError("unsupported channel type")


def test_channel(
    channel: NotificationChannel, config: dict
) -> tuple[bool, str | None]:
    sample = {
        "alarm_id": 0,
        "rule": {"id": 0, "name": "InduHub test"},
        "device": {"id": 0, "code": "test-device"},
        "severity": "info",
        "status": "active",
        "message": "InduHub notification channel test",
        "occurred_at": datetime.now(UTC).isoformat(),
    }
    try:
        send_channel(config, channel.type, sample)
    except SMTPUnavailableError:
        raise
    except DeliveryError as exc:
        return False, _error_text(exc)
    return True, None


def _delivery_payload(
    db: Session, delivery: NotificationDelivery
) -> dict[str, Any]:
    alarm = db.get(Alarm, delivery.alarm_id)
    if alarm is None:
        raise DeliveryError("alarm no longer exists")
    device = db.get(Device, alarm.device_id)
    rule = db.get(Rule, alarm.rule_id)
    occurred = _aware(alarm.last_triggered_at) or _aware(alarm.created_at)
    return {
        "alarm_id": alarm.id,
        "rule": {"id": alarm.rule_id, "name": rule.name if rule else None},
        "device": {
            "id": alarm.device_id,
            "code": device.code if device else None,
        },
        "severity": alarm.severity,
        "status": alarm.status,
        "message": alarm.message,
        "occurred_at": occurred.isoformat() if occurred else None,
    }


def _config_for_channel(db: Session, delivery: NotificationDelivery) -> tuple:
    channel = db.get(NotificationChannel, delivery.channel_id)
    if channel is None:
        raise PermanentDeliveryError("notification channel no longer exists")
    if not channel.enabled:
        raise PermanentDeliveryError("notification channel is disabled")
    try:
        config = decrypt_config(channel.config_encrypted)
    except ChannelCryptoError as exc:
        raise PermanentDeliveryError(
            "channel config cannot be decrypted"
        ) from exc
    return channel, config


def _next_due_row(
    db: Session, query_now: datetime
) -> NotificationDelivery | None:
    query = (
        select(NotificationDelivery)
        .where(
            NotificationDelivery.status.in_(("pending", "failed")),
            NotificationDelivery.attempts < MAX_ATTEMPTS,
            NotificationDelivery.next_attempt_at <= query_now,
        )
        .order_by(NotificationDelivery.next_attempt_at, NotificationDelivery.id)
        .limit(1)
    )
    if db.get_bind().dialect.name != "sqlite":
        query = query.with_for_update(skip_locked=True)
    return db.scalar(query)


def _claim_one(
    db: Session, query_now: datetime, now: datetime
) -> tuple[int, int] | bool | None:
    """Atomically bump attempts and lease one due row.

    Returns ``(delivery_id, claimed_attempts)``, ``None`` when nothing is due,
    or ``False`` when a concurrent worker won the CAS.
    """
    row = _next_due_row(db, query_now)
    if row is None:
        db.rollback()
        return None
    observed = row.attempts or 0
    claimed = observed + 1
    result = db.execute(
        update(NotificationDelivery)
        .where(
            NotificationDelivery.id == row.id,
            NotificationDelivery.attempts == observed,
            NotificationDelivery.next_attempt_at <= query_now,
            NotificationDelivery.status.in_(("pending", "failed")),
            NotificationDelivery.attempts < MAX_ATTEMPTS,
        )
        .values(
            attempts=claimed,
            next_attempt_at=_query_dt(
                db, now + timedelta(seconds=CLAIM_LEASE_SECONDS)
            ),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        return False
    db.commit()
    return row.id, claimed


def _finish(
    db: Session,
    delivery_id: int,
    claimed: int,
    *,
    status: str,
    error: str | None,
    next_attempt_at: datetime,
    now: datetime,
    attempts_override: int | None = None,
) -> None:
    values: dict[str, object] = {
        "status": status,
        "last_error": error,
        "next_attempt_at": _query_dt(db, next_attempt_at),
        "sent_at": _query_dt(db, now) if status == "sent" else None,
    }
    if attempts_override is not None:
        values["attempts"] = attempts_override
    db.execute(
        update(NotificationDelivery)
        .where(
            NotificationDelivery.id == delivery_id,
            NotificationDelivery.attempts == claimed,
        )
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def _attempt(db: Session, delivery_id: int, claimed: int, now: datetime) -> None:
    delivery = db.get(NotificationDelivery, delivery_id)
    if delivery is None:
        return
    try:
        channel, config = _config_for_channel(db, delivery)
        payload = _delivery_payload(db, delivery)
        send_channel(config, channel.type, payload, channel.template)
    except Exception as exc:
        error = _error_text(exc)
        if isinstance(exc, PermanentDeliveryError):
            # Mark the row terminal so the claim query cannot pick it up again.
            _finish(
                db,
                delivery_id,
                claimed,
                status="failed",
                error=error,
                next_attempt_at=now,
                now=now,
                attempts_override=MAX_ATTEMPTS,
            )
            outcome = "failed"
        elif claimed >= MAX_ATTEMPTS:
            _finish(
                db,
                delivery_id,
                claimed,
                status="failed",
                error=error,
                next_attempt_at=now,
                now=now,
            )
            outcome = "failed"
        else:
            delay = min(
                BACKOFF_BASE_SECONDS * 2 ** (claimed - 1),
                BACKOFF_MAX_SECONDS,
            )
            _finish(
                db,
                delivery_id,
                claimed,
                status="failed",
                error=error,
                next_attempt_at=now + timedelta(seconds=delay),
                now=now,
            )
            outcome = "retry"
        metrics.add_delivery(outcome)
        return
    _finish(
        db,
        delivery_id,
        claimed,
        status="sent",
        error=None,
        next_attempt_at=now,
        now=now,
    )
    metrics.add_delivery("sent")


def process_due_deliveries(
    db: Session, limit: int = 50, now: datetime | None = None
) -> int:
    """Process up to ``limit`` due delivery rows and return how many were attempted.

    ``MAX_ATTEMPTS`` is five total attempts (the initial send plus four
    retries) with 30/60/120/240-second backoff.  Each row is claimed with a
    compare-and-swap on ``attempts`` plus a short lease, so concurrent workers
    (SQLite included) cannot both send it.  When ``now`` is omitted it is
    refreshed for every claim/attempt rather than pinned to the batch start.
    """
    supplied_now = now
    processed = 0
    while processed < limit:
        current = supplied_now or datetime.now(UTC)
        if current.tzinfo is None:
            current = current.replace(tzinfo=UTC)
        query_now = _query_dt(db, current)
        claim = _claim_one(db, query_now, current)
        if claim is None:
            break
        if claim is False:
            continue
        delivery_id, claimed = claim
        _attempt(db, delivery_id, claimed, current)
        processed += 1
    return processed
