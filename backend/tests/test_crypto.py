"""Config encryption helpers."""

from __future__ import annotations

import pytest

from induhub.core.crypto import (
    ENCRYPTED_PREFIX,
    decrypt_json,
    decrypt_text,
    encrypt_json,
    encrypt_text,
)


def test_json_round_trip_is_prefixed_and_not_plaintext():
    payload = {"host": "10.0.0.5", "password": "secret"}
    stored = encrypt_json(payload)
    assert stored.startswith(ENCRYPTED_PREFIX)
    assert "secret" not in stored
    assert decrypt_json(stored) == payload


def test_legacy_plaintext_config_is_returned_unchanged():
    payload = {"host": "10.0.0.5"}
    assert decrypt_json(payload) is payload


def test_text_round_trip_and_plaintext_passthrough():
    stored = encrypt_text("oc_token")
    assert stored.startswith(ENCRYPTED_PREFIX)
    assert decrypt_text(stored) == "oc_token"
    assert decrypt_text("plain") == "plain"


def test_undecryptable_value_raises():
    with pytest.raises(ValueError):
        decrypt_text(ENCRYPTED_PREFIX + "not-a-token")
