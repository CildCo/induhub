from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.security import hash_password
from induhub.modules.iam.models import Role, User, UserRole
from induhub.modules.tenant.models import Tenant

TENANT_ADMIN_PERMISSIONS = [
    "tenant.admin",
    "iam.*",
    "device.*",
    "product.*",
    "site.*",
    "overview.*",
    "driver.*",
    "audit.*",
    "rule.*",
    "alarm.*",
    "notification.*",
    "edge.*",
    "dashboard.*",
    "report.*",
    "quota.quota.read",
]


def _conflict_error(db: Session, payload) -> AppError | None:
    if db.scalar(select(Tenant.id).where(Tenant.code == payload.code)) is not None:
        return AppError("CONFLICT_TENANT_CODE", "租户编码已存在", status_code=409)
    if (
        db.scalar(select(User.id).where(User.username == payload.admin_username))
        is not None
    ):
        return AppError("CONFLICT_USERNAME", "用户名已存在", status_code=409)
    return None


def create_tenant(db: Session, payload) -> Tenant:
    conflict = _conflict_error(db, payload)
    if conflict is not None:
        raise conflict
    tenant = Tenant(code=payload.code, name=payload.name)
    db.add(tenant)
    try:
        db.flush()
        role = Role(
            tenant_id=tenant.id,
            code="tenant_admin",
            name="Tenant Admin",
            permissions=TENANT_ADMIN_PERMISSIONS,
        )
        user = User(
            tenant_id=tenant.id,
            username=payload.admin_username,
            password_hash=hash_password(payload.admin_password),
            status="active",
        )
        db.add_all([role, user])
        db.flush()
        db.add(
            UserRole(
                tenant_id=tenant.id,
                user_id=user.id,
                role_id=role.id,
                scope_type="tenant",
            )
        )
        db.commit()
    except IntegrityError:
        # A concurrent request may have committed the same code/username after
        # our pre-check. Roll back the whole unit of work, then re-query to
        # report the actual conflict instead of leaking a 500.
        db.rollback()
        conflict = _conflict_error(db, payload)
        if conflict is None:
            conflict = AppError("CONFLICT_TENANT_CODE", "租户编码已存在", status_code=409)
        raise conflict from None
    return tenant


def update_tenant(db: Session, tenant: Tenant, payload) -> Tenant:
    if payload.name is not None:
        tenant.name = payload.name
    if payload.status is not None:
        tenant.status = payload.status
    db.commit()
    return tenant
