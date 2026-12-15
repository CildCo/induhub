from pydantic import BaseModel, ConfigDict

from induhub.modules.device.schemas import ImportHeader


class PointIn(BaseModel):
    code: str
    name: str
    data_type: str = "number"
    unit: str | None = None
    range_min: float | None = None
    range_max: float | None = None
    sample_interval: int | None = None


class PointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: int
    code: str
    name: str
    data_type: str
    unit: str | None
    range_min: float | None
    range_max: float | None


class PointImportMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ImportHeader
    name: ImportHeader
    data_type: ImportHeader | None = None
    unit: ImportHeader | None = None


class PointImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csv: str
    mapping: PointImportMapping
