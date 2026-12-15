from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.principal import ensure_active_tenant
from induhub.core.security import hash_password, verify_password
from induhub.modules.audit.service import record_audit
from induhub.modules.device.group_models import DeviceGroup
from induhub.modules.device.models import Device
from induhub.modules.iam.models import (
    Role,
    User,
    UserGroup,
    UserGroupMember,
    UserRole,
)
from induhub.modules.quota import service as quota_service
from induhub.modules.site.models import Asset, Site

_TENANT_SCOPE_TYPES = {"tenant", "org"}
_OBJECT_SCOPE_MODELS = {
    "site": Site,
    "asset": Asset,
    "device": Device,
    "device_group": DeviceGroup,
}

MAX_FAILURES = 5
LOCK_MINUTES = 15


def _as_utc(value: datetime) -> datetime:
    """SQLite drops timezone information, so reattach UTC for comparisons."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if user is None or user.status != "active":
        return None
    now = datetime.now(UTC)
    if user.locked_until is not None and _as_utc(user.locked_until) > now:
        raise AppError(
            "AUTH_LOCKED", "账号已锁定，请稍后再试", status_code=401  # noqa: RUF001
        )
    if not verify_password(password, user.password_hash):
        # Increment atomically so concurrent failures are not lost by a
        # read-modify-write race, and persist the counter before auditing.
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                failed_login_count=func.coalesce(User.failed_login_count, 0) + 1
            )
            .execution_options(synchronize_session=False)
        )
        db.commit()
        db.refresh(user)
        record_audit(
            db,
            tenant_id=user.tenant_id,
            user_id=user.id,
            action="AUTH_LOGIN_FAILED",
            result="failure",
        )
        if user.failed_login_count >= MAX_FAILURES:
            # Lock and reset in one transaction so the account cannot flap.
            db.execute(
                update(User)
                .where(User.id == user.id)
                .values(
                    locked_until=now + timedelta(minutes=LOCK_MINUTES),
                    failed_login_count=0,
                )
                .execution_options(synchronize_session=False)
            )
            db.commit()
            db.refresh(user)
            record_audit(
                db,
                tenant_id=user.tenant_id,
                user_id=user.id,
                action="AUTH_LOCKED",
                result="failure",
            )
        return None
    ensure_active_tenant(db, user.tenant_id)
    user.failed_login_count = 0
    user.locked_until = None
    db.commit()
    return user


def validate_scope(
    db: Session, tenant_id: int, scope_type: str, scope_id: int | None
) -> int | None:
    """Normalize and validate a role scope against the tenant.

    Returns the effective scope id. Tenant-level scopes default to the tenant
    itself; object scopes must exist inside the tenant.
    """
    if scope_type in _TENANT_SCOPE_TYPES:
        if scope_id in (None, tenant_id):
            return tenant_id
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    model = _OBJECT_SCOPE_MODELS.get(scope_type)
    if model is None or scope_id is None:
        raise AppError("VALID_BAD_INPUT", "无效的授权范围", status_code=422)
    target = db.get(model, scope_id)
    # Missing and cross-tenant objects are intentionally indistinguishable so
    # the endpoint never leaks the existence of another tenant's object.
    if target is None or target.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return scope_id


def create_user(db: Session, tenant_id: int, payload) -> User:
    if db.scalar(select(User).where(User.username == payload.username)):
        raise AppError("CONFLICT_USERNAME", "用户名已存在", status_code=409)
    quota_service.lock_tenant(db, tenant_id)
    quota_service.ensure_limit(db, tenant_id, "max_users")
    user = User(
        tenant_id=tenant_id,
        username=payload.username,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    return user


def assign_role(db: Session, tenant_id: int, user_id: int, payload) -> UserRole:
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_USER", "用户不存在", status_code=404)
    role = db.get(Role, payload.role_id)
    if role is None or role.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_ROLE", "角色不存在", status_code=404)
    scope_id = validate_scope(db, tenant_id, payload.scope_type, payload.scope_id)
    relation = UserRole(
        tenant_id=tenant_id,
        user_id=user_id,
        role_id=payload.role_id,
        scope_type=payload.scope_type,
        scope_id=scope_id,
    )
    db.add(relation)
    db.commit()
    return relation


def create_group(db: Session, tenant_id: int, name: str) -> UserGroup:
    group = UserGroup(tenant_id=tenant_id, name=name)
    db.add(group)
    db.commit()
    return group


def add_group_member(
    db: Session, tenant_id: int, group_id: int, user_id: int
) -> UserGroupMember:
    group = db.get(UserGroup, group_id)
    if group is None or group.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_GROUP", "用户组不存在", status_code=404)
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_USER", "用户不存在", status_code=404)
    member = UserGroupMember(tenant_id=tenant_id, group_id=group_id, user_id=user_id)
    db.add(member)
    db.commit()
    return member


def _tenant_user(db: Session, tenant_id: int, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_USER", "用户不存在", status_code=404)
    return user


def update_user(
    db: Session,
    tenant_id: int,
    user_id: int,
    payload,
    actor_user_id: int | None,
) -> User:
    user = _tenant_user(db, tenant_id, user_id)
    fields = payload.model_fields_set
    if "status" in fields and payload.status is not None:
        if payload.status == "disabled" and user_id == actor_user_id:
            raise AppError(
                "CANNOT_DISABLE_SELF", "不能停用当前登录用户", status_code=400
            )
        user.status = payload.status
    if "email" in fields:
        user.email = payload.email
    db.commit()
    return user


def reset_password(db: Session, tenant_id: int, user_id: int, password: str) -> None:
    user = _tenant_user(db, tenant_id, user_id)
    user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    db.commit()


def list_user_roles(db: Session, tenant_id: int, user_id: int) -> list[dict]:
    _tenant_user(db, tenant_id, user_id)
    rows = db.execute(
        select(
            UserRole.id,
            UserRole.role_id,
            Role.code,
            Role.name,
            UserRole.scope_type,
            UserRole.scope_id,
        )
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.user_id == user_id,
            UserRole.tenant_id == tenant_id,
            Role.tenant_id == tenant_id,
        )
        .order_by(UserRole.id)
    ).mappings()
    return [
        {
            "id": row["id"],
            "role_id": row["role_id"],
            "role_code": row["code"],
            "role_name": row["name"],
            "scope_type": row["scope_type"],
            "scope_id": row["scope_id"],
        }
        for row in rows
    ]


def remove_user_role(
    db: Session, tenant_id: int, user_id: int, relation_id: int
) -> None:
    _tenant_user(db, tenant_id, user_id)
    relation = db.get(UserRole, relation_id)
    if (
        relation is None
        or relation.user_id != user_id
        or relation.tenant_id != tenant_id
    ):
        raise AppError("NOT_FOUND_USER_ROLE", "用户角色不存在", status_code=404)
    db.delete(relation)
    db.commit()


def update_role(db: Session, tenant_id: int, role_id: int, payload) -> Role:
    role = db.get(Role, role_id)
    if role is None or role.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_ROLE", "角色不存在", status_code=404)
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        role.name = payload.name
    if "permissions" in fields and payload.permissions is not None:
        role.permissions = payload.permissions
    db.commit()
    return role


def delete_role(db: Session, tenant_id: int, role_id: int) -> None:
    role = db.get(Role, role_id)
    if role is None or role.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_ROLE", "角色不存在", status_code=404)
    if role.code == "tenant_admin":
        raise AppError("ROLE_PROTECTED", "内置角色不能删除", status_code=400)
    in_use = db.scalar(select(UserRole.id).where(UserRole.role_id == role_id))
    if in_use is not None:
        raise AppError("ROLE_IN_USE", "角色正在使用中", status_code=409)
    db.delete(role)
    db.commit()
