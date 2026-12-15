"""Tenant-scoped OTA jobs, target resolution, rollout and device delivery.

A job freezes its target device set at creation: the selector (device ids,
group, tag or all) is resolved once against the tenant and the caller's
principal scope, the canary subset is taken from the sorted ids, and one
``ota_target`` row per device is stored.  Rollout batches are then dispatched
from those rows; a device can only read or report on its own target.

State is derived honestly from device reports.  The platform never marks a
target successful on a device's behalf, and every action or report re-derives
the job status from the target rows.

Concurrency: job actions lock the job row with ``SELECT ... FOR UPDATE`` on
server databases (PostgreSQL); SQLite, which the test suite uses, has no
row-level locks and applies the same statements without one.  Batch dispatch
additionally uses a conditional ``UPDATE ... WHERE status = 'pending'`` so a
double dispatch cannot occur even without a row lock.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import ScopeContext, apply_device_scope, scoped_device
from induhub.modules.device.group_models import DeviceGroup, DeviceGroupMember
from induhub.modules.device.models import Device
from induhub.modules.device.tag_models import DeviceTag
from induhub.modules.ota import package_service
from induhub.modules.ota.job_schemas import (
    DevicePackageOut,
    DeviceStatusIn,
    DeviceStatusOut,
    DeviceTargetOut,
    JobCounts,
    JobCreateIn,
    JobDetailOut,
    JobOut,
    JobPackageOut,
    JobTargetIn,
    JobTargetOut,
    TenantDeviceJobOut,
)
from induhub.modules.ota.models import OtaJob, OtaPackage, OtaTarget

# A rollout may only target devices that are actually able to install it.
ACTIVE_DEVICE_STATUS = "active"

# Device-reported in-flight states.  ``dispatched`` means the platform has
# offered the job; the device has not started yet.
ACTIVE_STATUSES = frozenset({"downloading", "verifying", "applying"})
IN_FLIGHT_STATUSES = ACTIVE_STATUSES | {"dispatched"}

# Job statuses in which a device may still act on a target.
ACTIONABLE_JOB_STATUSES = frozenset({"running", "rollback_requested"})
# Target states that carry work a device can still perform.
ACTIONABLE_TARGET_STATUSES = frozenset(
    {"dispatched", "downloading", "verifying", "applying", "rollback_pending"}
)

# A running job keeps running while any target is still pending or in flight.
RUNNING_BLOCKERS = frozenset(
    {"pending", "dispatched", "downloading", "verifying", "applying"}
)
# A rollback is only complete once every target is terminal and no target is
# still waiting for its rollback.
ROLLBACK_BLOCKERS = RUNNING_BLOCKERS | {"rollback_pending"}
# Cancel stops anything not already terminal, including a pending rollback.
CANCELLABLE_TARGET_STATUSES = ROLLBACK_BLOCKERS

# Transitions a device may report outside a rollback.
DEVICE_TRANSITIONS: dict[str, frozenset[str]] = {
    "dispatched": frozenset({"downloading", "failed"}),
    "downloading": frozenset({"verifying", "failed"}),
    "verifying": frozenset({"applying", "failed"}),
    "applying": frozenset({"success", "failed"}),
    "rollback_pending": frozenset({"rolled_back", "failed"}),
}


def _now() -> datetime:
    return datetime.now(UTC)


def _job_not_found() -> AppError:
    return AppError("NOT_FOUND_OTA_JOB", "OTA 任务不存在", status_code=404)


def _target_not_found() -> AppError:
    return AppError("NOT_FOUND_OTA_TARGET", "OTA 目标不存在", status_code=404)


def _job_conflict(message: str, status: str) -> AppError:
    return AppError(
        "OTA_JOB_STATE", message, status_code=409, details={"status": status}
    )


def _target_conflict(message: str, status: str, requested: str) -> AppError:
    return AppError(
        "OTA_TARGET_STATE",
        message,
        status_code=409,
        details={"status": status, "requested": requested},
    )


def _selector_error(message: str) -> AppError:
    return AppError("OTA_TARGET_SELECTOR", message, status_code=422)


def _empty_target() -> AppError:
    return AppError("OTA_TARGET_EMPTY", "目标设备为空", status_code=422)


def _permission_denied() -> AppError:
    return AppError("PERM_DENIED", "没有权限", status_code=403)


# ---------------------------------------------------------------------------
# Scope, locking and job lookup
# ---------------------------------------------------------------------------


def _scope(principal: Principal) -> ScopeContext:
    return principal.scope or ScopeContext(tenant_id=principal.tenant_id)


def _base_device_query(db: Session, principal: Principal):
    return apply_device_scope(db.query(Device), _scope(principal)).filter(
        Device.lifecycle_status == ACTIVE_DEVICE_STATUS
    )


def _scoped_device_id_query(db: Session, principal: Principal):
    return apply_device_scope(db.query(Device.id), _scope(principal))


def _job_target_device_ids(db: Session, job_id: int) -> set[int]:
    return set(
        db.scalars(
            select(OtaTarget.device_id).where(OtaTarget.job_id == job_id)
        ).all()
    )


def _ensure_job_scope(db: Session, principal: Principal, job: OtaJob) -> None:
    """Reject a job when any of its target devices is outside the caller's scope.

    Creation is already scope-filtered; this guard keeps reads and actions
    honest if the caller's scope changed after the job was created.
    """
    target_ids = _job_target_device_ids(db, job.id)
    if not target_ids:
        return
    visible = set(
        db.scalars(
            _scoped_device_id_query(db, principal)
            .filter(Device.id.in_(target_ids))
            .statement
        ).all()
    )
    if visible != target_ids:
        raise _permission_denied()


def _lock_statement(db: Session, statement):
    """Apply ``FOR UPDATE`` on databases that support row locks.

    SQLite has no row-level locks; the test suite runs there and the
    conditional dispatch update still prevents double dispatch.
    """
    if db.get_bind().dialect.name != "sqlite":
        return statement.with_for_update()
    return statement


def _job_or_error(
    db: Session, principal: Principal, job_id: int, *, lock: bool = False
) -> OtaJob:
    statement = select(OtaJob).where(
        OtaJob.id == job_id,
        OtaJob.tenant_id == principal.tenant_id,
    )
    if lock:
        statement = _lock_statement(db, statement)
    job = db.scalar(statement)
    if job is None:
        raise _job_not_found()
    _ensure_job_scope(db, principal, job)
    return job


def _lock_job(db: Session, tenant_id: int, job_id: int) -> OtaJob:
    """Load and lock a job for a device report (tenant already resolved)."""
    statement = _lock_statement(
        db,
        select(OtaJob).where(
            OtaJob.id == job_id,
            OtaJob.tenant_id == tenant_id,
        ),
    )
    job = db.scalar(statement)
    if job is None:
        raise _job_not_found()
    return job


# ---------------------------------------------------------------------------
# Target resolution
# ---------------------------------------------------------------------------


def _devices_by_ids(
    db: Session, principal: Principal, device_ids: list[int]
) -> list[Device]:
    """Load requested devices, rejecting missing, foreign or out-of-scope ids.

    Every id must be visible to the caller; a partially visible list is
    rejected rather than silently narrowed.  Missing rows are 404 and
    cross-tenant/out-of-scope rows are 403, matching the device API.
    """
    unique = list(dict.fromkeys(device_ids))
    if any(device_id <= 0 for device_id in unique):
        raise _selector_error("设备 ID 必须为正整数")
    rows = db.scalars(select(Device).where(Device.id.in_(unique))).all()
    by_id = {row.id: row for row in rows}
    scope = _scope(principal)
    resolved: list[Device] = []
    inactive: list[dict] = []
    for device_id in unique:
        device = by_id.get(device_id)
        if device is None:
            raise AppError("NOT_FOUND_DEVICE", "设备不存在", status_code=404)
        if device.tenant_id != principal.tenant_id:
            raise _permission_denied()
        if scoped_device(db, device_id, scope) is None:
            raise _permission_denied()
        if device.lifecycle_status != ACTIVE_DEVICE_STATUS:
            inactive.append(
                {
                    "device_id": device.id,
                    "code": device.code,
                    "status": device.lifecycle_status,
                }
            )
            continue
        resolved.append(device)
    if inactive:
        # Reject the whole request; a partially active target set would be a
        # silent rollout gap.
        raise AppError(
            "OTA_TARGET_DEVICE_INACTIVE",
            "目标设备未激活",
            status_code=422,
            details={"devices": inactive},
        )
    return resolved


def _selector(target: JobTargetIn) -> str:
    """Validate that exactly one selector is present and return its name."""
    selectors: list[str] = []
    if target.device_ids is not None:
        if not target.device_ids:
            raise _selector_error("device_ids 不能为空")
        selectors.append("device_ids")
    if target.group_id is not None:
        selectors.append("group_id")
    if target.tag_key is not None or target.tag_value is not None:
        if not target.tag_key or not target.tag_value:
            raise _selector_error("tag_key 和 tag_value 必须同时提供")
        selectors.append("tag")
    if target.all:
        selectors.append("all")
    if len(selectors) != 1:
        raise _selector_error("必须且只能选择一个目标范围")
    return selectors[0]


def _resolve_targets(
    db: Session, principal: Principal, payload: JobCreateIn
) -> list[Device]:
    target = payload.target
    selector = _selector(target)
    if selector == "device_ids":
        return _devices_by_ids(db, principal, target.device_ids or [])
    if selector == "group_id":
        group = db.scalar(
            select(DeviceGroup).where(
                DeviceGroup.id == target.group_id,
                DeviceGroup.tenant_id == principal.tenant_id,
            )
        )
        if group is None:
            raise AppError(
                "NOT_FOUND_DEVICE_GROUP", "设备分组不存在", status_code=404
            )
        query = (
            _base_device_query(db, principal)
            .join(DeviceGroupMember, DeviceGroupMember.device_id == Device.id)
            .filter(
                DeviceGroupMember.group_id == group.id,
                DeviceGroupMember.tenant_id == principal.tenant_id,
            )
        )
        return list(query.order_by(Device.id).all())
    if selector == "tag":
        query = (
            _base_device_query(db, principal)
            .join(DeviceTag, DeviceTag.device_id == Device.id)
            .filter(
                DeviceTag.tenant_id == principal.tenant_id,
                DeviceTag.key == target.tag_key,
                DeviceTag.value == target.tag_value,
            )
        )
        return list(query.order_by(Device.id).all())
    return list(_base_device_query(db, principal).order_by(Device.id).all())


def _canary_ids(device_ids: list[int], rollout_percent: int) -> list[int]:
    """Take a deterministic canary subset from sorted device ids."""
    ordered = sorted(set(device_ids))
    if rollout_percent >= 100:
        return ordered
    count = max(1, (len(ordered) * rollout_percent + 99) // 100)
    return ordered[:count]


# ---------------------------------------------------------------------------
# Job views
# ---------------------------------------------------------------------------


def _targets_for_job(db: Session, job_id: int) -> list[OtaTarget]:
    return list(
        db.scalars(
            select(OtaTarget)
            .where(OtaTarget.job_id == job_id)
            .order_by(OtaTarget.device_id)
        ).all()
    )


def _counts(targets: list[OtaTarget]) -> JobCounts:
    values = {name: 0 for name in JobCounts.model_fields}
    values["total"] = len(targets)
    for target in targets:
        if target.status in ACTIVE_STATUSES:
            values["active"] += 1
        elif target.status in values and target.status != "total":
            values[target.status] += 1
    return JobCounts(**values)


def _package_out(package: OtaPackage) -> JobPackageOut:
    return JobPackageOut.model_validate(package)


def _job_out(db: Session, job: OtaJob) -> JobOut:
    package = db.get(OtaPackage, job.package_id)
    targets = _targets_for_job(db, job.id)
    return JobOut(
        id=job.id,
        name=job.name,
        status=job.status,
        package=_package_out(package) if package is not None else None,
        rollout_percent=job.rollout_percent,
        batch_size=job.batch_size,
        batch_index=job.batch_index,
        counts=_counts(targets),
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def _job_detail_out(db: Session, job: OtaJob) -> JobDetailOut:
    base = _job_out(db, job)
    targets = _targets_for_job(db, job.id)
    device_ids = [target.device_id for target in targets]
    devices = {
        device.id: device
        for device in db.scalars(
            select(Device).where(Device.id.in_(device_ids))
        ).all()
    }
    target_outs: list[JobTargetOut] = []
    for target in targets:
        device = devices.get(target.device_id)
        target_outs.append(
            JobTargetOut(
                device_id=target.device_id,
                device_code=device.code if device is not None else "",
                device_name=device.name if device is not None else "",
                status=target.status,
                progress=target.progress,
                error=target.error,
                updated_at=target.updated_at,
                reported_at=target.reported_at,
            )
        )
    return JobDetailOut(**base.model_dump(), targets=target_outs)


# ---------------------------------------------------------------------------
# Job actions
# ---------------------------------------------------------------------------


def create_job(
    db: Session,
    principal: Principal,
    payload: JobCreateIn,
    created_by: int | None = None,
) -> JobOut:
    """Resolve the target set once and create a pending job."""
    package = package_service.get_package(
        db, principal.tenant_id, payload.package_id
    )
    if package.status != "ready":
        raise AppError(
            "OTA_PACKAGE_NOT_READY",
            "OTA 包尚未就绪",
            status_code=409,
            details={"status": package.status},
        )

    devices = _resolve_targets(db, principal, payload)
    if not devices:
        raise _empty_target()
    # ``_canary_ids`` dedupes ids as well as sorting them.
    device_ids = _canary_ids(
        [device.id for device in devices], payload.rollout_percent
    )

    name = (
        payload.name or f"{package.name} {package.version}"
    ).strip()[:128]
    job = OtaJob(
        tenant_id=principal.tenant_id,
        package_id=package.id,
        name=name,
        status="pending",
        rollout_percent=payload.rollout_percent,
        batch_size=payload.batch_size,
        batch_index=0,
        created_by=created_by,
    )
    db.add(job)
    db.flush()
    for device_id in device_ids:
        db.add(
            OtaTarget(
                tenant_id=principal.tenant_id,
                job_id=job.id,
                device_id=device_id,
                status="pending",
                progress=0,
            )
        )
    db.commit()
    return _job_out(db, job)


def list_jobs(
    db: Session, principal: Principal, limit: int = 200, offset: int = 0
) -> tuple[list[JobOut], int]:
    """List tenant jobs, hiding any job with an out-of-scope target device."""
    visible_devices = _scoped_device_id_query(db, principal).statement
    hidden_job_ids = select(OtaTarget.job_id).where(
        OtaTarget.device_id.not_in(visible_devices)
    )
    conditions = (
        OtaJob.tenant_id == principal.tenant_id,
        OtaJob.id.not_in(hidden_job_ids),
    )
    total = (
        db.scalar(
            select(func.count()).select_from(OtaJob).where(*conditions)
        )
        or 0
    )
    jobs = db.scalars(
        select(OtaJob)
        .where(*conditions)
        .order_by(OtaJob.created_at.desc(), OtaJob.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [_job_out(db, job) for job in jobs], total


def get_job_detail(
    db: Session, principal: Principal, job_id: int
) -> JobDetailOut:
    return _job_detail_out(db, _job_or_error(db, principal, job_id))


def _dispatch_next_batch(db: Session, job: OtaJob) -> int:
    """Mark the next ``batch_size`` pending targets dispatched.

    The update is conditional on ``status == 'pending'`` so two concurrent
    advances cannot dispatch the same row twice; the batch counter only moves
    when the update actually changed rows.  A batch size of zero means the
    whole remaining set is one batch.
    """
    pending_ids = list(
        db.scalars(
            select(OtaTarget.device_id)
            .where(
                OtaTarget.job_id == job.id,
                OtaTarget.status == "pending",
            )
            .order_by(OtaTarget.device_id)
        ).all()
    )
    if not pending_ids:
        return 0
    count = (
        len(pending_ids)
        if job.batch_size == 0
        else min(job.batch_size, len(pending_ids))
    )
    batch = pending_ids[:count]
    result = db.execute(
        update(OtaTarget)
        .where(
            OtaTarget.job_id == job.id,
            OtaTarget.device_id.in_(batch),
            OtaTarget.status == "pending",
        )
        .values(status="dispatched")
        .execution_options(synchronize_session="evaluate")
    )
    dispatched = result.rowcount if (result.rowcount or 0) > 0 else 0
    if dispatched:
        job.batch_index += 1
    return dispatched


def _finalize_job(job: OtaJob, targets: list[OtaTarget]) -> None:
    """Finish a running job: completed only when every target succeeded."""
    if all(target.status == "success" for target in targets):
        job.status = "completed"
    else:
        job.status = "failed"
    job.finished_at = _now()


def _aggregate_job(job: OtaJob, targets: list[OtaTarget]) -> None:
    """Derive the job status from its target rows.

    A job stays running while any target is pending or in flight.  Once all
    targets are terminal it is completed only if every one succeeded and
    failed otherwise.  A rollback job becomes rolled_back once no target is
    pending, in flight or waiting for its rollback, and none is still marked
    successful.
    """
    if job.status == "rollback_requested":
        if any(
            target.status in ROLLBACK_BLOCKERS or target.status == "success"
            for target in targets
        ):
            return
        if any(target.status == "failed" for target in targets):
            job.status = "rollback_failed"
        else:
            job.status = "rolled_back"
        job.finished_at = _now()
        return

    if job.status != "running":
        return
    if any(target.status in RUNNING_BLOCKERS for target in targets):
        return
    if all(target.status == "success" for target in targets):
        job.status = "completed"
        job.finished_at = _now()
    elif any(target.status == "failed" for target in targets):
        job.status = "failed"
        job.finished_at = _now()


def start_job(db: Session, principal: Principal, job_id: int) -> JobOut:
    job = _job_or_error(db, principal, job_id, lock=True)
    if job.status != "pending":
        raise _job_conflict("任务状态不允许启动", job.status)
    job.status = "running"
    job.started_at = _now()
    job.batch_index = 0
    _dispatch_next_batch(db, job)
    db.commit()
    return _job_out(db, job)


def advance_job(db: Session, principal: Principal, job_id: int) -> JobOut:
    job = _job_or_error(db, principal, job_id, lock=True)
    if job.status != "running":
        raise _job_conflict("任务状态不允许推进", job.status)
    targets = _targets_for_job(db, job.id)
    if any(target.status in IN_FLIGHT_STATUSES for target in targets):
        raise _job_conflict("当前批次尚未完成", job.status)
    if any(target.status == "pending" for target in targets):
        _dispatch_next_batch(db, job)
    else:
        _finalize_job(job, targets)
    db.commit()
    return _job_out(db, job)


def cancel_job(db: Session, principal: Principal, job_id: int) -> JobOut:
    job = _job_or_error(db, principal, job_id, lock=True)
    if job.status not in {"pending", "running", "rollback_requested"}:
        raise _job_conflict("任务状态不允许取消", job.status)
    for target in _targets_for_job(db, job.id):
        if target.status in CANCELLABLE_TARGET_STATUSES:
            target.status = "cancelled"
    job.status = "cancelled"
    job.finished_at = _now()
    db.commit()
    return _job_out(db, job)


def rollback_job(db: Session, principal: Principal, job_id: int) -> JobOut:
    job = _job_or_error(db, principal, job_id, lock=True)
    if job.status not in {
        "running",
        "completed",
        "failed",
        "rollback_failed",
    }:
        raise _job_conflict("任务状态不允许回滚", job.status)
    retrying = job.status == "rollback_failed"
    for target in _targets_for_job(db, job.id):
        if target.status == "success" or (
            retrying and target.status == "failed"
        ):
            target.status = "rollback_pending"
        elif target.status in {"pending", "dispatched"}:
            # Nothing was installed on these devices, so there is nothing to
            # roll back; cancel them so the rollback can converge.
            target.status = "cancelled"
        # Active (downloading/verifying/applying) targets keep reporting; a
        # later success is converted to rollback_pending by the status handler.
    job.status = "rollback_requested"
    job.finished_at = None
    _aggregate_job(job, _targets_for_job(db, job.id))
    db.commit()
    return _job_out(db, job)


# ---------------------------------------------------------------------------
# Device delivery
# ---------------------------------------------------------------------------


def list_device_targets(db: Session, device: Device) -> list[DeviceTargetOut]:
    """Return this device's actionable targets with package information.

    Pending, cancelled, terminal and finished-job rows are not actionable and
    are omitted so a device never acts on a rollout that has not started or
    has already finished.
    """
    rows = db.execute(
        select(OtaTarget, OtaJob, OtaPackage)
        .join(OtaJob, OtaJob.id == OtaTarget.job_id)
        .join(OtaPackage, OtaPackage.id == OtaJob.package_id)
        .where(
            OtaTarget.tenant_id == device.tenant_id,
            OtaTarget.device_id == device.id,
            OtaJob.status.in_(ACTIONABLE_JOB_STATUSES),
            OtaTarget.status.in_(ACTIONABLE_TARGET_STATUSES),
        )
        .order_by(OtaJob.created_at.desc(), OtaJob.id.desc(), OtaTarget.id)
    ).all()
    items: list[DeviceTargetOut] = []
    for target, job, package in rows:
        action = (
            "rollback"
            if job.status == "rollback_requested"
            or target.status == "rollback_pending"
            else "install"
        )
        items.append(
            DeviceTargetOut(
                job_id=job.id,
                package=DevicePackageOut(
                    name=package.name,
                    version=package.version,
                    file_name=package.file_name,
                    size_bytes=package.size_bytes,
                    sha256=package.sha256,
                    signature=package.signature,
                ),
                job_status=job.status,
                status=target.status,
                progress=target.progress,
                error=target.error,
                action=action,
            )
        )
    return items


def _not_actionable(job: OtaJob, target: OtaTarget) -> AppError:
    return AppError(
        "OTA_TARGET_NOT_ACTIONABLE",
        "OTA 目标当前不可操作",
        status_code=409,
        details={"job_status": job.status, "status": target.status},
    )


def list_tenant_device_targets(
    db: Session, device: Device, limit: int = 200, offset: int = 0
) -> tuple[list[TenantDeviceJobOut], int]:
    """Return every target row for one device (tenant console view).

    This is a single join, so the device OTA tab does not fan out one job
    detail request per job.
    """
    scope = (
        OtaTarget.tenant_id == device.tenant_id,
        OtaTarget.device_id == device.id,
    )
    total = (
        db.scalar(
            select(func.count()).select_from(OtaTarget).where(*scope)
        )
        or 0
    )
    rows = db.execute(
        select(OtaTarget, OtaJob, OtaPackage)
        .join(OtaJob, OtaJob.id == OtaTarget.job_id)
        .outerjoin(OtaPackage, OtaPackage.id == OtaJob.package_id)
        .where(*scope)
        .order_by(
            OtaJob.created_at.desc(), OtaJob.id.desc(), OtaTarget.id
        )
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        TenantDeviceJobOut(
            job_id=job.id,
            job_name=job.name,
            package=_package_out(package) if package is not None else None,
            job_status=job.status,
            status=target.status,
            progress=target.progress,
            error=target.error,
            updated_at=target.updated_at,
        )
        for target, job, package in rows
    ]
    return items, total


def device_package_for_job(
    db: Session, device: Device, job_id: int
) -> OtaPackage:
    """Return the ready package for an actionable target of this device."""
    target = db.scalar(
        select(OtaTarget).where(
            OtaTarget.tenant_id == device.tenant_id,
            OtaTarget.device_id == device.id,
            OtaTarget.job_id == job_id,
        )
    )
    if target is None:
        raise _target_not_found()
    job = db.scalar(
        select(OtaJob).where(
            OtaJob.id == job_id,
            OtaJob.tenant_id == device.tenant_id,
        )
    )
    if job is None:
        raise _job_not_found()
    if (
        job.status not in ACTIONABLE_JOB_STATUSES
        or target.status not in ACTIONABLE_TARGET_STATUSES
    ):
        raise _not_actionable(job, target)
    package = db.get(OtaPackage, job.package_id)
    if package is None:
        raise AppError(
            "NOT_FOUND_OTA_PACKAGE", "OTA 包不存在", status_code=404
        )
    if package.status != "ready":
        raise AppError(
            "OTA_PACKAGE_NOT_READY",
            "OTA 包尚未就绪",
            status_code=409,
            details={"status": package.status},
        )
    return package


def _report_transition(
    job: OtaJob, previous: str, requested: str
) -> str | None:
    """Return the status to store, or ``None`` when the report is invalid.

    During a rollback a device may abort from any actionable state and report
    ``rolled_back``; a ``success`` reported from an active install is converted
    to ``rollback_pending`` so the platform never records success after a
    rollback was requested.
    """
    if job.status == "rollback_requested":
        if requested == "rolled_back" and previous in ACTIONABLE_TARGET_STATUSES:
            return "rolled_back"
        if requested == "success" and previous in ACTIVE_STATUSES:
            return "rollback_pending"
    if requested in DEVICE_TRANSITIONS.get(previous, frozenset()):
        return requested
    return None


def report_device_status(
    db: Session, device: Device, job_id: int, payload: DeviceStatusIn
) -> DeviceStatusOut:
    """Apply one device report and re-derive the job status."""
    # Lock the job first so a concurrent action cannot interleave; load the
    # target after acquiring it so the transition sees the committed state.
    job = _lock_job(db, device.tenant_id, job_id)
    target = db.scalar(
        select(OtaTarget).where(
            OtaTarget.tenant_id == device.tenant_id,
            OtaTarget.device_id == device.id,
            OtaTarget.job_id == job_id,
        )
    )
    if target is None:
        raise _target_not_found()

    previous = target.status
    new_status = _report_transition(job, previous, payload.status)
    if new_status is None:
        raise _target_conflict(
            "目标状态不允许该上报", previous, payload.status
        )

    target.status = new_status
    if (
        payload.status in {"success", "rolled_back"}
        or new_status in {"success", "rolled_back"}
    ):
        target.progress = 100
    elif payload.progress is not None:
        target.progress = payload.progress
    target.reported_at = _now()
    if payload.status in {"success", "rolled_back"}:
        target.error = None
    elif payload.error is not None:
        target.error = payload.error

    _aggregate_job(job, _targets_for_job(db, job.id))
    db.commit()
    return DeviceStatusOut(
        job_id=job.id, status=target.status, progress=target.progress
    )
