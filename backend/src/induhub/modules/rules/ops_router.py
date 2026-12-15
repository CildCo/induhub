"""Alarm maintenance windows, escalation chains and on-call API."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.rules import ops_service
from induhub.modules.rules.models import (
    AlarmEscalationPolicy,
    MaintenanceWindow,
    OnCallSchedule,
)

router = APIRouter(prefix="/alarm-ops", tags=["alarm-ops"])
_READ = require_tenant_permission("alarm.alarm.read")
_WRITE = require_tenant_permission("alarm.alarm.write")


class MaintenanceIn(BaseModel):
    name: str
    starts_at: datetime
    ends_at: datetime
    enabled: bool = True
    scope_type: str = "tenant"
    scope_id: int | None = None
    write_policy: str = "allow"


class MaintenanceUpdate(BaseModel):
    name: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    enabled: bool | None = None
    scope_type: str | None = None
    scope_id: int | None = None
    write_policy: str | None = None


class EscalationLevelIn(BaseModel):
    after_minutes: int = 15
    channel_ids: list[int] = Field(default_factory=list)
    severities: list[str] = Field(default_factory=list)
    use_on_call: bool = False


class EscalationIn(BaseModel):
    name: str
    after_minutes: int = 15
    channel_ids: list[int] = Field(default_factory=list)
    severities: list[str] = Field(default_factory=list)
    enabled: bool = True
    levels: list[EscalationLevelIn] | None = None


class EscalationUpdate(BaseModel):
    name: str | None = None
    after_minutes: int | None = None
    channel_ids: list[int] | None = None
    severities: list[str] | None = None
    enabled: bool | None = None
    levels: list[EscalationLevelIn] | None = None


class OnCallIn(BaseModel):
    name: str
    user_id: int | None = None
    channel_ids: list[int] = Field(default_factory=list)
    starts_at: datetime
    ends_at: datetime
    enabled: bool = True


class OnCallUpdate(BaseModel):
    name: str | None = None
    user_id: int | None = None
    channel_ids: list[int] | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    enabled: bool | None = None


def _window_out(item: MaintenanceWindow) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "starts_at": item.starts_at,
        "ends_at": item.ends_at,
        "scope_type": item.scope_type,
        "scope_id": item.scope_id,
        "write_policy": item.write_policy,
        "enabled": item.enabled,
    }


def _policy_out(db: Session, item: AlarmEscalationPolicy) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "after_minutes": item.after_minutes,
        "channel_ids": item.channel_ids,
        "severities": item.severities,
        "levels": ops_service.levels_for(db, item),
        "enabled": item.enabled,
    }


def _on_call_out(item: OnCallSchedule) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "user_id": item.user_id,
        "channel_ids": item.channel_ids,
        "starts_at": item.starts_at,
        "ends_at": item.ends_at,
        "enabled": item.enabled,
    }


@router.get("/maintenance-windows")
def list_maintenance_windows(
    principal: Principal = Depends(_READ),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            _window_out(item)
            for item in ops_service.list_windows(db, principal)
        ]
    }


@router.post("/maintenance-windows", status_code=201)
def create_maintenance_window(
    payload: MaintenanceIn,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _window_out(
        ops_service.create_window(
            db,
            principal,
            payload.name,
            payload.starts_at,
            payload.ends_at,
            payload.enabled,
            scope_type=payload.scope_type,
            scope_id=payload.scope_id,
            write_policy=payload.write_policy,
        )
    )


@router.put("/maintenance-windows/{window_id}")
def update_maintenance_window(
    window_id: int,
    payload: MaintenanceUpdate,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _window_out(
        ops_service.update_window(
            db,
            principal,
            window_id,
            name=payload.name,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            enabled=payload.enabled,
            scope_type=payload.scope_type,
            scope_id=payload.scope_id,
            write_policy=payload.write_policy,
        )
    )


@router.delete("/maintenance-windows/{window_id}", status_code=204)
def delete_maintenance_window(
    window_id: int,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    ops_service.delete_window(db, principal, window_id)


@router.get("/escalations")
def list_escalations(
    principal: Principal = Depends(_READ),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            _policy_out(db, item)
            for item in ops_service.list_policies(db, principal)
        ]
    }


@router.post("/escalations", status_code=201)
def create_escalation(
    payload: EscalationIn,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _policy_out(
        db,
        ops_service.create_policy(
            db,
            principal,
            payload.name,
            payload.after_minutes,
            payload.channel_ids,
            payload.severities,
            payload.enabled,
            levels=(
                [item.model_dump() for item in payload.levels]
                if payload.levels is not None
                else None
            ),
        ),
    )


@router.put("/escalations/{policy_id}")
def update_escalation(
    policy_id: int,
    payload: EscalationUpdate,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _policy_out(
        db,
        ops_service.update_policy(
            db,
            principal,
            policy_id,
            name=payload.name,
            after_minutes=payload.after_minutes,
            channel_ids=payload.channel_ids,
            severities=payload.severities,
            enabled=payload.enabled,
            levels=(
                [item.model_dump() for item in payload.levels]
                if payload.levels is not None
                else None
            ),
        ),
    )


@router.delete("/escalations/{policy_id}", status_code=204)
def delete_escalation(
    policy_id: int,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    ops_service.delete_policy(db, principal, policy_id)


@router.get("/on-call")
def list_on_call(
    principal: Principal = Depends(_READ),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            _on_call_out(item)
            for item in ops_service.list_on_call(db, principal)
        ]
    }


@router.post("/on-call", status_code=201)
def create_on_call(
    payload: OnCallIn,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _on_call_out(
        ops_service.create_on_call(
            db,
            principal,
            payload.name,
            payload.channel_ids,
            payload.starts_at,
            payload.ends_at,
            payload.enabled,
            user_id=payload.user_id,
        )
    )


@router.put("/on-call/{schedule_id}")
def update_on_call(
    schedule_id: int,
    payload: OnCallUpdate,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _on_call_out(
        ops_service.update_on_call(
            db,
            principal,
            schedule_id,
            name=payload.name,
            user_id=payload.user_id,
            channel_ids=payload.channel_ids,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            enabled=payload.enabled,
        )
    )


@router.delete("/on-call/{schedule_id}", status_code=204)
def delete_on_call(
    schedule_id: int,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    ops_service.delete_on_call(db, principal, schedule_id)
