"""HTTP routes for alarms and lifecycle actions."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.device.models import Device
from induhub.modules.iam.models import User
from induhub.modules.rules import alarm_service
from induhub.modules.rules.models import Rule
from induhub.modules.rules.schemas import (
    AlarmAssignIn,
    AlarmBulkIn,
    AlarmBulkOut,
    AlarmBulkSkipOut,
    AlarmDeliveryListOut,
    AlarmDeliveryOut,
    AlarmDetailOut,
    AlarmEventListOut,
    AlarmEventOut,
    AlarmListOut,
    AlarmNoteIn,
    AlarmOut,
    AlarmSilenceIn,
    AlarmSummaryOut,
)
from induhub.modules.site.models import Asset

router = APIRouter(prefix="/alarms", tags=["alarms"])

_REQUIRE_READ = require_tenant_permission("alarm.alarm.read")
_REQUIRE_WRITE = require_tenant_permission("alarm.alarm.write")

LIST_DEFAULT = 20
LIST_MAX = 200
EVENT_DEFAULT = 50
EVENT_MAX = 200
DETAIL_EVENTS = 100
DELIVERY_LIMIT = 50


def _asset_lookup(
    db: Session, device_ids: list[int]
) -> dict[int, tuple[int | None, str | None]]:
    if not device_ids:
        return {}
    rows = (
        db.query(Device.id, Device.asset_id, Asset.name)
        .outerjoin(Asset, Asset.id == Device.asset_id)
        .filter(Device.id.in_(device_ids))
        .all()
    )
    return {
        device_id: (asset_id, name)
        for device_id, asset_id, name in rows
    }


def _context_lookup(db: Session, alarms) -> dict:
    device_ids = [item.device_id for item in alarms]
    rule_ids = [item.rule_id for item in alarms]
    user_ids = [
        user_id
        for item in alarms
        for user_id in (item.assigned_to,)
        if user_id is not None
    ]
    assets = _asset_lookup(db, device_ids)
    rules = (
        dict(db.query(Rule.id, Rule.name).filter(Rule.id.in_(rule_ids)).all())
        if rule_ids
        else {}
    )
    devices = (
        {
            row.id: (row.code, row.name)
            for row in db.query(Device.id, Device.code, Device.name)
            .filter(Device.id.in_(device_ids))
            .all()
        }
        if device_ids
        else {}
    )
    users = (
        dict(db.query(User.id, User.username).filter(User.id.in_(user_ids)).all())
        if user_ids
        else {}
    )
    return {
        "assets": assets,
        "rules": rules,
        "devices": devices,
        "users": users,
    }


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _alarm_out(alarm, context: dict) -> AlarmOut:
    out = AlarmOut.model_validate(alarm)
    asset_id, asset_name = context["assets"].get(alarm.device_id, (None, None))
    out.asset_id = asset_id
    out.asset_name = asset_name
    out.rule_name = context["rules"].get(alarm.rule_id)
    code, name = context["devices"].get(alarm.device_id, (None, None))
    out.device_code = code
    out.device_name = name
    out.assignee_name = context["users"].get(alarm.assigned_to)
    now = datetime.now(UTC)
    first = _aware(alarm.first_triggered_at)
    out.age_seconds = (
        max(0, int((now - first).total_seconds())) if first else 0
    )
    out.sla_due_at = alarm_service.effective_sla_due(alarm)
    out.overdue = alarm_service.is_overdue(alarm, now)
    return out


@router.get("", response_model=AlarmListOut)
def list_alarms(
    status: str | None = None,
    severity: str | None = None,
    device_id: int | None = None,
    asset_id: int | None = None,
    assigned_to: int | None = None,
    unassigned: bool = False,
    overdue: bool = False,
    q: str | None = None,
    sort: str = "recent",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=LIST_DEFAULT, ge=1, le=LIST_MAX),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = alarm_service.list_alarms(
        db,
        principal,
        status=status,
        severity=severity,
        device_id=device_id,
        asset_id=asset_id,
        assigned_to=assigned_to,
        unassigned=unassigned,
        overdue=overdue,
        q=q,
        sort=sort,
        page=page,
        limit=limit,
    )
    context = _context_lookup(db, items)
    return AlarmListOut(
        items=[_alarm_out(item, context) for item in items],
        total=total,
        page=page,
        limit=limit,
    )


@router.get("/summary", response_model=AlarmSummaryOut)
def alarm_summary(
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    return alarm_service.summary(db, principal, principal.user_id)


@router.post("/bulk-ack", response_model=AlarmBulkOut)
def bulk_acknowledge(
    payload: AlarmBulkIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    updated, skipped = alarm_service.bulk_action(
        db,
        principal,
        payload.ids,
        "ack",
        actor_id=principal.user_id,
    )
    return AlarmBulkOut(
        updated=updated,
        skipped=[AlarmBulkSkipOut(**item) for item in skipped],
    )


@router.post("/bulk-resolve", response_model=AlarmBulkOut)
def bulk_resolve(
    payload: AlarmBulkIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    updated, skipped = alarm_service.bulk_action(
        db,
        principal,
        payload.ids,
        "resolve",
        actor_id=principal.user_id,
    )
    return AlarmBulkOut(
        updated=updated,
        skipped=[AlarmBulkSkipOut(**item) for item in skipped],
    )


@router.post("/bulk-assign", response_model=AlarmBulkOut)
def bulk_assign(
    payload: AlarmBulkIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    updated, skipped = alarm_service.bulk_action(
        db,
        principal,
        payload.ids,
        "assign",
        actor_id=principal.user_id,
        user_id=payload.user_id,
    )
    return AlarmBulkOut(
        updated=updated,
        skipped=[AlarmBulkSkipOut(**item) for item in skipped],
    )


@router.get("/{alarm_id}", response_model=AlarmDetailOut)
def get_alarm(
    alarm_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(db, principal, alarm_id)
    base = _alarm_out(alarm, _context_lookup(db, [alarm]))
    events, _total = alarm_service.list_events(
        db, alarm, limit=DETAIL_EVENTS
    )
    return AlarmDetailOut(
        **base.model_dump(),
        events=[AlarmEventOut.model_validate(event) for event in events],
    )


@router.get("/{alarm_id}/events", response_model=AlarmEventListOut)
def list_alarm_events(
    alarm_id: int,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=EVENT_DEFAULT, ge=1, le=EVENT_MAX),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(db, principal, alarm_id)
    events, total = alarm_service.list_events(
        db, alarm, page=page, limit=limit
    )
    return AlarmEventListOut(
        items=[AlarmEventOut.model_validate(event) for event in events],
        total=total,
        page=page,
        limit=limit,
    )


@router.get("/{alarm_id}/deliveries", response_model=AlarmDeliveryListOut)
def list_alarm_deliveries(
    alarm_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(db, principal, alarm_id)
    rows = alarm_service.list_deliveries(db, alarm, limit=DELIVERY_LIMIT)
    return AlarmDeliveryListOut(
        items=[
            AlarmDeliveryOut(
                id=delivery.id,
                channel_id=delivery.channel_id,
                channel_name=channel_name or f"#{delivery.channel_id}",
                status=delivery.status,
                attempts=delivery.attempts,
                last_error=delivery.last_error,
                next_attempt_at=delivery.next_attempt_at,
                sent_at=delivery.sent_at,
                created_at=delivery.created_at,
            )
            for delivery, channel_name in rows
        ]
    )


@router.post("/{alarm_id}/ack", response_model=AlarmOut)
def acknowledge_alarm(
    alarm_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(
        db, principal, alarm_id, for_update=True
    )
    alarm = alarm_service.acknowledge(db, alarm, principal.user_id)
    return _alarm_out(alarm, _context_lookup(db, [alarm]))


@router.post("/{alarm_id}/resolve", response_model=AlarmOut)
def resolve_alarm(
    alarm_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(
        db, principal, alarm_id, for_update=True
    )
    alarm = alarm_service.resolve(db, alarm, principal.user_id)
    return _alarm_out(alarm, _context_lookup(db, [alarm]))


@router.post("/{alarm_id}/silence", response_model=AlarmOut)
def silence_alarm(
    alarm_id: int,
    payload: AlarmSilenceIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(
        db, principal, alarm_id, for_update=True
    )
    alarm = alarm_service.silence(
        db, alarm, payload.until, principal.user_id
    )
    return _alarm_out(alarm, _context_lookup(db, [alarm]))


@router.post("/{alarm_id}/assign", response_model=AlarmOut)
def assign_alarm(
    alarm_id: int,
    payload: AlarmAssignIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(
        db, principal, alarm_id, for_update=True
    )
    alarm = alarm_service.assign(
        db, alarm, payload.user_id, principal.user_id
    )
    return _alarm_out(alarm, _context_lookup(db, [alarm]))


@router.post("/{alarm_id}/notes", response_model=AlarmEventOut)
def add_alarm_note(
    alarm_id: int,
    payload: AlarmNoteIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    alarm = alarm_service.get_alarm_or_error(
        db, principal, alarm_id, for_update=True
    )
    event = alarm_service.add_note(
        db, alarm, payload.message, principal.user_id
    )
    return AlarmEventOut.model_validate(event)
