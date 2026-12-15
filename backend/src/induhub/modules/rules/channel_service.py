"""Notification channel CRUD, validation, redaction and synchronous tests."""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.rules import delivery
from induhub.modules.rules.crypto import (
    ChannelCryptoError,
    decrypt_config,
    encrypt_config,
)
from induhub.modules.rules.models import (
    NotificationChannel,
    NotificationDelivery,
    Rule,
)

LIST_DEFAULT = 20
LIST_MAX = 200
MAX_CONFIG_BYTES = 4096
MAX_URL_LENGTH = 2048
MAX_HEADERS = 20
MAX_RECIPIENTS = 20
WEBHOOK_METHODS = frozenset({"POST", "PUT", "PATCH"})
_HOP_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "upgrade",
        "expect",
    }
)
_HEADER_NAME = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _fail(field: str, reason: str) -> None:
    raise AppError(
        "VALID_CHANNEL",
        "通知渠道校验失败",
        status_code=422,
        details={"field": field, "reason": reason},
    )


def _mapping(value, field: str) -> dict:
    if not isinstance(value, dict):
        _fail(field, "必须是对象")
    return value


def _reject_unknown(value: dict, allowed: set[str], prefix: str) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        _fail(f"{prefix}.{unknown[0]}", "未知字段")


def _validate_webhook(config: dict) -> dict:
    _reject_unknown(config, {"url", "headers", "method"}, "config")
    url = config.get("url")
    if not isinstance(url, str) or not 8 <= len(url) <= MAX_URL_LENGTH:
        _fail("config.url", "URL 长度或类型无效")
    if _CONTROL.search(url):
        _fail("config.url", "URL 不能包含控制字符")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        _fail("config.url", "URL 格式无效")
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        _fail("config.url", "URL 必须是 http/https")
    if parsed.username or parsed.password:
        _fail("config.url", "URL 不能包含凭据")
    if port is not None and not 1 <= port <= 65535:
        _fail("config.url", "URL 端口无效")

    headers = config.get("headers", {})
    headers = _mapping(headers, "config.headers")
    if len(headers) > MAX_HEADERS:
        _fail("config.headers", f"请求头不能超过 {MAX_HEADERS} 个")
    normalized_headers: dict[str, str] = {}
    for name, value in headers.items():
        if (
            not isinstance(name, str)
            or len(name) > 128
            or not _HEADER_NAME.fullmatch(name)
        ):
            _fail("config.headers", "请求头名称无效")
        if name.lower() in _HOP_HEADERS:
            _fail(f"config.headers.{name}", "不允许设置逐跳/框架请求头")
        if (
            not isinstance(value, str)
            or not 1 <= len(value) <= 1024
            or not all(0x20 <= ord(char) <= 0x7E for char in value)
        ):
            _fail(f"config.headers.{name}", "请求头值必须是可见 ASCII")
        normalized_headers[name] = value

    method = config.get("method", "POST")
    if not isinstance(method, str) or method.upper() not in WEBHOOK_METHODS:
        _fail("config.method", "请求方法必须是 POST、PUT 或 PATCH")
    return {
        "url": url,
        "headers": normalized_headers,
        "method": method.upper(),
    }


def _validate_email(config: dict) -> dict:
    _reject_unknown(config, {"to", "subject"}, "config")
    recipients = config.get("to")
    if not isinstance(recipients, list):
        _fail("config.to", "收件人必须是列表")
    if not 1 <= len(recipients) <= MAX_RECIPIENTS:
        _fail("config.to", f"收件人数量必须在 1-{MAX_RECIPIENTS} 之间")
    normalized: list[str] = []
    for index, address in enumerate(recipients):
        if not isinstance(address, str):
            _fail(f"config.to[{index}]", "收件人必须是字符串")
        try:
            valid = validate_email(address, check_deliverability=False)
        except EmailNotValidError:
            _fail(f"config.to[{index}]", "收件人邮箱无效")
        normalized.append(valid.normalized)
    result = {"to": normalized}
    subject = config.get("subject")
    if subject is not None:
        if (
            not isinstance(subject, str)
            or not 1 <= len(subject) <= 200
            or _CONTROL.search(subject)
        ):
            _fail("config.subject", "邮件主题无效")
        result["subject"] = subject
    return result


def normalize_config(channel_type: str, config) -> dict:
    if channel_type == "webhook":
        return _validate_webhook(_mapping(config, "config"))
    if channel_type == "email":
        return _validate_email(_mapping(config, "config"))
    _fail("type", "必须是 webhook 或 email")


def _encrypted_config(channel_type: str, config, secret: str | None = None) -> str:
    normalized = normalize_config(channel_type, config)
    encoded = json.dumps(
        normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    if len(encoded.encode("utf-8")) > MAX_CONFIG_BYTES:
        _fail("config", f"配置不能超过 {MAX_CONFIG_BYTES} 字节")
    token = encrypt_config(normalized, secret)
    if len(token) > MAX_CONFIG_BYTES:
        _fail("config", "加密后的配置过大")
    return token


def _mask_email(address: str) -> str:
    local, _, domain = address.partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}" if local else f"***@{domain}"


def redacted_summary(channel_type: str, config: dict) -> dict:
    if channel_type == "webhook":
        try:
            parsed = urlsplit(config.get("url", ""))
        except ValueError:
            return {"kind": "webhook", "unavailable": True}
        return {
            "kind": "webhook",
            "host": parsed.hostname,
            "path_configured": parsed.path not in ("", "/"),
            "method": config.get("method"),
            "headers_configured": bool(config.get("headers")),
        }
    recipients = [_mask_email(item) for item in config.get("to", [])]
    return {
        "kind": "email",
        "recipients": recipients,
        "subject": config.get("subject"),
    }


def channel_out(channel: NotificationChannel) -> dict:
    try:
        config = decrypt_config(channel.config_encrypted)
    except ChannelCryptoError:
        summary = {"kind": channel.type, "unavailable": True}
    else:
        summary = redacted_summary(channel.type, config)
    return {
        "id": channel.id,
        "name": channel.name,
        "type": channel.type,
        "enabled": channel.enabled,
        "template": channel.template or {},
        "created_at": channel.created_at,
        "summary": summary,
    }


def _channel_or_error(db: Session, tenant_id: int, channel_id: int) -> NotificationChannel:
    channel = db.get(NotificationChannel, channel_id)
    if channel is None:
        raise AppError(
            "NOT_FOUND_NOTIFICATION_CHANNEL", "通知渠道不存在", status_code=404
        )
    if channel.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return channel


def list_channels(
    db: Session,
    tenant_id: int,
    *,
    type: str | None = None,
    enabled: bool | None = None,
    page: int = 1,
    limit: int = LIST_DEFAULT,
) -> tuple[list[NotificationChannel], int]:
    query = select(NotificationChannel).where(
        NotificationChannel.tenant_id == tenant_id
    )
    if type is not None:
        query = query.where(NotificationChannel.type == type)
    if enabled is not None:
        query = query.where(NotificationChannel.enabled.is_(enabled))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(NotificationChannel.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def get_channel(db: Session, tenant_id: int, channel_id: int) -> NotificationChannel:
    return _channel_or_error(db, tenant_id, channel_id)


def _normalize_template(value) -> dict:
    if not isinstance(value, dict):
        raise AppError("VALID_CHANNEL_TEMPLATE", "模板必须是对象", status_code=422)
    allowed = {"subject", "body"}
    unknown = set(value) - allowed
    if unknown:
        raise AppError(
            "VALID_CHANNEL_TEMPLATE",
            "模板只支持 subject 和 body",
            status_code=422,
            details={"unknown": sorted(unknown)},
        )
    result: dict[str, str] = {}
    for key, item in value.items():
        if item is None:
            continue
        if not isinstance(item, str) or len(item) > 4000:
            raise AppError(
                "VALID_CHANNEL_TEMPLATE",
                f"{key} 必须是不超过 4000 字的字符串",
                status_code=422,
            )
        result[key] = item
    return result


def create_channel(
    db: Session,
    tenant_id: int,
    payload,
    created_by: int | None,
) -> NotificationChannel:
    channel = NotificationChannel(
        tenant_id=tenant_id,
        name=payload.name,
        type=payload.type,
        config_encrypted=_encrypted_config(payload.type, payload.config),
        template=_normalize_template(payload.template),
        enabled=payload.enabled,
        created_by=created_by,
    )
    db.add(channel)
    db.commit()
    return channel


def _enabled_rules_for_channel(
    db: Session, tenant_id: int, channel_id: int
) -> list[Rule]:
    rules = db.scalars(
        select(Rule)
        .where(Rule.tenant_id == tenant_id, Rule.enabled.is_(True))
        .order_by(Rule.id)
    ).all()
    referenced: list[Rule] = []
    for rule in rules:
        for action in rule.actions or []:
            if (
                isinstance(action, dict)
                and action.get("type") == "notify"
                and channel_id in (action.get("channel_ids") or [])
            ):
                referenced.append(rule)
                break
    return referenced


def _reject_if_rules_use_channel(
    db: Session, tenant_id: int, channel_id: int
) -> None:
    rules = _enabled_rules_for_channel(db, tenant_id, channel_id)
    if not rules:
        return
    names = ", ".join(f"{rule.name} (#{rule.id})" for rule in rules)
    raise AppError(
        "CHANNEL_IN_USE",
        f"通知渠道被启用规则引用, 请先停用规则: {names}",
        status_code=409,
        details={
            "rules": [{"id": rule.id, "name": rule.name} for rule in rules]
        },
    )


def update_channel(
    db: Session, tenant_id: int, channel_id: int, payload
) -> NotificationChannel:
    channel = _channel_or_error(db, tenant_id, channel_id)
    if payload.enabled is False:
        _reject_if_rules_use_channel(db, tenant_id, channel_id)
    channel.name = payload.name
    channel.type = payload.type
    channel.config_encrypted = _encrypted_config(payload.type, payload.config)
    channel.template = _normalize_template(payload.template)
    channel.enabled = payload.enabled
    db.commit()
    return channel


def patch_channel(
    db: Session, tenant_id: int, channel_id: int, payload
) -> NotificationChannel:
    channel = _channel_or_error(db, tenant_id, channel_id)
    if payload.enabled is False:
        _reject_if_rules_use_channel(db, tenant_id, channel_id)
    if payload.name is not None:
        channel.name = payload.name
    if payload.enabled is not None:
        channel.enabled = payload.enabled
    if payload.config is not None:
        channel.config_encrypted = _encrypted_config(
            channel.type, payload.config
        )
    if payload.template is not None:
        channel.template = _normalize_template(payload.template)
    db.commit()
    return channel


def delete_channel(db: Session, tenant_id: int, channel_id: int) -> None:
    """Delete a channel; referenced delivery rows make this a 409.

    Operators can disable the channel instead when delivery history exists.
    """
    channel = _channel_or_error(db, tenant_id, channel_id)
    _reject_if_rules_use_channel(db, tenant_id, channel_id)
    if db.scalar(
        select(NotificationDelivery.id)
        .where(
            NotificationDelivery.tenant_id == tenant_id,
            NotificationDelivery.channel_id == channel_id,
        )
        .limit(1)
    ) is not None:
        raise AppError(
            "CONFLICT_CHANNEL_IN_USE",
            "通知渠道已有投递记录; 请停用而不是删除",
            status_code=409,
        )
    db.delete(channel)
    db.commit()


def send_test(db: Session, tenant_id: int, channel_id: int) -> tuple[bool, str | None]:
    channel = _channel_or_error(db, tenant_id, channel_id)
    if not channel.enabled:
        raise AppError(
            "CHANNEL_DISABLED",
            "通知渠道已停用, 无法测试",
            status_code=409,
        )
    try:
        config = decrypt_config(channel.config_encrypted)
    except ChannelCryptoError as exc:
        raise AppError(
            "CHANNEL_CRYPTO_UNAVAILABLE",
            "通知渠道配置无法解密",
            status_code=503,
        ) from exc
    try:
        return delivery.test_channel(channel, config)
    except delivery.SMTPUnavailableError as exc:
        raise AppError(
            "CHANNEL_SMTP_UNAVAILABLE",
            "SMTP 未配置",
            status_code=503,
        ) from exc
