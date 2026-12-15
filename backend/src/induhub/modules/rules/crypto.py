"""Encryption for notification channel configuration at rest.

The Fernet key is derived with HKDF-SHA256 from ``INDUHUB_CHANNEL_SECRET`` when
set, otherwise from the JWT secret.  Changing either secret makes existing
channel configs undecryptable by design.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from induhub.core.config import settings

_HKDF_SALT = b"induhub-notification-channel"
_HKDF_INFO = b"induhub-notification-channel-v1"


class ChannelCryptoError(ValueError):
    """Raised when channel config cannot be encrypted or decrypted."""


def _secret_material(secret: str | None = None) -> str:
    return secret or settings.channel_secret or settings.jwt_secret


def _fernet(secret: str | None = None) -> Fernet:
    material = _secret_material(secret)
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=_HKDF_INFO,
    ).derive(material.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_config(config: dict[str, Any], secret: str | None = None) -> str:
    payload = json.dumps(
        config, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return _fernet(secret).encrypt(payload.encode("utf-8")).decode("ascii")


def decrypt_config(token: str, secret: str | None = None) -> dict[str, Any]:
    try:
        payload = _fernet(secret).decrypt(token.encode("ascii"))
        config = json.loads(payload.decode("utf-8"))
    except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
        raise ChannelCryptoError("channel config cannot be decrypted") from exc
    if not isinstance(config, dict):
        raise ChannelCryptoError("channel config is not an object")
    return config
