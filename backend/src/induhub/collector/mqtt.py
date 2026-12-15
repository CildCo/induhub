"""Thin MQTT publisher for the collector runtime."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiomqtt

from induhub.collector.config import RuntimeSettings

PUBLISH_TIMEOUT_SECONDS = 5.0
logger = logging.getLogger("induhub.collector.mqtt")


class MqttPublisher:
    def __init__(self, settings: RuntimeSettings) -> None:
        self.settings = settings
        self._client: aiomqtt.Client | None = None

    async def connect(self) -> None:
        if self._client is not None:
            return
        client = aiomqtt.Client(
            hostname=self.settings.mqtt_host,
            port=self.settings.mqtt_port,
            username=self.settings.mqtt_username or None,
            password=self.settings.mqtt_password or None,
            identifier=self.settings.mqtt_client_id,
        )
        await client.__aenter__()
        self._client = client
        logger.info("collector mqtt connected client_id=%s", self.settings.mqtt_client_id)

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.__aexit__(None, None, None)

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        await self.connect()
        assert self._client is not None
        try:
            await asyncio.wait_for(
                self._client.publish(
                    topic,
                    json.dumps(payload, ensure_ascii=False, default=str).encode(
                        "utf-8"
                    ),
                    qos=1,
                ),
                timeout=PUBLISH_TIMEOUT_SECONDS,
            )
        except Exception:
            await self.close()
            raise

    async def publish_readings(
        self,
        tenant_id: int,
        instance_id: int,
        device_code: str,
        readings: list[dict[str, Any]],
    ) -> None:
        await self.publish(
            "iot.internal.readings.batch",
            {
                "tenant_id": tenant_id,
                "driver_instance_id": instance_id,
                "device_code": device_code,
                "readings": readings,
            },
        )

    async def publish_health(
        self, instance_id: int, status: str, last_error: str | None, metrics: dict
    ) -> None:
        await self.publish(
            "iot.internal.driver-health",
            {
                "driver_instance_id": instance_id,
                "status": status,
                "last_error": last_error,
                "metrics": metrics,
            },
        )

    async def publish_trace(
        self,
        tenant_id: int,
        instance_id: int,
        direction: str,
        kind: str,
        payload: dict,
    ) -> None:
        await self.publish(
            "iot.internal.trace",
            {
                "tenant_id": tenant_id,
                "driver_instance_id": instance_id,
                "direction": direction,
                "kind": kind,
                "payload": payload,
            },
        )
