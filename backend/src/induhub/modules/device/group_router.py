from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import (
    apply_device_scope,
    scoped_device,
    tenant_object_or_error,
)
from induhub.modules.device.group_models import DeviceGroup, DeviceGroupMember
from induhub.modules.device.group_schemas import (
    DeviceGroupIn,
    DeviceGroupOut,
    DeviceGroupUpdate,
    MemberIn,
)
from induhub.modules.device.models import Device
from induhub.modules.device.schemas import DeviceOut

router = APIRouter(prefix="/device-groups", tags=["device"])


def _group_or_error(
    db: Session, group_id: int, principal: Principal
) -> DeviceGroup:
    return tenant_object_or_error(
        db,
        DeviceGroup,
        group_id,
        principal.tenant_id,
        "NOT_FOUND_DEVICE_GROUP",
        "设备分组不存在",
    )


def _member_or_error(
    db: Session, group_id: int, device_id: int
) -> DeviceGroupMember:
    member = (
        db.query(DeviceGroupMember)
        .filter(
            DeviceGroupMember.group_id == group_id,
            DeviceGroupMember.device_id == device_id,
        )
        .first()
    )
    if member is None:
        raise AppError(
            "NOT_FOUND_DEVICE_GROUP_MEMBER", "分组成员不存在", status_code=404
        )
    return member


@router.get("")
def list_device_groups(
    principal: Principal = Depends(require_tenant_permission("device.group.read")),
    db: Session = Depends(get_db),
):
    query = db.query(DeviceGroup).filter(
        DeviceGroup.tenant_id == principal.tenant_id
    )
    scope = principal.scope
    narrowed = scope is not None and any(
        value is not None
        for value in (
            scope.site_ids,
            scope.asset_ids,
            scope.device_ids,
            scope.group_ids,
        )
    )
    if narrowed:
        # Do not leak group names whose members are all outside the caller's
        # data scope. Tenant-wide users still see every group.
        visible_ids = apply_device_scope(db.query(Device.id), scope).subquery()
        query = (
            query.join(
                DeviceGroupMember,
                DeviceGroupMember.group_id == DeviceGroup.id,
            )
            .filter(DeviceGroupMember.device_id.in_(select(visible_ids.c.id)))
            .distinct()
        )
    groups = query.order_by(DeviceGroup.id).all()
    return {"items": [DeviceGroupOut.model_validate(g).model_dump() for g in groups]}


@router.post("", status_code=201)
def create_device_group(
    payload: DeviceGroupIn,
    principal: Principal = Depends(require_tenant_permission("device.group.write")),
    db: Session = Depends(get_db),
):
    if (
        db.query(DeviceGroup)
        .filter(
            DeviceGroup.tenant_id == principal.tenant_id,
            DeviceGroup.code == payload.code,
        )
        .first()
    ):
        raise AppError(
            "CONFLICT_DEVICE_GROUP_CODE", "设备分组编码已存在", status_code=409
        )
    group = DeviceGroup(tenant_id=principal.tenant_id, **payload.model_dump())
    db.add(group)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DEVICE_GROUP_CODE", "设备分组编码已存在", status_code=409
        ) from None
    return DeviceGroupOut.model_validate(group)


@router.put("/{group_id}")
def update_device_group(
    group_id: int,
    payload: DeviceGroupUpdate,
    principal: Principal = Depends(require_tenant_permission("device.group.write")),
    db: Session = Depends(get_db),
):
    group = _group_or_error(db, group_id, principal)
    provided = payload.model_fields_set
    if "code" in provided:
        if payload.code is None:
            raise AppError("VALID_BAD_INPUT", "分组编码不能为空", status_code=422)
        duplicate = (
            db.query(DeviceGroup)
            .filter(
                DeviceGroup.tenant_id == principal.tenant_id,
                DeviceGroup.code == payload.code,
                DeviceGroup.id != group.id,
            )
            .first()
        )
        if duplicate is not None:
            raise AppError(
                "CONFLICT_DEVICE_GROUP_CODE", "设备分组编码已存在", status_code=409
            )
        group.code = payload.code
    if "name" in provided:
        if payload.name is None:
            raise AppError("VALID_BAD_INPUT", "分组名称不能为空", status_code=422)
        group.name = payload.name
    if "description" in provided:
        group.description = payload.description
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DEVICE_GROUP_CODE", "设备分组编码已存在", status_code=409
        ) from None
    db.refresh(group)
    return DeviceGroupOut.model_validate(group)


@router.delete("/{group_id}")
def delete_device_group(
    group_id: int,
    principal: Principal = Depends(require_tenant_permission("device.group.write")),
    db: Session = Depends(get_db),
):
    group = _group_or_error(db, group_id, principal)
    # Children first, then the group, in one transaction so a failure cannot
    # leave orphan membership rows behind.
    db.query(DeviceGroupMember).filter(
        DeviceGroupMember.group_id == group.id
    ).delete(synchronize_session=False)
    db.delete(group)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DEVICE_GROUP_IN_USE", "设备分组仍被引用无法删除", status_code=409
        ) from None
    return {"deleted": True}


@router.get("/{group_id}/members")
def list_group_members(
    group_id: int,
    principal: Principal = Depends(require_tenant_permission("device.group.read")),
    db: Session = Depends(get_db),
):
    group = _group_or_error(db, group_id, principal)
    query = (
        db.query(Device)
        .join(DeviceGroupMember, DeviceGroupMember.device_id == Device.id)
        .filter(DeviceGroupMember.group_id == group.id)
    )
    query = apply_device_scope(query, principal.scope)
    devices = query.order_by(Device.id).all()
    return {"items": [DeviceOut.model_validate(d).model_dump() for d in devices]}


@router.post("/{group_id}/members", status_code=201)
def add_group_member(
    group_id: int,
    payload: MemberIn,
    principal: Principal = Depends(require_tenant_permission("device.group.write")),
    db: Session = Depends(get_db),
):
    group = _group_or_error(db, group_id, principal)
    device = tenant_object_or_error(
        db,
        Device,
        payload.device_id,
        principal.tenant_id,
        "NOT_FOUND_DEVICE",
        "设备不存在",
    )
    if scoped_device(db, device.id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    existing = (
        db.query(DeviceGroupMember)
        .filter(
            DeviceGroupMember.group_id == group.id,
            DeviceGroupMember.device_id == device.id,
        )
        .first()
    )
    if existing is not None:
        raise AppError(
            "CONFLICT_DEVICE_GROUP_MEMBER", "设备已在该分组中", status_code=409
        )
    member = DeviceGroupMember(
        tenant_id=principal.tenant_id, group_id=group.id, device_id=device.id
    )
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DEVICE_GROUP_MEMBER", "设备已在该分组中", status_code=409
        ) from None
    return {"group_id": group.id, "device_id": device.id}


@router.delete("/{group_id}/members/{device_id}")
def remove_group_member(
    group_id: int,
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.group.write")),
    db: Session = Depends(get_db),
):
    group = _group_or_error(db, group_id, principal)
    tenant_object_or_error(
        db,
        Device,
        device_id,
        principal.tenant_id,
        "NOT_FOUND_DEVICE",
        "设备不存在",
    )
    if scoped_device(db, device_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    member = _member_or_error(db, group.id, device_id)
    db.delete(member)
    db.commit()
    return {"removed": True}
