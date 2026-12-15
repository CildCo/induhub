from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import get_principal, require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.pagination import Pagination, page_response, pagination
from induhub.core.principal import Principal
from induhub.core.scope import ScopeContext
from induhub.core.security import create_access_token
from induhub.modules.iam import service
from induhub.modules.iam.models import Role, User, UserGroup
from induhub.modules.iam.schemas import (
    GroupCreate,
    GroupMemberIn,
    GroupOut,
    LoginIn,
    MeOut,
    MeScopeOut,
    PasswordReset,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    TokenOut,
    UserCreate,
    UserOut,
    UserRoleIn,
    UserRoleListOut,
    UserUpdate,
)
from induhub.modules.iam.service import authenticate
from induhub.modules.tenant.models import Tenant

router = APIRouter(tags=["iam"])


@router.post("/auth/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    user = authenticate(db, payload.username, payload.password)
    if user is None:
        raise AppError("AUTH_INVALID_CREDENTIALS", "用户名或密码错误", status_code=401)
    return TokenOut(access_token=create_access_token(user.id, user.tenant_id))


def _scope_out(scope: ScopeContext | None) -> MeScopeOut:
    if scope is None:
        return MeScopeOut()

    def as_list(values: frozenset[int] | None) -> list[int] | None:
        return None if values is None else sorted(values)

    return MeScopeOut(
        site_ids=as_list(scope.site_ids),
        asset_ids=as_list(scope.asset_ids),
        device_ids=as_list(scope.device_ids),
        group_ids=as_list(scope.group_ids),
    )


def _tenant_out(db: Session, tenant_id: int | None) -> tuple[str | None, str | None]:
    if tenant_id is None:
        return None, None
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        return None, None
    return tenant.code, tenant.name


@router.get("/me", response_model=MeOut)
def me(
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> MeOut:
    tenant_code, tenant_name = _tenant_out(db, principal.tenant_id)
    if principal.user_id is None:
        return MeOut(
            id=0,
            username="api:key",
            email=None,
            status="active",
            tenant_id=principal.tenant_id,
            tenant_code=tenant_code,
            tenant_name=tenant_name,
            is_platform_admin=False,
            permissions=sorted(principal.permissions),
            scope=_scope_out(principal.scope),
        )
    user = db.get(User, principal.user_id)
    if user is None:
        raise AppError("AUTH_INVALID_TOKEN", "登录已失效", status_code=401)
    return MeOut(
        id=user.id,
        username=user.username,
        email=user.email,
        status=user.status,
        tenant_id=principal.tenant_id,
        tenant_code=tenant_code,
        tenant_name=tenant_name,
        is_platform_admin=principal.is_platform_admin,
        permissions=sorted(principal.permissions),
        scope=_scope_out(principal.scope),
    )


@router.get("/users")
def list_users(
    p: Pagination = Depends(pagination),
    principal: Principal = Depends(require_tenant_permission("iam.user.read")),
    db: Session = Depends(get_db),
):
    query = db.query(User).filter(User.tenant_id == principal.tenant_id)
    items = query.offset(p.offset).limit(p.page_size).all()
    return page_response(
        [UserOut.model_validate(u).model_dump() for u in items], query.count(), p
    )


@router.post("/users", status_code=201)
def create_user(
    payload: UserCreate,
    principal: Principal = Depends(require_tenant_permission("iam.user.write")),
    db: Session = Depends(get_db),
):
    user = service.create_user(db, principal.tenant_id, payload)
    return UserOut.model_validate(user)


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    principal: Principal = Depends(require_tenant_permission("iam.user.write")),
    db: Session = Depends(get_db),
):
    user = service.update_user(
        db, principal.tenant_id, user_id, payload, principal.user_id
    )
    return UserOut.model_validate(user)


@router.post("/users/{user_id}/password", status_code=204)
def reset_user_password(
    user_id: int,
    payload: PasswordReset,
    principal: Principal = Depends(require_tenant_permission("iam.user.write")),
    db: Session = Depends(get_db),
):
    service.reset_password(db, principal.tenant_id, user_id, payload.password)
    return Response(status_code=204)


@router.get("/users/{user_id}/roles", response_model=UserRoleListOut)
def list_user_roles(
    user_id: int,
    principal: Principal = Depends(require_tenant_permission("iam.user.read")),
    db: Session = Depends(get_db),
):
    return {"items": service.list_user_roles(db, principal.tenant_id, user_id)}


@router.delete("/users/{user_id}/roles/{relation_id}", status_code=204)
def remove_user_role(
    user_id: int,
    relation_id: int,
    principal: Principal = Depends(require_tenant_permission("iam.user.write")),
    db: Session = Depends(get_db),
):
    service.remove_user_role(db, principal.tenant_id, user_id, relation_id)
    return Response(status_code=204)


@router.post("/users/{user_id}/roles", status_code=201)
def assign_role(
    user_id: int,
    payload: UserRoleIn,
    principal: Principal = Depends(require_tenant_permission("iam.user.write")),
    db: Session = Depends(get_db),
):
    relation = service.assign_role(db, principal.tenant_id, user_id, payload)
    return {"id": relation.id}


@router.get("/roles")
def list_roles(
    p: Pagination = Depends(pagination),
    principal: Principal = Depends(require_tenant_permission("iam.role.read")),
    db: Session = Depends(get_db),
):
    query = db.query(Role).filter(Role.tenant_id == principal.tenant_id)
    items = (
        query.order_by(Role.id.desc()).offset(p.offset).limit(p.page_size).all()
    )
    return page_response(
        [RoleOut.model_validate(r).model_dump() for r in items], query.count(), p
    )


@router.post("/roles", status_code=201)
def create_role(
    payload: RoleCreate,
    principal: Principal = Depends(require_tenant_permission("iam.role.write")),
    db: Session = Depends(get_db),
):
    existing = db.scalar(
        select(Role.id).where(
            Role.tenant_id == principal.tenant_id, Role.code == payload.code
        )
    )
    if existing is not None:
        raise AppError("CONFLICT_ROLE_CODE", "角色编码已存在", status_code=409)
    role = Role(tenant_id=principal.tenant_id, **payload.model_dump())
    db.add(role)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent request may have committed the same tenant/code pair
        # after our pre-check; report the conflict instead of a 500.
        db.rollback()
        raise AppError("CONFLICT_ROLE_CODE", "角色编码已存在", status_code=409) from None
    return RoleOut.model_validate(role)


@router.put("/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: int,
    payload: RoleUpdate,
    principal: Principal = Depends(require_tenant_permission("iam.role.write")),
    db: Session = Depends(get_db),
):
    return RoleOut.model_validate(
        service.update_role(db, principal.tenant_id, role_id, payload)
    )


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(
    role_id: int,
    principal: Principal = Depends(require_tenant_permission("iam.role.write")),
    db: Session = Depends(get_db),
):
    service.delete_role(db, principal.tenant_id, role_id)
    return Response(status_code=204)


@router.get("/groups")
def list_groups(
    principal: Principal = Depends(require_tenant_permission("iam.group.read")),
    db: Session = Depends(get_db),
):
    items = db.query(UserGroup).filter(UserGroup.tenant_id == principal.tenant_id).all()
    return {"items": [GroupOut.model_validate(g).model_dump() for g in items]}


@router.post("/groups", status_code=201)
def create_group(
    payload: GroupCreate,
    principal: Principal = Depends(require_tenant_permission("iam.group.write")),
    db: Session = Depends(get_db),
):
    group = service.create_group(db, principal.tenant_id, payload.name)
    return GroupOut.model_validate(group)


@router.post("/groups/{group_id}/members", status_code=201)
def add_group_member(
    group_id: int,
    payload: GroupMemberIn,
    principal: Principal = Depends(require_tenant_permission("iam.group.write")),
    db: Session = Depends(get_db),
):
    member = service.add_group_member(
        db, principal.tenant_id, group_id, payload.user_id
    )
    return {"id": member.id}
