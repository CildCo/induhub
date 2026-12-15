"""Platform-admin routes for reading and setting tenant quotas."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_platform_admin
from induhub.core.errors import AppError
from induhub.modules.quota import service
from induhub.modules.quota.schemas import QuotaLimitsOut, QuotaUpdate
from induhub.modules.tenant.models import Tenant

router = APIRouter(prefix="/platform/tenants", tags=["quota-platform"])


def _tenant_or_404(db: Session, tenant_id: int) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise AppError("NOT_FOUND_TENANT", "租户不存在", status_code=404)
    return tenant


@router.get("/{tenant_id}/quota", response_model=QuotaLimitsOut)
def get_tenant_quota(
    tenant_id: int,
    _=Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    _tenant_or_404(db, tenant_id)
    return QuotaLimitsOut.model_validate(service.get_limits(db, tenant_id))


@router.put("/{tenant_id}/quota", response_model=QuotaLimitsOut)
def update_tenant_quota(
    tenant_id: int,
    payload: QuotaUpdate,
    _=Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    _tenant_or_404(db, tenant_id)
    return QuotaLimitsOut.model_validate(
        service.set_limits(db, tenant_id, payload)
    )
