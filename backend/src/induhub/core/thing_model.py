import math
import re

from induhub.core.errors import AppError

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
TYPES = {"number", "integer", "boolean", "string", "enum", "object"}
ACCESS = {"r", "w", "rw"}
LEVELS = {"info", "warning", "critical"}
MAX_OBJECT_DEPTH = 8


def _fail(collection: str, index: int, field: str, message: str, **extra) -> None:
    raise AppError(
        "VALID_THING_MODEL",
        message,
        status_code=422,
        details={"collection": collection, "index": index, "field": field, **extra},
    )


def _is_finite_number(value) -> bool:
    """``math.isfinite`` overflows on ints too large for a float; those are finite."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _field(item, collection: str, index: int, *, depth: int = 0) -> dict:
    if not isinstance(item, dict):
        _fail(collection, index, "item", "字段必须是对象")
    key = item.get("key")
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        _fail(collection, index, "key", "key 必须匹配 ^[a-z][a-z0-9_]{0,63}$")
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        _fail(collection, index, "name", "name 不能为空")
    kind = item.get("type")
    if not isinstance(kind, str) or kind not in TYPES:
        _fail(collection, index, "type", "type 不支持")
    access = item.get("access", "r")
    if not isinstance(access, str) or access not in ACCESS:
        _fail(collection, index, "access", "access 只能是 r/w/rw")
    normalized = {**item, "access": access}
    if kind in {"number", "integer"}:
        low, high = item.get("min"), item.get("max")
        for field_name, value in (("min", low), ("max", high)):
            if value is not None and not _is_finite_number(value):
                _fail(collection, index, field_name, f"{field_name} 必须是有限数字")
        if low is not None and high is not None and low >= high:
            _fail(collection, index, "min", "min 必须小于 max")
        precision = item.get("precision")
        if precision is not None and (
            isinstance(precision, bool) or not isinstance(precision, int) or not 0 <= precision <= 6
        ):
            _fail(collection, index, "precision", "precision 必须是 0~6 的整数")
    if kind == "string":
        max_length = item.get("max_length")
        if max_length is not None and (
            isinstance(max_length, bool)
            or not isinstance(max_length, int)
            or not 1 <= max_length <= 4096
        ):
            _fail(collection, index, "max_length", "max_length 必须是 1~4096")
    if kind == "enum":
        values = item.get("values")
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(value, str) for value in values)
            or len(set(values)) != len(values)
        ):
            _fail(collection, index, "values", "values 必须是非空且不重复的字符串数组")
    if kind == "object":
        if depth >= MAX_OBJECT_DEPTH:
            _fail(
                collection,
                index,
                "properties",
                f"object 嵌套不能超过 {MAX_OBJECT_DEPTH} 层",
            )
        children = item.get("properties")
        if not isinstance(children, list):
            _fail(collection, index, "properties", "object 必须有 properties 数组")
        normalized["properties"] = _fields(children, collection, depth=depth + 1)
    return normalized


def _fields(items, collection: str, *, depth: int = 0) -> list[dict]:
    if not isinstance(items, list):
        _fail(collection, 0, "items", "必须是数组")
    seen: set[str] = set()
    normalized_items: list[dict] = []
    for index, item in enumerate(items):
        normalized = _field(item, collection, index, depth=depth)
        if normalized["key"] in seen:
            _fail(collection, index, "key", f"key 重复: {normalized['key']}")
        seen.add(normalized["key"])
        normalized_items.append(normalized)
    return normalized_items


def _named_fields(items, collection: str) -> list[dict]:
    if not isinstance(items, list):
        _fail(collection, 0, "items", "必须是数组")
    seen: set[str] = set()
    normalized_items: list[dict] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            _fail(collection, index, "item", "字段必须是对象")
        key = item.get("key")
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
            _fail(collection, index, "key", "key 必须匹配 ^[a-z][a-z0-9_]{0,63}$")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            _fail(collection, index, "name", "name 不能为空")
        if key in seen:
            _fail(collection, index, "key", f"key 重复: {key}")
        seen.add(key)
        normalized_items.append({**item})
    return normalized_items


def validate_thing_model(model: dict) -> dict:
    if not isinstance(model, dict):
        _fail("model", 0, "model", "物模型必须是对象")
    version = model.get("schemaVersion", 2)
    if version != 2:
        _fail("model", 0, "schemaVersion", "仅支持 schemaVersion=2")

    properties = _fields(model.get("properties", []), "properties")
    events = _named_fields(model.get("events", []), "events")
    services = _named_fields(model.get("services", []), "services")
    for index, event in enumerate(events):
        level = event.get("level", "info")
        if not isinstance(level, str) or level not in LEVELS:
            _fail("events", index, "level", "level 只能是 info/warning/critical")
        events[index] = {
            **event,
            "level": level,
            "params": _fields(event.get("params", []), "events"),
        }
    for index, service in enumerate(services):
        normalized_service = {**service}
        for side in ("input", "output"):
            normalized_service[side] = _fields(service.get(side, []), "services")
        services[index] = normalized_service

    return {
        **model,
        "schemaVersion": 2,
        "properties": properties,
        "events": events,
        "services": services,
    }
