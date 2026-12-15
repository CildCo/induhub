"""Request and response models for OTA jobs and device delivery."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class JobTargetIn(BaseModel):
    """One target selector; exactly one selector must be provided."""

    model_config = ConfigDict(extra="forbid")

    device_ids: list[int] | None = None
    group_id: int | None = None
    tag_key: str | None = Field(default=None, min_length=1, max_length=64)
    tag_value: str | None = Field(default=None, min_length=1, max_length=256)
    all: bool | None = None


class JobCreateIn(BaseModel):
    """Create a rollout for one ready package over a frozen target set."""

    model_config = ConfigDict(extra="forbid")

    package_id: int
    name: str | None = Field(default=None, min_length=1, max_length=128)
    target: JobTargetIn
    rollout_percent: int = Field(default=100, ge=1, le=100)
    batch_size: int = Field(default=0, ge=0)


class JobCounts(BaseModel):
    """Per-status target counts; ``active`` groups in-flight device states."""

    total: int = 0
    pending: int = 0
    dispatched: int = 0
    active: int = 0
    success: int = 0
    failed: int = 0
    cancelled: int = 0
    rollback_pending: int = 0
    rolled_back: int = 0


class JobPackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    version: str
    file_name: str
    size_bytes: int
    sha256: str
    signature: str


class JobOut(BaseModel):
    id: int
    name: str
    status: str
    # A package row can be missing only in defensive/stale data; the list
    # tombstones it instead of failing every other job.
    package: JobPackageOut | None
    rollout_percent: int
    batch_size: int
    batch_index: int
    counts: JobCounts
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class JobTargetOut(BaseModel):
    device_id: int
    device_code: str
    device_name: str
    status: str
    progress: int
    error: str | None
    updated_at: datetime
    reported_at: datetime | None


class JobDetailOut(JobOut):
    targets: list[JobTargetOut]


class JobListOut(BaseModel):
    items: list[JobOut]
    total: int


class DevicePackageOut(BaseModel):
    name: str
    version: str
    file_name: str
    size_bytes: int
    sha256: str
    signature: str


class DeviceTargetOut(BaseModel):
    job_id: int
    package: DevicePackageOut
    job_status: str
    status: str
    progress: int
    error: str | None
    action: Literal["install", "rollback"]


class DeviceJobListOut(BaseModel):
    items: list[DeviceTargetOut]


class TenantDeviceJobOut(BaseModel):
    """One target row as seen in a device's OTA tab."""

    job_id: int
    job_name: str
    package: JobPackageOut | None
    job_status: str
    status: str
    progress: int
    error: str | None
    updated_at: datetime


class TenantDeviceJobListOut(BaseModel):
    items: list[TenantDeviceJobOut]
    total: int


class DeviceStatusIn(BaseModel):
    """A device progress/state report for one target."""

    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "downloading",
        "verifying",
        "applying",
        "success",
        "failed",
        "rolled_back",
    ]
    progress: int | None = Field(default=None, ge=0, le=100)
    error: str | None = Field(default=None, max_length=512)


class DeviceStatusOut(BaseModel):
    job_id: int
    status: str
    progress: int
