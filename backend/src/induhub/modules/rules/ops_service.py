"""Maintenance windows, escalation chains and on-call schedules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.device.group_models import DeviceGroup
from induhub.modules.device.models import Device
from induhub.modules.iam.models import User
from induhub.modules.product.models import Product
from induhub.modules.rules.models import (
    Alarm,
    AlarmEscalation,
    AlarmEscalationLevel,
    AlarmEscalationPolicy,
    AlarmEvent,
    MaintenanceWindow,
    NotificationChannel,
    NotificationDelivery,
    OnCallSchedule,
)
from induhub.modules.rules.windows import SCOPE_TYPES, WRITE_POLICIES
from induhub.modules.site.models import Site

SEVERITIES = {"info", "warning", "critical"}
MAX_LEVELS = 5


def _bad(message: str) -> AppError:
    return AppError("VALID_ALARM_OPS", message, status_code=422)


def _query_dt(db: Session, value: datetime) -> datetime:
    if db.get_bind().dialect.name == "sqlite":
        return value.replace(tzinfo=None)
    return value


def _scope_entity(scope_type: str):
    return {
        "device": Device,
        "group": DeviceGroup,
        "site": Site,
        "product": Product,
    }.get(scope_type)


def _validate_scope(
    db: Session, tenant_id: int, scope_type: str, scope_id: int | None
) -> None:
    if scope_type not in SCOPE_TYPES:
        raise _bad("窗口范围必须是 tenant、device、group、site 或 product")
    if scope_type == "tenant":
        if scope_id is not None:
            raise _bad("租户级窗口不能指定范围 ID")
        return
    if scope_id is None:
        raise _bad("该窗口范围需要指定范围 ID")
    model = _scope_entity(scope_type)
    item = db.get(model, scope_id) if model is not None else None
    if item is None or getattr(item, "tenant_id", None) != tenant_id:
        raise _bad("窗口范围对象不存在或不属于当前租户")


def _window(db: Session, tenant_id: int, window_id: int) -> MaintenanceWindow:
    window = db.get(MaintenanceWindow, window_id)
    if window is None or window.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_MAINTENANCE", "维护窗口不存在", status_code=404)
    return window


def _overlap(
    db: Session,
    tenant_id: int,
    starts_at: datetime,
    ends_at: datetime,
    scope_type: str,
    scope_id: int | None,
    exclude_id: int | None = None,
) -> bool:
    query = select(MaintenanceWindow.id).where(
        MaintenanceWindow.tenant_id == tenant_id,
        MaintenanceWindow.enabled.is_(True),
        MaintenanceWindow.scope_type == scope_type,
        MaintenanceWindow.scope_id == scope_id,
        MaintenanceWindow.starts_at < _query_dt(db, ends_at),
        MaintenanceWindow.ends_at > _query_dt(db, starts_at),
    )
    if exclude_id is not None:
        query = query.where(MaintenanceWindow.id != exclude_id)
    return db.scalar(query) is not None


def list_windows(db: Session, principal: Principal) -> list[MaintenanceWindow]:
    return list(
        db.scalars(
            select(MaintenanceWindow)
            .where(MaintenanceWindow.tenant_id == principal.tenant_id)
            .order_by(MaintenanceWindow.starts_at.desc())
        ).all()
    )


def create_window(
    db: Session,
    principal: Principal,
    name: str,
    starts_at: datetime,
    ends_at: datetime,
    enabled: bool = True,
    scope_type: str = "tenant",
    scope_id: int | None = None,
    write_policy: str = "allow",
) -> MaintenanceWindow:
    name = (name or "").strip()
    if not name:
        raise _bad("维护窗口名称不能为空")
    if ends_at <= starts_at:
        raise _bad("结束时间必须晚于开始时间")
    if ends_at - starts_at > timedelta(days=366):
        raise _bad("维护窗口不能超过 366 天")
    if write_policy not in WRITE_POLICIES:
        raise _bad("写入策略必须是 allow、block 或 approval")
    _validate_scope(db, principal.tenant_id, scope_type, scope_id)
    if _overlap(
        db,
        principal.tenant_id,
        starts_at,
        ends_at,
        scope_type,
        scope_id,
    ):
        raise AppError("CONFLICT_MAINTENANCE", "维护窗口时间重叠", status_code=409)
    window = MaintenanceWindow(
        tenant_id=principal.tenant_id,
        name=name[:128],
        starts_at=starts_at,
        ends_at=ends_at,
        scope_type=scope_type,
        scope_id=scope_id,
        write_policy=write_policy,
        enabled=enabled,
        created_by=principal.user_id,
        created_at=datetime.now(UTC),
    )
    db.add(window)
    db.commit()
    db.refresh(window)
    return window


def update_window(
    db: Session,
    principal: Principal,
    window_id: int,
    *,
    name: str | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    enabled: bool | None = None,
    scope_type: str | None = None,
    scope_id: int | None = None,
    write_policy: str | None = None,
) -> MaintenanceWindow:
    window = _window(db, principal.tenant_id, window_id)
    if name is not None:
        name = name.strip()
        if not name:
            raise _bad("维护窗口名称不能为空")
        window.name = name[:128]
    if starts_at is not None:
        window.starts_at = starts_at
    if ends_at is not None:
        window.ends_at = ends_at
    if enabled is not None:
        window.enabled = enabled
    if scope_type is not None:
        window.scope_type = scope_type
    if scope_id is not None or scope_type is not None:
        window.scope_id = scope_id
    if write_policy is not None:
        if write_policy not in WRITE_POLICIES:
            raise _bad("写入策略必须是 allow、block 或 approval")
        window.write_policy = write_policy
    if window.ends_at <= window.starts_at:
        raise _bad("结束时间必须晚于开始时间")
    if window.ends_at - window.starts_at > timedelta(days=366):
        raise _bad("维护窗口不能超过 366 天")
    _validate_scope(db, principal.tenant_id, window.scope_type, window.scope_id)
    if window.enabled and _overlap(
        db,
        principal.tenant_id,
        window.starts_at,
        window.ends_at,
        window.scope_type,
        window.scope_id,
        exclude_id=window.id,
    ):
        raise AppError("CONFLICT_MAINTENANCE", "维护窗口时间重叠", status_code=409)
    db.commit()
    db.refresh(window)
    return window


def delete_window(db: Session, principal: Principal, window_id: int) -> None:
    window = _window(db, principal.tenant_id, window_id)
    db.delete(window)
    db.commit()


def list_policies(db: Session, principal: Principal) -> list[AlarmEscalationPolicy]:
    return list(
        db.scalars(
            select(AlarmEscalationPolicy)
            .where(AlarmEscalationPolicy.tenant_id == principal.tenant_id)
            .order_by(AlarmEscalationPolicy.id.desc())
        ).all()
    )


def levels_for(
    db: Session, policy: AlarmEscalationPolicy
) -> list[dict]:
    rows = list(
        db.scalars(
            select(AlarmEscalationLevel)
            .where(AlarmEscalationLevel.policy_id == policy.id)
            .order_by(AlarmEscalationLevel.level)
        ).all()
    )
    if rows:
        return [
            {
                "level": row.level,
                "after_minutes": row.after_minutes,
                "channel_ids": row.channel_ids or [],
                "severities": row.severities or [],
                "use_on_call": row.use_on_call,
            }
            for row in rows
        ]
    return [
        {
            "level": 1,
            "after_minutes": policy.after_minutes,
            "channel_ids": policy.channel_ids or [],
            "severities": policy.severities or [],
            "use_on_call": False,
        }
    ]


def _validate_channels(
    db: Session, tenant_id: int, channel_ids: list[int]
) -> list[int]:
    wanted = sorted({int(item) for item in channel_ids})
    if not wanted:
        return []
    found = list(
        db.scalars(
            select(NotificationChannel.id).where(
                NotificationChannel.tenant_id == tenant_id,
                NotificationChannel.id.in_(wanted),
                NotificationChannel.enabled.is_(True),
            )
        ).all()
    )
    if len(found) != len(wanted):
        raise _bad("通知通道不存在或已停用")
    return wanted


def _validate_severities(values: list[str]) -> list[str]:
    selected = sorted({str(item) for item in values})
    if any(item not in SEVERITIES for item in selected):
        raise _bad("升级级别必须是 info、warning、critical")
    return selected


def _normalize_levels(
    db: Session, tenant_id: int, levels: list[dict]
) -> list[dict]:
    if not levels:
        raise _bad("升级策略至少需要一个层级")
    if len(levels) > MAX_LEVELS:
        raise _bad(f"升级策略最多 {MAX_LEVELS} 个层级")
    normalized: list[dict] = []
    for index, item in enumerate(levels, start=1):
        after = item.get("after_minutes")
        if not isinstance(after, int) or isinstance(after, bool):
            raise _bad("升级等待时间必须是整数")
        if after < 1 or after > 1440:
            raise _bad("升级等待时间必须在 1 到 1440 分钟之间")
        channels = _validate_channels(
            db, tenant_id, list(item.get("channel_ids") or [])
        )
        use_on_call = bool(item.get("use_on_call", False))
        if not channels and not use_on_call:
            raise _bad("每个层级至少需要一个通知通道或开启值班表")
        normalized.append(
            {
                "level": index,
                "after_minutes": after,
                "channel_ids": channels,
                "severities": _validate_severities(
                    list(item.get("severities") or [])
                ),
                "use_on_call": use_on_call,
            }
        )
    return normalized


def _replace_levels(
    db: Session, policy: AlarmEscalationPolicy, levels: list[dict]
) -> None:
    db.query(AlarmEscalationLevel).filter(
        AlarmEscalationLevel.policy_id == policy.id
    ).delete(synchronize_session=False)
    for item in levels:
        db.add(
            AlarmEscalationLevel(
                policy_id=policy.id,
                level=item["level"],
                after_minutes=item["after_minutes"],
                channel_ids=item["channel_ids"],
                severities=item["severities"],
                use_on_call=item["use_on_call"],
                created_at=datetime.now(UTC),
            )
        )
    first = levels[0]
    policy.after_minutes = first["after_minutes"]
    policy.channel_ids = first["channel_ids"]
    policy.severities = first["severities"]


def create_policy(
    db: Session,
    principal: Principal,
    name: str,
    after_minutes: int,
    channel_ids: list[int],
    severities: list[str],
    enabled: bool = True,
    levels: list[dict] | None = None,
) -> AlarmEscalationPolicy:
    name = (name or "").strip()
    if not name:
        raise _bad("升级策略名称不能为空")
    if after_minutes < 1 or after_minutes > 1440:
        raise _bad("升级等待时间必须在 1 到 1440 分钟之间")
    policy = AlarmEscalationPolicy(
        tenant_id=principal.tenant_id,
        name=name[:128],
        after_minutes=after_minutes,
        channel_ids=_validate_channels(db, principal.tenant_id, channel_ids),
        severities=_validate_severities(severities),
        enabled=enabled,
        created_by=principal.user_id,
        created_at=datetime.now(UTC),
    )
    db.add(policy)
    db.flush()
    normalized = _normalize_levels(
        db,
        principal.tenant_id,
        levels
        or [
            {
                "after_minutes": after_minutes,
                "channel_ids": channel_ids,
                "severities": severities,
            }
        ],
    )
    _replace_levels(db, policy, normalized)
    db.commit()
    db.refresh(policy)
    return policy


def update_policy(
    db: Session,
    principal: Principal,
    policy_id: int,
    *,
    name: str | None = None,
    after_minutes: int | None = None,
    channel_ids: list[int] | None = None,
    severities: list[str] | None = None,
    enabled: bool | None = None,
    levels: list[dict] | None = None,
) -> AlarmEscalationPolicy:
    policy = db.get(AlarmEscalationPolicy, policy_id)
    if policy is None or policy.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_ESCALATION", "升级策略不存在", status_code=404)
    if name is not None:
        name = name.strip()
        if not name:
            raise _bad("升级策略名称不能为空")
        policy.name = name[:128]
    if after_minutes is not None:
        if after_minutes < 1 or after_minutes > 1440:
            raise _bad("升级等待时间必须在 1 到 1440 分钟之间")
        policy.after_minutes = after_minutes
    if channel_ids is not None:
        policy.channel_ids = _validate_channels(
            db, principal.tenant_id, channel_ids
        )
    if severities is not None:
        policy.severities = _validate_severities(severities)
    if enabled is not None:
        policy.enabled = enabled
    if levels is not None:
        normalized = _normalize_levels(db, principal.tenant_id, levels)
        _replace_levels(db, policy, normalized)
    elif any(
        value is not None
        for value in (after_minutes, channel_ids, severities)
    ):
        first = db.scalar(
            select(AlarmEscalationLevel)
            .where(AlarmEscalationLevel.policy_id == policy.id)
            .order_by(AlarmEscalationLevel.level)
        )
        if first is not None:
            first.after_minutes = policy.after_minutes
            first.channel_ids = policy.channel_ids
            first.severities = policy.severities
    db.commit()
    db.refresh(policy)
    return policy


def delete_policy(db: Session, principal: Principal, policy_id: int) -> None:
    policy = db.get(AlarmEscalationPolicy, policy_id)
    if policy is None or policy.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_ESCALATION", "升级策略不存在", status_code=404)
    db.query(AlarmEscalation).filter(
        AlarmEscalation.policy_id == policy.id
    ).delete(synchronize_session=False)
    db.query(AlarmEscalationLevel).filter(
        AlarmEscalationLevel.policy_id == policy.id
    ).delete(synchronize_session=False)
    db.delete(policy)
    db.commit()


def list_on_call(db: Session, principal: Principal) -> list[OnCallSchedule]:
    return list(
        db.scalars(
            select(OnCallSchedule)
            .where(OnCallSchedule.tenant_id == principal.tenant_id)
            .order_by(OnCallSchedule.starts_at.desc())
        ).all()
    )


def _validate_on_call_user(
    db: Session, tenant_id: int, user_id: int | None
) -> int | None:
    if user_id is None:
        return None
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise _bad("值班人员不存在或不属于当前租户")
    return user_id


def create_on_call(
    db: Session,
    principal: Principal,
    name: str,
    channel_ids: list[int],
    starts_at: datetime,
    ends_at: datetime,
    enabled: bool = True,
    user_id: int | None = None,
) -> OnCallSchedule:
    name = (name or "").strip()
    if not name:
        raise _bad("值班表名称不能为空")
    if ends_at <= starts_at:
        raise _bad("结束时间必须晚于开始时间")
    if ends_at - starts_at > timedelta(days=366):
        raise _bad("值班时间段不能超过 366 天")
    channels = _validate_channels(db, principal.tenant_id, channel_ids)
    if not channels:
        raise _bad("值班表至少需要一个通知通道")
    item = OnCallSchedule(
        tenant_id=principal.tenant_id,
        name=name[:128],
        user_id=_validate_on_call_user(db, principal.tenant_id, user_id),
        channel_ids=channels,
        starts_at=starts_at,
        ends_at=ends_at,
        enabled=enabled,
        created_by=principal.user_id,
        created_at=datetime.now(UTC),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def update_on_call(
    db: Session,
    principal: Principal,
    schedule_id: int,
    *,
    name: str | None = None,
    user_id: int | None = None,
    channel_ids: list[int] | None = None,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    enabled: bool | None = None,
) -> OnCallSchedule:
    item = db.get(OnCallSchedule, schedule_id)
    if item is None or item.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_ON_CALL", "值班表不存在", status_code=404)
    if name is not None:
        name = name.strip()
        if not name:
            raise _bad("值班表名称不能为空")
        item.name = name[:128]
    if user_id is not None:
        item.user_id = _validate_on_call_user(
            db, principal.tenant_id, user_id
        )
    if channel_ids is not None:
        channels = _validate_channels(db, principal.tenant_id, channel_ids)
        if not channels:
            raise _bad("值班表至少需要一个通知通道")
        item.channel_ids = channels
    if starts_at is not None:
        item.starts_at = starts_at
    if ends_at is not None:
        item.ends_at = ends_at
    if enabled is not None:
        item.enabled = enabled
    if item.ends_at <= item.starts_at:
        raise _bad("结束时间必须晚于开始时间")
    if item.ends_at - item.starts_at > timedelta(days=366):
        raise _bad("值班时间段不能超过 366 天")
    db.commit()
    db.refresh(item)
    return item


def delete_on_call(
    db: Session, principal: Principal, schedule_id: int
) -> None:
    item = db.get(OnCallSchedule, schedule_id)
    if item is None or item.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_ON_CALL", "值班表不存在", status_code=404)
    db.delete(item)
    db.commit()


def _on_call_channels(db: Session, tenant_id: int, now: datetime) -> list[int]:
    query_now = _query_dt(db, now)
    rows = db.scalars(
        select(OnCallSchedule).where(
            OnCallSchedule.tenant_id == tenant_id,
            OnCallSchedule.enabled.is_(True),
            OnCallSchedule.starts_at <= query_now,
            OnCallSchedule.ends_at >= query_now,
        )
    ).all()
    channels: set[int] = set()
    for row in rows:
        channels.update(int(item) for item in (row.channel_ids or []))
    return sorted(channels)


def run_escalations(db: Session, now: datetime | None = None) -> int:
    """Queue one notification per alarm, policy and escalation level."""
    now = now or datetime.now(UTC)
    policies = db.scalars(
        select(AlarmEscalationPolicy).where(
            AlarmEscalationPolicy.enabled.is_(True)
        )
    ).all()
    escalated = 0
    for policy in policies:
        for level in levels_for(db, policy):
            thresholds = now - timedelta(minutes=level["after_minutes"])
            query = select(Alarm).where(
                Alarm.tenant_id == policy.tenant_id,
                Alarm.status == "active",
                Alarm.first_triggered_at <= _query_dt(db, thresholds),
            )
            severities = [str(item) for item in (level["severities"] or [])]
            if severities:
                query = query.where(Alarm.severity.in_(severities))
            channel_ids = set(int(item) for item in (level["channel_ids"] or []))
            if level.get("use_on_call"):
                channel_ids.update(
                    _on_call_channels(db, policy.tenant_id, now)
                )
            channels = list(
                db.scalars(
                    select(NotificationChannel).where(
                        NotificationChannel.tenant_id == policy.tenant_id,
                        NotificationChannel.id.in_(sorted(channel_ids)),
                        NotificationChannel.enabled.is_(True),
                    )
                ).all()
            )
            if not channels:
                continue
            for alarm in db.scalars(query).all():
                try:
                    with db.begin_nested():
                        db.execute(
                            insert(AlarmEscalation).values(
                                tenant_id=alarm.tenant_id,
                                alarm_id=alarm.id,
                                policy_id=policy.id,
                                level=level["level"],
                                created_at=now,
                            )
                        )
                except IntegrityError:
                    continue
                if alarm.escalated_at is None:
                    alarm.escalated_at = now
                alarm.last_escalation_level = level["level"]
                db.add(
                    AlarmEvent(
                        tenant_id=alarm.tenant_id,
                        alarm_id=alarm.id,
                        type="escalate",
                        message=(
                            f"升级策略: {policy.name} L{level['level']}"
                        ),
                        created_at=now,
                    )
                )
                for channel in channels:
                    db.add(
                        NotificationDelivery(
                            tenant_id=alarm.tenant_id,
                            alarm_id=alarm.id,
                            channel_id=channel.id,
                            status="pending",
                            attempts=0,
                            next_attempt_at=now,
                            created_at=now,
                        )
                    )
                escalated += 1
    db.commit()
    return escalated
