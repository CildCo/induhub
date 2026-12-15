import pytest

from induhub.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_round_trip():
    hashed = hash_password("secret")
    assert hashed != "secret"
    assert verify_password("secret", hashed) is True
    assert verify_password("wrong", hashed) is False


def test_access_token_round_trip():
    token = create_access_token(42)
    assert decode_access_token(token).user_id == 42


def test_access_token_rejects_tampering():
    token = create_access_token(42)
    with pytest.raises(ValueError):
        decode_access_token(token + "x")
