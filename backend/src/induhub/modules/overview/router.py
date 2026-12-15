from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.overview import service

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("")
def get_overview(
    principal: Principal = Depends(require_tenant_permission("overview.overview.read")),
    db: Session = Depends(get_db),
):
    return service.overview(db, principal.scope)
