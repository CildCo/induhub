from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
)

RoleName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
PermissionCode = Annotated[str, StringConstraints(min_length=1, pattern=r"^\S+$")]


class LoginIn(BaseModel):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: EmailStr | None = None
    status: str


class MeScopeOut(BaseModel):
    site_ids: list[int] | None = None
    asset_ids: list[int] | None = None
    device_ids: list[int] | None = None
    group_ids: list[int] | None = None


class MeOut(BaseModel):
    id: int
    username: str
    email: str | None = None
    status: str
    tenant_id: int | None = None
    tenant_code: str | None = None
    tenant_name: str | None = None
    is_platform_admin: bool
    permissions: list[str]
    scope: MeScopeOut


class UserCreate(BaseModel):
    username: str
    password: str
    email: EmailStr | None = None


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    status: Literal["active", "disabled"] | None = None


class PasswordReset(BaseModel):
    password: str = Field(min_length=8, max_length=128)


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    permissions: list[str]


class RoleCreate(BaseModel):
    code: str
    name: str
    permissions: list[str] = []


class RoleUpdate(BaseModel):
    name: RoleName | None = None
    permissions: list[PermissionCode] | None = None


class UserRoleIn(BaseModel):
    role_id: int
    scope_type: str = "tenant"
    scope_id: int | None = None


class UserRoleOut(BaseModel):
    id: int
    role_id: int
    role_code: str
    role_name: str
    scope_type: str
    scope_id: int | None = None


class UserRoleListOut(BaseModel):
    items: list[UserRoleOut] = []


class GroupCreate(BaseModel):
    name: str


class GroupMemberIn(BaseModel):
    user_id: int


class GroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
