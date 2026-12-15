"""Alarm deduplication, lifecycle transitions and notification queueing."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import apply_device_scope, scoped_device, tenant_object_or_error
from induhub.modules.device.models import Device
from induhub.modules.iam.models import User
from induhub.modules.rules.evaluator import alarm_fingerprint
from induhub.modules.rules.models import (
    Alarm,
    AlarmEvent,
    MaintenanceWindow,
    NotificationChannel,
    NotificationDelivery,
    Rule,
)

ACTIVE_STATUSES = frozenset({"active", "acknowledged", "silenced"})
UNRESOLVED_STATUSES = ACTIVE_STATUSES
SILENCE_MAX_DAYS = 30
SLA_MINUTES = {"critical": 15, "warning": 60, "info": 240}
SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class TriggerResult:
    alarm: Alarm
    created: bool
    queued_channel_ids: tuple[int, ...] = ()
    skipped_channel_ids: tuple[int, ...] = ()


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _query_dt(db: Session, value: datetime) -> datetime:
    if db.get_bind().dialect.name == "sqlite":
        return value.replace(tzinfo=None)
    return value


def _clean_message(message: str | None) -> str:
    """Strip control characters before persisting operator-facing text."""
    return _CONTROL_CHARS.sub("", message or "")[:512]


def _alarm_severity(rule: Rule) -> str:
    for action in rule.actions or []:
        if isinstance(action, dict) and action.get("type") == "alarm":
            severity = action.get("severity")
            if severity in {"info", "warning", "critical"}:
                return severity
    return rule.severity


def _sla_due(first_triggered_at: datetime, severity: str) -> datetime:
    minutes = SLA_MINUTES.get(severity, SLA_MINUTES["info"])
    return _aware(first_triggered_at) + timedelta(minutes=minutes)


def effective_sla_due(alarm: Alarm) -> datetime | None:
    if alarm.sla_due_at is not None:
        return _aware(alarm.sla_due_at)
    if alarm.first_triggered_at is None:
        return None
    return _sla_due(alarm.first_triggered_at, alarm.severity)


def is_overdue(alarm: Alarm, now: datetime | None = None) -> bool:
    if alarm.status == "resolved":
        return False
    due = effective_sla_due(alarm)
    return due is not None and due < (now or _now())


def _add_event(
    db: Session,
    alarm: Alarm,
    event_type: str,
    *,
    actor_id: int | None = None,
    message: str | None = None,
) -> AlarmEvent:
    event = AlarmEvent(
        tenant_id=alarm.tenant_id,
        alarm_id=alarm.id,
        type=event_type,
        actor_id=actor_id,
        message=_clean_message(message) if message else None,
    )
    db.add(event)
    return event


def _find_non_resolved(
    db: Session,
    tenant_id: int,
    rule_id: int,
    device_id: int,
    fingerprint: str,
) -> Alarm | None:
    return db.scalar(
        select(Alarm)
        .where(
            Alarm.tenant_id == tenant_id,
            Alarm.rule_id == rule_id,
            Alarm.device_id == device_id,
            Alarm.fingerprint == fingerprint,
            Alarm.status != "resolved",
        )
        .with_for_update()
    )


def _touch_existing(
    db: Session,
    alarm: Alarm,
    rule: Rule,
    message: str,
    now: datetime,
) -> None:
    status_changed = False
    alarm.last_triggered_at = now
    alarm.count = (alarm.count or 0) + 1
    alarm.message = _clean_message(message)
    alarm.severity = _alarm_severity(rule)
    if alarm.sla_due_at is None:
        alarm.sla_due_at = _sla_due(alarm.first_triggered_at, alarm.severity)
    silenced_until = _aware(alarm.silenced_until)
    if alarm.status == "silenced" and silenced_until is not None:
        if silenced_until <= now:
            alarm.status = "active"
            alarm.silenced_until = None
            alarm.acknowledged_by = None
            alarm.acknowledged_at = None
            status_changed = True
    if status_changed:
        _add_event(db, alarm, "trigger", message=message)
    db.flush()


def expire_due_silences(db: Session, tenant_id: int | None = None) -> int:
    """Return due silenced alarms to active without waiting for a trigger."""
    now = datetime.now(UTC)
    query = (
        select(Alarm)
        .where(
            Alarm.status == "silenced",
            Alarm.silenced_until.is_not(None),
            Alarm.silenced_until <= _query_dt(db, now),
        )
        .with_for_update()
    )
    if tenant_id is not None:
        query = query.where(Alarm.tenant_id == tenant_id)
    expired = list(db.scalars(query))
    for alarm in expired:
        alarm.status = "active"
        alarm.silenced_until = None
        alarm.acknowledged_by = None
        alarm.acknowledged_at = None
        _add_event(db, alarm, "expire", message="silence expired")
    if expired:
        db.commit()
    return len(expired)


def _notify_channel_ids(rule: Rule) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for action in rule.actions or []:
        if not isinstance(action, dict) or action.get("type") != "notify":
            continue
        for channel_id in action.get("channel_ids") or []:
            if isinstance(channel_id, int) and not isinstance(channel_id, bool):
                if channel_id not in seen:
                    seen.add(channel_id)
                    ids.append(channel_id)
    return ids


def _queue_notifications(
    db: Session, rule: Rule, alarm: Alarm, now: datetime
) -> tuple[list[int], list[int]]:
    requested = _notify_channel_ids(rule)
    if not requested:
        return [], []
    channels = {
        channel.id: channel
        for channel in db.scalars(
            select(NotificationChannel).where(
                NotificationChannel.tenant_id == rule.tenant_id,
                NotificationChannel.id.in_(requested),
                NotificationChannel.enabled.is_(True),
            )
        )
    }
    queued: list[int] = []
    skipped: list[int] = []
    for channel_id in requested:
        if channel_id not in channels:
            skipped.append(channel_id)
            continue
        db.add(
            NotificationDelivery(
                tenant_id=rule.tenant_id,
                alarm_id=alarm.id,
                channel_id=channel_id,
                status="pending",
                attempts=0,
                next_attempt_at=now,
                created_at=now,
            )
        )
        queued.append(channel_id)
    return queued, skipped


def _active_maintenance(
    db: Session, tenant_id: int, device: Device, now: datetime
) -> MaintenanceWindow | None:
    from induhub.modules.rules import windows

    matches = windows.active_windows(db, tenant_id, now, device)
    return matches[0] if matches else None


def _storm_key(rule: Rule, now: datetime) -> tuple[str | None, int]:
    minutes = int(rule.merge_window_minutes or 0)
    if minutes <= 0:
        return None, 0
    bucket = int(now.timestamp() // (minutes * 60))
    return f"storm:{rule.id}:{bucket}", minutes


def _find_storm(
    db: Session, tenant_id: int, rule_id: int, fingerprint: str
) -> Alarm | None:
    return db.scalar(
        select(Alarm).where(
            Alarm.tenant_id == tenant_id,
            Alarm.rule_id == rule_id,
            Alarm.fingerprint == fingerprint,
            Alarm.status != "resolved",
        )
    )


def _merge_into_storm(
    db: Session,
    alarm: Alarm,
    rule: Rule,
    device: Device,
    message: str,
    maintenance: MaintenanceWindow | None,
    now: datetime,
) -> TriggerResult:
    alarm.count = int(alarm.count or 1) + 1
    alarm.last_triggered_at = now
    labels = dict(alarm.labels or {})
    devices = list(labels.get("devices") or [])
    if device.code not in devices and len(devices) < 50:
        devices.append(device.code)
    labels["devices"] = devices
    alarm.labels = labels
    if maintenance is not None:
        _enter_maintenance(db, alarm, maintenance, now)
    _add_event(db, alarm, "merge", message=message)
    db.flush()
    return TriggerResult(alarm, created=False)


def _enter_maintenance(
    db: Session,
    alarm: Alarm,
    window: MaintenanceWindow,
    now: datetime,
) -> None:
    current_until = _aware(alarm.silenced_until)
    if alarm.status == "silenced" and current_until == _aware(window.ends_at):
        return
    alarm.status = "silenced"
    alarm.silenced_until = window.ends_at
    labels = dict(alarm.labels or {})
    labels["maintenance"] = window.name
    alarm.labels = labels
    _add_event(
        db,
        alarm,
        "silence",
        message=f"维护窗口: {window.name}",
    )
    db.flush()


def trigger_alarm(
    db: Session,
    rule: Rule,
    device: Device,
    context: dict,
    message: str,
    labels: dict | None,
) -> TriggerResult:
    """Create or update the non-resolved alarm for this rule/device/labels.

    The caller owns the transaction.  A new alarm queues notification delivery
    rows for enabled tenant channels; a repeat trigger only updates the alarm
    (and its event timeline) so repeated readings do not spam channels.
    """
    labels = dict(labels or {})
    fingerprint = alarm_fingerprint(
        rule.tenant_id, rule.id, device.id, labels
    )
    now = _now()
    message = _clean_message(message)
    maintenance = _active_maintenance(db, rule.tenant_id, device, now)

    existing = _find_non_resolved(
        db, rule.tenant_id, rule.id, device.id, fingerprint
    )
    if existing is not None:
        _touch_existing(db, existing, rule, message, now)
        if maintenance is not None:
            _enter_maintenance(db, existing, maintenance, now)
        return TriggerResult(existing, created=False)

    storm_fingerprint, storm_minutes = _storm_key(rule, now)
    if storm_fingerprint:
        storm = _find_storm(db, rule.tenant_id, rule.id, storm_fingerprint)
        if storm is not None:
            return _merge_into_storm(
                db, storm, rule, device, message, maintenance, now
            )
        recent = db.scalar(
            select(func.count(Alarm.id)).where(
                Alarm.tenant_id == rule.tenant_id,
                Alarm.rule_id == rule.id,
                Alarm.status != "resolved",
                Alarm.created_at >= now - timedelta(minutes=storm_minutes),
            )
        )
        if recent is not None and recent >= int(rule.merge_threshold or 5):
            recent_codes = list(
                db.scalars(
                    select(Device.code)
                    .join(Alarm, Alarm.device_id == Device.id)
                    .where(
                        Alarm.tenant_id == rule.tenant_id,
                        Alarm.rule_id == rule.id,
                        Alarm.status != "resolved",
                        Alarm.created_at
                        >= now - timedelta(minutes=storm_minutes),
                    )
                ).all()
            )
            devices = []
            for code in [*recent_codes, device.code]:
                if code not in devices and len(devices) < 50:
                    devices.append(code)
            storm_labels = {
                "storm": True,
                "devices": devices,
            }
            if maintenance is not None:
                storm_labels["maintenance"] = maintenance.name
            storm_alarm = Alarm(
                tenant_id=rule.tenant_id,
                rule_id=rule.id,
                device_id=device.id,
                fingerprint=storm_fingerprint,
                severity=_alarm_severity(rule),
                status="silenced" if maintenance is not None else "active",
                message=(
                    f"{recent + 1} 台设备在 {storm_minutes} 分钟内触发"
                    f"规则 {rule.name}"
                )[:512],
                labels=storm_labels,
                first_triggered_at=now,
                last_triggered_at=now,
                silenced_until=(
                    maintenance.ends_at if maintenance is not None else None
                ),
                sla_due_at=_sla_due(now, _alarm_severity(rule)),
                count=recent + 1,
                created_at=now,
            )
            db.add(storm_alarm)
            db.flush()
            _add_event(db, storm_alarm, "trigger", message=message)
            if maintenance is not None:
                _add_event(
                    db,
                    storm_alarm,
                    "silence",
                    message=f"维护窗口: {maintenance.name}",
                )
                queued = []
                skipped = []
            else:
                queued, skipped = _queue_notifications(
                    db, rule, storm_alarm, now
                )
            db.flush()
            return TriggerResult(
                storm_alarm,
                created=True,
                queued_channel_ids=tuple(queued),
                skipped_channel_ids=tuple(skipped),
            )

    labels = dict(labels)
    if maintenance is not None:
        labels["maintenance"] = maintenance.name
    alarm = Alarm(
        tenant_id=rule.tenant_id,
        rule_id=rule.id,
        device_id=device.id,
        fingerprint=fingerprint,
        severity=_alarm_severity(rule),
        status="silenced" if maintenance is not None else "active",
        message=message,
        labels=labels,
        first_triggered_at=now,
        last_triggered_at=now,
        silenced_until=maintenance.ends_at if maintenance is not None else None,
        sla_due_at=_sla_due(now, _alarm_severity(rule)),
        count=1,
        created_at=now,
    )
    try:
        with db.begin_nested():
            db.add(alarm)
            db.flush()
    except IntegrityError:
        # A concurrent trigger inserted the same non-resolved fingerprint
        # after our look-up.  Only the alarm INSERT is protected by this
        # catch; event/notification failures must surface to the caller.
        existing = _find_non_resolved(
            db, rule.tenant_id, rule.id, device.id, fingerprint
        )
        if existing is None:
            raise
        _touch_existing(db, existing, rule, message, now)
        return TriggerResult(existing, created=False)

    _add_event(db, alarm, "trigger", message=message)
    if maintenance is not None:
        _add_event(
            db,
            alarm,
            "silence",
            message=f"维护窗口: {maintenance.name}",
        )
        queued: list[int] = []
        skipped: list[int] = []
    else:
        queued, skipped = _queue_notifications(db, rule, alarm, now)
    db.flush()

    return TriggerResult(
        alarm,
        created=True,
        queued_channel_ids=tuple(queued),
        skipped_channel_ids=tuple(skipped),
    )


def _conflict(alarm: Alarm, action: str) -> AppError:
    return AppError(
        "CONFLICT_ALARM_STATE",
        f"当前告警状态不允许{action}",
        status_code=409,
        details={"current": alarm.status},
    )


def acknowledge(
    db: Session, alarm: Alarm, actor_id: int | None, *, commit: bool = True
) -> Alarm:
    if alarm.status not in {"active", "silenced"}:
        raise _conflict(alarm, "确认")
    alarm.status = "acknowledged"
    alarm.acknowledged_by = actor_id
    alarm.acknowledged_at = _now()
    alarm.silenced_until = None
    _add_event(db, alarm, "acknowledge", actor_id=actor_id)
    if alarm.escalated_at is not None:
        _add_event(db, alarm, "escalation_ack", actor_id=actor_id)
    if commit:
        db.commit()
    return alarm


def resolve(
    db: Session, alarm: Alarm, actor_id: int | None, *, commit: bool = True
) -> Alarm:
    """Resolve a non-resolved alarm; resolving an already-resolved alarm is a no-op."""
    if alarm.status == "resolved":
        return alarm
    alarm.status = "resolved"
    alarm.resolved_at = _now()
    _add_event(db, alarm, "resolve", actor_id=actor_id)
    if commit:
        db.commit()
    return alarm


def silence(
    db: Session, alarm: Alarm, until: datetime, actor_id: int | None
) -> Alarm:
    if until.tzinfo is None or until.utcoffset() is None:
        raise AppError(
            "VALID_ALARM_SILENCE",
            "静默结束时间必须包含时区",
            status_code=422,
        )
    normalized = until.astimezone(UTC)
    now = _now()
    if normalized <= now:
        raise AppError(
            "VALID_ALARM_SILENCE",
            "静默结束时间必须晚于当前时间",
            status_code=422,
        )
    if normalized > now + timedelta(days=SILENCE_MAX_DAYS):
        raise AppError(
            "VALID_ALARM_SILENCE",
            f"静默时长不能超过 {SILENCE_MAX_DAYS} 天",
            status_code=422,
        )
    if alarm.status not in ACTIVE_STATUSES:
        raise _conflict(alarm, "静默")
    alarm.status = "silenced"
    alarm.silenced_until = normalized
    alarm.acknowledged_by = None
    alarm.acknowledged_at = None
    _add_event(
        db,
        alarm,
        "silence",
        actor_id=actor_id,
        message=normalized.isoformat(),
    )
    db.commit()
    return alarm


def _assignee_or_error(db: Session, tenant_id: int, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_USER", "用户不存在", status_code=404)
    if user.status != "active":
        raise AppError("USER_INACTIVE", "用户未启用", status_code=422)
    return user


def assign(
    db: Session,
    alarm: Alarm,
    user_id: int | None,
    actor_id: int | None,
    *,
    commit: bool = True,
) -> Alarm:
    if alarm.status == "resolved":
        raise _conflict(alarm, "分派")
    now = _now()
    alarm.assigned_by = actor_id
    alarm.assigned_at = now
    if user_id is None:
        alarm.assigned_to = None
        _add_event(db, alarm, "unassign", actor_id=actor_id)
    else:
        user = _assignee_or_error(db, alarm.tenant_id, user_id)
        alarm.assigned_to = user.id
        _add_event(
            db,
            alarm,
            "assign",
            actor_id=actor_id,
            message=f"{user.username} (#{user.id})",
        )
    if commit:
        db.commit()
    return alarm


def add_note(
    db: Session,
    alarm: Alarm,
    message: str,
    actor_id: int | None,
) -> AlarmEvent:
    cleaned = _clean_message(message).strip()
    if not cleaned:
        raise AppError(
            "VALID_ALARM_NOTE", "处理记录不能为空", status_code=422
        )
    event = _add_event(db, alarm, "comment", actor_id=actor_id, message=cleaned)
    db.commit()
    return event


def bulk_action(
    db: Session,
    principal: Principal,
    alarm_ids: list[int],
    action: str,
    *,
    actor_id: int | None,
    user_id: int | None = None,
) -> tuple[int, list[dict]]:
    """Apply one lifecycle action to many alarms, skipping conflicts.

    The caller selects at most one page of alarms; every id is still checked
    against tenant and device scope before it is touched.
    """
    if action not in {"ack", "resolve", "assign"}:
        raise AppError("VALID_ALARM_BULK", "不支持的批量操作", status_code=422)
    if action == "assign" and user_id is not None:
        _assignee_or_error(db, principal.tenant_id, user_id)

    updated = 0
    skipped: list[dict] = []
    seen: set[int] = set()
    for alarm_id in alarm_ids[:200]:
        if alarm_id in seen:
            continue
        seen.add(alarm_id)
        try:
            alarm = get_alarm_or_error(db, principal, alarm_id, for_update=True)
            if action == "ack":
                acknowledge(db, alarm, actor_id, commit=False)
            elif action == "resolve":
                if alarm.status == "resolved":
                    raise _conflict(alarm, "解决")
                resolve(db, alarm, actor_id, commit=False)
            else:
                assign(db, alarm, user_id, actor_id, commit=False)
            updated += 1
        except AppError as exc:
            skipped.append(
                {
                    "id": alarm_id,
                    "code": exc.code,
                    "message": exc.message,
                }
            )
    db.commit()
    return updated, skipped


def summary(db: Session, principal: Principal, actor_id: int | None = None) -> dict:
    expire_due_silences(db, principal.tenant_id)
    query = (
        db.query(Alarm)
        .join(Device, Device.id == Alarm.device_id)
        .filter(
            Alarm.tenant_id == principal.tenant_id,
            Alarm.status != "resolved",
        )
    )
    query = apply_device_scope(query, principal.scope)
    rows = query.with_entities(
        Alarm.status,
        Alarm.severity,
        Alarm.first_triggered_at,
        Alarm.sla_due_at,
        Alarm.assigned_to,
    ).all()

    now = _now()
    status_counts = {"active": 0, "acknowledged": 0, "silenced": 0}
    critical = overdue = unassigned = mine = 0
    oldest: datetime | None = None
    by_assignee: dict[int | None, dict] = {}
    for status, severity, first, due, assigned_to in rows:
        status_counts[status] = status_counts.get(status, 0) + 1
        if severity == "critical":
            critical += 1
        due_at = _aware(due) or _sla_due(first, severity)
        if due_at < now:
            overdue += 1
        if status == "active":
            if oldest is None or _aware(first) < oldest:
                oldest = _aware(first)
        if assigned_to is None:
            unassigned += 1
        if actor_id is not None and assigned_to == actor_id:
            mine += 1
        group = by_assignee.setdefault(
            assigned_to,
            {
                "assigned_to": assigned_to,
                "total": 0,
                "critical": 0,
                "overdue": 0,
                "oldest_at": first,
            },
        )
        group["total"] += 1
        if severity == "critical":
            group["critical"] += 1
        if due_at < now:
            group["overdue"] += 1
        if _aware(first) < _aware(group["oldest_at"]):
            group["oldest_at"] = first

    user_ids = [key for key in by_assignee if key is not None]
    names = {}
    if user_ids:
        names = dict(
            db.query(User.id, User.username)
            .filter(User.id.in_(user_ids))
            .all()
        )
    groups = []
    for key, value in by_assignee.items():
        groups.append(
            {
                **value,
                "assignee_name": names.get(key) if key is not None else None,
            }
        )
    groups.sort(key=lambda item: (-item["overdue"], -item["critical"], -item["total"]))
    return {
        "active": status_counts.get("active", 0),
        "acknowledged": status_counts.get("acknowledged", 0),
        "silenced": status_counts.get("silenced", 0),
        "critical": critical,
        "overdue": overdue,
        "unassigned": unassigned,
        "mine": mine,
        "oldest_active_at": oldest,
        "by_assignee": groups,
    }


def get_alarm_or_error(
    db: Session,
    principal: Principal,
    alarm_id: int,
    *,
    for_update: bool = False,
) -> Alarm:
    expire_due_silences(db, principal.tenant_id)
    if for_update:
        alarm = db.scalar(
            select(Alarm).where(Alarm.id == alarm_id).with_for_update()
        )
        if alarm is None:
            raise AppError("NOT_FOUND_ALARM", "告警不存在", status_code=404)
        if alarm.tenant_id != principal.tenant_id:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)
    else:
        alarm = tenant_object_or_error(
            db,
            Alarm,
            alarm_id,
            principal.tenant_id,
            "NOT_FOUND_ALARM",
            "告警不存在",
        )
    if scoped_device(db, alarm.device_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return alarm


def list_alarms(
    db: Session,
    principal: Principal,
    *,
    status: str | None = None,
    severity: str | None = None,
    device_id: int | None = None,
    asset_id: int | None = None,
    assigned_to: int | None = None,
    unassigned: bool = False,
    overdue: bool = False,
    q: str | None = None,
    sort: str = "recent",
    page: int = 1,
    limit: int = 20,
) -> tuple[list[Alarm], int]:
    expire_due_silences(db, principal.tenant_id)
    query = (
        db.query(Alarm)
        .join(Device, Device.id == Alarm.device_id)
        .filter(Alarm.tenant_id == principal.tenant_id)
    )
    query = apply_device_scope(query, principal.scope)
    if status == "open":
        query = query.filter(Alarm.status != "resolved")
    elif status is not None:
        query = query.filter(Alarm.status == status)
    if severity is not None:
        query = query.filter(Alarm.severity == severity)
    if device_id is not None:
        query = query.filter(Alarm.device_id == device_id)
    if asset_id is not None:
        query = query.filter(Device.asset_id == asset_id)
    if assigned_to is not None:
        query = query.filter(Alarm.assigned_to == assigned_to)
    if unassigned:
        query = query.filter(Alarm.assigned_to.is_(None))
    if overdue:
        query = query.filter(
            Alarm.status != "resolved",
            Alarm.sla_due_at.is_not(None),
            Alarm.sla_due_at < _query_dt(db, _now()),
        )
    if q:
        pattern = f"%{q.strip()[:100]}%"
        query = query.filter(Alarm.message.ilike(pattern))
    total = query.count()
    if sort == "severity":
        order = (
            case(
                (Alarm.severity == "critical", 0),
                (Alarm.severity == "warning", 1),
                else_=2,
            ).asc(),
            Alarm.last_triggered_at.desc(),
        )
    elif sort == "oldest":
        order = (Alarm.first_triggered_at.asc(), Alarm.id.asc())
    elif sort == "sla":
        order = (Alarm.sla_due_at.asc(), Alarm.id.asc())
    else:
        order = (Alarm.last_triggered_at.desc(), Alarm.id.desc())
    rows = (
        query.order_by(*order)
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return rows, int(total)


def list_events(
    db: Session, alarm: Alarm, *, page: int = 1, limit: int = 50
) -> tuple[list[AlarmEvent], int]:
    query = select(AlarmEvent).where(
        AlarmEvent.tenant_id == alarm.tenant_id,
        AlarmEvent.alarm_id == alarm.id,
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(AlarmEvent.created_at.asc(), AlarmEvent.id.asc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def list_deliveries(
    db: Session, alarm: Alarm, *, limit: int = 50
) -> list[tuple[NotificationDelivery, str | None]]:
    """Return the alarm's delivery rows with their channel name.

    The channel name is joined outer so a removed channel row (for example a
    hand-deleted row that predates the delete guard) still lists its delivery;
    the caller renders ``#<channel_id>`` when the name is missing.
    """
    rows = db.execute(
        select(NotificationDelivery, NotificationChannel.name)
        .outerjoin(
            NotificationChannel,
            NotificationChannel.id == NotificationDelivery.channel_id,
        )
        .where(
            NotificationDelivery.tenant_id == alarm.tenant_id,
            NotificationDelivery.alarm_id == alarm.id,
        )
        .order_by(
            NotificationDelivery.created_at.desc(),
            NotificationDelivery.id.desc(),
        )
        .limit(limit)
    ).all()
    return [(delivery, channel_name) for delivery, channel_name in rows]
