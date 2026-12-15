"""Request and response models for OTA package uploads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from induhub.core.config import settings


class UploadCreateIn(BaseModel):
    """Open a resumable upload session for a new package artifact."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    size_bytes: int = Field(gt=0)
    file_name: str | None = Field(default=None, max_length=255)

    @field_validator("file_name")
    @classmethod
    def _valid_file_name(cls, value: str | None) -> str | None:
        """Strip whitespace and reject control characters in stored names."""
        if value is None:
            return None
        candidate = value.strip()
        if not candidate:
            return None
        if any(ord(char) < 32 or ord(char) == 127 for char in candidate):
            raise PydanticCustomError(
                "ota_file_name_invalid",
                "file_name must not contain control characters",
            )
        return candidate

    @model_validator(mode="after")
    def _size_within_limit(self) -> UploadCreateIn:
        # The configured bound is read at request time so operators and tests
        # can change it without rebuilding the schema.  A Pydantic custom
        # error keeps the validation context JSON-serializable; a plain
        # ValueError would put the exception object in ``ctx`` and break the
        # error envelope.
        if self.size_bytes > settings.ota_max_bytes:
            raise PydanticCustomError(
                "ota_size_exceeds_limit",
                "size_bytes must not exceed {max_bytes} bytes",
                {"max_bytes": settings.ota_max_bytes},
            )
        return self


class UploadOut(BaseModel):
    """State of an upload session, including the durable offset."""

    upload_id: str
    name: str
    version: str
    size_bytes: int
    received_bytes: int
    status: str
    max_chunk_bytes: int


class UploadChunkOut(BaseModel):
    upload_id: str
    received_bytes: int


class PackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    version: str
    file_name: str
    size_bytes: int
    sha256: str
    signature: str
    status: str
    created_at: datetime


class PackageListOut(BaseModel):
    items: list[PackageOut]
    total: int


class OtaStatusOut(BaseModel):
    enabled: bool
    max_bytes: int


class PublicKeyOut(BaseModel):
    algorithm: Literal["ed25519"] = "ed25519"
    public_key_pem: str
