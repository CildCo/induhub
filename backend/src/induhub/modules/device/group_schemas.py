from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

GroupCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
GroupName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]


class DeviceGroupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: GroupCode
    name: GroupName
    description: str | None = Field(default=None, max_length=255)


class DeviceGroupUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: GroupCode | None = None
    name: GroupName | None = None
    description: str | None = Field(default=None, max_length=255)


class DeviceGroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None
    created_at: datetime


class MemberIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: int
