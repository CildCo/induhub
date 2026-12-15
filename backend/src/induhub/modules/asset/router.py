from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.asset import service
from induhub.modules.asset.schemas import AssetTypeIn, AssetTypeOut

router = APIRouter(prefix="/asset-types", tags=["asset"])


@router.get("")
def list_asset_types(
    principal: Principal = Depends(require_tenant_permission("site.asset.read")),
    db: Session = Depends(get_db),
):
    items = service.list_asset_types(db, principal.tenant_id)
    return {"items": [AssetTypeOut.model_validate(t).model_dump() for t in items]}


@router.post("", status_code=201)
def create_asset_type(
    payload: AssetTypeIn,
    principal: Principal = Depends(require_tenant_permission("site.asset.write")),
    db: Session = Depends(get_db),
):
    asset_type = service.create_asset_type(db, principal.tenant_id, payload)
    return AssetTypeOut.model_validate(asset_type)


@router.put("/{asset_type_id}")
def update_asset_type(
    asset_type_id: int,
    payload: AssetTypeIn,
    principal: Principal = Depends(require_tenant_permission("site.asset.write")),
    db: Session = Depends(get_db),
):
    asset_type = service.update_asset_type(
        db, principal.tenant_id, asset_type_id, payload
    )
    return AssetTypeOut.model_validate(asset_type)


@router.delete("/{asset_type_id}")
def delete_asset_type(
    asset_type_id: int,
    principal: Principal = Depends(require_tenant_permission("site.asset.write")),
    db: Session = Depends(get_db),
):
    service.delete_asset_type(db, principal.tenant_id, asset_type_id)
    return {"deleted": True}
