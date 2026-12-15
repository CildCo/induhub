"""Scheduled report API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.report import service
from induhub.modules.report.models import ReportDefinition, ReportRun

router = APIRouter(prefix="/reports", tags=["reports"])
_READ = require_tenant_permission("report.report.read")
_WRITE = require_tenant_permission("report.report.write")


class ReportIn(BaseModel):
    name: str
    device_ids: list[int] = []
    point_codes: list[str] = []
    period: str = "daily"
    format: str = "csv"
    columns: list[str] = []
    hour: int = 8
    channel_ids: list[int] = []
    enabled: bool = True


class ReportUpdate(BaseModel):
    name: str | None = None
    device_ids: list[int] | None = None
    point_codes: list[str] | None = None
    period: str | None = None
    format: str | None = None
    columns: list[str] | None = None
    hour: int | None = None
    channel_ids: list[int] | None = None
    enabled: bool | None = None


def _definition_out(item: ReportDefinition) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "device_ids": item.device_ids,
        "point_codes": item.point_codes,
        "period": item.period,
        "format": item.format,
        "columns": item.columns,
        "hour": item.hour,
        "channel_ids": item.channel_ids,
        "enabled": item.enabled,
        "last_run_at": item.last_run_at,
    }


def _run_out(item: ReportRun) -> dict:
    return {
        "id": item.id,
        "definition_id": item.definition_id,
        "status": item.status,
        "period_start": item.period_start,
        "period_end": item.period_end,
        "rows": item.rows,
        "size": item.size,
        "delivered": item.delivered,
        "error": item.error,
        "created_at": item.created_at,
        "completed_at": item.completed_at,
    }


@router.get("")
def list_reports(
    principal: Principal = Depends(_READ),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            _definition_out(item)
            for item in service.list_definitions(db, principal)
        ]
    }


@router.post("", status_code=201)
def create_report(
    payload: ReportIn,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    item = service.create_definition(
        db,
        principal,
        name=payload.name,
        device_ids=payload.device_ids,
        point_codes=payload.point_codes,
        period=payload.period,
        hour=payload.hour,
        channel_ids=payload.channel_ids,
        enabled=payload.enabled,
        format=payload.format,
        columns=payload.columns or None,
    )
    return _definition_out(item)


@router.put("/{report_id}")
def update_report(
    report_id: int,
    payload: ReportUpdate,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    item = service.update_definition(
        db,
        principal,
        report_id,
        **payload.model_dump(exclude_unset=True),
    )
    return _definition_out(item)


@router.delete("/{report_id}", status_code=204)
def delete_report(
    report_id: int,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    service.delete_definition(db, principal, report_id)


@router.post("/{report_id}/run")
def run_report(
    report_id: int,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _run_out(service.run_now(db, principal, report_id))


@router.get("/{report_id}/runs")
def list_report_runs(
    report_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(_READ),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            _run_out(item)
            for item in service.list_runs(db, principal, report_id, limit)
        ]
    }


@router.get("/runs/{run_id}/download")
def download_report_run(
    run_id: int,
    principal: Principal = Depends(_READ),
    db: Session = Depends(get_db),
):
    run = service.run_for_download(db, principal, run_id)
    definition = db.get(ReportDefinition, run.definition_id)
    report_format = (definition.format if definition else "csv") or "csv"
    extension = "xlsx" if report_format == "xlsx" else "csv"
    media_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if extension == "xlsx"
        else "text/csv"
    )
    filename = (
        f"report-{run.definition_id}-"
        f"{run.period_end.date().isoformat()}.{extension}"
    )
    return Response(
        content=run.data or b"",
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
