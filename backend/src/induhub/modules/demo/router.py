from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.demo import service

router = APIRouter(tags=["demo"])


def _tenant(principal: Principal) -> int:
    if principal.tenant_id is None:
        raise AppError("PERM_DENIED", "请选择租户", status_code=403)
    return principal.tenant_id


@router.get("/demo")
def demo_status(
    principal: Principal = Depends(require_tenant_permission("device.device.read")),
    db: Session = Depends(get_db),
):
    return service.demo_status(db, _tenant(principal))


@router.post("/demo/seed", status_code=201)
def seed_demo(
    background: BackgroundTasks,
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    result = service.seed_demo(
        db, tenant_id=_tenant(principal), user_id=principal.user_id
    )
    background.add_task(service.refresh_aggregates)
    return result


@router.delete("/demo")
def clear_demo(
    principal: Principal = Depends(require_tenant_permission("device.device.write")),
    db: Session = Depends(get_db),
):
    return service.clear_demo(db, tenant_id=_tenant(principal))
