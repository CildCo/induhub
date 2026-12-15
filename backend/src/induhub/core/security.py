from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from induhub.core.config import settings

_hasher = PasswordHasher()


@dataclass(frozen=True)
class TokenPayload:
    user_id: int
    tenant_id: int | None


def hash_password(raw: str) -> str:
    return _hasher.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, raw)
    except VerifyMismatchError:
        return False


def create_access_token(user_id: int, tenant_id: int | None = None) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "tenant_id": tenant_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> TokenPayload:
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        raw_tenant_id = payload.get("tenant_id")
        return TokenPayload(
            user_id=int(payload["sub"]),
            tenant_id=int(raw_tenant_id) if raw_tenant_id is not None else None,
        )
    except Exception as exc:
        raise ValueError("invalid token") from exc
