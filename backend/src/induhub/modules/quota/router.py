"""Tenant-scoped quota limits and usage route."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.quota import service
from induhub.modules.quota.schemas import (
    QuotaLimitsOut,
    QuotaOverviewOut,
    QuotaUsageOut,
)

router = APIRouter(prefix="/quota", tags=["quota"])


@router.get("", response_model=QuotaOverviewOut)
def get_quota(
    principal: Principal = Depends(
        require_tenant_permission("quota.quota.read")
    ),
    db: Session = Depends(get_db),
):
    return QuotaOverviewOut(
        limits=QuotaLimitsOut.model_validate(
            service.get_limits(db, principal.tenant_id)
        ),
        usage=QuotaUsageOut(**service.usage(db, principal.tenant_id)),
    )
