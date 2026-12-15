"""Driver Manager business logic: registration, instances and health.

Start/stop is state-only in P1-C1. The Node-RED host that actually launches
an instance arrives in P1-C2, so these operations only persist status and a
health row.
"""

from __future__ import annotations

import copy
import secrets
from datetime import UTC, datetime

from sqlalchemy import false, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query, Session

from induhub.core.crypto import decrypt_text, encrypt_text
from induhub.core.driver_manifest import validate_driver_manifest
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import ScopeContext, scoped_site, tenant_object_or_error
from induhub.modules.driver import provisioner
from induhub.modules.driver.models import (
    Driver,
    DriverChannel,
    DriverDeploy,
    DriverHealth,
    DriverIngestBatch,
    DriverInstance,
    DriverLog,
    DriverTag,
    DriverTraceEvent,
    DriverWrite,
)
from induhub.modules.driver.schemas import ChannelIn, DriverIn, InstanceIn
from induhub.modules.site.models import Site

REDACTED = "***"
SECRET_MARKERS = ("password", "secret", "token", "key", "credential", "authorization")


# --- config validation ---------------------------------------------------


def _type_matches(value, expected) -> bool:
    """Basic JSON-schema type check for the documented scalar/container types."""
    if isinstance(expected, list):
        return any(
            _type_matches(value, item) for item in expected if isinstance(item, str)
        )
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    # ``null`` and unknown JSON-schema types are not enforced in C1.
    return True


def _config_error(message: str, **details) -> None:
    raise AppError(
        "VALID_DRIVER_CONFIG",
        message,
        status_code=422,
        details={"field": "config", **details},
    )


def validate_instance_config(config: dict, schema: dict) -> None:
    """Validate instance config against a manifest ``config_schema``.

    Only the documented basics are enforced: ``required`` presence and the
    top-level ``properties`` types (string, integer, number, boolean, object,
    array). Extra config keys are allowed so driver-specific options can be
    added without a schema change.
    """
    if not isinstance(config, dict):
        _config_error("config 必须是对象")
    if not isinstance(schema, dict):
        return

    required = schema.get("required") or []
    if not isinstance(required, list):
        return  # manifest validation rejects this shape; stay defensive
    missing = [name for name in required if name not in config]
    if missing:
        _config_error("config 缺少必填字段", missing=missing)

    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return
    for name, subschema in properties.items():
        if name not in config or not isinstance(subschema, dict):
            continue
        expected = subschema.get("type")
        if expected is not None and not _type_matches(config[name], expected):
            _config_error("config 字段类型不匹配", key=name, expected=expected)


# --- redaction -----------------------------------------------------------


def redact_config(value):
    """Recursively mask values whose key contains a secret marker."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if isinstance(key, str) and any(
                marker in key.lower() for marker in SECRET_MARKERS
            ):
                result[key] = REDACTED
            else:
                result[key] = redact_config(item)
        return result
    if isinstance(value, list):
        return [redact_config(item) for item in value]
    return value


# --- drivers -------------------------------------------------------------


def _driver_conflict() -> AppError:
    return AppError("CONFLICT_DRIVER", "驱动编码与版本已存在", status_code=409)


def create_driver(db: Session, tenant_id: int, payload: DriverIn) -> Driver:
    manifest = validate_driver_manifest(payload.manifest)
    existing = (
        db.query(Driver.id)
        .filter(
            Driver.tenant_id == tenant_id,
            Driver.code == manifest["code"],
            Driver.version == manifest["version"],
        )
        .first()
    )
    if existing is not None:
        raise _driver_conflict()
    driver = Driver(
        tenant_id=tenant_id,
        code=manifest["code"],
        name=manifest["name"],
        version=manifest["version"],
        protocol=manifest["protocol"],
        manifest=manifest,
        package_uri=payload.package_uri,
        checksum=payload.checksum,
        status="active",
    )
    db.add(driver)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _driver_conflict() from None
    db.refresh(driver)
    return driver


def list_drivers(db: Session, tenant_id: int) -> list[Driver]:
    return (
        db.query(Driver)
        .filter(Driver.tenant_id == tenant_id)
        .order_by(Driver.id)
        .all()
    )


def get_driver(db: Session, driver_id: int, tenant_id: int) -> Driver:
    return tenant_object_or_error(
        db, Driver, driver_id, tenant_id, "NOT_FOUND_DRIVER", "驱动不存在"
    )


# --- instances -----------------------------------------------------------


def _scope_is_restricted(scope: ScopeContext | None) -> bool:
    return scope is not None and any(
        ids is not None
        for ids in (scope.site_ids, scope.asset_ids, scope.device_ids, scope.group_ids)
    )


def apply_instance_scope(
    query: Query, tenant_id: int, scope: ScopeContext | None
) -> Query:
    """Limit instances to the tenant and, when restricted, to permitted sites.

    The tenant filter is applied unconditionally so a missing scope can never
    widen a query across tenants. ``tenant_id`` is effectively required by
    the router permission dependency; a ``None`` value matches no rows.
    """
    query = query.filter(DriverInstance.tenant_id == tenant_id)
    if scope is None:
        return query
    if scope.site_ids is not None:
        query = query.filter(DriverInstance.site_id.in_(scope.site_ids))
    elif any(
        ids is not None
        for ids in (scope.asset_ids, scope.device_ids, scope.group_ids)
    ):
        # Only site scope applies to driver instances; other restricted
        # scopes must not silently widen to the whole tenant.
        query = query.filter(false())
    return query


def get_instance(
    db: Session, instance_id: int, principal: Principal
) -> DriverInstance:
    instance = tenant_object_or_error(
        db,
        DriverInstance,
        instance_id,
        principal.tenant_id,
        "NOT_FOUND_DRIVER_INSTANCE",
        "驱动实例不存在",
    )
    visible = apply_instance_scope(
        db.query(DriverInstance).filter(DriverInstance.id == instance_id),
        principal.tenant_id,
        principal.scope,
    ).first()
    if visible is None:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)
    return instance


def list_instances(db: Session, principal: Principal) -> list[DriverInstance]:
    query = apply_instance_scope(
        db.query(DriverInstance), principal.tenant_id, principal.scope
    )
    return query.order_by(DriverInstance.id).all()


def instance_tag_counts(db: Session, instance_ids: list[int]) -> dict[int, int]:
    """One grouped query so a list page never fans out per row."""
    if not instance_ids:
        return {}
    rows = (
        db.query(DriverTag.driver_instance_id, func.count(DriverTag.id))
        .filter(DriverTag.driver_instance_id.in_(instance_ids))
        .group_by(DriverTag.driver_instance_id)
        .all()
    )
    return {int(instance_id): int(count) for instance_id, count in rows}


def _issue_collector_token(instance: DriverInstance) -> str:
    token = "oc_" + secrets.token_urlsafe(32)
    instance.collector_token_cipher = encrypt_text(token)
    instance.collector_token_prefix = token[:11]
    instance.collector_token_rotated_at = datetime.now(UTC)
    return token


def collector_token_for(instance: DriverInstance) -> str | None:
    if not instance.collector_token_cipher:
        return None
    return decrypt_text(instance.collector_token_cipher)


def rotate_collector_token(
    db: Session, principal: Principal, instance_id: int
) -> tuple[DriverInstance, str]:
    instance = get_instance(db, instance_id, principal)
    token = _issue_collector_token(instance)
    db.commit()
    db.refresh(instance)
    return instance, token


PYTHON_PROTOCOLS = {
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


def switch_runtime(
    db: Session,
    principal: Principal,
    instance_id: int,
    runtime: str,
) -> DriverInstance:
    instance = get_instance(db, instance_id, principal)
    driver = db.get(Driver, instance.driver_id)
    if runtime == "python" and (
        driver is None or driver.protocol.lower() not in PYTHON_PROTOCOLS
    ):
        raise AppError(
            "VALID_DRIVER_RUNTIME",
            "该协议暂不支持 Python Collector",
            status_code=422,
        )
    instance.runtime = runtime
    instance.status = "stopped"
    instance.lease_owner = None
    instance.lease_expires_at = None
    db.commit()
    db.refresh(instance)
    if runtime != "node-red":
        provisioner.scale_host(instance.id, 0)
    return instance


def set_instance_resources(
    db: Session, principal: Principal, instance_id: int, resources: dict
) -> DriverInstance:
    instance = get_instance(db, instance_id, principal)
    instance.resources = dict(resources)
    db.commit()
    db.refresh(instance)
    if instance.runtime == "node-red" and instance.status == "running":
        driver = db.get(Driver, instance.driver_id)
        if driver is not None and driver.protocol.lower() == "custom":
            provisioner.ensure_host(
                instance.id,
                collector_token=collector_token_for(instance),
                node_package_ids=list(instance.node_package_ids or []),
                resources=instance.resources,
            )
    return instance


def create_instance(
    db: Session, principal: Principal, payload: InstanceIn
) -> tuple[DriverInstance, str]:
    driver = tenant_object_or_error(
        db,
        Driver,
        payload.driver_id,
        principal.tenant_id,
        "NOT_FOUND_DRIVER",
        "驱动不存在",
    )
    if payload.site_id is None and _scope_is_restricted(principal.scope):
        # A site/asset/device/group-restricted principal must not create a
        # tenant-level instance: it would fall outside every scoped query and
        # become an unmanageable orphan.
        raise AppError(
            "VALID_DRIVER_INSTANCE_SITE_REQUIRED",
            "受限范围必须指定站点",
            status_code=422,
        )
    if payload.site_id is not None:
        tenant_object_or_error(
            db,
            Site,
            payload.site_id,
            principal.tenant_id,
            "NOT_FOUND_SITE",
            "站点不存在",
        )
        if scoped_site(db, payload.site_id, principal.scope) is None:
            raise AppError("PERM_DENIED", "没有权限", status_code=403)

    channel = None
    merged_config = copy.deepcopy(payload.config)
    if payload.channel_id is not None:
        channel = tenant_object_or_error(
            db,
            DriverChannel,
            payload.channel_id,
            principal.tenant_id,
            "NOT_FOUND_CHANNEL",
            "连接通道不存在",
        )
        if channel.protocol != driver.protocol:
            raise AppError(
                "VALID_CHANNEL_PROTOCOL",
                "连接通道协议与驱动不一致",
                status_code=422,
            )
        overrides = {
            key: value
            for key, value in merged_config.items()
            if value not in ("", None, [], {})
        }
        merged_config = {**copy.deepcopy(channel.config), **overrides}
    validate_instance_config(
        merged_config, driver.manifest.get("config_schema", {})
    )

    existing = (
        db.query(DriverInstance.id)
        .filter(
            DriverInstance.tenant_id == principal.tenant_id,
            DriverInstance.name == payload.name,
        )
        .first()
    )
    if existing is not None:
        raise AppError("CONFLICT_DRIVER_INSTANCE", "驱动实例名称已存在", status_code=409)

    instance = DriverInstance(
        tenant_id=principal.tenant_id,
        driver_id=driver.id,
        site_id=payload.site_id,
        name=payload.name,
        device_code=payload.device_code,
        channel_id=channel.id if channel is not None else None,
        config=merged_config,
        runtime=payload.runtime,
        status="stopped",
    )
    token = _issue_collector_token(instance)
    db.add(instance)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_DRIVER_INSTANCE", "驱动实例名称已存在", status_code=409
        ) from None
    db.refresh(instance)
    return instance, token


def list_channels(db: Session, tenant_id: int) -> list[dict]:
    channels = (
        db.query(DriverChannel)
        .filter(DriverChannel.tenant_id == tenant_id)
        .order_by(DriverChannel.name)
        .all()
    )
    return [
        {
            "id": channel.id,
            "name": channel.name,
            "protocol": channel.protocol,
            "config": redact_config(channel.config or {}),
            "created_at": channel.created_at,
            "instance_count": db.query(DriverInstance)
            .filter(DriverInstance.channel_id == channel.id)
            .count(),
        }
        for channel in channels
    ]


def create_channel(db: Session, tenant_id: int, payload: ChannelIn) -> DriverChannel:
    protocol = payload.protocol.strip().lower()
    if not protocol:
        raise AppError("VALID_CHANNEL", "协议不能为空", status_code=422)
    if not isinstance(payload.config, dict):
        raise AppError("VALID_CHANNEL", "连接配置必须是对象", status_code=422)
    channel = DriverChannel(
        tenant_id=tenant_id,
        name=payload.name,
        protocol=protocol,
        config=copy.deepcopy(payload.config),
    )
    db.add(channel)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_CHANNEL", "连接通道名称已存在", status_code=409
        ) from None
    db.refresh(channel)
    return channel


def delete_channel(db: Session, tenant_id: int, channel_id: int) -> None:
    channel = tenant_object_or_error(
        db,
        DriverChannel,
        channel_id,
        tenant_id,
        "NOT_FOUND_CHANNEL",
        "连接通道不存在",
    )
    used = (
        db.query(DriverInstance)
        .filter(DriverInstance.channel_id == channel.id)
        .count()
    )
    if used:
        raise AppError(
            "CONFLICT_CHANNEL_IN_USE",
            "连接通道仍被采集器使用",
            status_code=409,
            details={"instances": used},
        )
    db.delete(channel)
    db.commit()


def _upsert_health(
    db: Session,
    instance: DriverInstance,
    status: str,
    *,
    clear_error: bool = False,
) -> DriverHealth:
    health = (
        db.query(DriverHealth)
        .filter(DriverHealth.driver_instance_id == instance.id)
        .first()
    )
    if health is None:
        health = DriverHealth(
            tenant_id=instance.tenant_id,
            driver_instance_id=instance.id,
            status=status,
            last_error=None,
            metrics={},
        )
        db.add(health)
        return health
    health.status = status
    if clear_error:
        health.last_error = None
    return health


def _save_instance_status(
    db: Session,
    instance: DriverInstance,
    status: str,
    *,
    clear_error: bool = False,
) -> DriverInstance:
    """Persist status plus its health row, retrying a concurrent first insert.

    Two starts racing on a fresh instance can both miss the health row and
    insert one; the unique constraint then surfaces as ``IntegrityError`` at
    commit. Roll back, reload, and update the row the other request created.
    """
    instance_id = instance.id
    for attempt in range(2):
        instance.status = status
        _upsert_health(db, instance, status, clear_error=clear_error)
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            reloaded = db.get(DriverInstance, instance_id)
            if reloaded is None:
                raise AppError(
                    "NOT_FOUND_DRIVER_INSTANCE", "驱动实例不存在", status_code=404
                ) from None
            instance = reloaded
            if attempt == 1:
                raise AppError(
                    "CONFLICT_DRIVER_HEALTH", "驱动健康状态更新冲突", status_code=409
                ) from None
    db.refresh(instance)
    return instance


def update_channel(
    db: Session, tenant_id: int, channel_id: int, payload: ChannelIn
) -> DriverChannel:
    channel = tenant_object_or_error(
        db,
        DriverChannel,
        channel_id,
        tenant_id,
        "NOT_FOUND_CHANNEL",
        "连接通道不存在",
    )
    protocol = payload.protocol.strip().lower()
    if not protocol:
        raise AppError("VALID_CHANNEL", "协议不能为空", status_code=422)
    if not isinstance(payload.config, dict):
        raise AppError("VALID_CHANNEL", "连接配置必须是对象", status_code=422)
    instances = (
        db.query(DriverInstance)
        .filter(DriverInstance.channel_id == channel.id)
        .all()
    )
    if protocol != channel.protocol and instances:
        raise AppError(
            "CONFLICT_CHANNEL_PROTOCOL",
            "通道仍被采集器使用, 不能修改协议",
            status_code=409,
            details={"instances": len(instances)},
        )
    old_config = channel.config or {}
    new_config = copy.deepcopy(payload.config)
    updated_configs: dict[int, dict] = {}
    for instance in instances:
        overrides = {
            key: value
            for key, value in (instance.config or {}).items()
            if old_config.get(key) != value
        }
        merged = {**copy.deepcopy(new_config), **overrides}
        driver = db.get(Driver, instance.driver_id)
        validate_instance_config(
            merged, (driver.manifest or {}).get("config_schema", {}) if driver else {}
        )
        updated_configs[instance.id] = merged
    channel.name = payload.name
    channel.protocol = protocol
    channel.config = new_config
    for instance in instances:
        instance.config = updated_configs[instance.id]
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_CHANNEL", "连接通道名称已存在", status_code=409
        ) from None
    db.refresh(channel)
    return channel


def start_instance(
    db: Session, principal: Principal, instance_id: int
) -> DriverInstance:
    instance = get_instance(db, instance_id, principal)
    driver = db.get(Driver, instance.driver_id)
    if driver is None or driver.status != "active":
        raise AppError("CONFLICT_DRIVER_INACTIVE", "驱动未激活", status_code=409)
    instance = _save_instance_status(db, instance, "running", clear_error=True)
    if instance.runtime == "node-red" and driver.protocol.lower() == "custom":
        provisioner.ensure_host(
            instance.id,
            collector_token=collector_token_for(instance),
            node_package_ids=list(instance.node_package_ids or []),
            resources=dict(instance.resources or {}),
        )
    return instance


def stop_instance(
    db: Session, principal: Principal, instance_id: int
) -> DriverInstance:
    instance = get_instance(db, instance_id, principal)
    instance = _save_instance_status(db, instance, "stopped")
    if instance.runtime == "node-red":
        provisioner.scale_host(instance.id, 0)
    return instance


def delete_instance(db: Session, principal: Principal, instance_id: int) -> None:
    instance = get_instance(db, instance_id, principal)
    for model in (
        DriverTraceEvent,
        DriverHealth,
        DriverTag,
        DriverWrite,
        DriverLog,
        DriverIngestBatch,
        DriverDeploy,
    ):
        db.query(model).filter(
            model.driver_instance_id == instance.id
        ).delete(synchronize_session=False)
    db.delete(instance)
    db.commit()
    if instance.runtime == "node-red":
        provisioner.remove_host(instance_id)


def get_health(
    db: Session, principal: Principal, instance_id: int
) -> DriverHealth:
    instance = get_instance(db, instance_id, principal)
    health = (
        db.query(DriverHealth)
        .filter(DriverHealth.driver_instance_id == instance.id)
        .first()
    )
    if health is None:
        raise AppError(
            "NOT_FOUND_DRIVER_HEALTH", "驱动健康状态不存在", status_code=404
        )
    return health
