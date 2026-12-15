"""Asset attribute templates, values and latest-reading resolution."""

from __future__ import annotations

import ast
import math

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.asset.models import (
    AssetAttribute,
    AssetAttributeBinding,
    AssetTypeAttribute,
)
from induhub.modules.asset.schemas import (
    AssetAttributeBulkIn,
    AssetAttributeValueIn,
    AttributeDefinitionIn,
)
from induhub.modules.device.models import Device
from induhub.modules.point.models import Point
from induhub.modules.site.models import Asset
from induhub.modules.telemetry.models import ReadingLatest


def list_definitions(
    db: Session, tenant_id: int, type_id: int
) -> list[AssetTypeAttribute]:
    return (
        db.query(AssetTypeAttribute)
        .filter(
            AssetTypeAttribute.tenant_id == tenant_id,
            AssetTypeAttribute.type_id == type_id,
        )
        .order_by(AssetTypeAttribute.sort_order, AssetTypeAttribute.id)
        .all()
    )


def get_definition(
    db: Session, tenant_id: int, type_id: int, definition_id: int
) -> AssetTypeAttribute:
    definition = db.get(AssetTypeAttribute, definition_id)
    if (
        definition is None
        or definition.tenant_id != tenant_id
        or definition.type_id != type_id
    ):
        raise AppError(
            "NOT_FOUND_ASSET_ATTRIBUTE",
            "资产属性不存在",
            status_code=404,
        )
    return definition


def _duplicate_definition_error() -> AppError:
    return AppError(
        "CONFLICT_ASSET_ATTRIBUTE_CODE", "属性编码已存在", status_code=409
    )


def create_definition(
    db: Session, tenant_id: int, type_id: int, payload: AttributeDefinitionIn
) -> AssetTypeAttribute:
    duplicate = (
        db.query(AssetTypeAttribute)
        .filter(
            AssetTypeAttribute.tenant_id == tenant_id,
            AssetTypeAttribute.type_id == type_id,
            AssetTypeAttribute.code == payload.code,
        )
        .first()
    )
    if duplicate is not None:
        raise _duplicate_definition_error()
    definition = AssetTypeAttribute(
        tenant_id=tenant_id,
        type_id=type_id,
        code=payload.code,
        name=payload.name,
        data_type=payload.data_type,
        unit=payload.unit,
        source=payload.source,
        required=payload.required,
        sort_order=payload.sort_order,
    )
    db.add(definition)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _duplicate_definition_error() from None
    return definition


def update_definition(
    db: Session,
    tenant_id: int,
    type_id: int,
    definition_id: int,
    payload: AttributeDefinitionIn,
) -> AssetTypeAttribute:
    definition = get_definition(db, tenant_id, type_id, definition_id)
    duplicate = (
        db.query(AssetTypeAttribute)
        .filter(
            AssetTypeAttribute.type_id == type_id,
            AssetTypeAttribute.code == payload.code,
            AssetTypeAttribute.id != definition.id,
        )
        .first()
    )
    if duplicate is not None:
        raise _duplicate_definition_error()
    definition.code = payload.code
    definition.name = payload.name
    definition.data_type = payload.data_type
    definition.unit = payload.unit
    definition.source = payload.source
    definition.required = payload.required
    definition.sort_order = payload.sort_order
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _duplicate_definition_error() from None
    return definition


def delete_definition(
    db: Session, tenant_id: int, type_id: int, definition_id: int
) -> None:
    definition = get_definition(db, tenant_id, type_id, definition_id)
    db.query(AssetAttribute).filter(
        AssetAttribute.definition_id == definition.id
    ).delete(synchronize_session=False)
    db.delete(definition)
    db.commit()


def clear_for_asset(db: Session, asset_id: int) -> None:
    attribute_ids = [
        row[0]
        for row in db.query(AssetAttribute.id)
        .filter(AssetAttribute.asset_id == asset_id)
        .all()
    ]
    if attribute_ids:
        db.query(AssetAttributeBinding).filter(
            AssetAttributeBinding.attribute_id.in_(attribute_ids)
        ).delete(synchronize_session=False)
    db.query(AssetAttribute).filter(
        AssetAttribute.asset_id == asset_id
    ).delete(synchronize_session=False)


def clear_for_device(db: Session, tenant_id: int, device_id: int) -> None:
    attribute_ids = [
        row[0]
        for row in db.query(AssetAttribute.id)
        .filter(
            AssetAttribute.tenant_id == tenant_id,
            AssetAttribute.device_id == device_id,
        )
        .all()
    ]
    if attribute_ids:
        db.query(AssetAttributeBinding).filter(
            AssetAttributeBinding.attribute_id.in_(attribute_ids)
        ).delete(synchronize_session=False)
    db.query(AssetAttributeBinding).filter(
        AssetAttributeBinding.tenant_id == tenant_id,
        AssetAttributeBinding.device_id == device_id,
    ).delete(synchronize_session=False)
    db.query(AssetAttribute).filter(
        AssetAttribute.tenant_id == tenant_id,
        AssetAttribute.device_id == device_id,
    ).delete(synchronize_session=False)


def _binding_maps(
    db: Session, tenant_id: int, attributes: list[AssetAttribute]
) -> tuple[dict[int, Device], dict[tuple[int, str], Point]]:
    device_ids = {item.device_id for item in attributes if item.device_id}
    codes = {item.point_code for item in attributes if item.point_code}
    if not device_ids:
        return {}, {}
    devices = {
        device.id: device
        for device in db.query(Device).filter(
            Device.tenant_id == tenant_id, Device.id.in_(device_ids)
        )
    }
    points = {
        (point.device_id, point.code): point
        for point in db.query(Point).filter(
            Point.tenant_id == tenant_id,
            Point.device_id.in_(device_ids),
            Point.code.in_(codes),
        )
    }
    return devices, points


def _latest_map(
    db: Session, tenant_id: int, attributes: list[AssetAttribute]
) -> dict[tuple[int, str], dict]:
    device_ids = {item.device_id for item in attributes if item.device_id}
    if not device_ids:
        return {}
    rows = db.execute(
        select(
            ReadingLatest.device_id,
            Point.code,
            ReadingLatest.value_double,
            ReadingLatest.value_text,
            ReadingLatest.quality,
            ReadingLatest.received_ts,
        )
        .join(Point, Point.id == ReadingLatest.point_id)
        .where(
            ReadingLatest.tenant_id == tenant_id,
            ReadingLatest.device_id.in_(device_ids),
        )
    ).all()
    latest: dict[tuple[int, str], dict] = {}
    for device_id, code, value_double, value_text, quality, received_ts in rows:
        latest[(device_id, code)] = {
            "value": value_double if value_double is not None else value_text,
            "quality": quality,
            "received_ts": received_ts,
        }
    return latest


def _numeric(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    return None


def _aggregate(values: list, mode: str):
    numeric = [item for item in (_numeric(value) for value in values) if item is not None]
    if mode == "count":
        return len(values)
    if not numeric:
        return values[0] if values and mode == "first" else None
    if mode == "sum":
        return sum(numeric)
    if mode == "avg":
        return sum(numeric) / len(numeric)
    if mode == "min":
        return min(numeric)
    if mode == "max":
        return max(numeric)
    return values[0]


def _eval_formula(expression: str, context: dict[str, float]):
    tree = ast.parse(expression, mode="eval")
    safe = {"min": min, "max": max, "abs": abs, "round": round}
    try:
        return eval(
            compile(tree, "<asset-formula>", "eval"),
            {"__builtins__": {}},
            {**safe, **context},
        )
    except (ArithmeticError, NameError, TypeError, ValueError):
        return None


def list_for_asset(
    db: Session, tenant_id: int, asset: Asset
) -> list[dict]:
    definitions = list_definitions(db, tenant_id, asset.type_id)
    if not definitions:
        return []
    values = {
        item.definition_id: item
        for item in db.query(AssetAttribute).filter(
            AssetAttribute.tenant_id == tenant_id,
            AssetAttribute.asset_id == asset.id,
            AssetAttribute.definition_id.in_(
                [definition.id for definition in definitions]
            ),
        )
    }
    attributes = list(values.values())
    attribute_ids = [item.id for item in attributes]
    binding_rows = (
        db.query(AssetAttributeBinding)
        .filter(AssetAttributeBinding.attribute_id.in_(attribute_ids))
        .all()
        if attribute_ids
        else []
    )
    binding_map: dict[int, list[tuple[int, str]]] = {}
    for row in binding_rows:
        binding_map.setdefault(row.attribute_id, []).append(
            (row.device_id, row.point_code)
        )

    device_ids = {item.device_id for item in attributes if item.device_id}
    device_ids.update(row.device_id for row in binding_rows)
    points = {
        (point.device_id, point.code): point
        for point in db.query(Point).filter(
            Point.tenant_id == tenant_id,
            Point.device_id.in_(device_ids),
        )
    } if device_ids else {}
    devices = {
        device.id: device
        for device in db.query(Device).filter(
            Device.tenant_id == tenant_id, Device.id.in_(device_ids)
        )
    } if device_ids else {}
    latest: dict[tuple[int, str], dict] = {}
    if device_ids:
        rows = db.execute(
            select(
                ReadingLatest.device_id,
                Point.code,
                ReadingLatest.value_double,
                ReadingLatest.value_text,
                ReadingLatest.quality,
                ReadingLatest.received_ts,
            )
            .join(Point, Point.id == ReadingLatest.point_id)
            .where(
                ReadingLatest.tenant_id == tenant_id,
                ReadingLatest.device_id.in_(device_ids),
            )
        ).all()
        for device_id, code, value_double, value_text, quality, received_ts in rows:
            latest[(device_id, code)] = {
                "value": value_double if value_double is not None else value_text,
                "quality": quality,
                "received_ts": received_ts,
            }

    items: list[dict] = []
    formula_rows: list[tuple[int, str]] = []
    context: dict[str, float] = {}
    for definition in definitions:
        value = values.get(definition.id)
        pairs = binding_map.get(value.id, []) if value else []
        if value is not None and value.device_id and not pairs:
            pairs = [(value.device_id, value.point_code or "")]
        readings = [
            latest.get((device_id, point_code))
            for device_id, point_code in pairs
        ]
        readings = [row for row in readings if row is not None]
        computed = None
        if not (value and value.formula):
            computed = _aggregate(
                [row["value"] for row in readings], value.aggregate if value else "first"
            )
            if computed is not None:
                number = _numeric(computed)
                if number is not None:
                    context[definition.code] = number
        first_device = devices.get(pairs[0][0]) if pairs else None
        first_point = points.get(pairs[0]) if pairs else None
        first_reading = readings[0] if readings else None
        item = {
            "id": value.id if value else None,
            "definition_id": definition.id,
            "code": definition.code,
            "name": definition.name,
            "data_type": definition.data_type,
            "unit": definition.unit,
            "source": definition.source,
            "required": definition.required,
            "sort_order": definition.sort_order,
            "value_text": value.value_text if value else None,
            "device_id": first_device.id if first_device else None,
            "device_code": first_device.code if first_device else None,
            "device_name": first_device.name if first_device else None,
            "point_code": first_point.code if first_point else None,
            "point_name": first_point.name if first_point else None,
            "latest_value": computed,
            "quality": first_reading["quality"] if first_reading else None,
            "received_ts": first_reading["received_ts"] if first_reading else None,
            "bindings": [
                {"device_id": device_id, "point_code": point_code}
                for device_id, point_code in pairs
            ],
            "formula": value.formula if value else None,
            "aggregate": value.aggregate if value else "first",
        }
        items.append(item)
        if value and value.formula:
            formula_rows.append((len(items) - 1, value.formula))

    for index, expression in formula_rows:
        result = _eval_formula(expression, context)
        if result is not None:
            number = _numeric(result)
            items[index]["latest_value"] = result
            if number is not None:
                context[items[index]["code"]] = number
    return items

def _check_formula(expression: str, codes: set[str]) -> None:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise AppError(
            "VALID_ASSET_FORMULA", "公式语法不正确", status_code=422
        ) from exc
    allowed_bin = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
    allowed_funcs = {"min", "max", "abs", "round"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Expression):
            continue
        if isinstance(node, ast.BinOp) and isinstance(node.op, allowed_bin):
            continue
        if isinstance(node, ast.UnaryOp) and isinstance(
            node.op, (ast.UAdd, ast.USub)
        ):
            continue
        if isinstance(node, ast.Constant) and isinstance(
            node.value, (int, float)
        ):
            continue
        if isinstance(node, ast.Name):
            if node.id not in codes:
                raise AppError(
                    "VALID_ASSET_FORMULA",
                    f"公式引用了未知属性 {node.id}",
                    status_code=422,
                )
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id not in allowed_funcs:
                raise AppError(
                    "VALID_ASSET_FORMULA",
                    f"公式函数 {node.func.id} 不受支持",
                    status_code=422,
                )
            continue
        if isinstance(node, (ast.Load, ast.operator, ast.unaryop)):
            continue
        raise AppError(
            "VALID_ASSET_FORMULA", "公式包含不支持的表达式", status_code=422
        )


def _has_content(
    definition: AssetTypeAttribute, item: AssetAttributeValueIn
) -> bool:
    if item.formula:
        return True
    if item.bindings:
        return True
    if definition.source == "telemetry":
        return item.device_id is not None and bool(item.point_code)
    return bool((item.value_text or "").strip())


def _validate_binding(
    db: Session,
    tenant_id: int,
    asset: Asset,
    definition: AssetTypeAttribute,
    device_id: int,
    point_code: str,
) -> None:
    device = db.get(Device, device_id)
    if device is None or device.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_DEVICE", "设备不存在", status_code=404)
    if device.asset_id != asset.id:
        raise AppError(
            "VALID_ASSET_ATTRIBUTE_DEVICE",
            f"属性「{definition.name}」只能绑定当前资产下的设备",
            status_code=422,
        )
    point = db.query(Point).filter(
        Point.tenant_id == tenant_id,
        Point.device_id == device.id,
        Point.code == point_code,
    ).first()
    if point is None:
        raise AppError(
            "NOT_FOUND_POINT",
            f"点位 {point_code} 不存在",
            status_code=404,
        )


def _validate_item(
    db: Session,
    tenant_id: int,
    asset: Asset,
    definition: AssetTypeAttribute,
    item: AssetAttributeValueIn,
    codes: set[str],
) -> None:
    if item.formula:
        _check_formula(item.formula, codes - {definition.code})
        if item.value_text or item.device_id or item.point_code or item.bindings:
            raise AppError(
                "VALID_ASSET_ATTRIBUTE_SOURCE",
                f"公式属性「{definition.name}」不能同时绑定点位或静态值",
                status_code=422,
            )
        return

    if definition.source == "static":
        if item.device_id is not None or item.point_code or item.bindings:
            raise AppError(
                "VALID_ASSET_ATTRIBUTE_SOURCE",
                f"静态属性「{definition.name}」不能绑定点位",
                status_code=422,
            )
        return

    if item.value_text:
        raise AppError(
            "VALID_ASSET_ATTRIBUTE_SOURCE",
            f"遥测属性「{definition.name}」只接受点位绑定",
            status_code=422,
        )
    if item.bindings and (item.device_id or item.point_code):
        raise AppError(
            "VALID_ASSET_ATTRIBUTE_BINDING",
            f"属性「{definition.name}」不能同时使用单绑定和绑定列表",
            status_code=422,
        )
    bindings = [
        (binding.device_id, binding.point_code) for binding in item.bindings
    ]
    if item.device_id or item.point_code:
        if item.device_id is None or not item.point_code:
            raise AppError(
                "VALID_ASSET_ATTRIBUTE_BINDING",
                f"属性「{definition.name}」需要同时选择设备和点位",
                status_code=422,
            )
        bindings = [(item.device_id, item.point_code)]
    for device_id, point_code in bindings:
        _validate_binding(
            db, tenant_id, asset, definition, device_id, point_code
        )



def replace_for_asset(
    db: Session,
    tenant_id: int,
    asset: Asset,
    payload: AssetAttributeBulkIn,
) -> None:
    definitions = list_definitions(db, tenant_id, asset.type_id)
    by_id = {definition.id: definition for definition in definitions}

    seen: set[int] = set()
    for item in payload.items:
        if item.definition_id in seen:
            raise AppError(
                "VALID_ASSET_ATTRIBUTE_DUPLICATE",
                "同一属性不能重复提交",
                status_code=422,
            )
        seen.add(item.definition_id)
        definition = by_id.get(item.definition_id)
        if definition is None:
            raise AppError(
                "VALID_ASSET_ATTRIBUTE_DEFINITION",
                "属性不属于该资产类型",
                status_code=422,
            )
        _validate_item(
            db,
            tenant_id,
            asset,
            definition,
            item,
            {entry.code for entry in definitions},
        )

    provided = {item.definition_id: item for item in payload.items}
    for definition in definitions:
        if not definition.required:
            continue
        item = provided.get(definition.id)
        if item is None or not _has_content(definition, item):
            raise AppError(
                "VALID_ASSET_ATTRIBUTE_REQUIRED",
                f"属性「{definition.name}」必填",
                status_code=422,
            )

    clear_for_asset(db, asset.id)
    for definition in definitions:
        item = provided.get(definition.id)
        if item is None or not _has_content(definition, item):
            continue
        if item.formula:
            db.add(
                AssetAttribute(
                    tenant_id=tenant_id,
                    asset_id=asset.id,
                    definition_id=definition.id,
                    value_text=None,
                    device_id=None,
                    point_code=None,
                    formula=item.formula,
                    aggregate=item.aggregate,
                )
            )
        elif definition.source == "telemetry":
            pairs = (
                [(row.device_id, row.point_code) for row in item.bindings]
                if item.bindings
                else [(item.device_id, item.point_code or "")]
            )
            attribute = AssetAttribute(
                tenant_id=tenant_id,
                asset_id=asset.id,
                definition_id=definition.id,
                value_text=None,
                device_id=pairs[0][0],
                point_code=pairs[0][1].strip(),
                aggregate=item.aggregate,
            )
            db.add(attribute)
            db.flush()
            for device_id, point_code in pairs:
                db.add(
                    AssetAttributeBinding(
                        tenant_id=tenant_id,
                        attribute_id=attribute.id,
                        device_id=device_id,
                        point_code=point_code.strip(),
                    )
                )
        else:
            db.add(
                AssetAttribute(
                    tenant_id=tenant_id,
                    asset_id=asset.id,
                    definition_id=definition.id,
                    value_text=(item.value_text or "").strip(),
                    device_id=None,
                    point_code=None,
                )
            )
    db.commit()
