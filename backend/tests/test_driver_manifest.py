import copy

import pytest

from induhub.core.driver_manifest import validate_driver_manifest, validate_mapping
from induhub.core.errors import AppError

VALID_MANIFEST = {
    "code": "modbus-tcp",
    "name": "Modbus TCP Driver",
    "version": "1.0.0",
    "protocol": "modbus",
    "config_schema": {
        "type": "object",
        "properties": {
            "host": {"type": "string"},
            "port": {"type": "integer"},
        },
        "required": ["host"],
    },
    "capabilities": ["read", "write"],
    "resources": {"cpu": "500m", "memory": "256Mi"},
}

VALID_MAPPING = {
    "points": {"temperature": "temp", "humidity": "hum"},
    "device_code_path": "device.code",
    "ts_path": "timestamp",
}


def _manifest(**overrides):
    manifest = copy.deepcopy(VALID_MANIFEST)
    manifest.update(overrides)
    return manifest


def _mapping(**overrides):
    mapping = copy.deepcopy(VALID_MAPPING)
    mapping.update(overrides)
    return mapping


def _manifest_error(manifest) -> AppError:
    with pytest.raises(AppError) as exc:
        validate_driver_manifest(manifest)
    assert exc.value.code == "VALID_DRIVER_MANIFEST"
    assert exc.value.status_code == 422
    assert exc.value.details
    return exc.value


def _mapping_error(mapping) -> AppError:
    with pytest.raises(AppError) as exc:
        validate_mapping(mapping)
    assert exc.value.code == "VALID_DRIVER_MAPPING"
    assert exc.value.status_code == 422
    assert exc.value.details
    return exc.value


def test_valid_manifest_is_returned_with_fields_preserved():
    result = validate_driver_manifest(VALID_MANIFEST)
    assert result == VALID_MANIFEST
    assert result is not VALID_MANIFEST


def test_manifest_resources_may_omit_cpu_and_memory():
    assert validate_driver_manifest(_manifest(resources={}))["resources"] == {}
    assert (
        validate_driver_manifest(_manifest(resources={"cpu": "1"}))["resources"]
        == {"cpu": "1"}
    )


def test_manifest_without_optional_keys_is_rejected():
    manifest = copy.deepcopy(VALID_MANIFEST)
    del manifest["resources"]
    _manifest_error(manifest)


@pytest.mark.parametrize(
    "manifest",
    [
        "not-a-dict",
        [],
    ],
)
def test_manifest_must_be_an_object(manifest):
    error = _manifest_error(manifest)
    assert error.details["field"] == "manifest"


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (None, "code"),
        ("", "code"),
        ("Modbus", "code"),
        ("a", "code"),
        ("has_underscore", "code"),
        ("1starts-with-digit", "code"),
        ("a" * 65, "code"),
    ],
)
def test_manifest_code_rejects_invalid_values(code, expected):
    manifest = _manifest()
    if code is None:
        del manifest["code"]
    else:
        manifest["code"] = code
    assert _manifest_error(manifest).details["field"] == expected


@pytest.mark.parametrize("code", ["ab", "modbus-tcp", "a" * 64])
def test_manifest_code_accepts_valid_values(code):
    assert validate_driver_manifest(_manifest(code=code))["code"] == code


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", None),
        ("name", ""),
        ("name", "   "),
        ("name", 7),
        ("version", None),
        ("version", ""),
        ("version", "1.0"),
        ("version", "v1.0.0"),
        ("version", "1.0.0-beta"),
        ("protocol", None),
        ("protocol", ""),
        ("protocol", 1),
    ],
)
def test_manifest_required_strings(field, value):
    manifest = _manifest()
    if value is None:
        del manifest[field]
    else:
        manifest[field] = value
    assert _manifest_error(manifest).details["field"] == field


def test_manifest_version_accepts_three_part_semver():
    result = validate_driver_manifest(_manifest(version="10.20.30"))
    assert result["version"] == "10.20.30"


def test_manifest_trims_surrounding_whitespace():
    result = validate_driver_manifest(
        _manifest(name="  Modbus  ", version=" 1.0.0 ", protocol=" modbus ")
    )

    assert result["name"] == "Modbus"
    assert result["version"] == "1.0.0"
    assert result["protocol"] == "modbus"


def test_manifest_accepts_max_length_strings():
    version = "1.0." + "1" * 28  # 32 chars, still \d+\.\d+\.\d+
    result = validate_driver_manifest(
        _manifest(name="n" * 128, version=version, protocol="p" * 32)
    )

    assert result["name"] == "n" * 128
    assert result["version"] == version
    assert result["protocol"] == "p" * 32


def test_manifest_name_rejects_overlong_value():
    error = _manifest_error(_manifest(name="n" * 129))

    assert error.details["field"] == "name"
    assert error.details["max"] == 128


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("version", "1.0." + "1" * 29),  # 33 chars
        ("protocol", "p" * 33),
    ],
)
def test_manifest_short_fields_reject_overlong_values(field, value):
    error = _manifest_error(_manifest(**{field: value}))

    assert error.details["field"] == field
    assert error.details["max"] == 32


@pytest.mark.parametrize(
    "config_schema",
    [
        None,
        "object",
        [],
        {"type": "array"},
        {"properties": {}},
        {"type": "object", "properties": "host"},
        {"type": "object", "properties": []},
        {"type": "object", "properties": {"url": "string"}},
        {"type": "object", "required": "host"},
        {"type": "object", "required": ["host", 1]},
    ],
)
def test_manifest_config_schema_must_be_object_schema(config_schema):
    manifest = _manifest()
    if config_schema is None:
        del manifest["config_schema"]
    else:
        manifest["config_schema"] = config_schema
    assert _manifest_error(manifest).details["field"] == "config_schema"


def test_manifest_config_schema_properties_values_must_be_objects():
    error = _manifest_error(
        _manifest(
            config_schema={
                "type": "object",
                "properties": {"url": "string"},
            }
        )
    )

    assert error.details["field"] == "config_schema"
    assert error.details["property"] == "url"


@pytest.mark.parametrize(
    "capabilities",
    [
        None,
        "read",
        {},
        ["read", 1],
        [None],
    ],
)
def test_manifest_capabilities_must_be_string_list(capabilities):
    manifest = _manifest()
    if capabilities is None:
        del manifest["capabilities"]
    else:
        manifest["capabilities"] = capabilities
    assert _manifest_error(manifest).details["field"] == "capabilities"


def test_manifest_capabilities_may_be_empty():
    assert validate_driver_manifest(_manifest(capabilities=[]))["capabilities"] == []


@pytest.mark.parametrize(
    "resources",
    [
        None,
        "cpu",
        [],
        {"cpu": None},
        {"cpu": ""},
        {"memory": ""},
        {"memory": True},
    ],
)
def test_manifest_resources_must_be_plain_object(resources):
    manifest = _manifest()
    if resources is None:
        del manifest["resources"]
    else:
        manifest["resources"] = resources
    assert _manifest_error(manifest).details["field"] == "resources"


def test_manifest_preserves_extra_keys():
    manifest = _manifest(vendor="acme")
    assert validate_driver_manifest(manifest)["vendor"] == "acme"


def test_manifest_result_is_a_deep_copy():
    manifest = _manifest()
    result = validate_driver_manifest(manifest)
    result["config_schema"]["properties"]["host"]["type"] = "integer"
    assert manifest["config_schema"]["properties"]["host"]["type"] == "string"


# --- mapping -------------------------------------------------------------


def test_valid_mapping_is_returned_with_known_keys_preserved():
    result = validate_mapping(VALID_MAPPING)
    assert result == VALID_MAPPING
    assert result is not VALID_MAPPING


def test_mapping_accepts_optional_quality_path():
    mapping = _mapping(quality_path="quality")
    assert validate_mapping(mapping)["quality_path"] == "quality"


@pytest.mark.parametrize(
    "mapping",
    [
        "not-a-dict",
        [],
    ],
)
def test_mapping_must_be_an_object(mapping):
    assert _mapping_error(mapping).details["field"] == "mapping"


@pytest.mark.parametrize(
    "points",
    [
        None,
        {},
        "temperature",
        [],
        {1: "temp"},
        {"temperature": 1},
        {"temperature": ""},
        {"": "temp"},
    ],
)
def test_mapping_points_must_be_non_empty_str_map(points):
    mapping = _mapping()
    if points is None:
        del mapping["points"]
    else:
        mapping["points"] = points
    assert _mapping_error(mapping).details["field"] == "points"


@pytest.mark.parametrize("field", ["device_code_path", "ts_path"])
@pytest.mark.parametrize("value", [None, "", "   ", 7])
def test_mapping_required_paths(field, value):
    mapping = _mapping()
    if value is None:
        del mapping[field]
    else:
        mapping[field] = value
    assert _mapping_error(mapping).details["field"] == field


@pytest.mark.parametrize("value", ["", "   ", 7])
def test_mapping_optional_quality_path_must_be_non_empty(value):
    assert _mapping_error(_mapping(quality_path=value)).details["field"] == "quality_path"


def test_mapping_rejects_unknown_keys():
    error = _mapping_error(_mapping(unknown="x"))
    assert error.details["field"] == "mapping"
    assert error.details["unknown"] == ["unknown"]


def test_mapping_preserves_all_known_keys():
    result = validate_mapping(_mapping(quality_path="status.quality"))
    assert set(result) == {
        "points",
        "device_code_path",
        "ts_path",
        "quality_path",
    }
