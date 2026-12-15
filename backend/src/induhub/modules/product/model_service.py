import copy

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.scope import tenant_object_or_error
from induhub.core.thing_model import validate_thing_model
from induhub.modules.product.models import Product, ThingModelVersion

NOT_FOUND_PRODUCT = ("NOT_FOUND_PRODUCT", "产品不存在")
NOT_FOUND_VERSION = ("NOT_FOUND_MODEL_VERSION", "模型版本不存在")


def _product(db: Session, tenant_id: int | None, product_id: int) -> Product:
    return tenant_object_or_error(
        db, Product, product_id, tenant_id, NOT_FOUND_PRODUCT[0], NOT_FOUND_PRODUCT[1]
    )


def _lock_product(db: Session, product: Product) -> Product:
    """Serialize version transitions on the product row (no-op on SQLite)."""
    return db.execute(
        select(Product).where(Product.id == product.id).with_for_update()
    ).scalar_one()


def _version_or_error(
    db: Session, product: Product, version: int
) -> ThingModelVersion:
    row = db.scalar(
        select(ThingModelVersion).where(
            ThingModelVersion.product_id == product.id,
            ThingModelVersion.tenant_id == product.tenant_id,
            ThingModelVersion.version == version,
        )
    )
    if row is None:
        raise AppError(NOT_FOUND_VERSION[0], NOT_FOUND_VERSION[1], status_code=404)
    return row


def _next_version(db: Session, product_id: int) -> int:
    return (
        db.scalar(
            select(func.max(ThingModelVersion.version)).where(
                ThingModelVersion.product_id == product_id
            )
        )
        or 0
    ) + 1


def list_versions(
    db: Session, tenant_id: int | None, product_id: int
) -> list[ThingModelVersion]:
    product = _product(db, tenant_id, product_id)
    return list(
        db.scalars(
            select(ThingModelVersion)
            .where(
                ThingModelVersion.product_id == product.id,
                ThingModelVersion.tenant_id == product.tenant_id,
            )
            .order_by(ThingModelVersion.version)
        )
    )


def create_version(
    db: Session,
    tenant_id: int | None,
    product_id: int,
    model: dict,
    user_id: int | None,
) -> ThingModelVersion:
    product = _product(db, tenant_id, product_id)
    normalized = validate_thing_model(model)
    version = ThingModelVersion(
        tenant_id=product.tenant_id,
        product_id=product.id,
        version=_next_version(db, product.id),
        model=normalized,
        status="draft",
        created_by=user_id,
    )
    db.add(version)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent request took the same version number first.
        db.rollback()
        raise AppError(
            "CONFLICT_MODEL_VERSION", "模型版本号冲突，请重试", status_code=409  # noqa: RUF001
        ) from None
    return version


def _archive_published(db: Session, product: Product, *, keep_id: int) -> None:
    db.query(ThingModelVersion).filter(
        ThingModelVersion.tenant_id == product.tenant_id,
        ThingModelVersion.product_id == product.id,
        ThingModelVersion.status == "published",
        ThingModelVersion.id != keep_id,
    ).update({ThingModelVersion.status: "archived"}, synchronize_session=False)


def publish(
    db: Session, tenant_id: int | None, product_id: int, version: int
) -> Product:
    product = _lock_product(db, _product(db, tenant_id, product_id))
    row = _version_or_error(db, product, version)
    if row.status != "draft":
        raise AppError(
            "CONFLICT_MODEL_VERSION_STATE", "只有草稿版本可以发布", status_code=409
        )
    _archive_published(db, product, keep_id=row.id)
    row.status = "published"
    product.current_model_version_id = row.id
    product.thing_model = copy.deepcopy(row.model)
    db.commit()
    return product


def rollback(
    db: Session, tenant_id: int | None, product_id: int, version: int
) -> Product:
    product = _lock_product(db, _product(db, tenant_id, product_id))
    row = _version_or_error(db, product, version)
    if row.status not in {"published", "archived"}:
        raise AppError(
            "CONFLICT_MODEL_VERSION_STATE",
            "只能回滚到已发布或已归档版本",
            status_code=409,
        )
    _archive_published(db, product, keep_id=row.id)
    row.status = "published"
    product.current_model_version_id = row.id
    product.thing_model = copy.deepcopy(row.model)
    db.commit()
    return product
