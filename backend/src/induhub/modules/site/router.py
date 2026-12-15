from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import (
    apply_asset_scope,
    apply_site_scope,
    scoped_asset,
    scoped_site,
    tenant_object_or_error,
)
from induhub.modules.asset import attribute_service
from induhub.modules.asset.service import resolve_asset_type
from induhub.modules.device.models import Device
from induhub.modules.site import service
from induhub.modules.site.models import Asset, Site
from induhub.modules.site.schemas import AssetIn, AssetOut, AssetUpdate, SiteIn, SiteOut

router = APIRouter(tags=["site"])


@router.get("/sites")
def list_sites(
    principal: Principal = Depends(require_tenant_permission("site.site.read")),
    db: Session = Depends(get_db),
):
    query = apply_site_scope(db.query(Site), principal.scope)
    return {"items": [SiteOut.model_validate(s).model_dump() for s in query.all()]}


@router.post("/sites", status_code=201)
def create_site(
    payload: SiteIn,
    principal: Principal = Depends(require_tenant_permission("site.site.write")),
    db: Session = Depends(get_db),
):
    if (
        db.query(Site)
        .filter(Site.tenant_id == principal.tenant_id, Site.code == payload.code)
        .first()
    ):
        raise AppError("CONFLICT_SITE_CODE", "站点编码已存在", status_code=409)
    site = Site(tenant_id=principal.tenant_id, **payload.model_dump())
    db.add(site)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_SITE_CODE", "站点编码已存在", status_code=409
        ) from None
    return SiteOut.model_validate(site)


@router.get("/assets/tree")
def asset_tree(
    site_id: int,
    principal: Principal = Depends(require_tenant_permission("site.asset.read")),
    db: Session = Depends(get_db),
):
    tenant_object_or_error(
        db, Site, site_id, principal.tenant_id, "NOT_FOUND_SITE", "站点不存在"
    )
    if scoped_site(db, site_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    assets = apply_asset_scope(
        db.query(Asset).filter(Asset.site_id == site_id), principal.scope
    ).all()
    asset_ids = [asset.id for asset in assets]
    counts: dict[int, int] = {}
    if asset_ids:
        rows = (
            db.query(Device.asset_id, func.count(Device.id))
            .filter(
                Device.tenant_id == principal.tenant_id,
                Device.asset_id.in_(asset_ids),
            )
            .group_by(Device.asset_id)
            .all()
        )
        counts = {asset_id: count for asset_id, count in rows if asset_id}
    return service.build_tree(assets, counts)


@router.get("/assets")
def list_assets(
    site_id: int | None = None,
    principal: Principal = Depends(require_tenant_permission("site.asset.read")),
    db: Session = Depends(get_db),
):
    query = apply_asset_scope(db.query(Asset), principal.scope)
    if site_id is not None:
        tenant_object_or_error(
            db, Site, site_id, principal.tenant_id, "NOT_FOUND_SITE", "站点不存在"
        )
        if scoped_site(db, site_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
        query = query.filter(Asset.site_id == site_id)
    items = query.order_by(Asset.site_id, Asset.code).all()
    return {
        "items": [AssetOut.model_validate(asset).model_dump() for asset in items]
    }


@router.post("/assets", status_code=201)
def create_asset(
    payload: AssetIn,
    principal: Principal = Depends(require_tenant_permission("site.asset.write")),
    db: Session = Depends(get_db),
):
    tenant_object_or_error(
        db, Site, payload.site_id, principal.tenant_id, "NOT_FOUND_SITE", "站点不存在"
    )
    if scoped_site(db, payload.site_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    if payload.parent_id is not None:
        parent = tenant_object_or_error(
            db,
            Asset,
            payload.parent_id,
            principal.tenant_id,
            "NOT_FOUND_ASSET",
            "资产不存在",
        )
        if parent.site_id != payload.site_id:
            raise AppError(
                "VALID_ASSET_PARENT_SITE", "父资产必须属于同一站点", status_code=422
            )
        if scoped_asset(db, payload.parent_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
    if (
        db.query(Asset)
        .filter(
            Asset.tenant_id == principal.tenant_id, Asset.code == payload.code
        )
        .first()
    ):
        raise AppError("CONFLICT_ASSET_CODE", "资产编码已存在", status_code=409)
    asset_type = resolve_asset_type(
        db, principal.tenant_id, payload.type_id, payload.type
    )
    asset = Asset(
        tenant_id=principal.tenant_id,
        site_id=payload.site_id,
        parent_id=payload.parent_id,
        code=payload.code,
        name=payload.name,
        type_id=asset_type.id,
    )
    db.add(asset)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_ASSET_CODE", "资产编码已存在", status_code=409
        ) from None
    return AssetOut.model_validate(asset)


@router.put("/assets/{asset_id}")
def update_asset(
    asset_id: int,
    payload: AssetUpdate,
    principal: Principal = Depends(require_tenant_permission("site.asset.write")),
    db: Session = Depends(get_db),
):
    asset = tenant_object_or_error(
        db, Asset, asset_id, principal.tenant_id, "NOT_FOUND_ASSET", "资产不存在"
    )
    if scoped_asset(db, asset_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    if payload.parent_id is not None:
        parent = tenant_object_or_error(
            db,
            Asset,
            payload.parent_id,
            principal.tenant_id,
            "NOT_FOUND_ASSET",
            "资产不存在",
        )
        if parent.site_id != asset.site_id:
            raise AppError(
                "VALID_ASSET_PARENT_SITE", "父资产必须属于同一站点", status_code=422
            )
        if scoped_asset(db, payload.parent_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
        service.ensure_no_cycle(db, asset, payload.parent_id)
        asset.parent_id = payload.parent_id
    if payload.name is not None:
        asset.name = payload.name
    provided = payload.model_fields_set
    new_type_id: int | None = None
    if "type_id" in provided and payload.type_id is not None:
        new_type_id = resolve_asset_type(
            db, principal.tenant_id, type_id=payload.type_id
        ).id
    elif "type" in provided and payload.type is not None:
        new_type_id = resolve_asset_type(
            db, principal.tenant_id, type_code=payload.type
        ).id
    if new_type_id is not None and new_type_id != asset.type_id:
        # Attribute values belong to the old type's template; keeping them
        # would leave orphaned rows no screen can render.
        attribute_service.clear_for_asset(db, asset.id)
        asset.type_id = new_type_id
    db.commit()
    return AssetOut.model_validate(asset)


@router.delete("/assets/{asset_id}")
def delete_asset(
    asset_id: int,
    principal: Principal = Depends(require_tenant_permission("site.asset.write")),
    db: Session = Depends(get_db),
):
    asset = tenant_object_or_error(
        db, Asset, asset_id, principal.tenant_id, "NOT_FOUND_ASSET", "资产不存在"
    )
    if scoped_asset(db, asset_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    has_child = (
        db.query(Asset.id)
        .filter(
            Asset.tenant_id == principal.tenant_id, Asset.parent_id == asset.id
        )
        .first()
    )
    if has_child is not None:
        raise AppError(
            "CONFLICT_ASSET_HAS_CHILDREN", "资产存在子资产", status_code=409
        )
    in_use = (
        db.query(Device.id)
        .filter(
            Device.tenant_id == principal.tenant_id, Device.asset_id == asset.id
        )
        .first()
    )
    if in_use is not None:
        raise AppError("CONFLICT_ASSET_IN_USE", "资产已被设备引用", status_code=409)
    attribute_service.clear_for_asset(db, asset.id)
    db.delete(asset)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_ASSET_IN_USE", "资产仍被引用", status_code=409
        ) from None
    return {"deleted": True}
