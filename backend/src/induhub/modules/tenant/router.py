from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_platform_admin
from induhub.core.errors import AppError
from induhub.modules.tenant import service
from induhub.modules.tenant.models import Tenant
from induhub.modules.tenant.schemas import TenantCreate, TenantOut, TenantUpdate

router = APIRouter(prefix="/tenants", tags=["tenant"])


@router.get("")
def list_tenants(_=Depends(require_platform_admin), db: Session = Depends(get_db)):
    return {"items": [TenantOut.model_validate(t).model_dump() for t in db.query(Tenant).all()]}


@router.post("", status_code=201)
def create_tenant(
    payload: TenantCreate,
    _=Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return TenantOut.model_validate(service.create_tenant(db, payload))


@router.get("/{tenant_id}")
def get_tenant(
    tenant_id: int,
    _=Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise AppError("NOT_FOUND_TENANT", "租户不存在", status_code=404)
    return TenantOut.model_validate(tenant)


@router.put("/{tenant_id}")
def update_tenant(
    tenant_id: int,
    payload: TenantUpdate,
    _=Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise AppError("NOT_FOUND_TENANT", "租户不存在", status_code=404)
    return TenantOut.model_validate(service.update_tenant(db, tenant, payload))
