from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.product import model_service
from induhub.modules.product.schemas import (
    ModelVersionIn,
    ModelVersionOut,
    ProductOut,
)

router = APIRouter(
    prefix="/products/{product_id}/model-versions", tags=["model-version"]
)


@router.get("")
def list_model_versions(
    product_id: int,
    principal: Principal = Depends(require_tenant_permission("product.product.read")),
    db: Session = Depends(get_db),
):
    items = model_service.list_versions(db, principal.tenant_id, product_id)
    return {"items": [ModelVersionOut.model_validate(v).model_dump() for v in items]}


@router.post("", status_code=201)
def create_model_version(
    product_id: int,
    payload: ModelVersionIn,
    principal: Principal = Depends(require_tenant_permission("product.product.write")),
    db: Session = Depends(get_db),
):
    version = model_service.create_version(
        db, principal.tenant_id, product_id, payload.model, principal.user_id
    )
    return ModelVersionOut.model_validate(version)


@router.post("/{version}/publish")
def publish_model_version(
    product_id: int,
    version: int,
    principal: Principal = Depends(require_tenant_permission("product.product.write")),
    db: Session = Depends(get_db),
):
    product = model_service.publish(db, principal.tenant_id, product_id, version)
    return ProductOut.model_validate(product)


@router.post("/{version}/rollback")
def rollback_model_version(
    product_id: int,
    version: int,
    principal: Principal = Depends(require_tenant_permission("product.product.write")),
    db: Session = Depends(get_db),
):
    product = model_service.rollback(db, principal.tenant_id, product_id, version)
    return ProductOut.model_validate(product)
