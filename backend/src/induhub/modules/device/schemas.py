from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

TimelineKind = Literal[
    "telemetry",
    "event",
    "shadow",
    "command",
    "alarm",
    "rule",
    "delivery",
    "ota",
    "certificate",
]

DeviceCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$",
    ),
]


class DeviceIn(BaseModel):
    code: DeviceCode
    name: str
    product_id: int
    site_id: int | None = None
    asset_id: int | None = None


class DeviceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    site_id: int | None = None
    asset_id: int | None = None


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    product_id: int
    site_id: int | None
    asset_id: int | None
    lifecycle_status: str
    connectivity_status: str
    model_version_id: int | None


CredentialName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]


class CredentialIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CredentialName = "default"
    expires_at: datetime | None = None


class CredentialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: str
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked: bool
    created_at: datetime


class TimelineItem(BaseModel):
    """One merged data-flow entry for a device."""

    time: datetime
    kind: TimelineKind
    title: str
    detail: str
    status: str


class DeviceTimelineOut(BaseModel):
    items: list[TimelineItem]


ImportStatus = Literal["created", "skipped", "failed"]

# CSV header names are user supplied; the mapping fields name the header that
# holds each logical column. ``strip_whitespace`` keeps padded input usable.
ImportHeader = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]


class ImportRowResult(BaseModel):
    """One row outcome of a bulk import.

    ``row`` is the 1-based ordinal of the data row (the header line is not
    counted), so it stays stable even when a quoted field contains a newline.
    """

    row: int
    code: str
    status: ImportStatus
    device_id: int | None = None
    error: str | None = None


class ImportBatchOut(BaseModel):
    items: list[ImportRowResult]
    created: int
    skipped: int
    failed: int


class DeviceImportMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ImportHeader
    name: ImportHeader
    product_code: ImportHeader
    site_code: ImportHeader | None = None


class DeviceImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csv: str
    mapping: DeviceImportMapping
    skip_existing: bool = False


class CommissioningDeviceOut(BaseModel):
    id: int
    code: str
    name: str
    lifecycle_status: str
    connectivity_status: str


class CommissioningEndpointsOut(BaseModel):
    http_ingest: str
    mqtt_topic: str
    mqtt_unqualified_topic: str


class CommissioningChecksOut(BaseModel):
    active: bool
    credential: bool
    telemetry: bool
    command: bool
    shadow: bool


class CommissioningOut(BaseModel):
    device: CommissioningDeviceOut
    endpoints: CommissioningEndpointsOut
    checks: CommissioningChecksOut
    latest_received_at: datetime | None
    last_command_status: str | None
    credential_count: int
