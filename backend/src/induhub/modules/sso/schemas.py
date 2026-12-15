"""Request/response models for tenant SSO providers."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

ProviderCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    ),
]
ProviderName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
Issuer = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
]
ClientId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
RoleCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
Scopes = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]

DEFAULT_SCOPES = "openid email profile"


def _validate_issuer(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parsed = urlsplit(value)
        parsed.port  # noqa: B018 - force URL parsing to validate the port
    except ValueError as exc:
        raise ValueError("issuer 必须是有效的 URL") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("issuer 必须是 http/https URL")
    if parsed.username or parsed.password:
        raise ValueError("issuer 不能包含凭据")
    if parsed.query or parsed.fragment:
        raise ValueError("issuer 不能包含查询参数或片段")
    return value


class SsoProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ProviderCode
    name: ProviderName
    issuer: Issuer
    client_id: ClientId
    client_secret: str = Field(min_length=1, max_length=4096)
    scopes: Scopes = DEFAULT_SCOPES
    default_role_code: RoleCode | None = None
    auto_create_users: bool = True
    enabled: bool = True

    @field_validator("issuer")
    @classmethod
    def validate_issuer(cls, value: str) -> str:
        return _validate_issuer(value)  # type: ignore[return-value]


class SsoProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ProviderCode | None = None
    name: ProviderName | None = None
    issuer: Issuer | None = None
    client_id: ClientId | None = None
    # Omitted or blank keeps the stored secret.
    client_secret: str | None = Field(default=None, max_length=4096)
    scopes: Scopes | None = None
    default_role_code: RoleCode | None = None
    auto_create_users: bool | None = None
    enabled: bool | None = None

    @field_validator("issuer")
    @classmethod
    def validate_issuer(cls, value: str | None) -> str | None:
        return _validate_issuer(value)


class SsoProviderOut(BaseModel):
    id: int
    code: str
    name: str
    issuer: str
    client_id: str
    scopes: str
    default_role_code: str | None = None
    auto_create_users: bool
    enabled: bool
    has_client_secret: bool
    created_at: datetime
    updated_at: datetime


class SsoProviderListOut(BaseModel):
    items: list[SsoProviderOut] = []


class SsoProviderTestOut(BaseModel):
    ok: bool
    issuer: str
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    error: str | None = None


class SsoPublicProviderOut(BaseModel):
    id: int
    code: str
    name: str


class SsoPublicProviderListOut(BaseModel):
    items: list[SsoPublicProviderOut] = []


class SsoLoginOut(BaseModel):
    authorization_url: str
