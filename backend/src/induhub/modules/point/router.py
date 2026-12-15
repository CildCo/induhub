from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import scoped_device, tenant_object_or_error
from induhub.modules.device.models import Device
from induhub.modules.device.schemas import ImportBatchOut
from induhub.modules.point import service
from induhub.modules.point.models import Point
from induhub.modules.point.schemas import PointImportIn, PointIn, PointOut

router = APIRouter(prefix="/devices/{device_id}/points", tags=["point"])


def _device_or_error(db: Session, device_id: int, principal: Principal) -> Device:
    device = tenant_object_or_error(
        db, Device, device_id, principal.tenant_id, "NOT_FOUND_DEVICE", "设备不存在"
    )
    if scoped_device(db, device_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return device


@router.get("")
def list_points(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.point.read")),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    items = (
        db.query(Point)
        .filter(
            Point.device_id == device_id,
            Point.tenant_id == principal.tenant_id,
        )
        .all()
    )
    return {"items": [PointOut.model_validate(p).model_dump() for p in items]}


@router.post("", status_code=201)
def create_point(
    device_id: int,
    payload: PointIn,
    principal: Principal = Depends(require_tenant_permission("device.point.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    service.validate_point(payload.range_min, payload.range_max)
    if (
        db.query(Point)
        .filter(
            Point.device_id == device_id,
            Point.tenant_id == principal.tenant_id,
            Point.code == payload.code,
        )
        .first()
    ):
        raise AppError("CONFLICT_POINT_CODE", "测点编码已存在", status_code=409)
    point = Point(
        tenant_id=device.tenant_id, device_id=device_id, **payload.model_dump()
    )
    db.add(point)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_POINT_CODE", "测点编码已存在", status_code=409
        ) from None
    return PointOut.model_validate(point)


@router.post("/import", response_model=ImportBatchOut)
def import_points(
    device_id: int,
    payload: PointImportIn,
    principal: Principal = Depends(require_tenant_permission("device.point.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    return service.import_points(db, device, payload)
