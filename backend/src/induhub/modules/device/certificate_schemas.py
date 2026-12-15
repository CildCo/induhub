"""Request/response schemas for the device certificate API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

CertificateName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
RevokeReason = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]

MIN_VALIDITY_DAYS = 1
MAX_VALIDITY_DAYS = 3650


class CertificateIssueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CertificateName = "default"
    # ``None`` means "use INDUHUB_CERT_DEFAULT_DAYS" (365 unless configured).
    validity_days: int | None = Field(
        default=None, ge=MIN_VALIDITY_DAYS, le=MAX_VALIDITY_DAYS
    )


class CertificateRotateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CertificateName | None = None
    validity_days: int | None = Field(
        default=None, ge=MIN_VALIDITY_DAYS, le=MAX_VALIDITY_DAYS
    )
    revoke_old: bool = False


class CertificateRevokeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: RevokeReason | None = None


class CertificateOut(BaseModel):
    """Certificate metadata; never contains either private key."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    serial: str
    subject_cn: str
    fingerprint_sha256: str
    not_before: datetime
    not_after: datetime
    status: str
    revoked_at: datetime | None
    revoke_reason: str | None
    created_at: datetime


class CertificateListOut(BaseModel):
    items: list[CertificateOut]


class IssuedCertificateOut(BaseModel):
    """An issued certificate: the private key is present exactly this once."""

    certificate_id: int
    name: str
    serial: str
    subject_cn: str
    fingerprint_sha256: str
    certificate_pem: str
    private_key_pem: str = Field(repr=False)
    not_before: datetime
    not_after: datetime


class CertificateRevokeOut(BaseModel):
    revoked: bool


class CaOut(BaseModel):
    certificate_pem: str
