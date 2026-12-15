from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

TenantCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$",
    ),
]
TenantName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
AdminUsername = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]


class TenantCreate(BaseModel):
    code: TenantCode
    name: TenantName
    admin_username: AdminUsername
    admin_password: str


class TenantUpdate(BaseModel):
    name: TenantName | None = None
    status: Literal["active", "disabled"] | None = None


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    status: str
