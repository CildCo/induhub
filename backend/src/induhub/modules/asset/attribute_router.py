"""HTTP routes for asset attribute templates and values."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import scoped_asset, tenant_object_or_error
from induhub.modules.asset import attribute_service
from induhub.modules.asset import service as asset_service
from induhub.modules.asset.schemas import (
    AssetAttributeBulkIn,
    AssetAttributeListOut,
    AssetAttributeOut,
    AttributeDefinitionIn,
    AttributeDefinitionListOut,
    AttributeDefinitionOut,
)
from induhub.modules.site.models import Asset

router = APIRouter(tags=["asset-attributes"])

_REQUIRE_READ = require_tenant_permission("site.asset.read")
_REQUIRE_WRITE = require_tenant_permission("site.asset.write")


def _asset_or_error(db: Session, principal: Principal, asset_id: int) -> Asset:
    asset = tenant_object_or_error(
        db, Asset, asset_id, principal.tenant_id, "NOT_FOUND_ASSET", "资产不存在"
    )
    if scoped_asset(db, asset_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return asset


@router.get(
    "/asset-types/{type_id}/attributes",
    response_model=AttributeDefinitionListOut,
)
def list_attribute_definitions(
    type_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    asset_service.get_asset_type(db, principal.tenant_id, type_id)
    items = attribute_service.list_definitions(db, principal.tenant_id, type_id)
    return AttributeDefinitionListOut(
        items=[AttributeDefinitionOut.model_validate(item) for item in items]
    )


@router.post(
    "/asset-types/{type_id}/attributes",
    response_model=AttributeDefinitionOut,
    status_code=201,
)
def create_attribute_definition(
    type_id: int,
    payload: AttributeDefinitionIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    asset_service.get_asset_type(db, principal.tenant_id, type_id)
    definition = attribute_service.create_definition(
        db, principal.tenant_id, type_id, payload
    )
    return AttributeDefinitionOut.model_validate(definition)


@router.put(
    "/asset-types/{type_id}/attributes/{attribute_id}",
    response_model=AttributeDefinitionOut,
)
def update_attribute_definition(
    type_id: int,
    attribute_id: int,
    payload: AttributeDefinitionIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    asset_service.get_asset_type(db, principal.tenant_id, type_id)
    definition = attribute_service.update_definition(
        db, principal.tenant_id, type_id, attribute_id, payload
    )
    return AttributeDefinitionOut.model_validate(definition)


@router.delete("/asset-types/{type_id}/attributes/{attribute_id}")
def delete_attribute_definition(
    type_id: int,
    attribute_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    asset_service.get_asset_type(db, principal.tenant_id, type_id)
    attribute_service.delete_definition(
        db, principal.tenant_id, type_id, attribute_id
    )
    return {"deleted": True}


@router.get("/assets/{asset_id}/attributes", response_model=AssetAttributeListOut)
def list_asset_attributes(
    asset_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    asset = _asset_or_error(db, principal, asset_id)
    items = attribute_service.list_for_asset(db, principal.tenant_id, asset)
    return AssetAttributeListOut(
        items=[AssetAttributeOut.model_validate(item) for item in items]
    )


@router.put("/assets/{asset_id}/attributes", response_model=AssetAttributeListOut)
def replace_asset_attributes(
    asset_id: int,
    payload: AssetAttributeBulkIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    asset = _asset_or_error(db, principal, asset_id)
    attribute_service.replace_for_asset(db, principal.tenant_id, asset, payload)
    items = attribute_service.list_for_asset(db, principal.tenant_id, asset)
    return AssetAttributeListOut(
        items=[AssetAttributeOut.model_validate(item) for item in items]
    )
