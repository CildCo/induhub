"""Approval requests for dangerous writes and device commands."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import scoped_device
from induhub.modules.approval.models import ApprovalRequest
from induhub.modules.device.models import Device
from induhub.modules.driver import service as driver_service
from induhub.modules.driver.models import DriverTag

KINDS = {"write", "command", "deploy"}
STATUSES = {"pending", "approved", "rejected", "executed", "cancelled", "expired"}
DEFAULT_TTL_MINUTES = 30
MAX_TTL_MINUTES = 1440


def _now() -> datetime:
    return datetime.now(UTC)


def _bad(message: str, code: str = "VALID_APPROVAL", **details) -> AppError:
    return AppError(code, message, status_code=422, details=details)


def _not_found() -> AppError:
    return AppError("NOT_FOUND_APPROVAL", "审批请求不存在", status_code=404)


def _request(db: Session, principal: Principal, approval_id: int) -> ApprovalRequest:
    item = db.get(ApprovalRequest, approval_id)
    if item is None or item.tenant_id != principal.tenant_id:
        raise _not_found()
    return item


def _expire_if_needed(item: ApprovalRequest, now: datetime) -> None:
    expires_at = item.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if item.status in {"pending", "approved"} and expires_at <= now:
        item.status = "expired"


def _write_payload(
    db: Session, principal: Principal, payload: dict
) -> dict:
    instance_id = payload.get("instance_id")
    if not isinstance(instance_id, int) or isinstance(instance_id, bool):
        raise _bad("instance_id 必须是整数", field="instance_id")
    instance = driver_service.get_instance(db, instance_id, principal)
    tag_id = payload.get("tag_id")
    point_code = payload.get("point_code")
    if tag_id is None and not point_code:
        raise _bad("需要 tag_id 或 point_code", field="tag_id")
    query = select(DriverTag).where(
        DriverTag.driver_instance_id == instance.id
    )
    if tag_id is not None:
        query = query.where(DriverTag.id == int(tag_id))
    else:
        query = query.where(DriverTag.point_code == str(point_code))
    tag = db.scalar(query)
    if tag is None:
        raise AppError("NOT_FOUND_DRIVER_TAG", "标签不存在", status_code=404)
    if not tag.enabled:
        raise _bad("标签已停用", tag_id=tag.id)
    if tag.access not in {"readwrite", "write"}:
        raise _bad("标签未开放写入", tag_id=tag.id)
    if "value" not in payload:
        raise _bad("缺少写入值", field="value")
    return {
        "instance_id": instance.id,
        "tag_id": tag.id,
        "point_code": tag.point_code,
        "value": payload["value"],
        "confirm": bool(payload.get("confirm", False)),
    }


def _deploy_payload(
    db: Session, principal: Principal, payload: dict
) -> dict:
    instance_id = payload.get("instance_id")
    if not isinstance(instance_id, int) or isinstance(instance_id, bool):
        raise _bad("instance_id 必须是整数", field="instance_id")
    instance = driver_service.get_instance(db, instance_id, principal)
    action = payload.get("action") or "deploy"
    if action not in {"deploy", "rollback"}:
        raise _bad("action 必须是 deploy 或 rollback", field="action")
    revision = payload.get("revision")
    if revision is not None and (
        not isinstance(revision, int) or isinstance(revision, bool)
    ):
        raise _bad("revision 必须是整数", field="revision")
    return {
        "instance_id": instance.id,
        "action": action,
        "revision": revision,
    }


def _command_payload(
    db: Session, principal: Principal, payload: dict
) -> dict:
    device_id = payload.get("device_id")
    if not isinstance(device_id, int) or isinstance(device_id, bool):
        raise _bad("device_id 必须是整数", field="device_id")
    device = db.get(Device, device_id)
    if device is None or device.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_DEVICE", "设备不存在", status_code=404)
    if scoped_device(db, device.id, principal.scope) is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    service = payload.get("service")
    if not isinstance(service, str) or not service.strip():
        raise _bad("缺少命令服务", field="service")
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        raise _bad("params 必须是对象", field="params")
    return {
        "device_id": device.id,
        "service": service.strip(),
        "params": params,
    }


def create_request(
    db: Session,
    principal: Principal,
    kind: str,
    payload: dict,
    reason: str = "",
    ttl_minutes: int = DEFAULT_TTL_MINUTES,
) -> ApprovalRequest:
    if kind not in KINDS:
        raise _bad("审批类型必须是 write 或 command", field="kind")
    if ttl_minutes < 1 or ttl_minutes > MAX_TTL_MINUTES:
        raise _bad(
            f"审批有效期必须在 1 到 {MAX_TTL_MINUTES} 分钟之间",
            field="ttl_minutes",
        )
    if kind == "write":
        normalized = _write_payload(db, principal, payload)
    elif kind == "command":
        normalized = _command_payload(db, principal, payload)
    else:
        normalized = _deploy_payload(db, principal, payload)
    now = _now()
    item = ApprovalRequest(
        tenant_id=principal.tenant_id,
        kind=kind,
        status="pending",
        requested_by=principal.user_id,
        reason=str(reason or "").strip()[:512],
        payload=normalized,
        result={},
        expires_at=now + timedelta(minutes=ttl_minutes),
        created_at=now,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def list_requests(
    db: Session,
    principal: Principal,
    *,
    status: str | None = None,
    kind: str | None = None,
    limit: int = 100,
) -> list[ApprovalRequest]:
    now = _now()
    query = select(ApprovalRequest).where(
        ApprovalRequest.tenant_id == principal.tenant_id
    )
    if status:
        if status not in STATUSES:
            raise _bad("审批状态不合法", field="status")
        query = query.where(ApprovalRequest.status == status)
    if kind:
        if kind not in KINDS:
            raise _bad("审批类型不合法", field="kind")
        query = query.where(ApprovalRequest.kind == kind)
    items = list(
        db.scalars(query.order_by(ApprovalRequest.id.desc()).limit(limit)).all()
    )
    for item in items:
        _expire_if_needed(item, now)
    db.commit()
    return items


def decide(
    db: Session,
    principal: Principal,
    approval_id: int,
    *,
    approve: bool,
    note: str = "",
) -> ApprovalRequest:
    item = _request(db, principal, approval_id)
    now = _now()
    _expire_if_needed(item, now)
    if item.status != "pending":
        db.commit()
        raise AppError("CONFLICT_APPROVAL", "审批请求已处理", status_code=409)
    if item.requested_by == principal.user_id:
        raise AppError(
            "CONFLICT_APPROVAL_SELF",
            "不能审批自己提交的请求",
            status_code=409,
        )
    item.status = "approved" if approve else "rejected"
    item.decided_by = principal.user_id
    item.decided_at = now
    item.decision_note = str(note or "").strip()[:512] or None
    db.commit()
    db.refresh(item)
    return item


def cancel(
    db: Session, principal: Principal, approval_id: int
) -> ApprovalRequest:
    item = _request(db, principal, approval_id)
    if item.requested_by != principal.user_id:
        raise AppError("PERM_DENIED", "只能取消自己的请求", status_code=403)
    _expire_if_needed(item, _now())
    if item.status not in {"pending", "approved"}:
        db.commit()
        raise AppError("CONFLICT_APPROVAL", "审批请求已处理", status_code=409)
    item.status = "cancelled"
    db.commit()
    db.refresh(item)
    return item


def validate_for_write(
    db: Session,
    principal: Principal,
    approval_id: int,
    *,
    instance_id: int,
    tag_id: int,
    value,
    confirm: bool,
) -> ApprovalRequest:
    item = _request(db, principal, approval_id)
    now = _now()
    _expire_if_needed(item, now)
    if item.status != "approved":
        db.commit()
        raise AppError(
            "CONFLICT_APPROVAL_STATE",
            "审批请求未通过或已使用",
            status_code=409,
            details={"status": item.status},
        )
    payload = item.payload or {}
    if (
        item.kind != "write"
        or payload.get("instance_id") != instance_id
        or payload.get("tag_id") != tag_id
        or payload.get("value") != value
        or bool(payload.get("confirm", False)) != bool(confirm)
    ):
        raise AppError(
            "CONFLICT_APPROVAL_MISMATCH",
            "审批请求与本次操作不一致",
            status_code=409,
        )
    return item


def validate_for_command_for_user(
    db: Session,
    tenant_id: int,
    user_id: int | None,
    approval_id: int,
    *,
    device_id: int,
    service: str,
    params: dict,
) -> ApprovalRequest:
    item = db.get(ApprovalRequest, approval_id)
    if item is None or item.tenant_id != tenant_id:
        raise _not_found()
    now = _now()
    _expire_if_needed(item, now)
    if item.status != "approved":
        db.commit()
        raise AppError(
            "CONFLICT_APPROVAL_STATE",
            "审批请求未通过或已使用",
            status_code=409,
            details={"status": item.status},
        )
    payload = item.payload or {}
    if (
        item.kind != "command"
        or payload.get("device_id") != device_id
        or payload.get("service") != service
        or payload.get("params") != params
    ):
        raise AppError(
            "CONFLICT_APPROVAL_MISMATCH",
            "审批请求与本次操作不一致",
            status_code=409,
        )
    return item


def validate_for_command(
    db: Session,
    principal: Principal,
    approval_id: int,
    *,
    device_id: int,
    service: str,
    params: dict,
) -> ApprovalRequest:
    return validate_for_command_for_user(
        db,
        principal.tenant_id,
        principal.user_id,
        approval_id,
        device_id=device_id,
        service=service,
        params=params,
    )


def validate_for_deploy(
    db: Session,
    principal: Principal,
    approval_id: int,
    *,
    instance_id: int,
    action: str,
    revision: int | None,
) -> ApprovalRequest:
    item = _request(db, principal, approval_id)
    now = _now()
    _expire_if_needed(item, now)
    if item.status != "approved":
        db.commit()
        raise AppError(
            "CONFLICT_APPROVAL_STATE",
            "审批请求未通过或已使用",
            status_code=409,
            details={"status": item.status},
        )
    payload = item.payload or {}
    if (
        item.kind != "deploy"
        or payload.get("instance_id") != instance_id
        or payload.get("action") != action
        or payload.get("revision") != revision
    ):
        raise AppError(
            "CONFLICT_APPROVAL_MISMATCH",
            "审批请求与本次操作不一致",
            status_code=409,
        )
    return item


def mark_executed(
    db: Session,
    approval_id: int,
    result: dict,
) -> ApprovalRequest:
    item = db.get(ApprovalRequest, approval_id)
    if item is None:
        raise _not_found()
    item.status = "executed"
    item.executed_at = _now()
    item.result = result
    db.commit()
    db.refresh(item)
    return item


def expire_due(db: Session, now: datetime | None = None) -> int:
    now = now or _now()
    query_now = (
        now.replace(tzinfo=None)
        if db.get_bind().dialect.name == "sqlite"
        else now
    )
    items = db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.status.in_({"pending", "approved"}),
            ApprovalRequest.expires_at <= query_now,
        )
    ).all()
    for item in items:
        item.status = "expired"
    db.commit()
    return len(items)


def execute(
    db: Session,
    principal: Principal,
    approval_id: int,
):
    item = db.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.tenant_id == principal.tenant_id,
        )
        .with_for_update()
    )
    if item is None:
        raise _not_found()
    now = _now()
    _expire_if_needed(item, now)
    if item.status != "approved":
        db.commit()
        raise AppError(
            "CONFLICT_APPROVAL_STATE",
            "审批请求未通过或已使用",
            status_code=409,
            details={"status": item.status},
        )
    payload = item.payload or {}
    if item.kind == "write":
        from induhub.modules.driver.schemas import WriteIn
        from induhub.modules.driver.write_service import create_write

        write = create_write(
            db,
            principal,
            int(payload["instance_id"]),
            WriteIn(
                tag_id=int(payload["tag_id"]),
                value=payload.get("value"),
                confirm=bool(payload.get("confirm", False)),
                approval_id=item.id,
            ),
        )
        return mark_executed(db, item.id, {"write_id": write.write_id})

    if item.kind == "deploy":
        from induhub.modules.driver import acquisition

        if payload.get("action") == "rollback":
            result = acquisition.rollback_deploy(
                db,
                principal,
                int(payload["instance_id"]),
                payload.get("revision"),
                approval_id=item.id,
            )
        else:
            result = acquisition.deploy(
                db,
                principal,
                int(payload["instance_id"]),
                approval_id=item.id,
            )
        return mark_executed(
            db, item.id, {"deployed_revision": result.deploy_revision}
        )

    from induhub.modules.command import service as command_service

    device = db.get(Device, int(payload["device_id"]))
    if device is None:
        raise _not_found()
    command = command_service.create_command(
        db,
        device,
        str(payload["service"]),
        payload.get("params") or {},
        requested_by=principal.user_id,
        approval_id=item.id,
    )
    return mark_executed(db, item.id, {"command_id": command.command_id})
