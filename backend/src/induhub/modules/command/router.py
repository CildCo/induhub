from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import scoped_device, tenant_object_or_error
from induhub.modules.command import service
from induhub.modules.command.models import DeviceCommand
from induhub.modules.command.schemas import CommandIn, CommandOut
from induhub.modules.device.router import _device_or_error
from induhub.modules.driver import command_interlocks
from induhub.modules.driver.models import DeviceCommandInterlock
from induhub.modules.driver.schemas import CommandInterlockIn, CommandInterlockOut

device_router = APIRouter(prefix="/devices", tags=["command"])
router = APIRouter(prefix="/commands", tags=["command"])

COMMAND_LIST_LIMIT = 100


def _command_or_error(
    db: Session, command_id: int, principal: Principal
) -> DeviceCommand:
    """Load a command for the principal's tenant and device scope.

    Access is checked before the caller reads or mutates the command.
    """
    command = tenant_object_or_error(
        db,
        DeviceCommand,
        command_id,
        principal.tenant_id,
        "NOT_FOUND_COMMAND",
        "命令不存在",
    )
    if scoped_device(db, command.device_id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return command


@device_router.post("/{device_id}/commands", status_code=201)
def create_device_command(
    device_id: int,
    payload: CommandIn,
    principal: Principal = Depends(require_tenant_permission("device.command.write")),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    device = _device_or_error(db, device_id, principal)
    command = service.create_command(
        db,
        device,
        payload.service,
        payload.params,
        requested_by=principal.user_id,
        expires_at=payload.expires_at,
        idempotency_key=idempotency_key,
        approval_id=payload.approval_id,
    )
    return CommandOut.model_validate(command)


@device_router.get("/{device_id}/commands")
def list_device_commands(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.command.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    rows = db.scalars(
        select(DeviceCommand)
        .where(
            DeviceCommand.tenant_id == device.tenant_id,
            DeviceCommand.device_id == device.id,
        )
        .order_by(DeviceCommand.id.desc())
        .limit(COMMAND_LIST_LIMIT)
    ).all()
    return {"items": [CommandOut.model_validate(row) for row in rows]}


@router.get("/{command_id}")
def get_command(
    command_id: int,
    principal: Principal = Depends(require_tenant_permission("device.command.read")),
    db: Session = Depends(get_db),
):
    command = _command_or_error(db, command_id, principal)
    return CommandOut.model_validate(command)


@router.post("/{command_id}/cancel")
def cancel_command(
    command_id: int,
    principal: Principal = Depends(require_tenant_permission("device.command.write")),
    db: Session = Depends(get_db),
):
    command = _command_or_error(db, command_id, principal)
    command = service.cancel_command(db, principal.tenant_id, command.id)
    return CommandOut.model_validate(command)


@device_router.get(
    "/{device_id}/command-interlocks",
    response_model=list[CommandInterlockOut],
)
def list_command_interlocks(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission("device.command.read")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    return command_interlocks.list_for_device(db, device)


@device_router.post(
    "/{device_id}/command-interlocks",
    status_code=201,
    response_model=CommandInterlockOut,
)
def create_command_interlock(
    device_id: int,
    payload: CommandInterlockIn,
    principal: Principal = Depends(require_tenant_permission("device.command.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    return command_interlocks.create(
        db,
        device,
        service=payload.service,
        source_point_code=payload.source_point_code,
        operator=payload.operator,
        threshold=payload.threshold,
        action=payload.action,
        message=payload.message,
        enabled=payload.enabled,
    )


@device_router.delete(
    "/{device_id}/command-interlocks/{interlock_id}",
    status_code=204,
)
def delete_command_interlock(
    device_id: int,
    interlock_id: int,
    principal: Principal = Depends(require_tenant_permission("device.command.write")),
    db: Session = Depends(get_db),
):
    device = _device_or_error(db, device_id, principal)
    item = db.get(DeviceCommandInterlock, interlock_id)
    if item is None or item.device_id != device.id:
        raise AppError("NOT_FOUND_COMMAND_INTERLOCK", "命令联锁不存在", status_code=404)
    command_interlocks.delete(db, item)
