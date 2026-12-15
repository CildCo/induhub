"""Collector configuration and external collector endpoints (P4)."""



from __future__ import annotations

import asyncio
import json
import secrets as pysecrets
import socket
import time

from fastapi import APIRouter, Depends, Header
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.db import SessionLocal, get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.driver import (
    acquisition,
    builtin_drivers,
    interlocks,
    node_packages,
    pcap,
    service,
    write_service,
)
from induhub.modules.driver.models import (
    Driver,
    DriverHealth,
    DriverInstance,
    DriverLog,
    DriverTag,
    DriverTagInterlock,
)
from induhub.modules.driver.schemas import (
    CollectorIn,
    CollectorOut,
    CollectorSecretOut,
    CustomFlowIn,
    DeployPreviewOut,
    DiscoverIn,
    DiscoverOut,
    HealthOut,
    InterlockIn,
    InterlockOut,
    InterlockUpdate,
    LogRetentionIn,
    TagBulkDeleteIn,
    TagBulkIn,
    TagImportIn,
    TagIn,
    TagOut,
    TagUpdate,
    TraceEventOut,
    TraceOut,
    TraceToggleIn,
    WriteIn,
    WriteOut,
)
from induhub.modules.tenant.models import Tenant

tag_router = APIRouter(prefix="/driver-instances", tags=["collector"])
catalog_router = APIRouter(prefix="/collector-catalog", tags=["collector"])
internal_router = APIRouter(prefix="/internal", tags=["internal"])
collector_router = APIRouter(prefix="/collectors", tags=["collector"])
collector_ingest_router = APIRouter(prefix="/collector-ingest", tags=["collector"])


@catalog_router.get("")
def driver_catalog(
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
):
    return {"items": builtin_drivers.BUILTINS}


@catalog_router.post("/ensure")
def ensure_driver_catalog(
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    drivers = builtin_drivers.ensure_builtins(db, principal.tenant_id)
    return {
        "items": [
            {
                "id": driver.id,
                "code": driver.code,
                "name": driver.name,
                "version": driver.version,
                "protocol": driver.protocol,
                "manifest": driver.manifest,
            }
            for driver in drivers
        ]
    }


@tag_router.get("/{instance_id}/tags")
def list_tags(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    items = acquisition.list_tags(db, principal, instance_id)
    return {"items": [TagOut.model_validate(item).model_dump() for item in items]}


@tag_router.post("/{instance_id}/tags", status_code=201)
def create_tag(
    instance_id: int,
    payload: TagIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    tag = acquisition.create_tag(db, principal, instance_id, payload)
    return TagOut.model_validate(tag)


@tag_router.put("/{instance_id}/tags/{tag_id}")
def update_tag(
    instance_id: int,
    tag_id: int,
    payload: TagUpdate,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    tag = acquisition.update_tag(db, principal, instance_id, tag_id, payload)
    return TagOut.model_validate(tag)


@tag_router.delete("/{instance_id}/tags/{tag_id}", status_code=204)
def delete_tag(
    instance_id: int,
    tag_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    acquisition.delete_tag(db, principal, instance_id, tag_id)


@tag_router.post("/{instance_id}/tags/bulk")
def bulk_update_tags(
    instance_id: int,
    payload: TagBulkIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return {"updated": acquisition.bulk_update(db, principal, instance_id, payload)}


@tag_router.post("/{instance_id}/tags/bulk-delete")
def bulk_delete_tags(
    instance_id: int,
    payload: TagBulkDeleteIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return {
        "deleted": acquisition.bulk_delete_tags(
            db, principal, instance_id, payload.ids
        )
    }


@tag_router.post("/{instance_id}/tags/import")
def import_tags(
    instance_id: int,
    payload: TagImportIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    rows = payload.rows
    if payload.csv is not None:
        from induhub.core.csv_import import read_csv_rows

        rows = read_csv_rows(payload.csv, payload.mapping, max_rows=5000)
    return acquisition.import_tags(db, principal, instance_id, rows)


def _interlock_tag(
    db: Session,
    principal: Principal,
    instance_id: int,
    tag_id: int,
) -> tuple[DriverInstance, DriverTag]:
    instance = service.get_instance(db, instance_id, principal)
    tag = db.scalar(
        select(DriverTag).where(
            DriverTag.id == tag_id,
            DriverTag.driver_instance_id == instance.id,
        )
    )
    if tag is None:
        raise AppError("NOT_FOUND_DRIVER_TAG", "标签不存在", status_code=404)
    return instance, tag


def _interlock_or_error(
    db: Session, tag: DriverTag, interlock_id: int
) -> DriverTagInterlock:
    item = db.get(DriverTagInterlock, interlock_id)
    if item is None or item.tag_id != tag.id:
        raise AppError("NOT_FOUND_INTERLOCK", "联锁不存在", status_code=404)
    return item


@tag_router.get(
    "/{instance_id}/tags/{tag_id}/interlocks",
    response_model=list[InterlockOut],
)
def list_tag_interlocks(
    instance_id: int,
    tag_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    _, tag = _interlock_tag(db, principal, instance_id, tag_id)
    return interlocks.list_for_tag(db, tag)


@tag_router.post(
    "/{instance_id}/tags/{tag_id}/interlocks",
    status_code=201,
    response_model=InterlockOut,
)
def create_tag_interlock(
    instance_id: int,
    tag_id: int,
    payload: InterlockIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance, tag = _interlock_tag(db, principal, instance_id, tag_id)
    return interlocks.create(
        db,
        instance,
        tag,
        source_point_code=payload.source_point_code,
        operator=payload.operator,
        threshold=payload.threshold,
        action=payload.action,
        message=payload.message,
        enabled=payload.enabled,
        source_device_code=payload.source_device_code,
    )


@tag_router.put(
    "/{instance_id}/tags/{tag_id}/interlocks/{interlock_id}",
    response_model=InterlockOut,
)
def update_tag_interlock(
    instance_id: int,
    tag_id: int,
    interlock_id: int,
    payload: InterlockUpdate,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    _, tag = _interlock_tag(db, principal, instance_id, tag_id)
    item = _interlock_or_error(db, tag, interlock_id)
    return interlocks.update(
        db, item, **payload.model_dump(exclude_unset=True)
    )


@tag_router.delete(
    "/{instance_id}/tags/{tag_id}/interlocks/{interlock_id}",
    status_code=204,
)
def delete_tag_interlock(
    instance_id: int,
    tag_id: int,
    interlock_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    _, tag = _interlock_tag(db, principal, instance_id, tag_id)
    item = _interlock_or_error(db, tag, interlock_id)
    interlocks.delete(db, item)


@tag_router.get("/{instance_id}/custom-flow")
def get_custom_flow(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return {
        "flow": acquisition.custom_flow_for(db, principal, instance_id) or []
    }


@tag_router.put("/{instance_id}/custom-flow")
def put_custom_flow(
    instance_id: int,
    payload: CustomFlowIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return {
        "flow": acquisition.save_custom_flow(
            db, principal, instance_id, payload.flow
        )
    }


@tag_router.post("/{instance_id}/custom-flow/template")
def post_custom_flow_template(
    instance_id: int,
    interval: int = 5,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return {
        "flow": acquisition.build_custom_template(
            db, principal, instance_id, max(1, min(3600, interval))
        )
    }


@tag_router.post("/{instance_id}/deploy")
def deploy_instance(
    instance_id: int,
    payload: dict | None = None,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    approval_id = (payload or {}).get("approval_id")
    return acquisition.deploy(
        db, principal, instance_id, approval_id=approval_id
    )


@tag_router.post("/{instance_id}/deploy/preview")
def preview_instance(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
) -> DeployPreviewOut:
    return acquisition.preview_deploy(db, principal, instance_id)


@tag_router.get("/{instance_id}/deploy/diff")
def deploy_diff_instance(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return acquisition.deploy_diff(db, principal, instance_id)


@tag_router.get("/{instance_id}/deploy/history")
def deploy_history_instance(
    instance_id: int,
    limit: int = 50,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return {"items": acquisition.deploy_history(db, principal, instance_id, limit)}


@tag_router.post("/{instance_id}/deploy/rollback")
def rollback_instance(
    instance_id: int,
    payload: dict,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    revision = payload.get("revision")
    return acquisition.rollback_deploy(
        db,
        principal,
        instance_id,
        int(revision) if revision is not None else None,
        approval_id=payload.get("approval_id"),
    )


@tag_router.get("/{instance_id}/writes")
def list_instance_writes(
    instance_id: int,
    limit: int = 50,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            WriteOut.model_validate(row).model_dump()
            for row in write_service.list_writes(
                db, principal, instance_id, limit
            )
        ]
    }


@tag_router.post("/{instance_id}/writes", status_code=201)
def create_instance_write(
    instance_id: int,
    payload: WriteIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    row = write_service.create_write(db, principal, instance_id, payload)
    return WriteOut.model_validate(row)


@tag_router.post("/{instance_id}/writes/{write_id}/cancel")
def cancel_instance_write(
    instance_id: int,
    write_id: str,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    row = write_service.cancel_write(db, principal, instance_id, write_id)
    return WriteOut.model_validate(row)


@tag_router.put("/{instance_id}/deploy-approval")
def set_deploy_approval(
    instance_id: int,
    payload: dict,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance = service.get_instance(db, instance_id, principal)
    instance.requires_deploy_approval = bool(payload.get("enabled"))
    db.commit()
    return {"enabled": instance.requires_deploy_approval}


@tag_router.put("/{instance_id}/write-lock")
def set_instance_write_lock(
    instance_id: int,
    payload: dict,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance = acquisition.set_write_lock(
        db, principal, instance_id, bool(payload.get("enabled"))
    )
    return {"write_locked": instance.write_locked}


@tag_router.post("/{instance_id}/discover")
def discover_instance(
    instance_id: int,
    payload: DiscoverIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
) -> DiscoverOut:
    return acquisition.discover(
        db,
        principal,
        instance_id,
        start=payload.start,
        count=payload.count,
        area=payload.area,
        unit_id=payload.unit_id,
        node_id=payload.node_id,
        depth=payload.depth,
        db_number=payload.db_number,
    )


@tag_router.post("/{instance_id}/test")
def test_instance(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return acquisition.test_connection(db, principal, instance_id)


@tag_router.get("/{instance_id}/diagnostics")
def instance_diagnostics(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    data = acquisition.diagnostics(db, principal, instance_id)
    health = data.get("health")
    if isinstance(health, DriverHealth):
        data["health"] = HealthOut.model_validate(health).model_dump()
    return data


@tag_router.get("/{instance_id}/logs/stream")
def stream_instance_logs(
    instance_id: int,
    after_id: int = 0,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    instance = service.get_instance(db, instance_id, principal)
    target_id = instance.id

    async def events():
        cursor = max(0, int(after_id))
        last_ping = 0.0
        while True:
            with SessionLocal() as session:
                rows = session.scalars(
                    select(DriverLog)
                    .where(
                        DriverLog.driver_instance_id == target_id,
                        DriverLog.id > cursor,
                    )
                    .order_by(DriverLog.id)
                    .limit(100)
                ).all()
                payloads = [
                    {
                        "id": row.id,
                        "level": row.level,
                        "message": row.message,
                        "created_at": row.created_at.isoformat(),
                    }
                    for row in rows
                ]
            for item in payloads:
                cursor = item["id"]
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
            if payloads:
                continue
            now = time.monotonic()
            if now - last_ping >= 15:
                last_ping = now
                yield ": keepalive\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@tag_router.put("/{instance_id}/log-retention")
def set_instance_log_retention(
    instance_id: int,
    payload: LogRetentionIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance = acquisition.set_log_retention(
        db, principal, instance_id, payload.rows, payload.days
    )
    return {
        "rows": instance.log_retention_rows,
        "days": instance.log_retention_days,
    }


@tag_router.put("/{instance_id}/trace")
def set_instance_trace(
    instance_id: int,
    payload: TraceToggleIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    from induhub.modules.driver import trace

    instance = trace.set_enabled(db, principal, instance_id, payload.enabled)
    return {"enabled": bool(instance.trace_enabled)}


@tag_router.get("/{instance_id}/trace/export.pcap")
def export_instance_trace_pcap(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    from induhub.modules.driver import trace

    instance = service.get_instance(db, instance_id, principal)
    driver = db.get(Driver, instance.driver_id)
    if driver is None or driver.protocol.lower() != "modbus-tcp":
        raise AppError(
            "DRIVER_PCAP_UNSUPPORTED",
            "仅 Modbus TCP 保存完整线缆帧, 可导出 pcap",
            status_code=422,
        )
    config = instance.config or {}
    host = str(config.get("host") or "").strip()
    if not host:
        raise AppError("VALID_COLLECTOR", "Modbus 数据源缺少 host", status_code=422)
    try:
        remote_ip = socket.gethostbyname(host)
    except OSError:
        remote_ip = "192.0.2.20"
    events = trace.list_events(
        db, principal, instance.id, limit=200, kind="raw"
    )["items"]
    content = pcap.build_pcap(
        events,
        local_ip="192.0.2.10",
        local_port=40000,
        remote_ip=remote_ip,
        remote_port=int(config.get("port") or 502),
    )
    return Response(
        content=content,
        media_type="application/vnd.tcpdump.pcap",
        headers={
            "Content-Disposition": f'attachment; filename="trace-{instance.id}.pcap"'
        },
    )


@tag_router.get("/{instance_id}/trace")
def read_instance_trace(
    instance_id: int,
    limit: int = 100,
    direction: str | None = None,
    kind: str | None = None,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
) -> TraceOut:
    from induhub.modules.driver import trace

    data = trace.list_events(
        db,
        principal,
        instance_id,
        limit=limit,
        direction=direction,
        kind=kind,
    )
    return TraceOut(
        enabled=data["enabled"],
        retention_minutes=data["retention_minutes"],
        items=[TraceEventOut.model_validate(item) for item in data["items"]],
    )


@tag_router.delete("/{instance_id}/trace", status_code=204)
def clear_instance_trace(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    from induhub.modules.driver import trace

    trace.clear(db, principal, instance_id)


def _authorize_collector(
    db: Session,
    token: str | None,
    instance_id: int | None,
    allow_global: bool = True,
) -> bool:
    if not token:
        return False
    if allow_global and pysecrets.compare_digest(token, settings.collector_token):
        return True
    if instance_id is None:
        return False
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        return False
    expected = service.collector_token_for(instance)
    return bool(expected) and pysecrets.compare_digest(token, expected)


@internal_router.get("/collector-config")
def collector_runtime_config(
    instance_id: int,
    x_collector_token: str | None = Header(default=None),
    x_collector_owner: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not _authorize_collector(
        db,
        x_collector_token,
        instance_id,
        allow_global=not settings.collector_require_instance_token,
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    owner = (x_collector_owner or "").strip()[:64] or None
    return acquisition.runtime_config(db, instance_id, owner=owner)


@internal_router.get("/collector-instances")
def collector_instances(
    x_collector_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Active Python-runtime instances for the bundle collector.

    The supervisor refreshes this list so an instance created and deployed in
    the console starts collecting without a Helm value change.
    """
    if not x_collector_token or not pysecrets.compare_digest(
        x_collector_token, settings.collector_token
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    ids = db.scalars(
        select(DriverInstance.id)
        .where(
            DriverInstance.status == "running",
            DriverInstance.runtime == "python",
        )
        .order_by(DriverInstance.id)
    ).all()
    return {"items": [int(item) for item in ids]}


@internal_router.get("/collector-credential")
def collector_credential(
    instance_id: int,
    x_collector_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not x_collector_token or not pysecrets.compare_digest(
        x_collector_token, settings.collector_token
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    token = service.collector_token_for(instance)
    if not token:
        raise AppError(
            "COLLECTOR_CREDENTIAL_MISSING",
            "采集器尚未签发实例凭据",
            status_code=409,
        )
    return {"token": token}


@internal_router.get("/custom-driver-config")
def custom_driver_config(
    instance_id: int,
    x_collector_token: str | None = Header(default=None),
    x_collector_owner: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not _authorize_collector(
        db, x_collector_token, instance_id, allow_global=True
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    driver = db.get(Driver, instance.driver_id)
    if driver is None or driver.protocol.lower() != "custom":
        raise AppError(
            "DRIVER_RUNTIME_MISMATCH",
            "该实例不是自定义驱动",
            status_code=409,
        )
    owner = (x_collector_owner or "").strip()[:64] or None
    if owner:
        instance = acquisition.claim_lease(db, instance.id, owner)
    tags = db.scalars(
        select(DriverTag)
        .where(DriverTag.driver_instance_id == instance.id)
        .order_by(DriverTag.id)
    ).all()
    return {
        "instance": {
            "id": instance.id,
            "tenant_id": instance.tenant_id,
            "name": instance.name,
            "device_code": instance.device_code,
            "protocol": driver.protocol if driver is not None else "",
            "config": instance.config or {},
        },
        "tags": [
            {
                "id": tag.id,
                "name": tag.name,
                "address": tag.address,
                "data_type": tag.data_type,
                "cycle_ms": tag.cycle_ms,
                "acquisition_mode": tag.acquisition_mode,
                "access": tag.access,
                "point_code": tag.point_code,
                "scale": tag.scale,
                "offset": tag.offset,
                "byte_order": tag.byte_order,
                "word_order": tag.word_order,
                "bit": tag.bit,
                "deadband": tag.deadband,
                "timestamp_source": tag.timestamp_source,
                "write_min": tag.write_min,
                "write_max": tag.write_max,
                "write_values": tag.write_values,
                "write_confirm": tag.write_confirm,
                "enabled": tag.enabled,
            }
            for tag in tags
        ],
        "lease": {
            "owner": instance.lease_owner,
            "expires_at": instance.lease_expires_at.isoformat()
            if instance.lease_expires_at is not None
            else None,
        },
    }


@internal_router.get("/collector-flows")
def collector_flows(
    instance_id: int | None = None,
    x_collector_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not _authorize_collector(
        db, x_collector_token, instance_id, allow_global=True
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return acquisition.runtime_bundle(db, instance_id=instance_id)


@internal_router.put("/driver-instances/{instance_id}/custom-flow")
def save_editor_custom_flow(
    instance_id: int,
    payload: CustomFlowIn,
    x_collector_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not _authorize_collector(
        db, x_collector_token, instance_id, allow_global=False
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    flow = acquisition.save_custom_flow_from_host(db, instance_id, payload.flow)
    return {"flow": flow, "nodes": len(flow)}


@internal_router.get("/node-packages")
def node_package_manifest(
    instance_id: int,
    x_collector_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not _authorize_collector(
        db, x_collector_token, instance_id, allow_global=False
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return node_packages.internal_manifest(db, instance_id)


@internal_router.get("/node-packages/{package_id}/bundle")
def node_package_bundle(
    instance_id: int,
    package_id: int,
    x_collector_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    if not _authorize_collector(
        db, x_collector_token, instance_id, allow_global=False
    ):
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    data = node_packages.bundle_for_instance(db, instance_id, package_id)
    return Response(
        content=data,
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="node-package-{package_id}.tar.gz"'
        },
    )


@collector_router.get("")
def list_collectors(
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            CollectorOut.model_validate(item).model_dump()
            for item in acquisition.list_collectors(db, principal.tenant_id)
        ]
    }


@collector_router.post("", status_code=201)
def create_collector(
    payload: CollectorIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    collector, secret = acquisition.create_collector(db, principal.tenant_id, payload)
    return CollectorSecretOut(
        collector=CollectorOut.model_validate(collector), secret=secret
    )


@collector_router.post("/{collector_id}/rotate")
def rotate_collector(
    collector_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    collector, secret = acquisition.rotate_collector(
        db, principal.tenant_id, collector_id
    )
    return CollectorSecretOut(
        collector=CollectorOut.model_validate(collector), secret=secret
    )


@collector_router.delete("/{collector_id}", status_code=204)
def delete_collector(
    collector_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    acquisition.delete_collector(db, principal.tenant_id, collector_id)


def _collector_tenant(db: Session, tenant_code: str) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.code == tenant_code))
    if tenant is None or tenant.status != "active":
        raise AppError("AUTH_TENANT_INVALID", "租户不存在或已停用", status_code=403)
    return tenant


@collector_ingest_router.get("/{tenant_code}/{collector_code}/config")
def collector_config(
    tenant_code: str,
    collector_code: str,
    x_collector_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    tenant = _collector_tenant(db, tenant_code)
    acquisition.authenticate_collector(
        db, tenant.id, collector_code, x_collector_secret or ""
    )
    db.commit()
    return acquisition.collector_config(db, tenant.id)


@collector_ingest_router.post("/{tenant_code}/{collector_code}/readings")
def collector_readings(
    tenant_code: str,
    collector_code: str,
    payload: dict,
    x_collector_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    tenant = _collector_tenant(db, tenant_code)
    acquisition.authenticate_collector(
        db, tenant.id, collector_code, x_collector_secret or ""
    )
    result = acquisition.collector_readings(db, tenant.id, payload)
    db.commit()
    return result


@collector_ingest_router.post("/{tenant_code}/{collector_code}/health")
def collector_health(
    tenant_code: str,
    collector_code: str,
    x_collector_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    tenant = _collector_tenant(db, tenant_code)
    acquisition.authenticate_collector(
        db, tenant.id, collector_code, x_collector_secret or ""
    )
    db.commit()
    return {"ok": True}
