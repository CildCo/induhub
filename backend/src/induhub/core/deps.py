from fastapi import Depends, Header
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.errors import AppError
from induhub.core.permissions import has_permission, permissions_cover
from induhub.core.principal import (
    Principal,
    ensure_active_tenant,
    principal_from_api_key,
    principal_from_user,
)
from induhub.core.security import decode_access_token
from induhub.modules.iam.models import User


def _user_from_authorization(db: Session, authorization: str | None) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError("AUTH_MISSING_TOKEN", "未登录", status_code=401)
    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_access_token(token)
    except ValueError:
        raise AppError("AUTH_INVALID_TOKEN", "登录已失效", status_code=401) from None
    user = db.get(User, payload.user_id)
    if user is None or user.status != "active":
        raise AppError("AUTH_INVALID_TOKEN", "登录已失效", status_code=401)
    ensure_active_tenant(db, user.tenant_id)
    return user


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    return _user_from_authorization(db, authorization)


def require_permission(code: str):
    def dependency(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not has_permission(db, user, code):
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
        return user

    return dependency


def get_principal(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    if x_api_key:
        return principal_from_api_key(db, x_api_key)
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError("AUTH_MISSING_TOKEN", "未登录", status_code=401)
    try:
        payload = decode_access_token(authorization.removeprefix("Bearer ").strip())
    except ValueError:
        raise AppError("AUTH_INVALID_TOKEN", "登录已失效", status_code=401) from None
    user = db.get(User, payload.user_id)
    if user is None or user.status != "active":
        raise AppError("AUTH_INVALID_TOKEN", "登录已失效", status_code=401)
    if payload.tenant_id != user.tenant_id:
        raise AppError("AUTH_INVALID_TOKEN", "登录已失效", status_code=401)
    ensure_active_tenant(db, user.tenant_id)
    return principal_from_user(db, user)


def require_tenant_permission(code: str):
    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        principal.require_tenant(code)
        return principal

    return dependency


def require_any_tenant_permission(*codes: str):
    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.tenant_id is None:
            raise AppError("PERM_DENIED", "请选择租户", status_code=403)
        for code in codes:
            if permissions_cover(principal.permissions, code):
                return principal
        raise AppError("PERM_DENIED", "没有权限", status_code=403)

    return dependency


def require_platform_admin(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.is_platform_admin:
        raise AppError("PERM_DENIED", "需要平台管理员", status_code=403)
    return principal
