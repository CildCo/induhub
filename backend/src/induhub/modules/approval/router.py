"""Approval request API for writes and commands."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_any_tenant_permission, require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.approval import service
from induhub.modules.approval.models import ApprovalRequest

router = APIRouter(prefix="/approvals", tags=["approval"])

_READ = require_tenant_permission("operation.approval.read")
_DECIDE = require_tenant_permission("operation.approval.decide")
_WRITE = require_any_tenant_permission(
    "driver.driver.write", "device.command.write", "operation.approval.decide"
)


class WriteApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instance_id: int
    tag_id: int | None = None
    point_code: str | None = None
    value: Any
    confirm: bool = False
    reason: str = Field(default="", max_length=512)
    ttl_minutes: int = 30


class CommandApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: int
    service: str = Field(min_length=1, max_length=64)
    params: dict = Field(default_factory=dict)
    reason: str = Field(default="", max_length=512)
    ttl_minutes: int = 30


class DeployApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instance_id: int
    action: Literal["deploy", "rollback"] = "deploy"
    revision: int | None = None
    reason: str = Field(default="", max_length=512)
    ttl_minutes: int = 30


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=512)


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    status: str
    requested_by: int | None
    decided_by: int | None
    reason: str
    decision_note: str | None
    payload: dict
    result: dict
    expires_at: datetime
    decided_at: datetime | None
    executed_at: datetime | None
    created_at: datetime


class ApprovalListOut(BaseModel):
    items: list[ApprovalOut]


def _record(entry: ApprovalRequest) -> dict:
    return ApprovalOut.model_validate(entry).model_dump()


@router.get("", response_model=ApprovalListOut)
def list_approvals(
    status: str | None = Query(default=None),
    kind: Literal["write", "command"] | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(_READ),
    db: Session = Depends(get_db),
):
    items = service.list_requests(
        db, principal, status=status, kind=kind, limit=limit
    )
    return {"items": [_record(item) for item in items]}


@router.post("/write", status_code=201, response_model=ApprovalOut)
def create_write_approval(
    payload: WriteApprovalIn,
    principal: Principal = Depends(
        require_tenant_permission("driver.driver.write")
    ),
    db: Session = Depends(get_db),
):
    item = service.create_request(
        db,
        principal,
        "write",
        payload.model_dump(exclude={"reason", "ttl_minutes"}),
        reason=payload.reason,
        ttl_minutes=payload.ttl_minutes,
    )
    return _record(item)


@router.post("/command", status_code=201, response_model=ApprovalOut)
def create_command_approval(
    payload: CommandApprovalIn,
    principal: Principal = Depends(
        require_tenant_permission("device.command.write")
    ),
    db: Session = Depends(get_db),
):
    item = service.create_request(
        db,
        principal,
        "command",
        payload.model_dump(exclude={"reason", "ttl_minutes"}),
        reason=payload.reason,
        ttl_minutes=payload.ttl_minutes,
    )
    return _record(item)


@router.post("/deploy", status_code=201, response_model=ApprovalOut)
def create_deploy_approval(
    payload: DeployApprovalIn,
    principal: Principal = Depends(
        require_tenant_permission("driver.driver.write")
    ),
    db: Session = Depends(get_db),
):
    item = service.create_request(
        db,
        principal,
        "deploy",
        payload.model_dump(exclude={"reason", "ttl_minutes"}),
        reason=payload.reason,
        ttl_minutes=payload.ttl_minutes,
    )
    return _record(item)


@router.post("/{approval_id}/approve", response_model=ApprovalOut)
def approve(
    approval_id: int,
    payload: DecisionIn,
    principal: Principal = Depends(_DECIDE),
    db: Session = Depends(get_db),
):
    return _record(
        service.decide(
            db, principal, approval_id, approve=True, note=payload.note
        )
    )


@router.post("/{approval_id}/reject", response_model=ApprovalOut)
def reject(
    approval_id: int,
    payload: DecisionIn,
    principal: Principal = Depends(_DECIDE),
    db: Session = Depends(get_db),
):
    return _record(
        service.decide(
            db, principal, approval_id, approve=False, note=payload.note
        )
    )


@router.post("/{approval_id}/cancel", response_model=ApprovalOut)
def cancel(
    approval_id: int,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _record(service.cancel(db, principal, approval_id))


@router.post("/{approval_id}/execute", response_model=ApprovalOut)
def execute(
    approval_id: int,
    principal: Principal = Depends(_WRITE),
    db: Session = Depends(get_db),
):
    return _record(service.execute(db, principal, approval_id))
