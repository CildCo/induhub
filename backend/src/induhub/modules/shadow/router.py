from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.device.router import _device_or_error
from induhub.modules.shadow import service
from induhub.modules.shadow.schemas import ShadowOut, ShadowPatch

router = APIRouter(prefix="/devices", tags=["shadow"])


@router.get("/{device_id}/shadow")
def get_device_shadow(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.device.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    return ShadowOut.model_validate(service.get_shadow(db, device))


@router.patch("/{device_id}/shadow")
def patch_device_shadow(
    device_id: int,
    payload: ShadowPatch,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    if device.lifecycle_status not in {"pre_registered", "active"}:
        raise AppError(
            "CONFLICT_DEVICE_STATE",
            "已禁用或已退役设备不可写入影子",
            status_code=409,
            details={"current": device.lifecycle_status},
        )
    state = service.patch_desired(db, device, payload.desired)
    return ShadowOut.model_validate(state)
