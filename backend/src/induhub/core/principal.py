import hmac
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.api_keys import extract_prefix, hash_api_key
from induhub.core.errors import AppError
from induhub.core.permissions import get_user_permissions, permissions_cover
from induhub.core.scope import ScopeContext, resolve_scope
from induhub.modules.iam.api_key_models import ApiKey
from induhub.modules.iam.models import User
from induhub.modules.tenant.models import Tenant


@dataclass(frozen=True)
class Principal:
    tenant_id: int | None
    user_id: int | None
    permissions: frozenset[str]
    is_platform_admin: bool
    scope: ScopeContext | None

    def require(self, code: str) -> None:
        if not permissions_cover(self.permissions, code):
            raise AppError("PERM_DENIED", "没有权限", status_code=403)

    def require_tenant(self, code: str) -> None:
        if self.tenant_id is None:
            raise AppError("PERM_DENIED", "请选择租户", status_code=403)
        self.require(code)


def ensure_active_tenant(db: Session, tenant_id: int | None) -> None:
    """Reject principals whose tenant is missing or no longer active."""
    if tenant_id is None:
        return
    tenant = db.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise AppError("TENANT_DISABLED", "租户已停用", status_code=403)


def principal_from_user(db: Session, user: User) -> Principal:
    permissions = frozenset(get_user_permissions(db, user))
    return Principal(
        tenant_id=user.tenant_id,
        user_id=user.id,
        permissions=permissions,
        is_platform_admin=user.tenant_id is None
        and ("*" in permissions or "platform.admin" in permissions),
        scope=resolve_scope(db, user),
    )


def _is_expired(expires_at: datetime) -> bool:
    # SQLite drops timezone information, so normalize before comparing.
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at < datetime.now(UTC)


def principal_from_api_key(db: Session, raw: str) -> Principal:
    prefix = extract_prefix(raw)
    key = db.scalar(select(ApiKey).where(ApiKey.prefix == prefix)) if prefix else None
    if key is None or key.revoked:
        raise AppError("AUTH_INVALID_API_KEY", "API Key 无效", status_code=401)
    if key.expires_at is not None and _is_expired(key.expires_at):
        raise AppError("AUTH_INVALID_API_KEY", "API Key 无效", status_code=401)
    if not hmac.compare_digest(key.key_hash, hash_api_key(raw)):
        raise AppError("AUTH_INVALID_API_KEY", "API Key 无效", status_code=401)
    ensure_active_tenant(db, key.tenant_id)
    return Principal(
        tenant_id=key.tenant_id,
        user_id=None,
        permissions=frozenset(key.scopes or []),
        is_platform_admin=False,
        scope=ScopeContext(tenant_id=key.tenant_id),
    )
