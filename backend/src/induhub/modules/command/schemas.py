from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CommandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str = Field(min_length=1)
    params: dict = Field(default_factory=dict)
    expires_at: datetime | None = None
    approval_id: int | None = None


class CommandReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: str = Field(min_length=1)
    status: Literal["success", "failed"]
    result: dict = Field(default_factory=dict)


class CommandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    command_id: str
    device_id: int
    service: str
    params: dict
    status: str
    requested_at: datetime
    approval_id: int | None = None
    expires_at: datetime
    response: dict | None
    responded_at: datetime | None
    retries: int
    error: str | None
    idempotency_key: str | None = None
