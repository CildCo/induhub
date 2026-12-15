"""Unauthenticated read-only routes for shared dashboards."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.modules.asset.schemas import (
    AssetAttributeListOut,
    AssetAttributeOut,
)
from induhub.modules.dashboard import service
from induhub.modules.dashboard.schemas import (
    PublicAlarmListOut,
    PublicAlarmOut,
    PublicDashboardOut,
    PublicLatestOut,
    PublicSeriesOut,
)

router = APIRouter(prefix="/public/dashboards", tags=["dashboard-public"])

Resolution = Literal["auto", "raw", "1m", "1h", "1d"]
Aggregate = Literal["avg", "min", "max", "count"]


@router.get("/{token}", response_model=PublicDashboardOut)
def get_public_dashboard(
    token: str,
    db: Session = Depends(get_db),
):
    return service.public_dashboard(db, token)


@router.get("/{token}/entities")
def get_public_entities(
    token: str,
    db: Session = Depends(get_db),
):
    dashboard = service.public_dashboard(db, token)
    return {"items": service.resolve_entities(db, dashboard)}


@router.get("/{token}/series", response_model=PublicSeriesOut)
def get_public_series(
    token: str,
    device_id: int,
    point_code: str,
    start: datetime,
    end: datetime,
    limit: int = Query(default=2000, ge=1, le=10000),
    resolution: Resolution = "auto",
    agg: Aggregate = "avg",
    db: Session = Depends(get_db),
):
    dashboard = service.public_dashboard(db, token)
    items, chosen = service.public_series(
        db,
        dashboard,
        device_id,
        point_code,
        start,
        end,
        limit=limit,
        resolution=resolution,
        agg=agg,
    )
    return PublicSeriesOut(items=items, resolution=chosen, agg=agg)


@router.get("/{token}/latest", response_model=PublicLatestOut)
def get_public_latest(
    token: str,
    device_id: int,
    db: Session = Depends(get_db),
):
    dashboard = service.public_dashboard(db, token)
    return PublicLatestOut(
        items=service.public_latest(db, dashboard, device_id)
    )


@router.get("/{token}/alarms", response_model=PublicAlarmListOut)
def get_public_alarms(
    token: str,
    status: str | None = "active",
    limit: int = Query(default=5, ge=1, le=50),
    db: Session = Depends(get_db),
):
    dashboard = service.public_dashboard(db, token)
    return PublicAlarmListOut(
        items=[
            PublicAlarmOut.model_validate(alarm)
            for alarm in service.public_alarms(
                db, dashboard, status=status, limit=limit
            )
        ]
    )


@router.get("/{token}/assets/{asset_id}/attributes", response_model=AssetAttributeListOut)
def get_public_asset_attributes(
    token: str,
    asset_id: int,
    db: Session = Depends(get_db),
):
    dashboard = service.public_dashboard(db, token)
    return AssetAttributeListOut(
        items=[
            AssetAttributeOut.model_validate(item)
            for item in service.public_asset_attributes(db, dashboard, asset_id)
        ]
    )
