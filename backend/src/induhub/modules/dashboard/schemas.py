"""Request and response models for dashboards and public share reads."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DashboardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str
    layout: dict
    widgets: list
    variables: list
    entities: list = []
    version: int
    is_public: bool
    is_template: bool
    created_by: int | None
    created_at: datetime
    updated_at: datetime


class PublicDashboardOut(BaseModel):
    """Public share view: no internal user id or share token."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str
    layout: dict
    widgets: list
    variables: list
    entities: list = []
    version: int
    updated_at: datetime


class DashboardSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str
    widget_count: int
    version: int
    is_public: bool
    is_template: bool
    created_at: datetime
    updated_at: datetime


class DashboardListOut(BaseModel):
    items: list[DashboardSummaryOut]
    total: int
    page: int
    limit: int


class DashboardShareOut(BaseModel):
    token: str
    url_path: str


class PublicSeriesOut(BaseModel):
    items: list[dict]
    resolution: str
    agg: str


class PublicLatestOut(BaseModel):
    items: list[dict]


class PublicAlarmOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: int
    severity: str
    status: str
    message: str
    labels: dict
    first_triggered_at: datetime
    last_triggered_at: datetime
    count: int


class PublicAlarmListOut(BaseModel):
    items: list[PublicAlarmOut]
