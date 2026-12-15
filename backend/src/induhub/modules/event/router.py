from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.device.router import _device_or_error
from induhub.modules.event.models import DeviceEvent
from induhub.modules.event.schemas import EventOut

router = APIRouter(prefix="/devices", tags=["event"])


def _query_dt(db: Session, value: datetime) -> datetime:
    """Normalize a query bound to UTC, matching how timestamps are stored."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    value = value.astimezone(UTC)
    if db.get_bind().dialect.name == "sqlite":
        return value.replace(tzinfo=None)
    return value


@router.get("/{device_id}/events")
def list_device_events(
    device_id: int,
    event_key: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(100, ge=1, le=500),
    principal: Principal = Depends(require_tenant_permission("device.event.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    query = select(DeviceEvent).where(
        DeviceEvent.tenant_id == device.tenant_id,
        DeviceEvent.device_id == device.id,
    )
    if event_key is not None:
        query = query.where(DeviceEvent.event_key == event_key)
    if start is not None:
        query = query.where(DeviceEvent.device_ts >= _query_dt(db, start))
    if end is not None:
        query = query.where(DeviceEvent.device_ts <= _query_dt(db, end))
    rows = db.scalars(
        query.order_by(
            DeviceEvent.device_ts.desc(), DeviceEvent.id.desc()
        ).limit(limit)
    ).all()
    return {"items": [EventOut.model_validate(row) for row in rows]}
