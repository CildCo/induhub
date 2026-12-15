"""Application-level encryption for stored collector and channel config.

The platform keeps a single external key in ``INDUHUB_CONFIG_KEY``. Values are
encrypted with Fernet and tagged with a version prefix so legacy plaintext
rows remain readable during a rolling upgrade.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import JSON
from sqlalchemy.types import TypeDecorator

from induhub.core.config import settings

ENCRYPTED_PREFIX = "enc:v1:"


def _fernet_for(raw_key: str) -> Fernet:
    raw = (raw_key or "").strip()
    if not raw:
        raise RuntimeError("INDUHUB_CONFIG_KEY is not configured")
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _fernet() -> Fernet:
    return _fernet_for(settings.config_key)


def encrypt_text(value: str) -> str:
    return encrypt_text_with_key(value, settings.config_key)


def encrypt_text_with_key(value: str, key: str) -> str:
    return (
        ENCRYPTED_PREFIX
        + _fernet_for(key).encrypt(value.encode("utf-8")).decode("ascii")
    )


def decrypt_text(value: str) -> str:
    return decrypt_text_with_key(value, settings.config_key)


def decrypt_text_with_key(value: str, key: str) -> str:
    if not value.startswith(ENCRYPTED_PREFIX):
        return value
    try:
        raw = _fernet_for(key).decrypt(value[len(ENCRYPTED_PREFIX) :].encode("ascii"))
    except InvalidToken as exc:
        raise ValueError("stored value cannot be decrypted with the given key") from exc
    return raw.decode("utf-8")


def encrypt_json(value: Any) -> str:
    return encrypt_json_with_key(value, settings.config_key)


def encrypt_json_with_key(value: Any, key: str) -> str:
    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return ENCRYPTED_PREFIX + _fernet_for(key).encrypt(payload).decode("ascii")


def decrypt_json(value: Any) -> Any:
    return decrypt_json_with_key(value, settings.config_key)


def decrypt_json_with_key(value: Any, key: str) -> Any:
    if not isinstance(value, str) or not value.startswith(ENCRYPTED_PREFIX):
        return value
    try:
        raw = _fernet_for(key).decrypt(value[len(ENCRYPTED_PREFIX) :].encode("ascii"))
    except InvalidToken as exc:
        raise ValueError("stored config cannot be decrypted with the given key") from exc
    return json.loads(raw.decode("utf-8"))


class EncryptedJSON(TypeDecorator):
    """JSON column that encrypts at rest and accepts legacy plaintext."""

    impl = JSON
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> Any:
        if value is None:
            return None
        return encrypt_json(value)

    def process_result_value(self, value: Any, dialect) -> Any:
        if value is None:
            return None
        return decrypt_json(value)
