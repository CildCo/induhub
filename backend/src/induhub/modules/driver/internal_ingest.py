"""Internal reading and health ingest for driver hosts (P1-C1).

Driver hosts publish normalized readings and health on ``iot.internal.*``
using the platform MQTT account. Device secrets are not part of this
contract; the tenant/instance boundary is enforced here before readings are
delegated to the shared telemetry writer.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.ingest.normalize import normalize_payload
from induhub.modules.device.models import Device
from induhub.modules.driver import trace
from induhub.modules.driver.models import (
    DriverHealth,
    DriverIngestBatch,
    DriverInstance,
    DriverLog,
)
from induhub.modules.point.models import Point
from induhub.modules.telemetry.models import Reading
from induhub.modules.telemetry.service import write_readings
from induhub.modules.tenant.models import Tenant

INTERNAL_READINGS_TOPIC = "iot.internal.readings"
INTERNAL_READINGS_BATCH_TOPIC = "iot.internal.readings.batch"
INTERNAL_HEALTH_TOPIC = "iot.internal.driver-health"
INTERNAL_TRACE_TOPIC = "iot.internal.trace"
INTERNAL_WRITE_RESULT_TOPIC = "iot.internal.write-result"
INTERNAL_LOG_TOPIC = "iot.internal.driver-log"

# Health reports carry the driver's own status; the instance only has the
# ``running``/``error`` states. ``connected`` is the documented driver health
# value for a healthy host and maps onto ``running``.
HEALTH_STATUSES = ("running", "connected", "error")
INSTANCE_STATUS_BY_HEALTH = {
    "running": "running",
    "connected": "running",
    "error": "error",
}
MAX_LAST_ERROR = 512
MAX_BATCH_READINGS = 2000


def _bad_payload(message: str, **details) -> AppError:
    return AppError("INGEST_BAD_PAYLOAD", message, status_code=422, details=details)


def _require_positive_int(payload: dict, key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise _bad_payload(f"{key} 必须是正整数", field=key)
    return value


def _require_code(payload: dict, key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _bad_payload(f"{key} 必须是非空字符串", field=key)
    return value


def _active_tenant(db: Session, tenant_id: int) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise AppError("AUTH_TENANT_INVALID", "租户不存在或已停用", status_code=403)
    return tenant


def _instance_for_tenant(
    db: Session, instance_id: int, tenant_id: int
) -> DriverInstance:
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("INGEST_UNKNOWN_INSTANCE", "驱动实例不存在", status_code=404)
    if instance.tenant_id != tenant_id:
        raise AppError("PERM_DENIED", "驱动实例不属于该租户", status_code=403)
    return instance


def handle_internal_reading(db: Session, payload: dict) -> int:
    """Validate one driver reading and persist it through ``write_readings``.

    Returns 1 when a new reading is written and 0 when the same
    ``(device, point, timestamp)`` already exists. Invalid or out-of-tenant
    input raises :class:`AppError` before anything is written.
    """
    if not isinstance(payload, dict):
        raise _bad_payload("载荷必须是对象")
    tenant_id = _require_positive_int(payload, "tenant_id")
    instance_id = _require_positive_int(payload, "driver_instance_id")
    device_code = _require_code(payload, "device_code")
    point_code = _require_code(payload, "point_code")

    tenant = _active_tenant(db, tenant_id)
    instance = _instance_for_tenant(db, instance_id, tenant.id)
    if instance.status != "running":
        raise AppError(
            "INGEST_INSTANCE_NOT_RUNNING", "驱动实例未运行", status_code=403
        )
    trace.record(
        db,
        instance,
        "reading",
        {
            "device_code": device_code,
            "point_code": point_code,
            "value": payload.get("value"),
            "ts": payload.get("ts"),
            "quality": payload.get("quality"),
            "raw": payload.get("raw"),
        },
    )

    device = db.scalar(
        select(Device).where(
            Device.tenant_id == tenant.id,
            Device.code == device_code,
        )
    )
    if device is None:
        raise AppError("INGEST_UNKNOWN_DEVICE", "设备不存在", status_code=404)
    # ``write_readings`` enforces this too; checking here keeps the failure
    # before any payload parsing while preserving the same code and status.
    if device.lifecycle_status != "active":
        raise AppError("DEVICE_INACTIVE", "设备未激活或已停用", status_code=403)

    point = db.scalar(
        select(Point).where(
            Point.device_id == device.id,
            Point.code == point_code,
        )
    )
    if point is None:
        raise AppError(
            "INGEST_UNKNOWN_POINT",
            "测点不存在",
            status_code=422,
            details={"missing": [point_code]},
        )

    # Reuse the device-ingest normalizer for ISO/UTC timestamps, the
    # case-insensitive quality map (GOOD by default) and value type checks.
    normalized_payload = {"points": {point_code: payload.get("value")}}
    if "ts" in payload:
        normalized_payload["ts"] = payload["ts"]
    if "quality" in payload:
        normalized_payload["quality"] = payload["quality"]
    reading = normalize_payload(normalized_payload)[0]

    if db.get(Reading, (device.id, point.id, reading.device_ts)) is not None:
        db.commit()
        return 0
    return write_readings(db, device, [reading])


def handle_internal_readings_batch(db: Session, payload: dict) -> int:
    """Validate and persist a batch of normalized readings for one instance."""
    if not isinstance(payload, dict):
        raise _bad_payload("载荷必须是对象")
    tenant_id = _require_positive_int(payload, "tenant_id")
    instance_id = _require_positive_int(payload, "driver_instance_id")
    device_code = _require_code(payload, "device_code")
    items = payload.get("readings")
    if not isinstance(items, list) or not items:
        raise _bad_payload("readings 必须是非空数组", field="readings")
    if len(items) > MAX_BATCH_READINGS:
        raise _bad_payload(
            f"readings 不能超过 {MAX_BATCH_READINGS} 条", field="readings"
        )

    tenant = _active_tenant(db, tenant_id)
    instance = _instance_for_tenant(db, instance_id, tenant.id)
    if instance.status != "running":
        raise AppError(
            "INGEST_INSTANCE_NOT_RUNNING", "驱动实例未运行", status_code=403
        )
    device = db.scalar(
        select(Device).where(
            Device.tenant_id == tenant.id,
            Device.code == device_code,
        )
    )
    if device is None:
        raise AppError("INGEST_UNKNOWN_DEVICE", "设备不存在", status_code=404)
    if device.lifecycle_status != "active":
        raise AppError("DEVICE_INACTIVE", "设备未激活或已停用", status_code=403)

    batch_id = payload.get("batch_id")
    if batch_id is not None:
        if not isinstance(batch_id, str) or not batch_id.strip() or len(batch_id) > 64:
            raise _bad_payload("batch_id 必须是不超过 64 字符的字符串", field="batch_id")
        existing = db.scalar(
            select(DriverIngestBatch).where(
                DriverIngestBatch.batch_id == batch_id.strip()
            )
        )
        if existing is not None:
            if (
                existing.driver_instance_id != instance.id
                or existing.tenant_id != tenant.id
            ):
                raise AppError("PERM_DENIED", "批次不属于该实例", status_code=403)
            return 0
        db.add(
            DriverIngestBatch(
                batch_id=batch_id.strip(),
                tenant_id=tenant.id,
                driver_instance_id=instance.id,
                received_at=datetime.now(UTC),
            )
        )

    normalized = []
    for item in items:
        if not isinstance(item, dict):
            raise _bad_payload("readings 每一项必须是对象")
        point_code = _require_code(item, "point_code")
        ts = item.get("ts")
        if ts is None:
            raise _bad_payload("readings 每一项必须包含 ts", field="ts")
        normalized.extend(
            normalize_payload(
                {
                    "ts": ts,
                    "points": {point_code: item.get("value")},
                    "quality": item.get("quality", "GOOD"),
                }
            )
        )
    return write_readings(db, device, normalized)


def handle_internal_trace(db: Session, payload: dict) -> int:
    """Store one bounded raw/normalized trace event for a driver instance."""
    if not isinstance(payload, dict):
        raise _bad_payload("载荷必须是对象")
    tenant_id = _require_positive_int(payload, "tenant_id")
    instance_id = _require_positive_int(payload, "driver_instance_id")
    direction = payload.get("direction", "up")
    if direction not in {"up", "down"}:
        raise _bad_payload("direction 必须是 up/down", field="direction")
    kind = payload.get("kind")
    if not isinstance(kind, str) or not kind.strip() or len(kind) > 32:
        raise _bad_payload("kind 必须是非空字符串", field="kind")
    body = payload.get("payload")
    if not isinstance(body, dict):
        raise _bad_payload("payload 必须是对象", field="payload")

    tenant = _active_tenant(db, tenant_id)
    instance = _instance_for_tenant(db, instance_id, tenant.id)
    trace.record(db, instance, kind.strip(), body, direction=direction)
    db.commit()
    return 1


def handle_internal_write_result(db: Session, payload: dict) -> int:
    """Apply one collector write result to its pending request."""
    from induhub.modules.driver import write_service

    if not isinstance(payload, dict):
        raise _bad_payload("载荷必须是对象")
    return write_service.handle_result(db, payload)


def handle_internal_driver_log(db: Session, payload: dict) -> int:
    """Store one connector log line, keeping the newest 500 per instance."""
    if not isinstance(payload, dict):
        raise _bad_payload("载荷必须是对象")
    tenant_id = _require_positive_int(payload, "tenant_id")
    instance_id = _require_positive_int(payload, "driver_instance_id")
    level = str(payload.get("level") or "info").lower()
    if level not in {"debug", "info", "warning", "error"}:
        raise _bad_payload("level 必须是 debug/info/warning/error", field="level")
    message = str(payload.get("message") or "").strip()
    if not message:
        raise _bad_payload("message 不能为空", field="message")
    tenant = _active_tenant(db, tenant_id)
    instance = _instance_for_tenant(db, instance_id, tenant.id)
    db.add(
        DriverLog(
            tenant_id=tenant.id,
            driver_instance_id=instance.id,
            level=level,
            message=message[:512],
            created_at=datetime.now(UTC),
        )
    )
    db.flush()
    keep = select(DriverLog.id).where(
        DriverLog.driver_instance_id == instance.id
    ).order_by(DriverLog.id.desc()).limit(
        max(
            1,
            instance.log_retention_rows
            or settings.driver_log_retention_rows,
        )
    )
    cutoff = datetime.now(UTC) - timedelta(
        days=max(
            1,
            instance.log_retention_days
            or settings.driver_log_retention_days,
        )
    )
    db.execute(
        delete(DriverLog).where(
            DriverLog.driver_instance_id == instance.id,
            (DriverLog.id.not_in(keep)) | (DriverLog.created_at < cutoff),
        )
    )
    db.commit()
    return 1


def _buffer_rule(db: Session, tenant_id: int):
    from induhub.modules.rules.models import Rule

    rule = db.scalar(
        select(Rule).where(
            Rule.tenant_id == tenant_id,
            Rule.system_key == "collector_buffer",
        )
    )
    if rule is None:
        rule = Rule(
            tenant_id=tenant_id,
            name="采集器缓冲丢弃",
            note="系统规则: 采集器缓冲容量不足时产生告警。",
            enabled=True,
            trigger={"type": "telemetry"},
            condition={"type": "group", "logic": "and", "children": []},
            actions=[{"type": "alarm", "severity": "warning"}],
            severity="warning",
            system_key="collector_buffer",
        )
        db.add(rule)
        db.flush()
    return rule


def _sync_buffer_alarm(
    db: Session, instance: DriverInstance, metrics: dict
) -> None:
    from induhub.modules.rules import alarm_service
    from induhub.modules.rules.evaluator import alarm_fingerprint
    from induhub.modules.rules.models import Alarm

    buffer = metrics.get("buffer")
    dropped = 0
    depth = 0
    if isinstance(buffer, dict):
        try:
            dropped = max(0, int(buffer.get("dropped") or 0))
            depth = max(0, int(buffer.get("depth") or 0))
        except (TypeError, ValueError):
            return
    seen = int(instance.buffer_dropped_seen or 0)
    if dropped == seen:
        return
    instance.buffer_dropped_seen = dropped
    device = None
    if instance.device_code:
        device = db.scalar(
            select(Device).where(
                Device.tenant_id == instance.tenant_id,
                Device.code == instance.device_code,
            )
        )
    if device is None:
        db.commit()
        return
    rule = _buffer_rule(db, instance.tenant_id)
    labels = {"source": "collector-buffer", "instance_id": str(instance.id)}
    if dropped < seen and depth == 0:
        fingerprint = alarm_fingerprint(
            instance.tenant_id, rule.id, device.id, labels
        )
        alarm = db.scalar(
            select(Alarm).where(
                Alarm.tenant_id == instance.tenant_id,
                Alarm.rule_id == rule.id,
                Alarm.device_id == device.id,
                Alarm.fingerprint == fingerprint,
                Alarm.status != "resolved",
            )
        )
        if alarm is not None:
            alarm_service.resolve(db, alarm, None, commit=False)
    elif dropped > seen:
        alarm_service.trigger_alarm(
            db,
            rule,
            device,
            {},
            f"采集器 {instance.name} 缓冲已丢弃 {dropped} 个最旧批次",
            labels,
        )
    db.commit()


def cleanup_ingest_batches(db: Session, days: int = 7) -> int:
    """Drop idempotency keys older than the replay window."""
    cutoff = datetime.now(UTC) - timedelta(days=max(1, days))
    result = db.execute(
        delete(DriverIngestBatch).where(DriverIngestBatch.received_at < cutoff)
    )
    db.commit()
    return int(result.rowcount or 0)


def _upsert_health(
    db: Session,
    instance: DriverInstance,
    status: str,
    last_error: str | None,
    metrics: dict,
) -> DriverHealth:
    health = db.scalar(
        select(DriverHealth).where(
            DriverHealth.driver_instance_id == instance.id
        )
    )
    if health is None:
        health = DriverHealth(
            tenant_id=instance.tenant_id,
            driver_instance_id=instance.id,
            status=status,
            last_error=last_error,
            metrics=metrics,
        )
        db.add(health)
        return health
    health.status = status
    health.last_error = last_error
    health.metrics = metrics
    return health


def handle_driver_health(db: Session, payload: dict) -> int:
    """Upsert driver health and mirror the status onto the instance.

    Accepted health statuses are ``running``, ``connected`` (both map to an
    instance status of ``running``) and ``error`` (maps to ``error``).
    Returns 1 on success and 0 when the instance is stopped; heartbeats for a
    stopped instance are ignored so an operator's stop is not undone.
    """
    if not isinstance(payload, dict):
        raise _bad_payload("载荷必须是对象")
    instance_id = _require_positive_int(payload, "driver_instance_id")

    raw_status = payload.get("status")
    if not isinstance(raw_status, str):
        raise AppError("INGEST_BAD_STATUS", "健康状态不合法", status_code=422)
    status = raw_status.strip().lower()
    if status not in HEALTH_STATUSES:
        raise AppError("INGEST_BAD_STATUS", "健康状态不合法", status_code=422)

    last_error = payload.get("last_error")
    if last_error is not None and not isinstance(last_error, str):
        raise _bad_payload("last_error 必须是字符串或 null", field="last_error")
    if last_error is not None:
        last_error = last_error[:MAX_LAST_ERROR]

    metrics = payload.get("metrics", {})
    if metrics is None:
        metrics = {}
    if not isinstance(metrics, dict):
        raise _bad_payload("metrics 必须是对象", field="metrics")

    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("INGEST_UNKNOWN_INSTANCE", "驱动实例不存在", status_code=404)
    _active_tenant(db, instance.tenant_id)
    # An explicit platform stop must win over host heartbeats: accepting a
    # connected/running report here would resurrect the instance.
    if instance.status == "stopped":
        return 0
    instance_status = INSTANCE_STATUS_BY_HEALTH[status]

    # Two workers may race to create the first health row; retry once against
    # the row the other request committed.
    for attempt in range(2):
        _upsert_health(db, instance, status, last_error, metrics)
        instance.status = instance_status
        trace.record(
            db,
            instance,
            "health",
            {
                "status": status,
                "last_error": last_error,
                "metrics": metrics,
            },
        )
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            reloaded = db.get(DriverInstance, instance_id)
            if reloaded is None:
                raise AppError(
                    "INGEST_UNKNOWN_INSTANCE", "驱动实例不存在", status_code=404
                ) from None
            instance = reloaded
            if attempt == 1:
                raise AppError(
                    "CONFLICT_DRIVER_HEALTH", "驱动健康状态更新冲突", status_code=409
                ) from None
    try:
        _sync_buffer_alarm(db, instance, metrics)
    except Exception:
        db.rollback()
    return 1
