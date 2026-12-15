from __future__ import annotations

import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_platform_admin, require_tenant_permission
from induhub.core.pagination import Pagination, page_response, pagination
from induhub.core.principal import Principal
from induhub.modules.audit import service
from induhub.modules.audit.models import AuditEvent

router = APIRouter(prefix="/audit-events", tags=["audit"])
platform_router = APIRouter(prefix="/platform/audit-events", tags=["audit-platform"])


def _event_payload(item: AuditEvent) -> dict:
    return {
        "id": item.id,
        "time": item.time,
        "tenant_id": item.tenant_id,
        "user_id": item.user_id,
        "action": item.action,
        "object_type": item.object_type,
        "object_id": item.object_id,
        "trace_id": item.trace_id,
        "result": item.result,
    }


@router.get("")
def list_audit_events(
    p: Pagination = Depends(pagination),
    principal: Principal = Depends(require_tenant_permission("audit.event.read")),
    db: Session = Depends(get_db),
):
    query = (
        db.query(AuditEvent)
        .filter(AuditEvent.tenant_id == principal.tenant_id)
        .order_by(AuditEvent.time.desc())
    )
    items = query.offset(p.offset).limit(p.page_size).all()
    return page_response([_event_payload(item) for item in items], query.count(), p)


@router.get("/verify")
def verify_audit_chain(
    principal: Principal = Depends(require_tenant_permission("audit.event.read")),
    db: Session = Depends(get_db),
):
    return service.verify_chain(db, principal.tenant_id)


@platform_router.get("/verify")
def verify_platform_chain(
    principal: Principal = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return service.verify_chain(db, None)


@router.get("/export")
def export_audit_events(
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    limit: int = Query(default=50000, ge=1, le=50000),
    principal: Principal = Depends(require_tenant_permission("audit.event.read")),
    db: Session = Depends(get_db),
):
    query = db.query(AuditEvent).filter(
        AuditEvent.tenant_id == principal.tenant_id
    )
    if start is not None:
        query = query.filter(AuditEvent.time >= start)
    if end is not None:
        query = query.filter(AuditEvent.time <= end)
    rows = query.order_by(AuditEvent.time.desc()).limit(limit).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "time",
            "tenant_id",
            "user_id",
            "action",
            "object_type",
            "object_id",
            "trace_id",
            "result",
        ]
    )
    for item in rows:
        writer.writerow(
            [
                item.id,
                item.time.isoformat() if item.time else "",
                item.tenant_id,
                item.user_id,
                item.action,
                item.object_type,
                item.object_id,
                item.trace_id,
                item.result,
            ]
        )
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="audit-events.csv"'},
    )


@platform_router.get("")
def list_platform_audit_events(
    p: Pagination = Depends(pagination),
    tenant_id: int | None = Query(default=None),
    _=Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    query = db.query(AuditEvent)
    if tenant_id is not None:
        query = query.filter(AuditEvent.tenant_id == tenant_id)
    query = query.order_by(AuditEvent.time.desc())
    items = query.offset(p.offset).limit(p.page_size).all()
    return page_response([_event_payload(item) for item in items], query.count(), p)
