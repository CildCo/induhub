"""Request and response models for tenant quotas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class QuotaLimitsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    max_devices: int | None = None
    max_users: int | None = None
    max_dashboards: int | None = None
    max_readings_per_day: int | None = None


class QuotaUpdate(BaseModel):
    """Full replacement: an omitted or null field clears that limit."""

    max_devices: int | None = Field(default=None, ge=0)
    max_users: int | None = Field(default=None, ge=0)
    max_dashboards: int | None = Field(default=None, ge=0)
    max_readings_per_day: int | None = Field(default=None, ge=0)


class QuotaUsageOut(BaseModel):
    devices: int
    users: int
    dashboards: int
    readings_today: int


class QuotaOverviewOut(BaseModel):
    limits: QuotaLimitsOut
    usage: QuotaUsageOut
