"""HTTP routes for notification channels."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.rules import channel_service
from induhub.modules.rules.channel_schemas import (
    ChannelIn,
    ChannelListOut,
    ChannelOut,
    ChannelPatchIn,
    ChannelTestOut,
)

router = APIRouter(prefix="/notification-channels", tags=["notifications"])

_REQUIRE_READ = require_tenant_permission("notification.channel.read")
_REQUIRE_WRITE = require_tenant_permission("notification.channel.write")


def _require_tenant_level(
    principal: Principal = Depends(_REQUIRE_WRITE),
) -> Principal:
    scope = principal.scope
    if scope is not None and any(
        value is not None
        for value in (
            scope.site_ids,
            scope.asset_ids,
            scope.device_ids,
            scope.group_ids,
        )
    ):
        raise AppError(
            "PERM_DENIED", "通知渠道写操作需要租户级权限", status_code=403
        )
    return principal


@router.get("", response_model=ChannelListOut)
def list_channels(
    type: str | None = None,
    enabled: bool | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(
        default=channel_service.LIST_DEFAULT,
        ge=1,
        le=channel_service.LIST_MAX,
    ),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = channel_service.list_channels(
        db,
        principal.tenant_id,
        type=type,
        enabled=enabled,
        page=page,
        limit=limit,
    )
    return ChannelListOut(
        items=[channel_service.channel_out(item) for item in items],
        total=total,
        page=page,
        limit=limit,
    )


@router.post("", status_code=201, response_model=ChannelOut)
def create_channel(
    payload: ChannelIn,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    channel = channel_service.create_channel(
        db, principal.tenant_id, payload, principal.user_id
    )
    return channel_service.channel_out(channel)


@router.get("/{channel_id}", response_model=ChannelOut)
def get_channel(
    channel_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    channel = channel_service.get_channel(
        db, principal.tenant_id, channel_id
    )
    return channel_service.channel_out(channel)


@router.put("/{channel_id}", response_model=ChannelOut)
def update_channel(
    channel_id: int,
    payload: ChannelIn,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    channel = channel_service.update_channel(
        db, principal.tenant_id, channel_id, payload
    )
    return channel_service.channel_out(channel)


@router.patch("/{channel_id}", response_model=ChannelOut)
def patch_channel(
    channel_id: int,
    payload: ChannelPatchIn,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    channel = channel_service.patch_channel(
        db, principal.tenant_id, channel_id, payload
    )
    return channel_service.channel_out(channel)


@router.delete("/{channel_id}", status_code=204)
def delete_channel(
    channel_id: int,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    channel_service.delete_channel(db, principal.tenant_id, channel_id)
    return Response(status_code=204)


@router.post("/{channel_id}/test", response_model=ChannelTestOut)
def test_channel(
    channel_id: int,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    sent, error = channel_service.send_test(
        db, principal.tenant_id, channel_id
    )
    return ChannelTestOut(sent=sent, error=error)
