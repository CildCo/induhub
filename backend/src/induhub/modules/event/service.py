from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.json_safety import NonFiniteJSONError, reject_non_finite
from induhub.modules.device.models import Device
from induhub.modules.event.models import DeviceEvent
from induhub.modules.product.models import Product, ThingModelVersion

LEVELS = {"info", "warning", "critical"}


def _invalid_params(field: str, message: str, **extra) -> None:
    raise AppError(
        "VALID_EVENT_PARAMS",
        message,
        status_code=422,
        details={"field": field, **extra},
    )


def _is_number(value) -> bool:
    """Numbers exclude booleans and non-finite floats."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _has_non_finite(value) -> bool:
    """Detect NaN/Infinity anywhere in a JSON-like structure."""
    try:
        reject_non_finite(value)
    except NonFiniteJSONError:
        return True
    return False


def _value_matches(param: dict, value) -> bool:
    kind = param.get("type")
    if kind == "number":
        return _is_number(value)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "string":
        return isinstance(value, str)
    if kind == "enum":
        values = param.get("values")
        return isinstance(value, str) and isinstance(values, list) and value in values
    if kind == "object":
        return isinstance(value, dict)
    return False


def _check_params(event: dict, params: dict) -> None:
    definitions: dict[str, dict] = {}
    for param in event.get("params") or []:
        if isinstance(param, dict) and isinstance(param.get("key"), str):
            definitions[param["key"]] = param

    for key in params:
        if key not in definitions:
            _invalid_params(str(key), f"未定义的事件参数: {key}")

    for key, param in definitions.items():
        if param.get("required") is True and key not in params:
            _invalid_params(key, f"缺少必填的事件参数: {key}", required=True)

    for key, value in params.items():
        if not _value_matches(definitions[key], value):
            _invalid_params(
                key,
                f"事件参数 {key} 的类型不匹配",
                type=definitions[key].get("type"),
            )


def _effective_level(event: dict, level: str | None) -> str:
    if level is not None:
        if not isinstance(level, str) or level not in LEVELS:
            raise AppError(
                "VALID_EVENT_LEVEL",
                "事件级别只能是 info/warning/critical",
                status_code=422,
            )
        return level
    model_level = event.get("level", "info")
    if not isinstance(model_level, str) or model_level not in LEVELS:
        raise AppError(
            "VALID_EVENT_LEVEL",
            "事件级别只能是 info/warning/critical",
            status_code=422,
        )
    return model_level


def validate_event(
    model: dict, event_key: str, params: dict, level: str | None
) -> str:
    """Validate an event payload against the model and return the effective level."""
    if not isinstance(params, dict):
        _invalid_params("params", "params 必须是对象")
    if _has_non_finite(params):
        _invalid_params("params", "params 不能包含 NaN 或 Infinity")

    events = model.get("events") if isinstance(model, dict) else None
    event = None
    for candidate in events if isinstance(events, list) else []:
        if isinstance(candidate, dict) and candidate.get("key") == event_key:
            event = candidate
            break
    if event is None:
        raise AppError(
            "INGEST_UNKNOWN_EVENT",
            "未登记的物模型事件",
            status_code=422,
            details={"event_key": event_key},
        )

    _check_params(event, params)
    return _effective_level(event, level)


def _current_model(db: Session, device: Device) -> dict:
    """Resolve the device's effective model version, preferring the device pin."""
    version_id = device.model_version_id
    if version_id is None:
        product = db.scalar(
            select(Product).where(
                Product.id == device.product_id,
                Product.tenant_id == device.tenant_id,
            )
        )
        version_id = product.current_model_version_id if product is not None else None

    version = None
    if version_id is not None:
        version = db.scalar(
            select(ThingModelVersion).where(
                ThingModelVersion.id == version_id,
                ThingModelVersion.tenant_id == device.tenant_id,
                ThingModelVersion.product_id == device.product_id,
                ThingModelVersion.status == "published",
            )
        )
    if version is None:
        raise AppError(
            "INGEST_NO_MODEL",
            "设备未绑定可用的物模型版本",
            status_code=422,
        )
    return version.model or {}


def _parse_ts(raw) -> datetime:
    try:
        value = raw if isinstance(raw, datetime) else datetime.fromisoformat(
            str(raw).replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise AppError(
            "INGEST_BAD_TIMESTAMP", "时间格式不合法", status_code=422
        ) from exc
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def record_event(db: Session, device: Device, payload: dict) -> int:
    """Validate and store one device event; return 1 inserted or 0 duplicate.

    Validation errors raise ``AppError`` before any row is written, leaving the
    session unchanged. On a duplicate the nested savepoint is rolled back and
    the outer transaction is released, so the session holds no write lock and
    may be reused by the caller. Success commits the row.
    """
    if not isinstance(payload, dict):
        raise AppError("INGEST_BAD_PAYLOAD", "载荷必须是对象", status_code=422)
    if "ts" not in payload:
        raise AppError("INGEST_MISSING_TIMESTAMP", "缺少 ts", status_code=422)
    device_ts = _parse_ts(payload["ts"])

    event_key = payload.get("event_key")
    if not isinstance(event_key, str) or not event_key:
        raise AppError(
            "INGEST_UNKNOWN_EVENT",
            "事件标识不合法",
            status_code=422,
            details={"event_key": event_key},
        )
    params = payload.get("params", {})
    if not isinstance(params, dict):
        _invalid_params("params", "params 必须是对象")

    model = _current_model(db, device)
    level = validate_event(model, event_key, params, payload.get("level"))

    received = datetime.now(UTC)
    try:
        with db.begin_nested():
            event = DeviceEvent(
                tenant_id=device.tenant_id,
                device_id=device.id,
                event_key=event_key,
                level=level,
                params=params,
                device_ts=device_ts,
                received_ts=received,
            )
            db.add(event)
            db.flush()
    except IntegrityError:
        # The savepoint rolled back the duplicate row; release the outer
        # transaction so the session holds no write lock for the caller.
        db.rollback()
        return 0

    db.commit()
    try:
        from induhub.modules.rules.hooks import on_event

        on_event(db, device, event)
    except Exception:
        db.rollback()
    return 1
