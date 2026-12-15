from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ShadowPatch(BaseModel):
    desired: dict


class ShadowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    reported: dict
    desired: dict
    delta: dict
    version: int
    updated_at: datetime
