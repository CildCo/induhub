# ruff: noqa: RUF001 — Chinese messages use fullwidth punctuation.
from __future__ import annotations

import math
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.core.json_safety import NonFiniteJSONError, reject_non_finite
from induhub.core.mqtt_topics import device_topic
from induhub.modules.approval import service as approval_service
from induhub.modules.command.models import DeviceCommand
from induhub.modules.device.models import Device
from induhub.modules.device.service import has_active_credential
from induhub.modules.driver import command_interlocks
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.product.models import Product, ThingModelVersion
from induhub.modules.rules import windows
from induhub.modules.tenant.models import Tenant

ACTIVE_STATUSES = {"pending", "sent"}


def _invalid_params(field: str, message: str, **extra) -> None:
    raise AppError(
        "VALID_COMMAND_PARAMS",
        message,
        status_code=422,
        details={"field": field, **extra},
    )


def _is_number(value) -> bool:
    """Numbers exclude booleans and non-finite floats."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _value_matches(param: dict, value) -> bool:
    kind = param.get("type")
    if kind == "number":
        return _is_number(value)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "string":
        return isinstance(value, str)
    if kind == "enum":
        values = param.get("values")
        return isinstance(value, str) and isinstance(values, list) and value in values
    if kind == "object":
        return isinstance(value, dict)
    return False


def _check_params(service: dict, params: dict) -> None:
    definitions: dict[str, dict] = {}
    for param in service.get("input") or []:
        if isinstance(param, dict) and isinstance(param.get("key"), str):
            definitions[param["key"]] = param

    for key in params:
        if key not in definitions:
            _invalid_params(str(key), f"未定义的命令参数: {key}")

    for key, param in definitions.items():
        if param.get("required") is True and key not in params:
            _invalid_params(key, f"缺少必填的命令参数: {key}", required=True)

    for key, value in params.items():
        if not _value_matches(definitions[key], value):
            _invalid_params(
                key,
                f"命令参数 {key} 的类型不匹配",
                type=definitions[key].get("type"),
            )


def _current_model(db: Session, device: Device) -> dict:
    """Resolve the device's effective model version, preferring the device pin."""
    version_id = device.model_version_id
    if version_id is None:
        product = db.scalar(
            select(Product).where(
                Product.id == device.product_id,
                Product.tenant_id == device.tenant_id,
            )
        )
        version_id = product.current_model_version_id if product is not None else None

    version = None
    if version_id is not None:
        version = db.scalar(
            select(ThingModelVersion).where(
                ThingModelVersion.id == version_id,
                ThingModelVersion.tenant_id == device.tenant_id,
                ThingModelVersion.product_id == device.product_id,
                ThingModelVersion.status == "published",
            )
        )
    if version is None:
        raise AppError(
            "VALID_COMMAND_NO_MODEL",
            "设备未绑定可用的物模型版本",
            status_code=422,
        )
    return version.model or {}


def _service_definition(db: Session, device: Device, service: str) -> dict:
    model = _current_model(db, device)
    services = model.get("services") if isinstance(model, dict) else None
    for candidate in services if isinstance(services, list) else []:
        if isinstance(candidate, dict) and candidate.get("key") == service:
            return candidate
    raise AppError(
        "VALID_COMMAND_UNKNOWN_SERVICE",
        "未登记的命令服务",
        status_code=422,
        details={"service": service},
    )


def validate_command(
    db: Session, device: Device, service: str, params: dict
) -> dict:
    """Validate command parameters against the device's current model service."""
    definition = _service_definition(db, device, service)

    if not isinstance(params, dict):
        _invalid_params("params", "params 必须是对象")
    try:
        reject_non_finite(params)
    except NonFiniteJSONError:
        _invalid_params("params", "params 不能包含 NaN 或 Infinity")

    _check_params(definition, params)
    return deepcopy(params)


def _command_or_error(
    db: Session, tenant_id: int, command_id_or_pk: int | str
) -> DeviceCommand:
    if isinstance(command_id_or_pk, int):
        command = db.get(DeviceCommand, command_id_or_pk)
    else:
        command = db.scalar(
            select(DeviceCommand).where(
                DeviceCommand.command_id == command_id_or_pk
            )
        )
    if command is None:
        raise AppError("NOT_FOUND_COMMAND", "命令不存在", status_code=404)
    if command.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return command


def _command_for_update(
    db: Session, tenant_id: int, command_id_or_pk: int | str
) -> DeviceCommand:
    """Load a command with a row lock so terminal transitions serialize."""
    if isinstance(command_id_or_pk, int):
        query = select(DeviceCommand).where(DeviceCommand.id == command_id_or_pk)
    else:
        query = select(DeviceCommand).where(
            DeviceCommand.command_id == command_id_or_pk
        )
    command = db.scalar(query.with_for_update())
    if command is None:
        raise AppError("NOT_FOUND_COMMAND", "命令不存在", status_code=404)
    if command.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return command


def _existing_idempotent_command(
    db: Session,
    tenant_id: int,
    requested_by: int | None,
    idempotency_key: str,
) -> DeviceCommand | None:
    return db.scalar(
        select(DeviceCommand).where(
            DeviceCommand.tenant_id == tenant_id,
            DeviceCommand.requested_by == requested_by,
            DeviceCommand.idempotency_key == idempotency_key,
        )
    )


def run_command_hook(
    db: Session, device: Device, command: DeviceCommand, status: str
) -> None:
    """Evaluate command rules after the transition is committed."""
    try:
        from induhub.modules.rules.hooks import on_command

        on_command(db, device, command, status)
    except Exception:
        db.rollback()


def create_command(
    db: Session,
    device: Device,
    service: str,
    params: dict,
    requested_by: int | None,
    expires_at: datetime | None = None,
    idempotency_key: str | None = None,
    approval_id: int | None = None,
) -> DeviceCommand:
    """Validate and persist a pending command, enqueuing its MQTT outbox row."""
    if device.lifecycle_status != "active":
        raise AppError(
            "CONFLICT_DEVICE_STATE",
            "设备当前状态不允许下发命令",
            status_code=409,
        )
    if not has_active_credential(db, device.id):
        raise AppError(
            "CONFLICT_DEVICE_CREDENTIAL",
            "设备没有可用的凭证，无法下发命令",
            status_code=409,
        )

    tenant_id = device.tenant_id
    device_id = device.id
    if idempotency_key is not None:
        if len(idempotency_key) > 128:
            raise AppError(
                "VALID_IDEMPOTENCY_KEY",
                "Idempotency-Key 长度不能超过 128 个字符",
                status_code=422,
            )
        existing = _existing_idempotent_command(
            db, tenant_id, requested_by, idempotency_key
        )
        if existing is not None:
            return existing

    normalized = validate_command(db, device, service, params)
    definition = _service_definition(db, device, service)
    now = datetime.now(UTC)
    policy, window = windows.write_policy(
        db, device.tenant_id, device, now
    )
    if policy == "block":
        raise AppError(
            "COMMAND_MAINTENANCE_BLOCKED",
            f"维护窗口禁止命令：{window.name if window else ''}".strip(),
            status_code=409,
        )
    blocked, approval_message = command_interlocks.evaluate(
        db, device, service, now
    )
    if blocked is not None:
        raise AppError(
            "COMMAND_INTERLOCK_BLOCKED", blocked, status_code=409
        )
    requires_approval = (
        definition.get("requires_approval") is True
        or approval_message is not None
        or policy == "approval"
    )
    if requires_approval and approval_id is None:
        reason = approval_message or (
            f"维护窗口要求审批：{window.name}" if window else service
        )
        raise AppError(
            "APPROVAL_REQUIRED",
            "该命令需要审批",
            status_code=409,
            details={"service": service, "reason": reason},
        )
    if approval_id is not None:
        approval_service.validate_for_command_for_user(
            db,
            device.tenant_id,
            requested_by,
            approval_id,
            device_id=device.id,
            service=service,
            params=normalized,
        )

    if expires_at is None:
        expires_at = now + timedelta(seconds=settings.command_timeout_seconds)
    else:
        if not isinstance(expires_at, datetime):
            raise AppError(
                "VALID_COMMAND_EXPIRY", "过期时间必须是时间对象", status_code=422
            )
        if expires_at.tzinfo is None or expires_at.tzinfo.utcoffset(expires_at) is None:
            raise AppError(
                "VALID_COMMAND_EXPIRY", "过期时间必须包含时区", status_code=422
            )
        expires_at = expires_at.astimezone(UTC)
        if expires_at <= now:
            raise AppError(
                "VALID_COMMAND_EXPIRY", "过期时间必须晚于当前时间", status_code=422
            )

    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise AppError("NOT_FOUND_TENANT", "租户不存在", status_code=404)

    command = DeviceCommand(
        command_id=f"cmd_{uuid4().hex}",
        tenant_id=tenant_id,
        device_id=device_id,
        service=service,
        params=normalized,
        status="pending",
        requested_by=requested_by,
        approval_id=approval_id,
        requested_at=now,
        expires_at=expires_at,
        idempotency_key=idempotency_key,
    )
    db.add(command)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent request with the same key won the race. Roll back this
        # attempt and return the row it committed instead of failing the call.
        db.rollback()
        if idempotency_key is not None:
            existing = _existing_idempotent_command(
                db, tenant_id, requested_by, idempotency_key
            )
            if existing is not None:
                return existing
        raise
    db.add(
        MqttOutbox(
            tenant_id=tenant_id,
            topic=device_topic(tenant.code, device.code, "command"),
            payload={
                "command_id": command.command_id,
                "service": service,
                "params": normalized,
                "expires_at": expires_at.isoformat(),
            },
            qos=1,
            retain=False,
            reference_type="command",
            reference_id=command.id,
        )
    )
    db.commit()
    run_command_hook(db, device, command, command.status)
    return command


def get_command(
    db: Session, tenant_id: int, command_id_or_pk: int | str
) -> DeviceCommand:
    return _command_or_error(db, tenant_id, command_id_or_pk)


def cancel_command(
    db: Session, tenant_id: int, command_pk: int | str
) -> DeviceCommand:
    command = _command_for_update(db, tenant_id, command_pk)
    if command.status not in ACTIVE_STATUSES:
        raise AppError(
            "CONFLICT_COMMAND_STATE", "命令已结束，无法取消", status_code=409
        )
    command.status = "cancelled"
    command.responded_at = datetime.now(UTC)
    db.commit()
    device = db.get(Device, command.device_id)
    if device is not None:
        run_command_hook(db, device, command, command.status)
    return command


def handle_reply(db: Session, device: Device, payload: dict) -> int:
    """Apply a device reply; return 1 when a pending/sent command was updated."""
    if not isinstance(payload, dict):
        raise AppError("VALID_COMMAND_REPLY", "回复载荷必须是对象", status_code=422)
    command_id = payload.get("command_id")
    if not isinstance(command_id, str) or not command_id:
        raise AppError("VALID_COMMAND_REPLY", "command_id 不合法", status_code=422)
    status = payload.get("status")
    if not isinstance(status, str) or status not in {"success", "failed"}:
        raise AppError(
            "VALID_COMMAND_REPLY", "status 只能是 success/failed", status_code=422
        )
    result = payload.get("result", {})
    if not isinstance(result, dict):
        raise AppError("VALID_COMMAND_REPLY", "result 必须是对象", status_code=422)
    try:
        reject_non_finite(result)
    except NonFiniteJSONError:
        raise AppError(
            "VALID_COMMAND_REPLY", "result 不能包含 NaN 或 Infinity", status_code=422
        ) from None

    command = db.scalar(
        select(DeviceCommand)
        .where(
            DeviceCommand.command_id == command_id,
            DeviceCommand.device_id == device.id,
            DeviceCommand.tenant_id == device.tenant_id,
        )
        .with_for_update()
    )
    if command is None or command.status not in ACTIVE_STATUSES:
        return 0

    # The worker owns timeout/retry; a reply is still valid for any
    # pending/sent command. First terminal transition wins.
    command.status = status
    command.response = result
    command.responded_at = datetime.now(UTC)
    command.error = None
    db.commit()
    run_command_hook(db, device, command, status)
    return 1
