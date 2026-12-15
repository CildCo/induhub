from dataclasses import dataclass
from typing import TypeVar

from sqlalchemy import false, or_, select, text
from sqlalchemy.orm import Query, Session

from induhub.core.errors import AppError
from induhub.modules.device.group_models import DeviceGroupMember
from induhub.modules.device.models import Device
from induhub.modules.iam.models import User, UserRole
from induhub.modules.site.models import Asset, Site

_TenantModel = TypeVar("_TenantModel")


@dataclass(frozen=True)
class ScopeContext:
    tenant_id: int | None
    site_ids: frozenset[int] | None = None
    asset_ids: frozenset[int] | None = None
    device_ids: frozenset[int] | None = None
    group_ids: frozenset[int] | None = None


def resolve_asset_subtree(db: Session, tenant_id: int, asset_id: int) -> frozenset[int]:
    rows = db.execute(
        text(
            """
            WITH RECURSIVE subtree(id) AS (
                SELECT id FROM asset WHERE id = :root AND tenant_id = :tenant
                UNION ALL
                SELECT a.id FROM asset a JOIN subtree s ON a.parent_id = s.id
                WHERE a.tenant_id = :tenant
            )
            SELECT id FROM subtree
            """
        ),
        {"root": asset_id, "tenant": tenant_id},
    ).scalars()
    return frozenset(rows)


def resolve_scope(db: Session, user: User) -> ScopeContext:
    if user.tenant_id is None:
        return ScopeContext(tenant_id=None)

    rows = db.execute(
        select(UserRole.scope_type, UserRole.scope_id).where(
            UserRole.user_id == user.id,
            UserRole.tenant_id == user.tenant_id,
        )
    ).all()
    if any(scope_type in {"tenant", "org"} for scope_type, _ in rows):
        return ScopeContext(tenant_id=user.tenant_id)

    site_ids: set[int] = set()
    asset_ids: set[int] = set()
    device_ids: set[int] = set()
    group_ids: set[int] = set()
    for scope_type, scope_id in rows:
        if scope_id is None:
            continue
        if scope_type == "site":
            site_ids.add(scope_id)
        elif scope_type == "asset":
            asset_ids.update(resolve_asset_subtree(db, user.tenant_id, scope_id))
        elif scope_type == "device":
            device_ids.add(scope_id)
        elif scope_type == "device_group":
            group_ids.add(scope_id)
    return ScopeContext(
        tenant_id=user.tenant_id,
        site_ids=frozenset(site_ids),
        asset_ids=frozenset(asset_ids),
        device_ids=frozenset(device_ids),
        group_ids=frozenset(group_ids),
    )


def apply_device_scope(query: Query, scope: ScopeContext) -> Query:
    if scope.tenant_id is not None:
        query = query.filter(Device.tenant_id == scope.tenant_id)
    conditions = []
    if scope.site_ids is not None:
        conditions.append(Device.site_id.in_(scope.site_ids))
    if scope.asset_ids is not None:
        conditions.append(Device.asset_id.in_(scope.asset_ids))
    if scope.device_ids is not None:
        conditions.append(Device.id.in_(scope.device_ids))
    if scope.group_ids is not None:
        member_query = select(DeviceGroupMember.device_id).where(
            DeviceGroupMember.group_id.in_(scope.group_ids)
        )
        if scope.tenant_id is not None:
            member_query = member_query.where(
                DeviceGroupMember.tenant_id == scope.tenant_id
            )
        conditions.append(Device.id.in_(member_query))
    if conditions:
        query = query.filter(or_(*conditions))
    return query


def apply_asset_scope(query: Query, scope: ScopeContext) -> Query:
    if scope.tenant_id is not None:
        query = query.filter(Asset.tenant_id == scope.tenant_id)
    conditions = []
    if scope.asset_ids is not None:
        conditions.append(Asset.id.in_(scope.asset_ids))
    if scope.site_ids is not None:
        conditions.append(Asset.site_id.in_(scope.site_ids))
    if scope.group_ids is not None:
        asset_query = (
            select(Device.asset_id)
            .join(DeviceGroupMember, DeviceGroupMember.device_id == Device.id)
            .where(
                DeviceGroupMember.group_id.in_(scope.group_ids),
                Device.asset_id.is_not(None),
            )
        )
        if scope.tenant_id is not None:
            asset_query = asset_query.where(
                DeviceGroupMember.tenant_id == scope.tenant_id,
                Device.tenant_id == scope.tenant_id,
            )
        conditions.append(Asset.id.in_(asset_query))
    if conditions:
        query = query.filter(or_(*conditions))
    elif scope.device_ids is not None:
        # Defense in depth: a restricted context with no asset-applicable
        # predicate (e.g. a device-only context built directly) must match
        # nothing rather than silently widening to the whole tenant.
        query = query.filter(false())
    return query


def apply_site_scope(query: Query, scope: ScopeContext) -> Query:
    if scope.tenant_id is not None:
        query = query.filter(Site.tenant_id == scope.tenant_id)
    conditions = []
    if scope.site_ids is not None:
        conditions.append(Site.id.in_(scope.site_ids))
    if scope.asset_ids is not None:
        conditions.append(
            Site.id.in_(select(Asset.site_id).where(Asset.id.in_(scope.asset_ids)))
        )
    if scope.group_ids is not None:
        site_query = (
            select(Device.site_id)
            .join(DeviceGroupMember, DeviceGroupMember.device_id == Device.id)
            .where(
                DeviceGroupMember.group_id.in_(scope.group_ids),
                Device.site_id.is_not(None),
            )
        )
        if scope.tenant_id is not None:
            site_query = site_query.where(
                DeviceGroupMember.tenant_id == scope.tenant_id,
                Device.tenant_id == scope.tenant_id,
            )
        conditions.append(Site.id.in_(site_query))
    if conditions:
        query = query.filter(or_(*conditions))
    elif scope.device_ids is not None:
        query = query.filter(false())
    return query


def tenant_object_or_error(
    db: Session,
    model: type[_TenantModel],
    object_id: int,
    tenant_id: int | None,
    not_found_code: str,
    not_found_message: str,
) -> _TenantModel:
    """Load a business row, returning 404 when absent and 403 across tenants."""
    obj = db.get(model, object_id)
    if obj is None:
        raise AppError(not_found_code, not_found_message, status_code=404)
    if obj.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return obj


def scoped_site(db: Session, site_id: int, scope: ScopeContext) -> Site | None:
    return apply_site_scope(db.query(Site).filter(Site.id == site_id), scope).first()


def scoped_asset(db: Session, asset_id: int, scope: ScopeContext) -> Asset | None:
    return apply_asset_scope(db.query(Asset).filter(Asset.id == asset_id), scope).first()


def scoped_device(db: Session, device_id: int, scope: ScopeContext) -> Device | None:
    return apply_device_scope(
        db.query(Device).filter(Device.id == device_id), scope
    ).first()


def scoped_device_or_error(
    db: Session,
    device_id: int,
    tenant_id: int | None,
    scope: ScopeContext,
    not_found_code: str = "NOT_FOUND_DEVICE",
    not_found_message: str = "设备不存在",
) -> Device:
    """Load a device with tenant + scope checks shared by device routes.

    Missing devices are 404; cross-tenant and out-of-scope devices are 403,
    matching the rest of the device API.
    """
    device = tenant_object_or_error(
        db, Device, device_id, tenant_id, not_found_code, not_found_message
    )
    if scoped_device(db, device_id, scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return device
