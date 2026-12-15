import copy

import pytest

from induhub.core.errors import AppError
from induhub.core.thing_model import validate_thing_model


def test_normalizes_missing_schema_version_and_collections():
    model = validate_thing_model(
        {"properties": [{"key": "temperature", "name": "温度", "type": "number"}]}
    )
    assert model["schemaVersion"] == 2
    assert model["events"] == []
    assert model["services"] == []
    assert model["properties"][0]["access"] == "r"


@pytest.mark.parametrize(
    "model, collection, field",
    [
        (
            {"properties": [{"key": "Bad Key", "name": "X", "type": "number"}]},
            "properties",
            "key",
        ),
        (
            {"properties": [{"key": "x", "name": "X", "type": "float"}]},
            "properties",
            "type",
        ),
        (
            {
                "properties": [
                    {"key": "x", "name": "X", "type": "number", "min": 5, "max": 1}
                ]
            },
            "properties",
            "min",
        ),
        (
            {"properties": [{"key": "x", "name": "X", "type": "enum", "values": []}]},
            "properties",
            "values",
        ),
        (
            {"events": [{"key": "e", "name": "E", "level": "bad"}]},
            "events",
            "level",
        ),
        (
            {
                "services": [
                    {
                        "key": "s",
                        "name": "S",
                        "input": [
                            {"key": "p", "name": "P", "type": "enum", "values": []}
                        ],
                    }
                ]
            },
            "services",
            "values",
        ),
    ],
)
def test_rejects_invalid_models(model, collection, field):
    with pytest.raises(AppError) as exc:
        validate_thing_model(model)
    assert exc.value.code == "VALID_THING_MODEL"
    assert exc.value.details["collection"] == collection
    assert exc.value.details["field"] == field


def test_rejects_unhashable_type_without_crashing():
    with pytest.raises(AppError) as exc:
        validate_thing_model(
            {"properties": [{"key": "x", "name": "X", "type": []}]}
        )
    assert exc.value.code == "VALID_THING_MODEL"
    assert exc.value.details["field"] == "type"


def test_object_property_recurses_and_rejects_duplicate_nested_keys():
    with pytest.raises(AppError) as exc:
        validate_thing_model(
            {
                "properties": [
                    {
                        "key": "payload",
                        "name": "负载",
                        "type": "object",
                        "properties": [
                            {"key": "a", "name": "A", "type": "number"},
                            {"key": "a", "name": "A2", "type": "number"},
                        ],
                    }
                ]
            }
        )
    assert exc.value.details["field"] == "key"


def test_does_not_mutate_input_model():
    model = {
        "properties": [{"key": "temperature", "name": "温度", "type": "number"}],
        "events": [{"key": "alarm", "name": "报警", "params": []}],
        "services": [
            {
                "key": "set",
                "name": "设置",
                "input": [{"key": "target", "name": "目标", "type": "number"}],
            }
        ],
    }
    snapshot = copy.deepcopy(model)
    validate_thing_model(model)
    assert model == snapshot


def test_normalizes_nested_object_and_service_io():
    model = {
        "properties": [
            {
                "key": "payload",
                "name": "负载",
                "type": "object",
                "properties": [{"key": "a", "name": "A", "type": "number"}],
            }
        ],
        "events": [
            {
                "key": "alarm",
                "name": "报警",
                "params": [{"key": "detail", "name": "详情", "type": "string"}],
            }
        ],
        "services": [
            {
                "key": "set",
                "name": "设置",
                "input": [{"key": "target", "name": "目标", "type": "number"}],
                "output": [{"key": "accepted", "name": "已接受", "type": "boolean"}],
            }
        ],
    }
    snapshot = copy.deepcopy(model)
    result = validate_thing_model(model)

    assert model == snapshot
    assert result["properties"][0]["access"] == "r"
    assert result["properties"][0]["properties"][0]["access"] == "r"
    assert result["events"][0]["level"] == "info"
    assert result["events"][0]["params"][0]["access"] == "r"
    assert result["services"][0]["input"][0]["access"] == "r"
    assert result["services"][0]["output"][0]["access"] == "r"


@pytest.mark.parametrize("model", [None, [], "x", 1])
def test_rejects_non_dict_model(model):
    with pytest.raises(AppError) as exc:
        validate_thing_model(model)
    assert exc.value.code == "VALID_THING_MODEL"
    assert exc.value.status_code == 422
    assert exc.value.details == {
        "collection": "model",
        "index": 0,
        "field": "model",
    }


@pytest.mark.parametrize(
    "field, value",
    [
        ("min", float("inf")),
        ("min", float("-inf")),
        ("min", float("nan")),
        ("max", float("inf")),
    ],
)
def test_rejects_non_finite_numeric_bounds(field, value):
    with pytest.raises(AppError) as exc:
        validate_thing_model(
            {
                "properties": [
                    {"key": "t", "name": "T", "type": "number", field: value}
                ]
            }
        )
    assert exc.value.code == "VALID_THING_MODEL"
    assert exc.value.details["field"] == field


def test_huge_integer_bounds_are_treated_as_finite():
    model = validate_thing_model(
        {
            "properties": [
                {"key": "t", "name": "T", "type": "integer", "min": 10**400}
            ]
        }
    )
    assert model["properties"][0]["min"] == 10**400


def test_huge_integer_bounds_still_validate_range_order():
    with pytest.raises(AppError) as exc:
        validate_thing_model(
            {
                "properties": [
                    {
                        "key": "t",
                        "name": "T",
                        "type": "number",
                        "min": 10**400,
                        "max": 1,
                    }
                ]
            }
        )
    assert exc.value.code == "VALID_THING_MODEL"
    assert exc.value.status_code == 422
    assert exc.value.details["field"] == "min"


def _nested_object(depth: int) -> dict:
    item = {"key": "leaf", "name": "Leaf", "type": "number"}
    for level in range(depth):
        item = {
            "key": f"level{level}",
            "name": "Object",
            "type": "object",
            "properties": [item],
        }
    return item


def test_accepts_object_nesting_at_limit():
    model = validate_thing_model({"properties": [_nested_object(8)]})
    assert model["properties"][0]["type"] == "object"


def test_rejects_object_nesting_beyond_limit():
    with pytest.raises(AppError) as exc:
        validate_thing_model({"properties": [_nested_object(9)]})
    assert exc.value.code == "VALID_THING_MODEL"
    assert exc.value.details["collection"] == "properties"
    assert exc.value.details["field"] == "properties"
