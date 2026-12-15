from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import tenant_object_or_error
from induhub.core.thing_model import validate_thing_model
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product, ThingModelVersion
from induhub.modules.product.schemas import ProductIn, ProductOut, ProductUpdate

router = APIRouter(prefix="/products", tags=["product"])


@router.get("")
def list_products(
    principal: Principal = Depends(require_tenant_permission("product.product.read")),
    db: Session = Depends(get_db),
):
    items = db.query(Product).filter(Product.tenant_id == principal.tenant_id).all()
    return {"items": [ProductOut.model_validate(p).model_dump() for p in items]}


@router.post("", status_code=201)
def create_product(
    payload: ProductIn,
    principal: Principal = Depends(require_tenant_permission("product.product.write")),
    db: Session = Depends(get_db),
):
    normalized = validate_thing_model(payload.thing_model)
    if (
        db.query(Product)
        .filter(Product.tenant_id == principal.tenant_id, Product.code == payload.code)
        .first()
    ):
        raise AppError("CONFLICT_PRODUCT_CODE", "产品编码已存在", status_code=409)
    product = Product(
        tenant_id=principal.tenant_id,
        **{**payload.model_dump(), "thing_model": normalized},
    )
    db.add(product)
    try:
        db.flush()  # Assign the product id.
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_PRODUCT_CODE", "产品编码已存在", status_code=409
        ) from None
    version = ThingModelVersion(
        tenant_id=principal.tenant_id,
        product_id=product.id,
        version=1,
        model=normalized,
        status="published",
        created_by=principal.user_id,
    )
    db.add(version)
    db.flush()  # Assign the version id.
    product.current_model_version_id = version.id
    db.commit()
    return ProductOut.model_validate(product)


@router.get("/{product_id}")
def get_product(
    product_id: int,
    principal: Principal = Depends(require_tenant_permission("product.product.read")),
    db: Session = Depends(get_db),
):
    product = tenant_object_or_error(
        db, Product, product_id, principal.tenant_id, "NOT_FOUND_PRODUCT", "产品不存在"
    )
    return ProductOut.model_validate(product)


@router.get("/{product_id}/points")
def list_product_points(
    product_id: int,
    principal: Principal = Depends(require_tenant_permission("device.point.read")),
    db: Session = Depends(get_db),
):
    """Distinct points across every device of the product.

    The thing-model editor uses this to build properties from acquisition
    points, so a field is configured once instead of twice.
    """
    tenant_object_or_error(
        db, Product, product_id, principal.tenant_id, "NOT_FOUND_PRODUCT", "产品不存在"
    )
    rows = (
        db.query(Point)
        .join(Device, Device.id == Point.device_id)
        .filter(
            Point.tenant_id == principal.tenant_id,
            Device.product_id == product_id,
        )
        .order_by(Point.code, Point.id)
        .all()
    )
    items = []
    seen: set[str] = set()
    for point in rows:
        if point.code in seen:
            continue
        seen.add(point.code)
        items.append(
            {
                "code": point.code,
                "name": point.name,
                "data_type": point.data_type,
                "unit": point.unit,
                "range_min": point.range_min,
                "range_max": point.range_max,
            }
        )
    return {"items": items}


@router.put("/{product_id}")
def update_product(
    product_id: int,
    payload: ProductUpdate,
    principal: Principal = Depends(require_tenant_permission("product.product.write")),
    db: Session = Depends(get_db),
):
    product = tenant_object_or_error(
        db, Product, product_id, principal.tenant_id, "NOT_FOUND_PRODUCT", "产品不存在"
    )
    # ``code`` is immutable and intentionally absent from ProductUpdate.
    provided = payload.model_fields_set
    if payload.name is not None:
        product.name = payload.name
    # ``category`` can be explicitly cleared to null, so presence in the
    # request (not a non-null value) drives the update.
    if "category" in provided:
        product.category = payload.category
    if payload.profile is not None:
        product.profile = payload.profile
    if payload.auto_activate is not None:
        product.auto_activate = payload.auto_activate
    db.commit()
    db.refresh(product)
    return ProductOut.model_validate(product)


@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    principal: Principal = Depends(require_tenant_permission("product.product.write")),
    db: Session = Depends(get_db),
):
    product = tenant_object_or_error(
        db, Product, product_id, principal.tenant_id, "NOT_FOUND_PRODUCT", "产品不存在"
    )
    if db.query(Device).filter(Device.product_id == product.id).first() is not None:
        raise AppError(
            "CONFLICT_PRODUCT_IN_USE", "产品已被设备引用", status_code=409
        )
    # Versions first: the product row must survive until its history is gone.
    db.query(ThingModelVersion).filter(
        ThingModelVersion.product_id == product.id
    ).delete(synchronize_session=False)
    db.delete(product)
    try:
        db.commit()
    except IntegrityError:
        # A device can be created between the check above and this commit.
        db.rollback()
        raise AppError(
            "CONFLICT_PRODUCT_IN_USE", "产品已被设备引用", status_code=409
        ) from None
    return {"deleted": True}
