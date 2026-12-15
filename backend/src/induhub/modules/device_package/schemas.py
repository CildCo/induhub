"""Request and response models for device packages."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DevicePackageCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    name: str
    description: str = ""
    manifest: dict


class DevicePackageSummaryOut(BaseModel):
    id: int
    code: str
    name: str
    description: str
    device_count: int
    point_count: int
    has_dashboard: bool
    rule_count: int
    created_at: datetime


class DevicePackageOut(DevicePackageSummaryOut):
    manifest: dict
    created_by: int | None


class DevicePackageListOut(BaseModel):
    items: list[DevicePackageSummaryOut]
    total: int
    page: int
    limit: int


class DevicePackageInstallIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site_id: int | None = None


class DevicePackageInstallCreatedOut(BaseModel):
    product_id: int | None
    device_ids: list[int]
    point_count: int
    dashboard_id: int | None
    rule_ids: list[int]


class DevicePackageInstallOut(BaseModel):
    created: DevicePackageInstallCreatedOut
    skipped: list[dict]
    errors: list[dict]
