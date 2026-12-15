from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.scope import tenant_object_or_error
from induhub.modules.asset.models import AssetType
from induhub.modules.asset.schemas import AssetTypeIn
from induhub.modules.site.models import Asset

DEFAULT_ASSET_TYPE_CODE = "group"


def list_asset_types(db: Session, tenant_id: int) -> list[AssetType]:
    return (
        db.query(AssetType)
        .filter(AssetType.tenant_id == tenant_id)
        .order_by(AssetType.id)
        .all()
    )


def get_asset_type(db: Session, tenant_id: int, asset_type_id: int) -> AssetType:
    return tenant_object_or_error(
        db,
        AssetType,
        asset_type_id,
        tenant_id,
        "NOT_FOUND_ASSET_TYPE",
        "资产类型不存在",
    )


def create_asset_type(
    db: Session, tenant_id: int, payload: AssetTypeIn
) -> AssetType:
    if (
        db.query(AssetType)
        .filter(AssetType.tenant_id == tenant_id, AssetType.code == payload.code)
        .first()
    ):
        raise AppError("CONFLICT_ASSET_TYPE_CODE", "资产类型编码已存在", status_code=409)
    asset_type = AssetType(
        tenant_id=tenant_id,
        code=payload.code,
        name=payload.name.strip(),
    )
    db.add(asset_type)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_ASSET_TYPE_CODE", "资产类型编码已存在", status_code=409
        ) from None
    return asset_type


def update_asset_type(
    db: Session, tenant_id: int, asset_type_id: int, payload: AssetTypeIn
) -> AssetType:
    asset_type = get_asset_type(db, tenant_id, asset_type_id)
    duplicate = (
        db.query(AssetType)
        .filter(
            AssetType.tenant_id == tenant_id,
            AssetType.code == payload.code,
            AssetType.id != asset_type.id,
        )
        .first()
    )
    if duplicate is not None:
        raise AppError("CONFLICT_ASSET_TYPE_CODE", "资产类型编码已存在", status_code=409)
    asset_type.code = payload.code
    asset_type.name = payload.name.strip()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_ASSET_TYPE_CODE", "资产类型编码已存在", status_code=409
        ) from None
    return asset_type


def delete_asset_type(db: Session, tenant_id: int, asset_type_id: int) -> None:
    asset_type = get_asset_type(db, tenant_id, asset_type_id)
    in_use = (
        db.query(Asset.id)
        .filter(Asset.tenant_id == tenant_id, Asset.type_id == asset_type.id)
        .first()
    )
    if in_use is not None:
        raise AppError(
            "CONFLICT_ASSET_TYPE_IN_USE", "资产类型已被资产引用", status_code=409
        )
    db.delete(asset_type)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_ASSET_TYPE_IN_USE", "资产类型已被资产引用", status_code=409
        ) from None


def _find_asset_type_by_code(
    db: Session, tenant_id: int, code: str
) -> AssetType | None:
    return (
        db.query(AssetType)
        .filter(AssetType.tenant_id == tenant_id, AssetType.code == code)
        .first()
    )


def resolve_asset_type(
    db: Session,
    tenant_id: int,
    type_id: int | None = None,
    type_code: str | None = None,
) -> AssetType:
    """Return the tenant's asset type for an explicit id or legacy code.

    An explicit ``type_id`` must belong to the tenant. When only a legacy
    string is supplied (the P0 ``asset.type`` input), an existing type with
    that code is reused, or a new one is created so the string keeps working
    after the column is dropped.
    """
    if type_id is not None:
        return get_asset_type(db, tenant_id, type_id)

    code = (type_code or "").strip() or DEFAULT_ASSET_TYPE_CODE
    existing = _find_asset_type_by_code(db, tenant_id, code)
    if existing is not None:
        return existing

    asset_type = AssetType(tenant_id=tenant_id, code=code, name=code)
    try:
        # Keep the insert in a SAVEPOINT: a concurrent request may create the
        # same legacy code first, and rolling back the whole session would
        # silently discard the caller's already-applied asset changes.
        with db.begin_nested():
            db.add(asset_type)
            db.flush()
    except IntegrityError:
        existing = _find_asset_type_by_code(db, tenant_id, code)
        if existing is None:  # pragma: no cover - unreachable without a real race
            raise
        return existing
    return asset_type
