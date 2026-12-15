from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: str = Field(min_length=1)
    event_key: str = Field(min_length=1)
    level: str | None = None
    params: dict = Field(default_factory=dict)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_key: str
    level: str
    params: dict
    device_ts: datetime
    received_ts: datetime
