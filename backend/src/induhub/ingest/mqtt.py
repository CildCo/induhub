import asyncio
import json
import logging
from contextlib import suppress
from datetime import UTC, datetime

import aiomqtt
from sqlalchemy import select

import induhub.models  # noqa: F401
from induhub.core.config import settings
from induhub.core.db import SessionLocal
from induhub.core.errors import AppError
from induhub.core.mqtt_topics import parse_topic
from induhub.ingest.normalize import normalize_payload
from induhub.modules.command.models import DeviceCommand
from induhub.modules.command.service import handle_reply
from induhub.modules.device.models import Device
from induhub.modules.device.service import has_active_credential
from induhub.modules.driver.internal_ingest import (
    INTERNAL_HEALTH_TOPIC,
    INTERNAL_LOG_TOPIC,
    INTERNAL_READINGS_BATCH_TOPIC,
    INTERNAL_READINGS_TOPIC,
    INTERNAL_TRACE_TOPIC,
    INTERNAL_WRITE_RESULT_TOPIC,
    handle_driver_health,
    handle_internal_driver_log,
    handle_internal_reading,
    handle_internal_readings_batch,
    handle_internal_trace,
    handle_internal_write_result,
)
from induhub.modules.event.service import record_event
from induhub.modules.outbox.models import MqttOutbox
from induhub.modules.shadow.service import update_reported
from induhub.modules.telemetry.service import write_readings
from induhub.modules.tenant.models import Tenant

logger = logging.getLogger("induhub.ingest.mqtt")

HANDLED_TYPES = {"telemetry", "event", "shadow/reported", "command_reply"}

# Internal topics are only reachable by the platform MQTT account (see the
# ACL endpoint); they are matched before device topic parsing.
INTERNAL_HANDLERS = {
    INTERNAL_READINGS_TOPIC: handle_internal_reading,
    INTERNAL_READINGS_BATCH_TOPIC: handle_internal_readings_batch,
    INTERNAL_HEALTH_TOPIC: handle_driver_health,
    INTERNAL_TRACE_TOPIC: handle_internal_trace,
    INTERNAL_WRITE_RESULT_TOPIC: handle_internal_write_result,
    INTERNAL_LOG_TOPIC: handle_internal_driver_log,
}

SUBSCRIPTIONS = (
    "iot/v1/+/telemetry",
    "iot/v1/+/event",
    "iot/v1/+/shadow/reported",
    "iot/v1/+/command_reply",
    "iot/v1/+/+/telemetry",
    "iot/v1/+/+/event",
    "iot/v1/+/+/shadow/reported",
    "iot/v1/+/+/command_reply",
    INTERNAL_READINGS_TOPIC,
    INTERNAL_READINGS_BATCH_TOPIC,
    INTERNAL_HEALTH_TOPIC,
    INTERNAL_TRACE_TOPIC,
    INTERNAL_WRITE_RESULT_TOPIC,
    INTERNAL_LOG_TOPIC,
)

PUBLISH_INTERVAL_SECONDS = 1.0


def _decode_body(payload: bytes) -> dict:
    body = json.loads(payload.decode("utf-8"))
    if not isinstance(body, dict):
        raise ValueError("payload must be a JSON object")
    return body


def _handle_internal_message(db, topic: str, handler, payload: bytes) -> int:
    """Run a trusted ``iot.internal.*`` handler and log rejections.

    The broker ACL already restricts these topics to the platform account, so
    no device credential is checked here. Validation failures are logged and
    reported as zero accepted messages rather than retried.
    """
    body = None
    try:
        body = _decode_body(payload)
        accepted = handler(db, body)
    except AppError as exc:
        db.rollback()
        logger.warning(
            "mqtt rejected internal topic=%s code=%s instance=%s device=%s",
            topic,
            exc.code,
            (body or {}).get("driver_instance_id"),
            (body or {}).get("device_code"),
        )
        return 0
    except Exception as exc:
        db.rollback()
        logger.warning(
            "mqtt rejected internal topic=%s error=%s instance=%s",
            topic,
            exc,
            (body or {}).get("driver_instance_id"),
        )
        return 0
    logger.info("mqtt accepted internal topic=%s accepted=%d", topic, accepted)
    return accepted


def handle_mqtt_message(db, topic: str, payload: bytes) -> int:
    """Dispatch one MQTT message and return the accepted count (0 on rejection).

    Internal ``iot.internal.*`` topics are handled first with the platform
    handler and never go through device topic parsing. Device telemetry is
    normalized into readings, ``shadow/reported`` merges into the device
    shadow, ``event`` stores one device event and ``command_reply`` updates
    the referenced command. Device-published downlink topics
    (``shadow/desired``, ``shadow/delta``, ``command``) are skipped.
    """
    internal_handler = INTERNAL_HANDLERS.get(topic)
    if internal_handler is not None:
        return _handle_internal_message(db, topic, internal_handler, payload)
    if topic.startswith("iot.internal"):
        logger.warning("mqtt rejected: unknown internal topic=%s", topic)
        return 0

    identity = parse_topic(topic)
    if identity is None:
        logger.warning("mqtt rejected: bad topic=%s", topic)
        return 0
    if identity.message_type not in HANDLED_TYPES:
        logger.debug(
            "mqtt skipped unhandled type=%s topic=%s", identity.message_type, topic
        )
        return 0

    tenant = db.scalar(select(Tenant).where(Tenant.code == identity.tenant_code))
    if tenant is None or tenant.status != "active":
        logger.warning(
            "mqtt rejected: unknown or inactive tenant=%s", identity.tenant_code
        )
        return 0
    device = db.scalar(
        select(Device).where(
            Device.tenant_id == tenant.id,
            Device.code == identity.device_code,
        )
    )
    if device is None:
        logger.warning("mqtt rejected: unknown device=%s", identity.device_code)
        return 0
    if device.lifecycle_status != "active":
        logger.warning("mqtt rejected: device inactive device=%s", identity.device_code)
        return 0
    if not has_active_credential(db, device.id):
        logger.warning(
            "mqtt rejected: no active credential device=%s", identity.device_code
        )
        return 0

    try:
        body = _decode_body(payload)
        if identity.message_type == "telemetry":
            accepted = write_readings(db, device, normalize_payload(body))
        elif identity.message_type == "shadow/reported":
            update_reported(db, device, body)
            accepted = 1
        elif identity.message_type == "command_reply":
            accepted = handle_reply(db, device, body)
        else:
            accepted = record_event(db, device, body)
    except Exception as exc:
        db.rollback()
        logger.warning(
            "mqtt rejected: type=%s device=%s error=%s",
            identity.message_type,
            identity.device_code,
            exc,
        )
        return 0

    logger.info(
        "mqtt accepted type=%s device=%s accepted=%d",
        identity.message_type,
        identity.device_code,
        accepted,
    )
    return accepted


async def publish_outbox(client, db_factory, limit: int = 50) -> int:
    """Publish pending outbox rows in id order and return how many succeeded.

    Each row is committed on its own. A publish failure increments
    ``attempts``/``last_error`` and leaves ``published_at`` unset so the row is
    retried on the next pass.

    A row referencing a command is only sent while that command is still
    ``pending``. Missing or already-terminal commands (cancelled, timed out or
    replied) win over the queued publish: the row is marked published without
    contacting the broker and is not counted. After a successful command
    publish the command moves to ``sent`` when it is still pending; the outbox
    row keeps its reference for auditing.
    """
    published = 0
    with db_factory() as db:
        rows = db.scalars(
            select(MqttOutbox)
            .where(MqttOutbox.published_at.is_(None))
            .order_by(MqttOutbox.id)
            .limit(limit)
        ).all()
        for row in rows:
            command = None
            if row.reference_type == "command":
                command = (
                    db.get(DeviceCommand, row.reference_id)
                    if row.reference_id is not None
                    else None
                )
                if command is None or command.status != "pending":
                    row.published_at = datetime.now(UTC)
                    row.last_error = None
                    db.commit()
                    logger.info(
                        "mqtt outbox skipped command row=%s reason=%s",
                        row.id,
                        "missing" if command is None else command.status,
                    )
                    continue
            try:
                await client.publish(
                    row.topic,
                    json.dumps(row.payload, ensure_ascii=False),
                    qos=row.qos,
                    retain=row.retain,
                )
            except Exception as exc:
                row.attempts = (row.attempts or 0) + 1
                row.last_error = (str(exc) or exc.__class__.__name__)[:512]
                db.commit()
                logger.warning(
                    "mqtt outbox publish failed id=%s error=%s", row.id, exc
                )
                continue
            row.published_at = datetime.now(UTC)
            row.last_error = None
            sent_transition = False
            if command is not None:
                # A cancel may have won the race while the broker call was in
                # flight; re-read the row under a lock before promoting it.
                db.refresh(command, with_for_update=True)
                if command.status == "pending":
                    command.status = "sent"
                    sent_transition = True
            db.commit()
            if sent_transition:
                device = db.get(Device, command.device_id)
                if device is not None:
                    from induhub.modules.command.service import run_command_hook

                    run_command_hook(
                        db, device, command, command.status
                    )
            published += 1
    return published


async def _publish_loop(client) -> None:
    """Continuously drain the outbox while the MQTT connection is open."""
    while True:
        try:
            await publish_outbox(client, SessionLocal, limit=50)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("mqtt outbox pass failed error=%s", exc)
        await asyncio.sleep(PUBLISH_INTERVAL_SECONDS)


async def run_mqtt_subscriber() -> None:
    while True:
        try:
            async with aiomqtt.Client(
                hostname=settings.mqtt_host,
                port=settings.mqtt_port,
                username=settings.mqtt_username,
                password=settings.mqtt_password,
            ) as client:
                for pattern in SUBSCRIPTIONS:
                    await client.subscribe(pattern, qos=1)
                publisher = asyncio.create_task(
                    _publish_loop(client), name="mqtt-outbox-publisher"
                )
                try:
                    async for message in client.messages:
                        with SessionLocal() as db:
                            handle_mqtt_message(
                                db, str(message.topic), message.payload
                            )
                finally:
                    publisher.cancel()
                    with suppress(Exception, asyncio.CancelledError):
                        await publisher
        except Exception as exc:
            logger.warning("mqtt subscriber reconnecting after error=%s", exc)
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(run_mqtt_subscriber())
