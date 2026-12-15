from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

TAG_KEY_PATTERN = r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$"

TagKey = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=TAG_KEY_PATTERN,
    ),
]
TagValue = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)
]


class TagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: TagKey
    value: TagValue


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: str
    created_at: datetime
