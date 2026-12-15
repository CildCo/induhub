"""Structural validation for driver manifests and point mappings.

This module validates shape only: the driver ``config_schema`` is declared as
a JSON-schema object and its ``properties``/``required`` containers are
checked structurally, but instance values are not compiled or enforced here.
Basic instance-type checking lives in the driver service.
"""

import copy
import math
import re

from induhub.core.errors import AppError

CODE_RE = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")

# Database column widths in ``driver``: name(128), version(32), protocol(32).
NAME_MAX = 128
VERSION_MAX = 32
PROTOCOL_MAX = 32

MAPPING_KEYS = {"points", "device_code_path", "ts_path", "quality_path"}


def _fail(code: str, field: str, message: str, **extra) -> None:
    raise AppError(
        code,
        message,
        status_code=422,
        details={"field": field, **extra},
    )


def _non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _resource_value(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value > 0
    if isinstance(value, float):
        return math.isfinite(value) and value > 0
    return _non_empty_str(value)


def validate_driver_manifest(manifest: dict) -> dict:
    """Validate a driver manifest and return a normalized copy.

    Required fields are ``code``, ``name``, ``version``, ``protocol``,
    ``config_schema`` (an object schema), ``capabilities`` and ``resources``.
    Unknown keys are preserved for forward compatibility.
    """
    if not isinstance(manifest, dict):
        _fail("VALID_DRIVER_MANIFEST", "manifest", "驱动清单必须是对象")

    code = manifest.get("code")
    if not isinstance(code, str) or not CODE_RE.fullmatch(code):
        _fail(
            "VALID_DRIVER_MANIFEST",
            "code",
            "code 必须匹配 ^[a-z][a-z0-9-]{1,63}$",
        )

    if not _non_empty_str(manifest.get("name")):
        _fail("VALID_DRIVER_MANIFEST", "name", "name 不能为空")
    name = manifest["name"].strip()
    if len(name) > NAME_MAX:
        _fail(
            "VALID_DRIVER_MANIFEST",
            "name",
            f"name 长度不能超过 {NAME_MAX}",
            max=NAME_MAX,
        )

    version = manifest.get("version")
    if not isinstance(version, str):
        _fail(
            "VALID_DRIVER_MANIFEST",
            "version",
            "version 必须匹配 \\d+\\.\\d+\\.\\d+",
        )
    version = version.strip()
    if not VERSION_RE.fullmatch(version):
        _fail(
            "VALID_DRIVER_MANIFEST",
            "version",
            "version 必须匹配 \\d+\\.\\d+\\.\\d+",
        )
    if len(version) > VERSION_MAX:
        _fail(
            "VALID_DRIVER_MANIFEST",
            "version",
            f"version 长度不能超过 {VERSION_MAX}",
            max=VERSION_MAX,
        )

    if not _non_empty_str(manifest.get("protocol")):
        _fail("VALID_DRIVER_MANIFEST", "protocol", "protocol 不能为空")
    protocol = manifest["protocol"].strip()
    if len(protocol) > PROTOCOL_MAX:
        _fail(
            "VALID_DRIVER_MANIFEST",
            "protocol",
            f"protocol 长度不能超过 {PROTOCOL_MAX}",
            max=PROTOCOL_MAX,
        )

    config_schema = manifest.get("config_schema")
    if not isinstance(config_schema, dict) or config_schema.get("type") != "object":
        _fail(
            "VALID_DRIVER_MANIFEST",
            "config_schema",
            "config_schema 必须是 type=object 的对象",
        )
    properties = config_schema.get("properties")
    if properties is not None and not isinstance(properties, dict):
        _fail(
            "VALID_DRIVER_MANIFEST",
            "config_schema",
            "config_schema.properties 必须是对象",
        )
    if isinstance(properties, dict):
        for prop_name, subschema in properties.items():
            if not isinstance(subschema, dict):
                _fail(
                    "VALID_DRIVER_MANIFEST",
                    "config_schema",
                    "config_schema.properties 的每个值必须是对象",
                    property=prop_name,
                )
    required = config_schema.get("required")
    if required is not None and (
        not isinstance(required, list)
        or any(not isinstance(item, str) for item in required)
    ):
        _fail(
            "VALID_DRIVER_MANIFEST",
            "config_schema",
            "config_schema.required 必须是字符串数组",
        )

    capabilities = manifest.get("capabilities")
    if not isinstance(capabilities, list) or any(
        not isinstance(item, str) for item in capabilities
    ):
        _fail(
            "VALID_DRIVER_MANIFEST",
            "capabilities",
            "capabilities 必须是字符串数组",
        )

    resources = manifest.get("resources")
    if not isinstance(resources, dict):
        _fail("VALID_DRIVER_MANIFEST", "resources", "resources 必须是对象")
    for key in ("cpu", "memory"):
        if key in resources and not _resource_value(resources[key]):
            _fail(
                "VALID_DRIVER_MANIFEST",
                "resources",
                f"resources.{key} 必须是非空字符串或正数",
                resource=key,
            )

    normalized = copy.deepcopy(manifest)
    normalized["name"] = name
    normalized["version"] = version
    normalized["protocol"] = protocol
    return normalized


def validate_mapping(mapping: dict) -> dict:
    """Validate a driver point mapping and return only the known keys.

    ``points`` is a non-empty ``raw field -> point code`` string map.
    ``device_code_path`` and ``ts_path`` are required; ``quality_path`` is
    optional. Unknown keys are rejected.
    """
    if not isinstance(mapping, dict):
        _fail("VALID_DRIVER_MAPPING", "mapping", "点位映射必须是对象")

    unknown = sorted(
        (key for key in mapping if key not in MAPPING_KEYS), key=str
    )
    if unknown:
        _fail(
            "VALID_DRIVER_MAPPING",
            "mapping",
            "点位映射包含未知字段",
            unknown=unknown,
        )

    points = mapping.get("points")
    if not isinstance(points, dict) or not points:
        _fail("VALID_DRIVER_MAPPING", "points", "points 必须是非空对象")
    for key, value in points.items():
        if not _non_empty_str(key) or not _non_empty_str(value):
            _fail(
                "VALID_DRIVER_MAPPING",
                "points",
                "points 的键和值必须是非空字符串",
            )

    for field in ("device_code_path", "ts_path"):
        if not _non_empty_str(mapping.get(field)):
            _fail("VALID_DRIVER_MAPPING", field, f"{field} 不能为空")

    if "quality_path" in mapping and not _non_empty_str(mapping["quality_path"]):
        _fail("VALID_DRIVER_MAPPING", "quality_path", "quality_path 不能为空")

    return {key: mapping[key] for key in MAPPING_KEYS if key in mapping}
