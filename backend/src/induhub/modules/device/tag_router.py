from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.device.router import _device_or_error
from induhub.modules.device.tag_models import DeviceTag
from induhub.modules.device.tag_schemas import TAG_KEY_PATTERN, TagIn, TagOut

router = APIRouter(prefix="/devices", tags=["device"])

TagKeyPath = Annotated[str, Path(pattern=TAG_KEY_PATTERN)]


def _tag_or_error(db: Session, device_id: int, key: str) -> DeviceTag:
    tag = (
        db.query(DeviceTag)
        .filter(DeviceTag.device_id == device_id, DeviceTag.key == key)
        .first()
    )
    if tag is None:
        raise AppError("NOT_FOUND_DEVICE_TAG", "设备标签不存在", status_code=404)
    return tag


@router.get("/{device_id}/tags")
def list_device_tags(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.tag.read")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    tags = (
        db.query(DeviceTag)
        .filter(DeviceTag.device_id == device_id)
        .order_by(DeviceTag.id)
        .all()
    )
    return {"items": [TagOut.model_validate(tag).model_dump() for tag in tags]}


@router.post("/{device_id}/tags", status_code=201)
def create_device_tag(
    device_id: int,
    payload: TagIn,
    principal: Principal = Depends(require_tenant_permission("device.tag.write")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    existing = (
        db.query(DeviceTag)
        .filter(DeviceTag.device_id == device_id, DeviceTag.key == payload.key)
        .first()
    )
    if existing is not None:
        raise AppError(
            "CONFLICT_DEVICE_TAG_KEY", "设备标签键已存在", status_code=409
        )
    tag = DeviceTag(
        tenant_id=principal.tenant_id,
        device_id=device_id,
        key=payload.key,
        value=payload.value,
    )
    db.add(tag)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DEVICE_TAG_KEY", "设备标签键已存在", status_code=409
        ) from None
    return TagOut.model_validate(tag)


@router.put("/{device_id}/tags/{key}")
def upsert_device_tag(
    device_id: int,
    key: TagKeyPath,
    payload: TagIn,
    principal: Principal = Depends(require_tenant_permission("device.tag.write")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    if payload.key != key:
        raise AppError(
            "VALID_BAD_INPUT", "路径标签键与请求体不一致", status_code=422
        )
    tag = (
        db.query(DeviceTag)
        .filter(DeviceTag.device_id == device_id, DeviceTag.key == key)
        .first()
    )
    if tag is not None:
        tag.value = payload.value
    else:
        tag = DeviceTag(
            tenant_id=principal.tenant_id,
            device_id=device_id,
            key=key,
            value=payload.value,
        )
        db.add(tag)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent request created the row between the lookup and commit;
        # fall back to updating it so this upsert still converges.
        db.rollback()
        tag = (
            db.query(DeviceTag)
            .filter(DeviceTag.device_id == device_id, DeviceTag.key == key)
            .first()
        )
        if tag is None:
            raise AppError(
                "CONFLICT_DEVICE_TAG_KEY", "设备标签键已存在", status_code=409
            ) from None
        tag.value = payload.value
        try:
            db.commit()
        except SQLAlchemyError:
            # The retry can still lose to another concurrent writer (or the
            # row may have been removed). Surface a conflict instead of an
            # unhandled 500.
            db.rollback()
            raise AppError(
                "CONFLICT_DEVICE_TAG_KEY", "设备标签键已存在", status_code=409
            ) from None
    try:
        db.refresh(tag)
    except SQLAlchemyError:
        # The row disappeared between commit and refresh; report it as gone
        # rather than letting the refresh error escape as a 500.
        raise AppError(
            "NOT_FOUND_DEVICE_TAG", "设备标签不存在", status_code=404
        ) from None
    return TagOut.model_validate(tag)


@router.delete("/{device_id}/tags/{key}")
def delete_device_tag(
    device_id: int,
    key: TagKeyPath,
    principal: Principal = Depends(require_tenant_permission("device.tag.write")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    tag = _tag_or_error(db, device_id, key)
    db.delete(tag)
    db.commit()
    return {"deleted": True}
