"""OIDC discovery, login, callback exchange and provider administration."""

from __future__ import annotations

import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.core.principal import ensure_active_tenant
from induhub.core.security import create_access_token, hash_password
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.quota import service as quota_service
from induhub.modules.rules.crypto import (
    ChannelCryptoError,
    decrypt_config,
    encrypt_config,
)
from induhub.modules.sso.models import SsoProvider
from induhub.modules.tenant.models import Tenant

logger = logging.getLogger(__name__)

STATE_TTL_SECONDS = 600
STATE_PURPOSE = "sso_state"
HTTP_TIMEOUT_SECONDS = 10.0
DEFAULT_NEXT_PATH = "/overview"
DEFAULT_SCOPES = "openid email profile"
MAX_USERNAME_LENGTH = 64

# Only asymmetric algorithms are accepted for id_token signatures; HS* would
# let a provider sign tokens with a shared secret we cannot bind to a JWKS.
_ID_TOKEN_ALGORITHMS = frozenset(
    {
        "RS256",
        "RS384",
        "RS512",
        "ES256",
        "ES384",
        "ES512",
        "PS256",
        "PS384",
        "PS512",
        "EdDSA",
    }
)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_WHITESPACE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# HTTP boundary
# ---------------------------------------------------------------------------


def _http_client() -> httpx.Client:
    """Build the short-timeout client used for every provider call.

    Tests replace this factory (and therefore httpx) so no OIDC call leaves
    the process.
    """
    return httpx.Client(timeout=HTTP_TIMEOUT_SECONDS)


def _endpoint(config: dict, name: str, *, required: bool = True) -> str | None:
    value = config.get(name)
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.startswith(("http://", "https://")):
        raise AppError(
            "SSO_DISCOVERY_INVALID",
            "OIDC 发现文档缺少有效端点",
            status_code=502,
            details={"field": name},
        )
    return value


def discover(provider: SsoProvider) -> dict:
    """Fetch and validate the provider's OpenID discovery document."""
    url = provider.issuer.rstrip("/") + "/.well-known/openid-configuration"
    try:
        with _http_client() as client:
            response = client.get(url)
            response.raise_for_status()
            config = response.json()
    except httpx.HTTPError as exc:
        raise AppError(
            "SSO_DISCOVERY_FAILED", "无法连接 OIDC 提供方", status_code=502
        ) from exc
    except ValueError as exc:
        raise AppError(
            "SSO_DISCOVERY_INVALID", "OIDC 发现文档无效", status_code=502
        ) from exc
    if not isinstance(config, dict):
        raise AppError(
            "SSO_DISCOVERY_INVALID", "OIDC 发现文档无效", status_code=502
        )
    _endpoint(config, "authorization_endpoint")
    _endpoint(config, "token_endpoint")
    return config


def test_provider(provider: SsoProvider) -> dict:
    """Perform discovery and report a secret-free summary."""
    try:
        config = discover(provider)
    except AppError as exc:
        return {
            "ok": False,
            "issuer": provider.issuer,
            "authorization_endpoint": None,
            "token_endpoint": None,
            "error": exc.message,
        }
    return {
        "ok": True,
        "issuer": config.get("issuer") or provider.issuer,
        "authorization_endpoint": config.get("authorization_endpoint"),
        "token_endpoint": config.get("token_endpoint"),
        "error": None,
    }


# ---------------------------------------------------------------------------
# Secrets and serialization
# ---------------------------------------------------------------------------


def _encrypt_secret(secret: str) -> str:
    return encrypt_config({"client_secret": secret})


def _decrypt_secret(provider: SsoProvider) -> str:
    try:
        config = decrypt_config(provider.client_secret_encrypted)
    except ChannelCryptoError as exc:
        raise AppError(
            "SSO_SECRET_UNAVAILABLE",
            "SSO 客户端密钥不可用, 请重新保存",
            status_code=503,
        ) from exc
    secret = config.get("client_secret")
    if not isinstance(secret, str) or not secret:
        raise AppError(
            "SSO_SECRET_UNAVAILABLE",
            "SSO 客户端密钥不可用, 请重新保存",
            status_code=503,
        )
    return secret


def _has_secret(provider: SsoProvider) -> bool:
    try:
        return bool(decrypt_config(provider.client_secret_encrypted).get("client_secret"))
    except ChannelCryptoError:
        return False


def serialize_provider(provider: SsoProvider) -> dict:
    """Serialize a provider without ever returning the client secret."""
    return {
        "id": provider.id,
        "code": provider.code,
        "name": provider.name,
        "issuer": provider.issuer,
        "client_id": provider.client_id,
        "scopes": provider.scopes,
        "default_role_code": provider.default_role_code,
        "auto_create_users": provider.auto_create_users,
        "enabled": provider.enabled,
        "has_client_secret": _has_secret(provider),
        "created_at": provider.created_at,
        "updated_at": provider.updated_at,
    }


# ---------------------------------------------------------------------------
# Admin CRUD
# ---------------------------------------------------------------------------


def _tenant_provider(
    db: Session, tenant_id: int, provider_id: int
) -> SsoProvider:
    provider = db.get(SsoProvider, provider_id)
    if provider is None:
        raise AppError(
            "NOT_FOUND_SSO_PROVIDER", "SSO 提供方不存在", status_code=404
        )
    if provider.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return provider


def get_provider(
    db: Session, tenant_id: int, provider_id: int
) -> SsoProvider:
    return _tenant_provider(db, tenant_id, provider_id)


def _code_conflict() -> AppError:
    return AppError(
        "CONFLICT_SSO_PROVIDER_CODE", "SSO 提供方编码已存在", status_code=409
    )


def list_providers(db: Session, tenant_id: int) -> list[dict]:
    rows = db.scalars(
        select(SsoProvider)
        .where(SsoProvider.tenant_id == tenant_id)
        .order_by(SsoProvider.id)
    ).all()
    return [serialize_provider(row) for row in rows]


def create_provider(db: Session, tenant_id: int, payload) -> SsoProvider:
    existing = db.scalar(
        select(SsoProvider.id).where(
            SsoProvider.tenant_id == tenant_id,
            SsoProvider.code == payload.code,
        )
    )
    if existing is not None:
        raise _code_conflict()
    provider = SsoProvider(
        tenant_id=tenant_id,
        code=payload.code,
        name=payload.name,
        issuer=payload.issuer,
        client_id=payload.client_id,
        client_secret_encrypted=_encrypt_secret(payload.client_secret),
        scopes=payload.scopes,
        default_role_code=payload.default_role_code,
        auto_create_users=payload.auto_create_users,
        enabled=payload.enabled,
    )
    db.add(provider)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _code_conflict() from None
    return provider


def update_provider(
    db: Session, tenant_id: int, provider_id: int, payload
) -> SsoProvider:
    provider = _tenant_provider(db, tenant_id, provider_id)
    fields = payload.model_fields_set
    if "code" in fields and payload.code is not None:
        if payload.code != provider.code and db.scalar(
            select(SsoProvider.id).where(
                SsoProvider.tenant_id == tenant_id,
                SsoProvider.code == payload.code,
                SsoProvider.id != provider_id,
            )
        ) is not None:
            raise _code_conflict()
        provider.code = payload.code
    if "name" in fields and payload.name is not None:
        provider.name = payload.name
    if "issuer" in fields and payload.issuer is not None:
        provider.issuer = payload.issuer
    if "client_id" in fields and payload.client_id is not None:
        provider.client_id = payload.client_id
    if "client_secret" in fields and payload.client_secret:
        provider.client_secret_encrypted = _encrypt_secret(payload.client_secret)
    if "scopes" in fields and payload.scopes is not None:
        provider.scopes = payload.scopes
    if "default_role_code" in fields:
        provider.default_role_code = payload.default_role_code
    if "auto_create_users" in fields and payload.auto_create_users is not None:
        provider.auto_create_users = payload.auto_create_users
    if "enabled" in fields and payload.enabled is not None:
        provider.enabled = payload.enabled
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _code_conflict() from None
    return provider


def delete_provider(db: Session, tenant_id: int, provider_id: int) -> None:
    provider = _tenant_provider(db, tenant_id, provider_id)
    db.delete(provider)
    db.commit()


# ---------------------------------------------------------------------------
# State, login and callback
# ---------------------------------------------------------------------------


def _safe_next(value) -> str:
    """Only accept a same-origin absolute path as the post-login target."""
    if not isinstance(value, str):
        return DEFAULT_NEXT_PATH
    value = value.strip()
    if (
        not value
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or _CONTROL_CHARS.search(value)
    ):
        return DEFAULT_NEXT_PATH
    return value[:2048]


def create_state(provider_id: int, next_path: str) -> tuple[str, str]:
    """Return a signed state token and its nonce (expires in 10 minutes)."""
    now = datetime.now(UTC)
    nonce = secrets.token_urlsafe(24)
    payload = {
        "purpose": STATE_PURPOSE,
        "provider_id": provider_id,
        "nonce": nonce,
        "next": _safe_next(next_path),
        "iat": now,
        "exp": now + timedelta(seconds=STATE_TTL_SECONDS),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    return token, nonce


def decode_state(state: str) -> dict:
    try:
        payload = jwt.decode(
            state,
            settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(
            "SSO_STATE_INVALID", "登录状态无效或已过期", status_code=400
        ) from exc
    provider_id = payload.get("provider_id")
    nonce = payload.get("nonce")
    issued = payload.get("iat")
    expires = payload.get("exp")
    if (
        payload.get("purpose") != STATE_PURPOSE
        or not isinstance(provider_id, int)
        or not isinstance(nonce, str)
        or not nonce
        or not isinstance(issued, int | float)
        or not isinstance(expires, int | float)
        or expires - issued > STATE_TTL_SECONDS
    ):
        raise AppError(
            "SSO_STATE_INVALID", "登录状态无效或已过期", status_code=400
        )
    return payload


def redirect_uri() -> str:
    return (
        settings.public_url.rstrip("/")
        + settings.api_prefix
        + "/auth/sso/callback"
    )


def _public_provider(
    db: Session, provider_id: int, *, require_enabled: bool
) -> SsoProvider:
    provider = db.get(SsoProvider, provider_id)
    if provider is None or (require_enabled and not provider.enabled):
        raise AppError(
            "NOT_FOUND_SSO_PROVIDER", "SSO 提供方不存在", status_code=404
        )
    return provider


def build_login_url(db: Session, provider_id: int, next_path: str) -> str:
    provider = _public_provider(db, provider_id, require_enabled=True)
    ensure_active_tenant(db, provider.tenant_id)
    config = discover(provider)
    endpoint = _endpoint(config, "authorization_endpoint")
    state, nonce = create_state(provider.id, next_path)
    params = {
        "response_type": "code",
        "client_id": provider.client_id,
        "redirect_uri": redirect_uri(),
        "scope": provider.scopes or DEFAULT_SCOPES,
        "state": state,
        "nonce": nonce,
    }
    separator = "&" if "?" in endpoint else "?"
    return endpoint + separator + urlencode(params)


def exchange_code(
    provider: SsoProvider, code: str, config: dict
) -> dict:
    endpoint = _endpoint(config, "token_endpoint")
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(),
        "client_id": provider.client_id,
        "client_secret": _decrypt_secret(provider),
    }
    try:
        with _http_client() as client:
            response = client.post(
                endpoint, data=data, headers={"Accept": "application/json"}
            )
            response.raise_for_status()
            tokens = response.json()
    except httpx.HTTPError as exc:
        raise AppError(
            "SSO_TOKEN_EXCHANGE_FAILED", "OIDC 令牌交换失败", status_code=502
        ) from exc
    except ValueError as exc:
        raise AppError(
            "SSO_TOKEN_EXCHANGE_FAILED", "OIDC 令牌交换失败", status_code=502
        ) from exc
    if not isinstance(tokens, dict) or not (
        tokens.get("id_token") or tokens.get("access_token")
    ):
        raise AppError(
            "SSO_TOKEN_EXCHANGE_FAILED", "OIDC 令牌交换失败", status_code=502
        )
    return tokens


def _verify_id_token(
    id_token: str,
    config: dict,
    provider: SsoProvider,
    nonce: str,
) -> dict:
    jwks_uri = _endpoint(config, "jwks_uri")
    try:
        header = jwt.get_unverified_header(id_token)
    except jwt.PyJWTError as exc:
        raise AppError(
            "SSO_ID_TOKEN_INVALID", "OIDC 身份令牌无效", status_code=400
        ) from exc
    algorithm = header.get("alg")
    if algorithm not in _ID_TOKEN_ALGORITHMS:
        raise AppError(
            "SSO_ID_TOKEN_INVALID", "OIDC 身份令牌算法不受信任", status_code=400
        )
    issuer = config.get("issuer") or provider.issuer
    try:
        signing_key = jwt.PyJWKClient(
            jwks_uri, timeout=HTTP_TIMEOUT_SECONDS
        ).get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=[algorithm],
            audience=provider.client_id,
            issuer=issuer,
            options={"require": ["exp", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(
            "SSO_ID_TOKEN_INVALID", "OIDC 身份令牌无效", status_code=400
        ) from exc
    if claims.get("nonce") != nonce:
        raise AppError(
            "SSO_ID_TOKEN_INVALID", "OIDC 身份令牌 nonce 不匹配", status_code=400
        )
    return claims


def _fetch_userinfo(config: dict, access_token: str) -> dict:
    endpoint = _endpoint(config, "userinfo_endpoint")
    try:
        with _http_client() as client:
            response = client.get(
                endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            response.raise_for_status()
            claims = response.json()
    except httpx.HTTPError as exc:
        raise AppError(
            "SSO_USERINFO_FAILED", "OIDC 用户信息获取失败", status_code=502
        ) from exc
    except ValueError as exc:
        raise AppError(
            "SSO_USERINFO_FAILED", "OIDC 用户信息获取失败", status_code=502
        ) from exc
    if not isinstance(claims, dict):
        raise AppError(
            "SSO_USERINFO_FAILED", "OIDC 用户信息获取失败", status_code=502
        )
    return claims


def _profile(
    provider: SsoProvider, tokens: dict, config: dict, nonce: str
) -> dict:
    id_token = tokens.get("id_token")
    if id_token:
        if not isinstance(id_token, str):
            raise AppError(
                "SSO_ID_TOKEN_INVALID", "OIDC 身份令牌无效", status_code=400
            )
        claims = _verify_id_token(id_token, config, provider, nonce)
    else:
        access_token = tokens.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise AppError(
                "SSO_TOKEN_EXCHANGE_FAILED", "OIDC 令牌交换失败", status_code=502
            )
        claims = _fetch_userinfo(config, access_token)
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise AppError(
            "SSO_PROFILE_INVALID", "OIDC 用户信息缺少 sub", status_code=400
        )
    return claims


def _claim(claims: dict, key: str) -> str | None:
    value = claims.get(key)
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return None


def _username_base(
    preferred_username: str | None,
    email: str | None,
    name: str | None,
    subject: str,
) -> str:
    base = (
        preferred_username
        or (email.split("@", 1)[0] if email and "@" in email else None)
        or name
        or f"sso_{subject}"
    )
    base = _WHITESPACE.sub("_", base).strip("_")
    if not base:
        base = f"sso_{subject}"
    return base[:MAX_USERNAME_LENGTH]


def _unique_username(db: Session, base: str) -> str:
    candidate = base
    suffix = 2
    while db.scalar(select(User.id).where(User.username == candidate)) is not None:
        suffix_text = f"_{suffix}"
        candidate = base[: MAX_USERNAME_LENGTH - len(suffix_text)] + suffix_text
        suffix += 1
    return candidate


def _find_user(
    db: Session, tenant_id: int, email: str | None, preferred_username: str | None
) -> User | None:
    conditions = []
    if email:
        conditions.append(User.email == email)
    if preferred_username:
        conditions.append(User.username == preferred_username)
    if not conditions:
        return None
    return db.scalar(
        select(User)
        .where(User.tenant_id == tenant_id, or_(*conditions))
        .order_by(User.id)
        .limit(1)
    )


def find_or_create_user(
    db: Session, provider: SsoProvider, claims: dict
) -> User:
    ensure_active_tenant(db, provider.tenant_id)
    email = _claim(claims, "email")
    preferred_username = _claim(claims, "preferred_username")
    display_name = _claim(claims, "name")
    subject = _claim(claims, "sub") or "unknown"
    if email is not None:
        email = email[:255]

    user = _find_user(db, provider.tenant_id, email, preferred_username)
    if user is not None:
        if user.status != "active":
            raise AppError(
                "SSO_USER_DISABLED", "用户已停用", status_code=403
            )
        return user
    if not provider.auto_create_users:
        raise AppError(
            "SSO_USER_NOT_FOUND", "用户不存在且未开启自动创建", status_code=403
        )

    role = None
    if provider.default_role_code:
        role = db.scalar(
            select(Role).where(
                Role.tenant_id == provider.tenant_id,
                Role.code == provider.default_role_code,
            )
        )
        if role is None:
            raise AppError(
                "SSO_ROLE_MISSING",
                "SSO 默认角色不存在",
                status_code=400,
                details={"role_code": provider.default_role_code},
            )

    quota_service.lock_tenant(db, provider.tenant_id)
    quota_service.ensure_limit(db, provider.tenant_id, "max_users")
    user = User(
        tenant_id=provider.tenant_id,
        username=_unique_username(
            db,
            _username_base(preferred_username, email, display_name, subject),
        ),
        email=email,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        status="active",
    )
    db.add(user)
    try:
        db.flush()
        if role is not None:
            db.add(
                UserRole(
                    tenant_id=provider.tenant_id,
                    user_id=user.id,
                    role_id=role.id,
                    scope_type="tenant",
                    scope_id=provider.tenant_id,
                )
            )
        db.commit()
    except IntegrityError:
        # A concurrent callback may have provisioned the same identity.
        db.rollback()
        existing = _find_user(
            db, provider.tenant_id, email, preferred_username
        )
        if existing is not None and existing.status == "active":
            return existing
        raise AppError(
            "SSO_USER_CONFLICT", "SSO 用户自动创建冲突", status_code=409
        ) from None
    if role is None:
        logger.info(
            "sso: auto-created user %s without a default role (provider %s)",
            user.id,
            provider.id,
        )
    return user


def callback(db: Session, code: str, state: str) -> str:
    """Complete the authorization-code flow and return the SPA redirect."""
    payload = decode_state(state)
    provider = _public_provider(
        db, int(payload["provider_id"]), require_enabled=True
    )
    ensure_active_tenant(db, provider.tenant_id)
    config = discover(provider)
    tokens = exchange_code(provider, code, config)
    claims = _profile(provider, tokens, config, str(payload["nonce"]))
    user = find_or_create_user(db, provider, claims)
    access_token = create_access_token(user.id, user.tenant_id)
    fragment = urlencode(
        {"token": access_token, "next": _safe_next(payload.get("next"))}
    )
    return settings.public_url.rstrip("/") + "/sso/callback#" + fragment


# ---------------------------------------------------------------------------
# Public provider directory
# ---------------------------------------------------------------------------


def list_public_providers(db: Session) -> list[dict]:
    rows = db.scalars(
        select(SsoProvider)
        .join(Tenant, Tenant.id == SsoProvider.tenant_id)
        .where(SsoProvider.enabled.is_(True), Tenant.status == "active")
        .order_by(SsoProvider.id)
    ).all()
    return [
        {"id": row.id, "code": row.code, "name": row.name} for row in rows
    ]
