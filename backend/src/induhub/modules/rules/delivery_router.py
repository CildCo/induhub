"""Notification delivery health for the operations console."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.rules.models import (
    Alarm,
    NotificationChannel,
    NotificationDelivery,
)

router = APIRouter(
    prefix="/notification-deliveries", tags=["notifications"]
)


@router.get("/summary")
def delivery_summary(
    hours: int = Query(default=24, ge=1, le=168),
    principal: Principal = Depends(
        require_tenant_permission("notification.channel.read")
    ),
    db: Session = Depends(get_db),
):
    since = datetime.now(UTC) - timedelta(hours=hours)
    query_now = (
        since.replace(tzinfo=None)
        if db.get_bind().dialect.name == "sqlite"
        else since
    )
    status_rows = db.execute(
        select(NotificationDelivery.status, func.count(NotificationDelivery.id))
        .where(
            NotificationDelivery.tenant_id == principal.tenant_id,
            NotificationDelivery.created_at >= query_now,
        )
        .group_by(NotificationDelivery.status)
    ).all()
    channel_rows = db.execute(
        select(
            NotificationChannel.id,
            NotificationChannel.name,
            NotificationDelivery.status,
            func.count(NotificationDelivery.id),
        )
        .join(
            NotificationChannel,
            NotificationChannel.id == NotificationDelivery.channel_id,
        )
        .where(
            NotificationDelivery.tenant_id == principal.tenant_id,
            NotificationDelivery.created_at >= query_now,
        )
        .group_by(
            NotificationChannel.id,
            NotificationChannel.name,
            NotificationDelivery.status,
        )
    ).all()
    failed = db.execute(
        select(
            NotificationDelivery.id,
            NotificationDelivery.alarm_id,
            NotificationChannel.name,
            NotificationDelivery.attempts,
            NotificationDelivery.last_error,
            NotificationDelivery.created_at,
            Alarm.message,
        )
        .join(
            NotificationChannel,
            NotificationChannel.id == NotificationDelivery.channel_id,
        )
        .join(Alarm, Alarm.id == NotificationDelivery.alarm_id)
        .where(
            NotificationDelivery.tenant_id == principal.tenant_id,
            NotificationDelivery.status == "failed",
            NotificationDelivery.created_at >= query_now,
        )
        .order_by(NotificationDelivery.id.desc())
        .limit(20)
    ).all()

    by_status = {status: count for status, count in status_rows}
    by_channel: dict[int, dict] = {}
    for channel_id, name, status, count in channel_rows:
        entry = by_channel.setdefault(
            channel_id, {"id": channel_id, "name": name, "counts": {}}
        )
        entry["counts"][status] = count
    return {
        "hours": hours,
        "total": sum(by_status.values()),
        "by_status": by_status,
        "by_channel": list(by_channel.values()),
        "recent_failures": [
            {
                "id": row[0],
                "alarm_id": row[1],
                "channel": row[2],
                "attempts": row[3],
                "error": row[4],
                "created_at": row[5],
                "message": row[6],
            }
            for row in failed
        ],
    }
