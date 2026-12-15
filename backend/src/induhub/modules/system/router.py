from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.system import health_service
from induhub.modules.tenant import retention_service

router = APIRouter(prefix="/system", tags=["system"])


class RetentionIn(BaseModel):
    raw_days: int = 30
    aggregate_days: int = 400
    report_days: int = 90
    audit_days: int = 365
    enabled: bool = True


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": settings.version}


@router.get("/info")
def info() -> dict:
    return {
        "name": settings.app_name,
        "version": settings.version,
        "components": ["api", "postgresql", "mosquitto"],
    }


@router.get("/platform-health")
def platform_health(
    principal: Principal = Depends(
        require_tenant_permission("system.settings.read")
    ),
    db: Session = Depends(get_db),
):
    return health_service.platform_health(db)


@router.get("/retention")
def get_retention(
    principal: Principal = Depends(
        require_tenant_permission("system.settings.read")
    ),
    db: Session = Depends(get_db),
):
    return retention_service.retention_settings(db, principal.tenant_id)


@router.put("/retention")
def put_retention(
    payload: RetentionIn,
    principal: Principal = Depends(
        require_tenant_permission("system.settings.write")
    ),
    db: Session = Depends(get_db),
):
    row = retention_service.update_retention(
        db,
        principal.tenant_id,
        raw_days=payload.raw_days,
        aggregate_days=payload.aggregate_days,
        report_days=payload.report_days,
        audit_days=payload.audit_days,
        enabled=payload.enabled,
    )
    return {
        "raw_days": row.raw_days,
        "aggregate_days": row.aggregate_days,
        "report_days": row.report_days,
        "audit_days": row.audit_days,
        "enabled": row.enabled,
        "configured": True,
    }
