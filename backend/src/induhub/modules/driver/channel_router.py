"""Reusable connection channels for driver instances (P11)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.driver import service
from induhub.modules.driver.models import DriverInstance
from induhub.modules.driver.schemas import ChannelIn, ChannelOut

router = APIRouter(prefix="/driver-channels", tags=["driver"])


@router.get("")
def list_channels(
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return {"items": service.list_channels(db, principal.tenant_id)}


@router.post("", status_code=201)
def create_channel(
    payload: ChannelIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    channel = service.create_channel(db, principal.tenant_id, payload)
    return ChannelOut(
        id=channel.id,
        name=channel.name,
        protocol=channel.protocol,
        config=service.redact_config(channel.config or {}),
        created_at=channel.created_at,
        instance_count=0,
    )


@router.put("/{channel_id}")
def update_channel(
    channel_id: int,
    payload: ChannelIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    channel = service.update_channel(
        db, principal.tenant_id, channel_id, payload
    )
    return ChannelOut(
        id=channel.id,
        name=channel.name,
        protocol=channel.protocol,
        config=service.redact_config(channel.config or {}),
        created_at=channel.created_at,
        instance_count=db.query(DriverInstance)
        .filter(DriverInstance.channel_id == channel.id)
        .count(),
    )


@router.delete("/{channel_id}", status_code=204)
def delete_channel(
    channel_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    service.delete_channel(db, principal.tenant_id, channel_id)
