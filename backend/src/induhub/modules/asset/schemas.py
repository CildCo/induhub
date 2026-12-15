from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

AssetTypeCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
AssetTypeName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
AttributeCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
AttributeName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
AttributeUnit = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)
]
AttributeDataType = Literal["number", "string", "boolean"]
AttributeSource = Literal["static", "telemetry"]


class AssetTypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: AssetTypeCode
    name: AssetTypeName


class AssetTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


class AttributeDefinitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: AttributeCode
    name: AttributeName
    data_type: AttributeDataType = "number"
    unit: AttributeUnit | None = None
    source: AttributeSource = "static"
    required: bool = False
    sort_order: int = 0


class AttributeDefinitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type_id: int
    code: str
    name: str
    data_type: str
    unit: str | None
    source: str
    required: bool
    sort_order: int


class AttributeDefinitionListOut(BaseModel):
    items: list[AttributeDefinitionOut]


class AssetAttributeBindingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: int = Field(gt=0)
    point_code: str = Field(min_length=1, max_length=64)


class AssetAttributeValueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    definition_id: int = Field(gt=0)
    value_text: str | None = Field(default=None, max_length=512)
    device_id: int | None = Field(default=None, gt=0)
    point_code: str | None = Field(default=None, max_length=64)
    bindings: list[AssetAttributeBindingIn] = Field(default_factory=list, max_length=50)
    formula: str | None = Field(default=None, max_length=512)
    aggregate: Literal["first", "sum", "avg", "min", "max", "count"] = "first"


class AssetAttributeBulkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AssetAttributeValueIn] = Field(default_factory=list, max_length=200)


class AssetAttributeOut(BaseModel):
    """A template merged with the asset's value, binding and latest reading."""

    id: int | None
    definition_id: int
    code: str
    name: str
    data_type: str
    unit: str | None
    source: str
    required: bool
    sort_order: int
    value_text: str | None
    device_id: int | None
    device_code: str | None
    device_name: str | None
    point_code: str | None
    point_name: str | None
    latest_value: float | str | None
    quality: int | None
    received_ts: datetime | None
    bindings: list[AssetAttributeBindingIn] = []
    formula: str | None = None
    aggregate: str = "first"


class AssetAttributeListOut(BaseModel):
    items: list[AssetAttributeOut]
