from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import (
    apply_device_scope,
    scoped_device,
    tenant_object_or_error,
)
from induhub.ingest.normalize import NormalizedReading, _parse_ts, normalize_quality
from induhub.modules.device.models import Device
from induhub.modules.telemetry import service, stream

router = APIRouter(tags=["telemetry"])

Resolution = Literal["auto", "raw", "1m", "1h", "1d"]
Aggregate = Literal["avg", "min", "max", "count"]

STREAM_MAX_DEVICES = 50


def _device_or_error(db: Session, device_id: int, principal: Principal) -> Device:
    device = tenant_object_or_error(
        db, Device, device_id, principal.tenant_id, "NOT_FOUND_DEVICE", "设备不存在"
    )
    if scoped_device(db, device_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return device


@router.get("/devices/{device_id}/latest")
def latest(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.telemetry.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    return {"items": service.get_latest(db, device_id, device.tenant_id)}


@router.get("/telemetry/series")
def series(
    device_id: int,
    point_code: str,
    start: datetime,
    end: datetime,
    limit: int = Query(2000, ge=1, le=10000),
    resolution: Resolution = "auto",
    agg: Aggregate = "avg",
    principal: Principal = Depends(require_tenant_permission("device.telemetry.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    items, chosen = service.get_series(
        db,
        device_id,
        device.tenant_id,
        point_code,
        start,
        end,
        limit,
        resolution=resolution,
        agg=agg,
    )
    return {"items": items, "resolution": chosen, "agg": agg}


def _scope_is_narrowed(principal: Principal) -> bool:
    scope = principal.scope
    if scope is None:
        return False
    return any(
        value is not None
        for value in (
            scope.site_ids,
            scope.asset_ids,
            scope.device_ids,
            scope.group_ids,
        )
    )


def _visible_device_ids(db: Session, principal: Principal) -> list[int]:
    return list(
        db.scalars(
            apply_device_scope(
                select(Device.id).where(Device.tenant_id == principal.tenant_id),
                principal.scope,
            )
        ).all()
    )


def _stream_device_ids(
    db: Session, raw: str | None, principal: Principal
) -> list[int] | None:
    """Resolve the stream's device filter before any bytes are streamed.

    ``None`` means "every device in the caller's tenant scope"; the generator
    then relies on the tenant predicate. Every explicitly requested device is
    checked with the same tenant and scope rule as ``/devices/{id}/latest``.
    """
    if raw is None or not raw.strip():
        if _scope_is_narrowed(principal):
            return _visible_device_ids(db, principal)
        return None

    requested: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            device_id = int(part)
        except ValueError:
            raise AppError(
                "STREAM_DEVICE_INVALID", "设备 ID 不合法", status_code=422
            ) from None
        if device_id not in requested:
            requested.append(device_id)

    if not requested:
        if _scope_is_narrowed(principal):
            return _visible_device_ids(db, principal)
        return None
    if len(requested) > STREAM_MAX_DEVICES:
        raise AppError(
            "STREAM_DEVICE_LIMIT",
            f"最多订阅 {STREAM_MAX_DEVICES} 台设备",
            status_code=422,
        )
    for device_id in requested:
        _device_or_error(db, device_id, principal)
    return requested


@router.get("/telemetry/stream")
def stream_readings(
    request: Request,
    device_ids: str | None = None,
    principal: Principal = Depends(require_tenant_permission("device.telemetry.read")),
    db: Session = Depends(get_db),
):
    resolved = _stream_device_ids(db, device_ids, principal)
    tenant_id = principal.tenant_id
    assert tenant_id is not None
    # Release the request-scoped connection before the long-lived response;
    # the generator opens its own session for each poll.
    db.close()
    return StreamingResponse(
        stream.iter_reading_events(request, tenant_id, resolved),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/telemetry/export")
def export(
    device_id: int,
    start: datetime,
    end: datetime,
    point_codes: str | None = None,
    resolution: str = "raw",
    principal: Principal = Depends(require_tenant_permission("device.telemetry.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    chunks = service.iter_export_csv(
        db,
        device,
        start,
        end,
        point_codes=point_codes,
        resolution=resolution,
    )
    filename = service.export_filename(device.code)
    return StreamingResponse(
        chunks,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


class BackfillRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point_code: str = Field(min_length=1, max_length=64)
    time: str = Field(min_length=1, max_length=64)
    value: float | int | str | bool
    quality: str | int | None = None


class BackfillIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[BackfillRow] = Field(min_length=1, max_length=5000)


@router.post("/devices/{device_id}/readings/backfill")
def backfill_readings(
    device_id: int,
    payload: BackfillIn,
    principal: Principal = Depends(
        require_tenant_permission("device.telemetry.write")
    ),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    readings = [
        NormalizedReading(
            point_code=row.point_code.strip(),
            value=row.value,
            quality=normalize_quality(
                row.quality if row.quality is not None else "GOOD"
            ),
            device_ts=_parse_ts(row.time),
        )
        for row in payload.rows
    ]
    service.write_readings(
        db,
        device,
        readings,
        mark_online=False,
        evaluate_rules=False,
    )
    return {"accepted": len(readings)}
