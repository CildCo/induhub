from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ProductIn(BaseModel):
    code: str
    name: str
    category: str | None = None
    thing_model: dict = {}
    profile: dict = {}
    auto_activate: bool = True


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    category: str | None = None
    profile: dict | None = None
    auto_activate: bool | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    category: str | None
    thing_model: dict
    profile: dict
    auto_activate: bool
    current_model_version_id: int | None


class ModelVersionIn(BaseModel):
    model: dict


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    version: int
    model: dict
    status: str
    created_at: datetime
