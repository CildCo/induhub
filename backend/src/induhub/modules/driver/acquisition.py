"""Collector configuration, deployment and runtime bundle (P4)."""

# ruff: noqa: RUF001 — Chinese messages use fullwidth punctuation.

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import socket
import struct
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.security import hash_password, verify_password
from induhub.ingest.normalize import normalize_payload
from induhub.modules.device.models import Device
from induhub.modules.driver import custom_flow, provisioner, service
from induhub.modules.driver.flow_builder import (
    BUILDERS,
    normalize_data_type,
    validate_tag,
)
from induhub.modules.driver.models import (
    Collector,
    Driver,
    DriverDeploy,
    DriverHealth,
    DriverInstance,
    DriverLog,
    DriverTag,
)
from induhub.modules.driver.schemas import (
    CollectorIn,
    DeployOut,
    DeployPreviewIssue,
    DeployPreviewOut,
    DiscoverOut,
    DiscoverPointOut,
    TagBulkIn,
    TagIn,
    TagUpdate,
    TestCheckOut,
    TestOut,
)
from induhub.modules.point.models import Point
from induhub.modules.product.models import Product
from induhub.modules.quota import service as quota_service
from induhub.modules.telemetry.service import get_latest, write_readings

PYTHON_RUNTIME_PROTOCOLS = {
    "modbus-tcp",
    "s7",
    "opcua",
    "http",
    "http-pull",
    "mqtt",
    "mqtt-bridge",
    "snmp",
    "ethernet-ip",
    "mitsubishi-modbus",
    "omron-modbus",
    "delta-modbus",
    "bacnet",
    "iec104",
}

COLLECTOR_PRODUCT_CODE = "COLLECTOR"
COLLECTOR_PRODUCT_NAME = "采集设备"


def _bad(message: str, **details) -> AppError:
    return AppError("VALID_COLLECTOR", message, status_code=422, details=details)


def _instance(db: Session, principal: Principal, instance_id: int) -> DriverInstance:
    return service.get_instance(db, instance_id, principal)


def _driver(db: Session, instance: DriverInstance) -> Driver:
    driver = db.get(Driver, instance.driver_id)
    if driver is None:
        raise AppError("NOT_FOUND_DRIVER", "驱动不存在", status_code=404)
    return driver


def _slug(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", value).strip("_")
    if cleaned:
        return cleaned[:64]
    return fallback


def _as_bool(value, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def list_tags(db: Session, principal: Principal, instance_id: int) -> list[DriverTag]:
    instance = _instance(db, principal, instance_id)
    return db.scalars(
        select(DriverTag)
        .where(
            DriverTag.tenant_id == principal.tenant_id,
            DriverTag.driver_instance_id == instance.id,
        )
        .order_by(DriverTag.id)
    ).all()


def _next_point_code(db: Session, device_id: int, tag: DriverTag) -> str:
    if tag.point_code:
        return tag.point_code
    base = _slug(tag.name, f"P{tag.id or 1}")
    code = base
    suffix = 2
    while db.scalar(
        select(Point.id).where(Point.device_id == device_id, Point.code == code)
    ):
        code = f"{base[:58]}_{suffix}"
        suffix += 1
    return code


def _validate(tag: DriverTag, protocol: str) -> None:
    try:
        validate_tag(tag, protocol)
    except ValueError as exc:
        raise _bad(str(exc), tag=tag.name) from exc


def _validate_runtime_capability(
    tag: DriverTag, instance: DriverInstance, protocol: str
) -> None:
    if tag.access != "read" and instance.runtime != "python" and not (
        instance.runtime == "node-red" and protocol == "custom"
    ):
        raise _bad("写入仅支持 Python Collector 或自定义 Node-RED 运行时", tag=tag.name)
    if tag.acquisition_mode == "subscribe":
        if instance.runtime != "python" or protocol not in {"opcua", "mqtt"}:
            raise _bad("订阅采集仅支持 Python OPC UA / MQTT Bridge 运行时", tag=tag.name)
    if (
        tag.write_min is not None
        and tag.write_max is not None
        and tag.write_min > tag.write_max
    ):
        raise _bad("写入下限不能大于上限", tag=tag.name)
    if tag.write_values is not None and not isinstance(tag.write_values, list):
        raise _bad("写入枚举必须是列表", tag=tag.name)


def create_tag(db: Session, principal: Principal, instance_id: int, payload: TagIn) -> DriverTag:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    tag = DriverTag(
        tenant_id=principal.tenant_id,
        driver_instance_id=instance.id,
        name=payload.name,
        comment=payload.comment,
        address=payload.address,
        data_type=normalize_data_type(payload.data_type),
        cycle_ms=payload.cycle_ms,
        acquisition_mode=payload.acquisition_mode,
        access=payload.access,
        point_code=payload.point_code or "",
        scale=payload.scale,
        offset=payload.offset,
        byte_order=payload.byte_order,
        word_order=payload.word_order,
        bit=payload.bit,
        deadband=payload.deadband,
        timestamp_source=payload.timestamp_source,
        write_min=payload.write_min,
        write_max=payload.write_max,
        write_values=payload.write_values,
        write_confirm=payload.write_confirm,
        requires_approval=payload.requires_approval,
        enabled=payload.enabled,
    )
    _validate(tag, driver.protocol.lower())
    _validate_runtime_capability(tag, instance, driver.protocol.lower())
    if not tag.point_code:
        tag.point_code = _slug(tag.name, f"P{int(datetime.now(UTC).timestamp())}")
    exists = db.scalar(
        select(DriverTag.id).where(
            DriverTag.driver_instance_id == instance.id,
            DriverTag.name == tag.name,
        )
    )
    if exists:
        raise AppError("CONFLICT_DRIVER_TAG", "标签名已存在", status_code=409)
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return tag


def update_tag(
    db: Session, principal: Principal, instance_id: int, tag_id: int, payload: TagUpdate
) -> DriverTag:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    tag = db.get(DriverTag, tag_id)
    if tag is None or tag.driver_instance_id != instance.id:
        raise AppError("NOT_FOUND_DRIVER_TAG", "标签不存在", status_code=404)
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if key == "data_type" and value is not None:
            value = normalize_data_type(value)
        setattr(tag, key, value)
    _validate(tag, driver.protocol.lower())
    _validate_runtime_capability(tag, instance, driver.protocol.lower())
    if not tag.point_code:
        tag.point_code = _slug(tag.name, f"P{tag.id}")
    db.commit()
    db.refresh(tag)
    return tag


def delete_tag(db: Session, principal: Principal, instance_id: int, tag_id: int) -> None:
    instance = _instance(db, principal, instance_id)
    tag = db.get(DriverTag, tag_id)
    if tag is None or tag.driver_instance_id != instance.id:
        raise AppError("NOT_FOUND_DRIVER_TAG", "标签不存在", status_code=404)
    db.delete(tag)
    db.commit()


def bulk_update(
    db: Session, principal: Principal, instance_id: int, payload: TagBulkIn
) -> int:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    tags = db.scalars(
        select(DriverTag).where(
            DriverTag.driver_instance_id == instance.id,
            DriverTag.id.in_(payload.ids),
        )
    ).all()
    if len(tags) != len(set(payload.ids)):
        raise AppError("NOT_FOUND_DRIVER_TAG", "部分标签不存在", status_code=404)
    for tag in tags:
        if payload.cycle_ms is not None:
            tag.cycle_ms = payload.cycle_ms
        if payload.acquisition_mode is not None:
            tag.acquisition_mode = payload.acquisition_mode
        if payload.access is not None:
            tag.access = payload.access
        if payload.enabled is not None:
            tag.enabled = payload.enabled
        _validate(tag, driver.protocol.lower())
        _validate_runtime_capability(tag, instance, driver.protocol.lower())
    db.commit()
    return len(tags)


def import_tags(
    db: Session,
    principal: Principal,
    instance_id: int,
    rows: list[dict],
) -> dict:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    created: list[str] = []
    errors: list[dict] = []
    items: list[dict] = []
    existing = {
        tag.name
        for tag in db.scalars(
            select(DriverTag).where(DriverTag.driver_instance_id == instance.id)
        ).all()
    }
    for index, row in enumerate(rows, start=1):
        try:
            name = str(row.get("name") or "").strip()
            if not name:
                raise ValueError("标签名不能为空")
            if name in existing:
                raise ValueError("标签名已存在")
            tag = DriverTag(
                tenant_id=principal.tenant_id,
                driver_instance_id=instance.id,
                name=name,
                comment=str(row.get("comment") or "") or None,
                address=str(row.get("address") or "").strip(),
                data_type=normalize_data_type(str(row.get("data_type") or "real")),
                cycle_ms=int(row.get("cycle_ms") or 1000),
                acquisition_mode=str(row.get("acquisition_mode") or "cyclic"),
                access=str(row.get("access") or "read"),
                point_code=str(row.get("point_code") or "").strip(),
                scale=float(row.get("scale") or 1),
                offset=float(row.get("offset") or 0),
                byte_order=str(row.get("byte_order") or "big"),
                word_order=str(row.get("word_order") or "big"),
                bit=(
                    int(row["bit"])
                    if row.get("bit") not in (None, "")
                    else None
                ),
                deadband=(
                    float(row["deadband"])
                    if row.get("deadband") not in (None, "")
                    else None
                ),
                timestamp_source=str(row.get("timestamp_source") or "collector"),
                write_confirm=_as_bool(row.get("write_confirm")),
                requires_approval=_as_bool(row.get("requires_approval")),
                enabled=_as_bool(row.get("enabled"), True),
            )
            validate_tag(tag, driver.protocol.lower())
            if not tag.point_code:
                tag.point_code = _slug(tag.name, f"P{index}")
            db.add(tag)
            db.commit()
            existing.add(name)
            created.append(name)
            items.append(
                {"row": index, "code": name, "status": "created", "error": None}
            )
        except (ValueError, TypeError) as exc:
            errors.append(
                {"row": index, "name": row.get("name"), "error": str(exc)}
            )
            items.append(
                {
                    "row": index,
                    "code": str(row.get("name") or ""),
                    "status": "failed",
                    "error": str(exc),
                }
            )
    db.commit()
    return {
        "items": items,
        "created": len(created),
        "skipped": 0,
        "failed": len(errors),
        "errors": errors,
    }


def _ensure_device(
    db: Session, principal: Principal, instance: DriverInstance
) -> tuple[Device, bool]:
    code = (instance.device_code or "").strip() or f"COL-{instance.id}"
    device = db.scalar(
        select(Device).where(
            Device.tenant_id == principal.tenant_id, Device.code == code
        )
    )
    if device is not None:
        return device, False
    product = db.scalar(
        select(Product).where(
            Product.tenant_id == principal.tenant_id,
            Product.code == COLLECTOR_PRODUCT_CODE,
        )
    )
    if product is None:
        product = Product(
            tenant_id=principal.tenant_id,
            code=COLLECTOR_PRODUCT_CODE,
            name=COLLECTOR_PRODUCT_NAME,
            auto_activate=True,
            thing_model={"schemaVersion": 2, "properties": [], "events": [], "services": []},
        )
        db.add(product)
        db.flush()
    quota_service.lock_tenant(db, principal.tenant_id)
    quota_service.ensure_capacity(db, principal.tenant_id, "max_devices", 1)
    device = Device(
        tenant_id=principal.tenant_id,
        product_id=product.id,
        site_id=instance.site_id,
        code=code,
        name=instance.name,
        lifecycle_status="active",
        connectivity_status="offline",
    )
    db.add(device)
    db.flush()
    instance.device_code = code
    return device, True


def _point_type(data_type: str) -> str:
    if data_type == "bool":
        return "boolean"
    if data_type == "string":
        return "string"
    return "number"


TAG_DIFF_FIELDS = (
    "name",
    "address",
    "data_type",
    "cycle_ms",
    "acquisition_mode",
    "access",
    "point_code",
    "scale",
    "offset",
    "byte_order",
    "word_order",
    "bit",
    "deadband",
    "timestamp_source",
    "write_min",
    "write_max",
    "write_values",
    "write_confirm",
    "requires_approval",
    "enabled",
)


def _tag_snapshot(tag: DriverTag) -> dict:
    return {"id": tag.id, **{field: getattr(tag, field) for field in TAG_DIFF_FIELDS}}


def _check_deploy_approval(
    db: Session,
    principal: Principal,
    instance: DriverInstance,
    approval_id: int | None,
    action: str,
    revision: int | None = None,
) -> None:
    if not instance.requires_deploy_approval:
        return
    if approval_id is None:
        raise AppError(
            "APPROVAL_REQUIRED",
            "该采集器部署需要审批",
            status_code=409,
            details={"action": action},
        )
    from induhub.modules.approval import service as approval_service

    approval_service.validate_for_deploy(
        db,
        principal,
        approval_id,
        instance_id=instance.id,
        action=action,
        revision=revision,
    )


def deploy(
    db: Session,
    principal: Principal,
    instance_id: int,
    approval_id: int | None = None,
) -> DeployOut:
    instance = _instance(db, principal, instance_id)
    _check_deploy_approval(
        db, principal, instance, approval_id, "deploy"
    )
    driver = _driver(db, instance)
    tags = [
        tag
        for tag in db.scalars(
            select(DriverTag).where(DriverTag.driver_instance_id == instance.id)
        ).all()
        if tag.enabled
    ]
    if not tags:
        raise _bad("至少需要一个启用的标签")
    protocol = driver.protocol.lower()
    if protocol == "custom":
        if instance.runtime != "node-red" or not instance.custom_flow:
            raise _bad("自定义驱动需要 Node-RED 流程")
        instance.custom_flow = custom_flow.refresh_platform_nodes(
            instance, tags, instance.custom_flow
        )
        custom_flow.validate_flow(instance.custom_flow)
    if protocol not in BUILDERS and not (
        protocol == "custom" and instance.custom_flow
    ) and not (
        instance.runtime == "python" and protocol in PYTHON_RUNTIME_PROTOCOLS
    ):
        raise _bad(f"当前版本不支持协议 {driver.protocol}")
    for tag in tags:
        _validate(tag, driver.protocol.lower())
        _validate_runtime_capability(tag, instance, driver.protocol.lower())
    device, created = _ensure_device(db, principal, instance)
    points_created = 0
    for tag in tags:
        tag.point_code = _next_point_code(db, device.id, tag)
        point = db.scalar(
            select(Point).where(Point.device_id == device.id, Point.code == tag.point_code)
        )
        if point is None:
            db.add(
                Point(
                    tenant_id=principal.tenant_id,
                    device_id=device.id,
                    code=tag.point_code,
                    name=tag.comment or tag.name,
                    data_type=_point_type(tag.data_type),
                )
            )
            points_created += 1
    instance.status = "running"
    instance.deploy_revision += 1
    instance.deployed_at = datetime.now(UTC)
    snapshot_tags = db.scalars(
        select(DriverTag).where(DriverTag.driver_instance_id == instance.id)
    ).all()
    snapshot = {
        "revision": instance.deploy_revision,
        "deployed_at": instance.deployed_at.isoformat(),
        "device_code": instance.device_code,
        "config": dict(instance.config or {}),
        "tags": [_tag_snapshot(tag) for tag in snapshot_tags],
    }
    instance.deployed_snapshot = snapshot
    db.add(
        DriverDeploy(
            tenant_id=instance.tenant_id,
            driver_instance_id=instance.id,
            revision=instance.deploy_revision,
            deployed_by=principal.user_id,
            deployed_at=instance.deployed_at,
            snapshot=snapshot,
        )
    )
    db.commit()
    db.refresh(instance)
    if protocol == "custom":
        provisioner.ensure_host(
            instance.id,
            collector_token=service.collector_token_for(instance),
            node_package_ids=list(instance.node_package_ids or []),
            resources=dict(instance.resources or {}),
        )
    return DeployOut(
        id=instance.id,
        deploy_revision=instance.deploy_revision,
        status=instance.status,
        device_code=instance.device_code,
        device_created=created,
        points_created=points_created,
        tags=len(tags),
    )


def set_write_lock(
    db: Session, principal: Principal, instance_id: int, enabled: bool
) -> DriverInstance:
    instance = _instance(db, principal, instance_id)
    instance.write_locked = enabled
    db.commit()
    db.refresh(instance)
    return instance


def set_log_retention(
    db: Session,
    principal: Principal,
    instance_id: int,
    rows: int,
    days: int,
) -> DriverInstance:
    if rows < 50 or rows > 5000:
        raise _bad("日志保留条数必须在 50 到 5000 之间")
    if days < 1 or days > 365:
        raise _bad("日志保留天数必须在 1 到 365 之间")
    instance = _instance(db, principal, instance_id)
    instance.log_retention_rows = rows
    instance.log_retention_days = days
    db.commit()
    db.refresh(instance)
    return instance


def save_custom_flow(
    db: Session, principal: Principal, instance_id: int, flow: list
) -> list:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    if driver.protocol.lower() != "custom" or instance.runtime != "node-red":
        raise _bad("只有自定义 Node-RED 驱动可以保存流程")
    tags = list_tags(db, principal, instance.id)
    flow = custom_flow.refresh_platform_nodes(instance, tags, flow)
    custom_flow.validate_flow(flow)
    instance.custom_flow = flow
    db.commit()
    db.refresh(instance)
    return flow


def save_custom_flow_from_host(db: Session, instance_id: int, flow: list) -> list:
    """Persist a flow deployed in the instance editor.

    The host's flows.json also contains the platform-owned MQTT broker node;
    it is removed here because the runtime bundle adds it again. Contract nodes
    are refreshed to the current template before validation.
    """
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    driver = db.get(Driver, instance.driver_id)
    if (
        driver is None
        or driver.protocol.lower() != "custom"
        or instance.runtime != "node-red"
    ):
        raise AppError(
            "DRIVER_RUNTIME_MISMATCH", "该实例不是自定义驱动", status_code=409
        )
    nodes = [
        node
        for node in flow
        if isinstance(node, dict)
        and node.get("id") != custom_flow.INTERNAL_BROKER_ID
    ]
    tags = db.scalars(
        select(DriverTag).where(DriverTag.driver_instance_id == instance.id)
    ).all()
    nodes = custom_flow.refresh_platform_nodes(instance, list(tags), nodes)
    custom_flow.validate_flow(nodes)
    instance.custom_flow = nodes
    db.commit()
    db.refresh(instance)
    return nodes


def build_custom_template(
    db: Session, principal: Principal, instance_id: int, interval: int = 5
) -> list:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    if driver.protocol.lower() != "custom" or instance.runtime != "node-red":
        raise _bad("只有自定义 Node-RED 驱动可以生成流程模板")
    tags = list_tags(db, principal, instance.id)
    flow = custom_flow.build_template(instance, tags, interval)
    custom_flow.validate_flow(flow)
    instance.custom_flow = flow
    db.commit()
    db.refresh(instance)
    return flow


def custom_flow_for(
    db: Session, principal: Principal, instance_id: int
) -> list | None:
    instance = _instance(db, principal, instance_id)
    return instance.custom_flow if isinstance(instance.custom_flow, list) else None


def deploy_history(
    db: Session, principal: Principal, instance_id: int, limit: int = 50
) -> list[dict]:
    instance = _instance(db, principal, instance_id)
    rows = db.scalars(
        select(DriverDeploy)
        .where(DriverDeploy.driver_instance_id == instance.id)
        .order_by(DriverDeploy.revision.desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    return [
        {
            "id": row.id,
            "revision": row.revision,
            "deployed_by": row.deployed_by,
            "deployed_at": row.deployed_at,
            "rolled_back_from": row.rolled_back_from,
            "tag_count": len((row.snapshot or {}).get("tags") or []),
            "config_keys": sorted((row.snapshot or {}).get("config") or {}),
        }
        for row in rows
    ]


def rollback_deploy(
    db: Session,
    principal: Principal,
    instance_id: int,
    revision: int | None,
    approval_id: int | None = None,
) -> DeployOut:
    instance = _instance(db, principal, instance_id)
    _check_deploy_approval(
        db, principal, instance, approval_id, "rollback", revision
    )
    driver = _driver(db, instance)
    query = select(DriverDeploy).where(
        DriverDeploy.driver_instance_id == instance.id
    )
    if revision is None:
        query = query.where(DriverDeploy.revision < instance.deploy_revision)
    else:
        query = query.where(DriverDeploy.revision == revision)
    target = db.scalar(query.order_by(DriverDeploy.revision.desc()))
    if target is None:
        raise _bad("没有可回滚的部署版本")
    snapshot = target.snapshot if isinstance(target.snapshot, dict) else {}
    instance.config = dict(snapshot.get("config") or {})
    if snapshot.get("device_code"):
        instance.device_code = str(snapshot["device_code"])
    restored: list[DriverTag] = []
    existing = {
        tag.id: tag
        for tag in db.scalars(
            select(DriverTag).where(
                DriverTag.driver_instance_id == instance.id
            )
        ).all()
    }
    wanted: set[int] = set()
    for item in snapshot.get("tags") or []:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        wanted.add(int(item["id"]))
        tag = existing.get(int(item["id"]))
        if tag is None:
            tag = DriverTag(
                tenant_id=instance.tenant_id,
                driver_instance_id=instance.id,
                name=str(item.get("name") or f"tag-{item['id']}"),
                address=str(item.get("address") or ""),
                data_type=str(item.get("data_type") or "uint16"),
                cycle_ms=int(item.get("cycle_ms") or 1000),
                acquisition_mode=str(item.get("acquisition_mode") or "cyclic"),
                access=str(item.get("access") or "read"),
                point_code=str(item.get("point_code") or item.get("name") or ""),
                byte_order=str(item.get("byte_order") or "big"),
                word_order=str(item.get("word_order") or "big"),
                timestamp_source=str(item.get("timestamp_source") or "collector"),
                requires_approval=_as_bool(item.get("requires_approval")),
            )
            db.add(tag)
        for field in TAG_DIFF_FIELDS:
            if field != "id" and field in item:
                setattr(tag, field, item[field])
        _validate(tag, driver.protocol.lower())
        _validate_runtime_capability(tag, instance, driver.protocol.lower())
        restored.append(tag)
    for tag_id, tag in existing.items():
        if tag_id not in wanted:
            tag.enabled = False
    instance.deploy_revision += 1
    instance.deployed_at = datetime.now(UTC)
    instance.status = "running"
    db.flush()
    all_tags = list_tags(db, principal, instance.id)
    new_snapshot = {
        "revision": instance.deploy_revision,
        "deployed_at": instance.deployed_at.isoformat(),
        "device_code": instance.device_code,
        "config": dict(instance.config or {}),
        "tags": [_tag_snapshot(tag) for tag in all_tags],
    }
    instance.deployed_snapshot = new_snapshot
    db.add(
        DriverDeploy(
            tenant_id=instance.tenant_id,
            driver_instance_id=instance.id,
            revision=instance.deploy_revision,
            deployed_by=principal.user_id,
            deployed_at=instance.deployed_at,
            rolled_back_from=target.revision,
            snapshot=new_snapshot,
        )
    )
    db.commit()
    db.refresh(instance)
    return DeployOut(
        id=instance.id,
        deploy_revision=instance.deploy_revision,
        status=instance.status,
        device_code=instance.device_code,
        device_created=False,
        points_created=0,
        tags=len(restored),
    )


def _tcp_target(protocol: str, config: dict) -> tuple[str, int]:
    if protocol == "s7":
        return str(config.get("ip_address") or config.get("host") or ""), 102
    if protocol == "modbus-tcp":
        return str(config.get("host") or ""), int(config.get("port") or 502)
    if protocol == "opcua":
        parsed = urlparse(str(config.get("endpoint") or ""))
        return parsed.hostname or "", parsed.port or 4840
    if protocol in {"http", "http-pull"}:
        parsed = urlparse(str(config.get("url") or ""))
        return parsed.hostname or "", parsed.port or (443 if parsed.scheme == "https" else 80)
    if protocol in {"mqtt", "mqtt-bridge"}:
        return str(config.get("broker") or ""), int(config.get("port") or 1883)
    if protocol == "snmp":
        return str(config.get("host") or ""), int(config.get("port") or 161)
    if protocol in {"ethernet-ip", "ethernet_ip", "enip"}:
        return str(config.get("host") or ""), int(config.get("port") or 44818)
    if protocol in {"mitsubishi-modbus", "omron-modbus", "delta-modbus"}:
        return str(config.get("host") or ""), int(config.get("port") or 502)
    if protocol == "bacnet":
        return str(config.get("host") or ""), int(config.get("port") or 47808)
    if protocol in {"iec104", "iec-104", "iec60870"}:
        return str(config.get("host") or ""), int(config.get("port") or 2404)
    return "", 0


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    buffer = b""
    while len(buffer) < size:
        chunk = sock.recv(size - len(buffer))
        if not chunk:
            raise OSError("连接被对端关闭")
        buffer += chunk
    return buffer


def _modbus_read(
    host: str,
    port: int,
    unit: int,
    start: int,
    count: int,
    area: str = "HR",
) -> list[int]:
    function = 3 if area.upper() == "HR" else 4
    transaction = secrets.randbits(16)
    pdu = struct.pack(">BHH", function, start, count)
    frame = struct.pack(">HHHB", transaction, 0, len(pdu) + 1, unit) + pdu
    with socket.create_connection((host, port), timeout=3) as sock:
        sock.sendall(frame)
        header = _recv_exact(sock, 7)
        _, _, length, _ = struct.unpack(">HHHB", header)
        body = _recv_exact(sock, max(0, length - 1))
    if not body:
        raise OSError("Modbus 响应为空")
    if body[0] == function | 0x80:
        code = body[1] if len(body) > 1 else "?"
        raise OSError(f"Modbus 异常码 {code}")
    if body[0] != function or len(body) < 2:
        raise OSError("Modbus 响应格式不正确")
    byte_count = body[1]
    data = body[2 : 2 + byte_count]
    if len(data) < byte_count:
        raise OSError("Modbus 响应数据不完整")
    return [int.from_bytes(data[index : index + 2], "big") for index in range(0, byte_count, 2)]


def _http_check(url: str) -> tuple[bool, str]:
    request = Request(url, headers={"User-Agent": "InduHub-Diagnostic/1.0"})
    with urlopen(request, timeout=3) as response:
        status = response.status
        content_type = response.headers.get("Content-Type", "")
        body = response.read(65536)
    if status < 200 or status >= 300:
        return False, f"HTTP {status}"
    detail = f"HTTP {status}"
    if "json" in content_type.lower() or body[:1] in {b"{", b"["}:
        try:
            json.loads(body.decode("utf-8"))
            detail += "，JSON 可解析"
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False, f"{detail}，响应不是有效 JSON"
    return True, detail


def _mqtt_check(host: str, port: int, config: dict) -> tuple[bool, str]:
    try:
        import paho.mqtt.client as mqtt
    except ImportError:  # pragma: no cover - dependency is installed in production
        return False, "服务器缺少 paho-mqtt，无法测试 MQTT"
    import threading

    connected = threading.Event()
    reason: dict[str, str] = {}

    def on_connect(client, userdata, flags, rc, properties=None):
        reason["code"] = str(rc)
        connected.set()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"induhub-test-{secrets.token_hex(4)}",
    )
    username = config.get("username")
    if username:
        client.username_pw_set(username, config.get("password") or "")
    client.on_connect = on_connect
    try:
        client.connect(host, port, keepalive=5)
        client.loop_start()
        if not connected.wait(3):
            return False, f"MQTT {host}:{port} 未返回 CONNACK"
        code = reason.get("code", "")
        if code not in {"0", "Success"}:
            return False, f"MQTT 认证/连接被拒绝（{code}）"
        return True, f"MQTT {host}:{port} 连接成功"
    finally:
        client.loop_stop()
        client.disconnect()


def test_connection(db: Session, principal: Principal, instance_id: int) -> TestOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    config = instance.config or {}
    host, port = _tcp_target(protocol, config)
    now = datetime.now(UTC)
    checks: list[TestCheckOut] = []

    def add(key: str, label: str, status: str, message: str) -> None:
        checks.append(
            TestCheckOut(key=key, label=label, status=status, message=message)
        )

    reachable = False
    if not host or not port:
        add("tcp", "TCP 连通", "fail", "数据源缺少地址或端口")
    else:
        try:
            with socket.create_connection((host, port), timeout=3):
                reachable = True
            add("tcp", "TCP 连通", "pass", f"{host}:{port} 可连接")
        except OSError as exc:
            add("tcp", "TCP 连通", "fail", f"{host}:{port} 连接失败：{exc}")

    if reachable and protocol == "modbus-tcp":
        tags = [
            tag
            for tag in db.scalars(
                select(DriverTag).where(
                    DriverTag.driver_instance_id == instance.id,
                    DriverTag.enabled.is_(True),
                )
            ).all()
        ]
        target = tags[0] if tags else None
        area = "HR"
        start = int(config.get("start_address") or 0)
        count = 1
        label = f"HR:{start}"
        if target is not None:
            try:
                from induhub.modules.driver.flow_builder import parse_modbus_address

                node_area, offset, quantity, _ = parse_modbus_address(
                    target.address, target.data_type
                )
                if node_area in {"HoldingRegister", "InputRegister"}:
                    area = "HR" if node_area == "HoldingRegister" else "IR"
                    start, count = offset, quantity
                    label = target.address
                else:
                    add(
                        "protocol",
                        "协议读取",
                        "skip",
                        "线圈/离散输入暂不支持诊断读取，部署后由采集器确认",
                    )
                    target = None
            except ValueError as exc:
                add("protocol", "协议读取", "fail", f"标签地址无效：{exc}")
                target = None
        if target is not None or not tags:
            try:
                values = _modbus_read(
                    host,
                    port,
                    int(config.get("unit_id") or 1),
                    start,
                    count,
                    area,
                )
                add(
                    "protocol",
                    "协议读取",
                    "pass",
                    f"{label} 读取成功：{values[0] if values else '—'}",
                )
            except (OSError, ValueError) as exc:
                add("protocol", "协议读取", "fail", str(exc))
    elif reachable and protocol in {"http", "http-pull"}:
        url = str(config.get("url") or "")
        try:
            ok, detail = _http_check(url)
            add("protocol", "HTTP 响应", "pass" if ok else "fail", detail)
        except (OSError, ValueError) as exc:
            add("protocol", "HTTP 响应", "fail", str(exc))
    elif reachable and protocol in {"mqtt", "mqtt-bridge"}:
        try:
            ok, detail = _mqtt_check(host, port, config)
            add("protocol", "MQTT 握手", "pass" if ok else "fail", detail)
        except (OSError, ValueError) as exc:
            add("protocol", "MQTT 握手", "fail", str(exc))
    elif reachable:
        add(
            "protocol",
            "协议握手",
            "skip",
            "已确认 TCP；完整协议握手需部署后由采集器状态确认",
        )

    failed = [check for check in checks if check.status == "fail"]
    ok = not failed
    if ok:
        message = "；".join(check.message for check in checks)
    else:
        message = "；".join(check.message for check in failed)

    instance.last_test_at = now
    instance.last_test_ok = ok
    instance.last_test_error = None if ok else message[:512]
    db.commit()
    return TestOut(ok=ok, message=message, tested_at=now, checks=checks)


def preview_deploy(
    db: Session, principal: Principal, instance_id: int
) -> DeployPreviewOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    tags = list_tags(db, principal, instance.id)
    enabled = [tag for tag in tags if tag.enabled]
    errors: list[DeployPreviewIssue] = []
    warnings: list[str] = []
    if not tags:
        errors.append(
            DeployPreviewIssue(tag_id=0, tag_name="", message="至少需要一个标签")
        )
    if enabled and protocol not in BUILDERS and not (
        instance.runtime == "python" and protocol in PYTHON_RUNTIME_PROTOCOLS
    ):
        errors.append(
            DeployPreviewIssue(
                tag_id=0, tag_name="", message=f"当前版本不支持协议 {protocol}"
            )
        )
    for tag in enabled:
        try:
            validate_tag(tag, protocol)
        except ValueError as exc:
            errors.append(
                DeployPreviewIssue(tag_id=tag.id, tag_name=tag.name, message=str(exc))
            )

    addresses: dict[str, list[str]] = {}
    for tag in enabled:
        key = (tag.address or "").strip().upper()
        if key:
            addresses.setdefault(key, []).append(tag.name)
    duplicate_addresses = sorted(
        address for address, names in addresses.items() if len(names) > 1
    )
    for address in duplicate_addresses:
        warnings.append(
            f"地址 {address} 被多个标签使用：{', '.join(addresses[address])}"
        )

    device_code = (instance.device_code or "").strip() or None
    device = None
    if device_code:
        device = db.scalar(
            select(Device).where(
                Device.tenant_id == principal.tenant_id,
                Device.code == device_code,
            )
        )
    existing_codes: set[str] = set()
    if device is not None:
        existing_codes = set(
            db.scalars(select(Point.code).where(Point.device_id == device.id)).all()
        )
    used_codes = set(existing_codes)
    points_created = 0
    points_reused = 0
    for tag in enabled:
        if any(issue.tag_id == tag.id for issue in errors):
            continue
        if tag.point_code:
            code = tag.point_code
        else:
            base = _slug(tag.name, f"P{tag.id or 1}")
            code = base
            suffix = 2
            while code in used_codes:
                code = f"{base[:58]}_{suffix}"
                suffix += 1
        if code in existing_codes:
            points_reused += 1
        else:
            points_created += 1
        used_codes.add(code)

    return DeployPreviewOut(
        ok=not errors,
        errors=errors,
        warnings=warnings,
        enabled_tags=len(enabled),
        disabled_tags=len(tags) - len(enabled),
        points_created=points_created,
        points_reused=points_reused,
        device_code=device_code,
        device_created=device is None,
        duplicate_addresses=duplicate_addresses,
    )


def deploy_diff(
    db: Session, principal: Principal, instance_id: int
) -> dict:
    instance = _instance(db, principal, instance_id)
    tags = list_tags(db, principal, instance.id)
    current = {tag.id: _tag_snapshot(tag) for tag in tags}
    snapshot = instance.deployed_snapshot
    if not isinstance(snapshot, dict):
        return {
            "has_snapshot": False,
            "baseline_revision": instance.deploy_revision,
            "baseline_deployed_at": instance.deployed_at,
            "current_tags": len(current),
            "config_changes": [],
            "added": [],
            "removed": [],
            "changed": [],
        }
    baseline = {
        item.get("id"): item
        for item in snapshot.get("tags", [])
        if isinstance(item, dict) and item.get("id") is not None
    }
    added = [current[tag_id] for tag_id in current if tag_id not in baseline]
    removed = [baseline[tag_id] for tag_id in baseline if tag_id not in current]
    changed = []
    for tag_id in sorted(set(current) & set(baseline)):
        fields = [
            {
                "field": field,
                "before": baseline[tag_id].get(field),
                "after": current[tag_id].get(field),
            }
            for field in TAG_DIFF_FIELDS
            if baseline[tag_id].get(field) != current[tag_id].get(field)
        ]
        if fields:
            changed.append(
                {"id": tag_id, "name": current[tag_id]["name"], "fields": fields}
            )
    before_config = snapshot.get("config") or {}
    after_config = instance.config or {}
    config_changes = [
        {
            "key": key,
            "before": before_config.get(key),
            "after": after_config.get(key),
        }
        for key in sorted(set(before_config) | set(after_config))
        if before_config.get(key) != after_config.get(key)
    ]
    return {
        "has_snapshot": True,
        "baseline_revision": snapshot.get("revision"),
        "baseline_deployed_at": snapshot.get("deployed_at"),
        "current_tags": len(current),
        "config_changes": config_changes,
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def discover_modbus(
    db: Session,
    principal: Principal,
    instance_id: int,
    *,
    start: int = 0,
    count: int = 16,
    area: str = "HR",
    unit_id: int | None = None,
) -> DiscoverOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    if protocol != "modbus-tcp":
        return DiscoverOut(
            protocol=protocol,
            supported=False,
            error="当前仅支持 Modbus TCP 点位扫描",
        )
    if start < 0 or start > 65535:
        raise _bad("起始地址必须在 0 到 65535 之间")
    if count < 1 or count > 125:
        raise _bad("扫描数量必须在 1 到 125 之间")
    normalized_area = area.strip().upper() or "HR"
    if normalized_area not in {"HR", "IR"}:
        raise _bad("仅支持保持寄存器 HR 或输入寄存器 IR")
    config = instance.config or {}
    host = str(config.get("host") or "").strip()
    port = int(config.get("port") or 502)
    unit = int(unit_id or config.get("unit_id") or 1)
    if not host:
        raise _bad("数据源缺少主机地址")
    try:
        values = _modbus_read(host, port, unit, start, count, normalized_area)
    except (OSError, ValueError) as exc:
        return DiscoverOut(protocol=protocol, supported=True, error=str(exc))
    return DiscoverOut(
        protocol=protocol,
        supported=True,
        points=[
            DiscoverPointOut(
                address=start + index,
                value=value,
                label=f"{normalized_area}:{start + index}",
            )
            for index, value in enumerate(values)
        ],
    )


def _flatten_json_points(payload) -> list[DiscoverPointOut]:
    points: list[DiscoverPointOut] = []

    def walk(value, prefix: str) -> None:
        if len(points) >= 200:
            return
        if isinstance(value, dict):
            for key, item in list(value.items())[:100]:
                walk(item, f"{prefix}.{key}" if prefix else str(key))
        elif isinstance(value, list):
            for index, item in enumerate(value[:20]):
                walk(item, f"{prefix}[{index}]")
        else:
            points.append(
                DiscoverPointOut(
                    address=0,
                    value=value if isinstance(value, (int, float, str)) else None,
                    label=prefix,
                    node_id=prefix,
                )
            )

    walk(payload, "")
    return points


def discover_http(
    db: Session,
    principal: Principal,
    instance_id: int,
) -> DiscoverOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    if protocol not in {"http", "http-pull"}:
        return DiscoverOut(
            protocol=protocol,
            supported=False,
            error="当前仅支持 HTTP Pull 响应扫描",
        )
    config = instance.config or {}
    url = str(config.get("url") or "").strip()
    if not url:
        raise _bad("HTTP Pull 数据源缺少 URL")
    headers = config.get("headers")
    request = Request(url, headers=headers if isinstance(headers, dict) else {})
    try:
        with urlopen(request, timeout=float(config.get("timeout") or 5)) as response:
            body = response.read(1_000_000)
    except Exception as exc:
        return DiscoverOut(protocol=protocol, supported=True, error=str(exc))
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return DiscoverOut(
            protocol=protocol, supported=True, error="响应不是有效 JSON"
        )
    return DiscoverOut(
        protocol=protocol,
        supported=True,
        points=_flatten_json_points(payload),
    )


def _mqtt_client_kwargs(config: dict) -> dict:
    broker = str(config.get("broker") or "").strip()
    topic = str(config.get("topic") or "").strip()
    if not broker or not topic:
        raise ValueError("MQTT Bridge 数据源缺少 broker 或 topic")
    kwargs = {
        "hostname": broker,
        "port": int(config.get("port") or 1883),
        "identifier": f"induhub-discover-{uuid4().hex[:8]}",
    }
    username = str(config.get("username") or "")
    if username:
        kwargs["username"] = username
        kwargs["password"] = str(config.get("password") or "")
    if config.get("tls"):
        import ssl

        from aiomqtt import TLSParameters

        insecure = bool(config.get("tls_insecure"))
        kwargs["tls_params"] = TLSParameters(
            ca_certs=str(config.get("ca_cert") or "") or None,
            certfile=str(config.get("client_cert") or "") or None,
            keyfile=str(config.get("client_key") or "") or None,
            cert_reqs=ssl.CERT_NONE if insecure else None,
        )
        kwargs["tls_insecure"] = insecure
    return kwargs


async def _sample_mqtt(config: dict) -> bytes:
    import aiomqtt

    topic = str(config.get("topic") or "").strip()
    kwargs = _mqtt_client_kwargs(config)
    async with aiomqtt.Client(**kwargs) as client:
        await client.subscribe(topic, qos=1)
        async with asyncio.timeout(float(config.get("timeout") or 5)):
            async for message in client.messages:
                return bytes(message.payload)
    raise TimeoutError("未在超时时间内收到 MQTT 消息")


def discover_mqtt(
    db: Session,
    principal: Principal,
    instance_id: int,
) -> DiscoverOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    if protocol not in {"mqtt", "mqtt-bridge"}:
        return DiscoverOut(
            protocol=protocol,
            supported=False,
            error="当前仅支持 MQTT Bridge 消息扫描",
        )
    try:
        payload = asyncio.run(_sample_mqtt(dict(instance.config or {})))
    except Exception as exc:
        return DiscoverOut(protocol=protocol, supported=True, error=str(exc))
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        text = payload.decode("utf-8", "replace")[:200]
        return DiscoverOut(
            protocol=protocol,
            supported=True,
            points=[
                DiscoverPointOut(
                    address=0, value=text, label="payload", node_id="payload"
                )
            ],
        )
    return DiscoverOut(
        protocol=protocol,
        supported=True,
        points=_flatten_json_points(parsed),
    )


def discover_opcua(
    db: Session,
    principal: Principal,
    instance_id: int,
    *,
    node_id: str | None = None,
    depth: int = 2,
) -> DiscoverOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    if protocol != "opcua":
        return DiscoverOut(
            protocol=protocol,
            supported=False,
            error="当前仅支持 OPC UA 地址空间浏览",
        )
    endpoint = str((instance.config or {}).get("endpoint") or "").strip()
    if not endpoint.startswith("opc.tcp://"):
        raise _bad("OPC UA 端点必须以 opc.tcp:// 开头")
    root = (node_id or "ns=0;i=85").strip() or "ns=0;i=85"
    depth = max(1, min(3, int(depth)))
    try:
        return asyncio.run(
            _browse_opcua(dict(instance.config or {}), root, depth)
        )
    except Exception as exc:
        return DiscoverOut(protocol=protocol, supported=True, error=str(exc))


async def _browse_opcua(config: dict, root_id: str, depth: int) -> DiscoverOut:
    from asyncua import Client, ua
    from asyncua.crypto import security_policies

    endpoint = str(config.get("endpoint") or "").strip()
    client = Client(url=endpoint, timeout=float(config.get("timeout") or 5))
    username = str(config.get("username") or "")
    if username:
        client.set_user(username)
        if config.get("password"):
            client.set_password(str(config["password"]))
    policy = str(config.get("security_policy") or "None")
    if policy != "None":
        policy_class = getattr(security_policies, policy, None)
        if policy_class is None:
            raise ValueError(f"unsupported OPC UA security policy: {policy}")
        mode_name = str(config.get("security_mode") or "SignAndEncrypt")
        mode = getattr(
            ua.MessageSecurityMode,
            "None_" if mode_name == "None" else mode_name,
            None,
        )
        if mode is None:
            raise ValueError(f"unsupported OPC UA security mode: {mode_name}")
        certificate = str(config.get("certificate") or "")
        private_key = str(config.get("private_key") or "")
        if not certificate or not private_key:
            raise ValueError("OPC UA 加密连接需要证书和私钥")
        client.set_security(
            policy_class, certificate, private_key, mode=mode
        )

    points: list[DiscoverPointOut] = []
    seen: set[str] = set()

    async with client:
        root = client.get_node(root_id)

        async def walk(node, remaining: int) -> None:
            if len(points) >= 500:
                return
            try:
                children = await node.get_children()
            except ua.UaError:
                return
            for child in children:
                if len(points) >= 500:
                    return
                node_key = child.nodeid.to_string()
                if node_key in seen:
                    continue
                seen.add(node_key)
                try:
                    name = (await child.read_browse_name()).Name
                except ua.UaError:
                    name = node_key
                try:
                    node_class = str(await child.read_node_class())
                except ua.UaError:
                    node_class = None
                points.append(
                    DiscoverPointOut(
                        address=0,
                        value=None,
                        label=name or node_key,
                        node_id=node_key,
                        node_class=node_class,
                    )
                )
                if remaining > 1:
                    await walk(child, remaining - 1)

        await walk(root, depth)
    return DiscoverOut(protocol="opcua", supported=True, points=points)


def discover_s7(
    db: Session,
    principal: Principal,
    instance_id: int,
    *,
    db_number: int | None = None,
    start: int = 0,
    count: int = 16,
) -> DiscoverOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    if protocol != "s7":
        return DiscoverOut(
            protocol=protocol,
            supported=False,
            error="当前仅支持 S7 数据块扫描",
        )
    config = instance.config or {}
    host = str(config.get("ip_address") or config.get("host") or "").strip()
    if not host:
        raise _bad("S7 数据源缺少 IPv4 地址")
    block = int(db_number or 1)
    if block < 1 or block > 65535:
        raise _bad("DB 号必须在 1 到 65535 之间")
    if start < 0 or start > 65534:
        raise _bad("起始字节必须在 0 到 65534 之间")
    size = int(count)
    if size < 2 or size > 256:
        raise _bad("读取字节数必须在 2 到 256 之间")
    size -= size % 2
    try:
        import snap7

        client = snap7.client.Client()
        client.connect(
            host,
            int(config.get("rack_number") or 0),
            int(config.get("slot_number") or 1),
            tcp_port=int(config.get("port") or 102),
        )
        try:
            data = client.db_read(block, start, size)
        finally:
            client.disconnect()
    except Exception as exc:
        return DiscoverOut(protocol=protocol, supported=True, error=str(exc))
    points = [
        DiscoverPointOut(
            address=0,
            value=int.from_bytes(data[index : index + 2], "big"),
            label=f"DB{block}.DBW{start + index}",
            node_class="word",
        )
        for index in range(0, len(data) - 1, 2)
    ]
    return DiscoverOut(protocol=protocol, supported=True, points=points)


def discover(
    db: Session,
    principal: Principal,
    instance_id: int,
    *,
    start: int = 0,
    count: int = 16,
    area: str = "HR",
    unit_id: int | None = None,
    node_id: str | None = None,
    depth: int = 2,
    db_number: int | None = None,
) -> DiscoverOut:
    instance = _instance(db, principal, instance_id)
    driver = _driver(db, instance)
    protocol = driver.protocol.lower()
    if protocol == "modbus-tcp":
        return discover_modbus(
            db,
            principal,
            instance_id,
            start=start,
            count=count,
            area=area,
            unit_id=unit_id,
        )
    if protocol == "opcua":
        return discover_opcua(
            db, principal, instance_id, node_id=node_id, depth=depth
        )
    if protocol == "s7":
        return discover_s7(
            db,
            principal,
            instance_id,
            db_number=db_number,
            start=start,
            count=count,
        )
    if protocol in {"http", "http-pull"}:
        return discover_http(db, principal, instance_id)
    if protocol in {"mqtt", "mqtt-bridge"}:
        return discover_mqtt(db, principal, instance_id)
    return DiscoverOut(
        protocol=protocol,
        supported=False,
        error="当前版本支持 Modbus TCP、S7、OPC UA、HTTP Pull 与 MQTT Bridge 点位发现",
    )


def bulk_delete_tags(
    db: Session, principal: Principal, instance_id: int, ids: list[int]
) -> int:
    instance = _instance(db, principal, instance_id)
    unique_ids = set(ids)
    if not unique_ids:
        raise _bad("请选择要删除的标签")
    tags = db.scalars(
        select(DriverTag).where(
            DriverTag.driver_instance_id == instance.id,
            DriverTag.id.in_(unique_ids),
        )
    ).all()
    if len(tags) != len(unique_ids):
        raise AppError("NOT_FOUND_DRIVER_TAG", "部分标签不存在", status_code=404)
    for tag in tags:
        db.delete(tag)
    db.commit()
    return len(tags)



def diagnostics(db: Session, principal: Principal, instance_id: int) -> dict:
    instance = _instance(db, principal, instance_id)
    tags = list_tags(db, principal, instance.id)
    health = db.scalar(
        select(DriverHealth).where(DriverHealth.driver_instance_id == instance.id)
    )
    live: list[dict] = []
    if instance.device_code:
        device = db.scalar(
            select(Device).where(
                Device.tenant_id == instance.tenant_id,
                Device.code == instance.device_code,
            )
        )
        if device is not None:
            live = get_latest(db, device.id, instance.tenant_id)
    logs = [
        {
            "id": row.id,
            "level": row.level,
            "message": row.message,
            "created_at": row.created_at,
        }
        for row in db.scalars(
            select(DriverLog)
            .where(DriverLog.driver_instance_id == instance.id)
            .order_by(DriverLog.id.desc())
            .limit(100)
        ).all()
    ]
    return {
        "instance": {
            "id": instance.id,
            "name": instance.name,
            "status": instance.status,
            "device_code": instance.device_code,
            "deploy_revision": instance.deploy_revision,
            "deployed_at": instance.deployed_at,
        },
        "tags": len(tags),
        "enabled_tags": len([tag for tag in tags if tag.enabled]),
        "device_code": instance.device_code,
        "health": health,
        "live": live,
        "logs": logs,
        "last_test_ok": instance.last_test_ok,
        "last_test_error": instance.last_test_error,
        "last_test_at": instance.last_test_at,
    }


LEASE_TTL_SECONDS = 45


def claim_lease(db: Session, instance_id: int, owner: str) -> DriverInstance:
    """Claim or renew the single-active collector lease for one instance."""
    instance = db.scalar(
        select(DriverInstance)
        .where(DriverInstance.id == instance_id)
        .with_for_update()
    )
    if instance is None:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    now = datetime.now(UTC)
    expires = instance.lease_expires_at
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if (
        instance.lease_owner
        and instance.lease_owner != owner
        and expires
        and expires > now
    ):
        raise AppError(
            "COLLECTOR_LEASE_HELD",
            "采集器已由其他活动实例持有",
            status_code=409,
        )
    instance.lease_owner = owner
    instance.lease_expires_at = now + timedelta(seconds=LEASE_TTL_SECONDS)
    db.commit()
    return instance


def runtime_config(
    db: Session, instance_id: int, owner: str | None = None
) -> dict:
    """Return the normalized runtime config for one collector instance."""
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    if instance.runtime != "python":
        raise AppError(
            "DRIVER_RUNTIME_MISMATCH",
            "该实例未分配 Python 运行时",
            status_code=409,
        )
    if owner:
        instance = claim_lease(db, instance_id, owner)
    driver = db.get(Driver, instance.driver_id)
    tags = db.scalars(
        select(DriverTag)
        .where(DriverTag.driver_instance_id == instance.id)
        .order_by(DriverTag.id)
    ).all()
    tag_payload = [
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
            "requires_approval": tag.requires_approval,
            "enabled": tag.enabled,
        }
        for tag in tags
    ]
    instance_payload = {
        "id": instance.id,
        "tenant_id": instance.tenant_id,
        "name": instance.name,
        "driver_code": driver.code if driver is not None else "",
        "protocol": driver.protocol if driver is not None else "",
        "device_code": instance.device_code,
        "config": instance.config or {},
        "status": instance.status,
        "trace_enabled": bool(instance.trace_enabled),
        "deploy_revision": instance.deploy_revision,
    }
    revision = hashlib.sha256(
        json.dumps(
            {"instance": instance_payload, "tags": tag_payload},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        ).encode("utf-8")
    ).hexdigest()[:16]
    return {
        "schema_version": 1,
        "revision": revision,
        "instance": instance_payload,
        "tags": tag_payload,
    }


def runtime_bundle(db: Session, instance_id: int | None = None) -> dict:
    from induhub.modules.driver.flow_builder import build_runtime

    query = select(DriverInstance).where(
        DriverInstance.status == "running",
        DriverInstance.runtime != "python",
    )
    if instance_id is not None:
        instance = db.get(DriverInstance, instance_id)
        if instance is None:
            raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
        if instance.status != "running":
            result = build_runtime([])
            result["custom_instances"] = []
            return result
        query = query.where(DriverInstance.id == instance_id)
    instances = db.scalars(query).all()
    pairs = []
    for instance in instances:
        driver = db.get(Driver, instance.driver_id)
        if driver is None:
            continue
        if (
            instance_id is None
            and settings.driver_host_per_instance
            and driver.protocol.lower() == "custom"
        ):
            continue
        if driver.protocol.lower() not in BUILDERS and not (
            instance.runtime == "python"
            and driver.protocol.lower() in PYTHON_RUNTIME_PROTOCOLS
        ) and not (
            driver.protocol.lower() == "custom" and instance.custom_flow
        ):
            continue
        tags = db.scalars(
            select(DriverTag).where(DriverTag.driver_instance_id == instance.id)
        ).all()
        pairs.append((instance, list(tags)))
    result = build_runtime(pairs)
    result["custom_instances"] = [
        {
            "id": instance.id,
            "name": instance.name,
            "device_code": instance.device_code,
        }
        for instance, _tags in pairs
        if instance.driver is not None
        and instance.driver.protocol.lower() == "custom"
        and isinstance(instance.custom_flow, list)
    ]
    return result


# --- external collectors -------------------------------------------------


def list_collectors(db: Session, tenant_id: int) -> list[Collector]:
    return db.scalars(
        select(Collector).where(Collector.tenant_id == tenant_id).order_by(Collector.id)
    ).all()


def create_collector(db: Session, tenant_id: int, payload: CollectorIn) -> tuple[Collector, str]:
    exists = db.scalar(
        select(Collector.id).where(
            Collector.tenant_id == tenant_id, Collector.code == payload.code
        )
    )
    if exists:
        raise AppError("CONFLICT_COLLECTOR", "采集器编码已存在", status_code=409)
    secret = secrets.token_urlsafe(24)
    collector = Collector(
        tenant_id=tenant_id,
        code=payload.code,
        name=payload.name,
        secret_hash=hash_password(secret),
    )
    db.add(collector)
    db.commit()
    db.refresh(collector)
    return collector, secret


def rotate_collector(db: Session, tenant_id: int, collector_id: int) -> tuple[Collector, str]:
    collector = db.get(Collector, collector_id)
    if collector is None or collector.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_COLLECTOR", "采集器不存在", status_code=404)
    secret = secrets.token_urlsafe(24)
    collector.secret_hash = hash_password(secret)
    db.commit()
    db.refresh(collector)
    return collector, secret


def delete_collector(db: Session, tenant_id: int, collector_id: int) -> None:
    collector = db.get(Collector, collector_id)
    if collector is None or collector.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_COLLECTOR", "采集器不存在", status_code=404)
    db.delete(collector)
    db.commit()


def authenticate_collector(db: Session, tenant_id: int, code: str, secret: str) -> Collector:
    collector = db.scalar(
        select(Collector).where(
            Collector.tenant_id == tenant_id,
            Collector.code == code,
            Collector.status == "active",
        )
    )
    if collector is None or not verify_password(secret, collector.secret_hash):
        raise AppError("AUTH_COLLECTOR_INVALID", "采集器认证失败", status_code=401)
    collector.last_seen_at = datetime.now(UTC)
    return collector


def collector_config(db: Session, tenant_id: int) -> dict:
    devices = db.scalars(
        select(Device).where(Device.tenant_id == tenant_id).order_by(Device.id)
    ).all()
    result = []
    for device in devices:
        points = db.scalars(
            select(Point).where(Point.device_id == device.id).order_by(Point.code)
        ).all()
        result.append(
            {
                "code": device.code,
                "name": device.name,
                "points": [
                    {"code": point.code, "name": point.name, "data_type": point.data_type}
                    for point in points
                ],
            }
        )
    return {"devices": result}


def collector_readings(
    db: Session, tenant_id: int, payload: dict
) -> dict:
    device_code = str(payload.get("device_code") or "").strip()
    rows = payload.get("readings")
    if not device_code or not isinstance(rows, list) or not rows:
        raise _bad("device_code 和 readings 不能为空")
    device = db.scalar(
        select(Device).where(Device.tenant_id == tenant_id, Device.code == device_code)
    )
    if device is None:
        raise AppError("INGEST_UNKNOWN_DEVICE", "设备不存在", status_code=404)
    points = {point.code: point for point in db.scalars(
        select(Point).where(Point.device_id == device.id)
    ).all()}
    readings = []
    for row in rows:
        if not isinstance(row, dict):
            raise _bad("readings 每项必须是对象")
        code = str(row.get("point") or row.get("point_code") or "").strip()
        if code not in points:
            raise _bad(f"未登记的点位：{code}")
        ts = row.get("ts") or datetime.now(UTC).isoformat()
        quality = row.get("quality") or "GOOD"
        norm = normalize_payload(
            {"points": {code: row.get("value")}, "ts": ts, "quality": quality}
        )[0]
        readings.append(norm)
    accepted = write_readings(db, device, readings)
    return {"accepted": accepted}
