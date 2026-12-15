"""MQTT Bridge subscription driver for the Python collector runtime."""

from __future__ import annotations

import json
import ssl
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import aiomqtt
from aiomqtt import TLSParameters

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_GOOD, Frame, Reading, TagConfig
from induhub.collector.paths import resolve_path
from induhub.collector.timeutil import payload_timestamp


class MqttBridgeDriver(Driver):
    protocol = "mqtt"
    supports_subscription = True
    force_subscription = True

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.broker = str(config.get("broker") or "").strip()
        self.topic = str(config.get("topic") or "").strip()
        if not self.broker or not self.topic:
            raise DriverError("MQTT Bridge 数据源缺少 broker 或 topic")
        self.port = int(config.get("port") or 1883)
        self.username = str(config.get("username") or "")
        self.password = str(config.get("password") or "")
        self.tls = bool(config.get("tls"))
        self.ca_cert = str(config.get("ca_cert") or "")
        self.client_cert = str(config.get("client_cert") or "")
        self.client_key = str(config.get("client_key") or "")
        self.tls_insecure = bool(config.get("tls_insecure"))
        self._client: aiomqtt.Client | None = None

    def _kwargs(self) -> dict:
        kwargs = {
            "hostname": self.broker,
            "port": self.port,
            "identifier": f"induhub-bridge-{uuid4().hex[:12]}",
        }
        if self.username:
            kwargs["username"] = self.username
            kwargs["password"] = self.password
        if self.tls:
            kwargs["tls_params"] = TLSParameters(
                ca_certs=self.ca_cert or None,
                certfile=self.client_cert or None,
                keyfile=self.client_key or None,
                cert_reqs=ssl.CERT_NONE if self.tls_insecure else None,
            )
            kwargs["tls_insecure"] = self.tls_insecure
        return kwargs

    async def connect(self) -> None:
        client = aiomqtt.Client(**self._kwargs())
        try:
            await client.__aenter__()
            await client.subscribe(self.topic, qos=1)
        except Exception as exc:
            try:
                await client.__aexit__(None, None, None)
            except Exception:
                pass
            raise DriverError(f"MQTT connect failed: {exc}") from exc
        self._client = client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.__aexit__(None, None, None)
            except Exception:
                pass

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        raise DriverError("MQTT Bridge 使用订阅模式")

    async def subscribe(
        self, tags: list[TagConfig]
    ) -> AsyncIterator[list[Reading]]:
        client = self._client
        if client is None:
            raise DriverError("MQTT connection is not open")
        async for message in client.messages:
            raw = bytes(message.payload)
            readings = self._readings_from_payload(raw, tags)
            self.frames.append(
                Frame(
                    direction="up",
                    protocol=self.protocol,
                    data=f"{message.topic} {len(raw)}B",
                )
            )
            if readings:
                yield readings

    @staticmethod
    def _readings_from_payload(
        raw: bytes, tags: list[TagConfig]
    ) -> list[Reading]:
        try:
            payload = json.loads(raw.decode("utf-8"))
            text = None
        except (UnicodeDecodeError, ValueError):
            payload = None
            text = raw.decode("utf-8", "replace")[:2000]
        now = datetime.now(UTC)
        source_ts = payload_timestamp(payload, now)
        readings: list[Reading] = []
        for tag in tags:
            if payload is not None:
                value = resolve_path(payload, tag.address)
            elif tag.address in {"", "$", "payload"}:
                value = text
            else:
                value = None
            if value is None:
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = value * tag.scale + tag.offset
            readings.append(
                Reading(
                    point_code=tag.point_code,
                    value=value,
                    quality=QUALITY_GOOD,
                    source_ts=source_ts if tag.timestamp_source == "source" else now,
                    raw={"path": tag.address},
                )
            )
        return readings
