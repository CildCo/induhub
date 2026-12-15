"""OPC UA driver for the Python collector runtime."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import (
    QUALITY_BAD,
    QUALITY_GOOD,
    Frame,
    Reading,
    TagConfig,
)
from induhub.collector.timeutil import parse_timestamp

_SECURITY_POLICIES = {
    "Basic128Rsa15": "Basic128Rsa15",
    "Basic256": "Basic256",
    "Basic256Sha256": "Basic256Sha256",
    "Aes128Sha256RsaOaep": "Aes128Sha256RsaOaep",
    "Aes256Sha256RsaPss": "Aes256Sha256RsaPss",
}


class OpcUaDriver(Driver):
    protocol = "opcua"
    supports_subscription = True

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.endpoint = str(config.get("endpoint") or "").strip()
        if not self.endpoint.startswith(("opc.tcp://", "opc.https://")):
            raise DriverError("OPC UA 端点必须以 opc.tcp:// 开头")
        self.username = str(config.get("username") or "")
        self.password = str(config.get("password") or "")
        self.security_policy = str(config.get("security_policy") or "None")
        self.security_mode = str(config.get("security_mode") or "None")
        self.certificate = str(config.get("certificate") or "")
        self.private_key = str(config.get("private_key") or "")
        self.timeout = float(config.get("timeout") or 10)
        self._client = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        from asyncua import Client, ua

        client = Client(url=self.endpoint, timeout=self.timeout)
        if self.username:
            client.set_user(self.username)
            if self.password:
                client.set_password(self.password)
        if self.security_policy != "None":
            from asyncua.crypto import security_policies

            policy_name = _SECURITY_POLICIES.get(self.security_policy)
            if policy_name is None:
                raise DriverError(
                    f"unsupported OPC UA security policy: {self.security_policy}"
                )
            if not self.certificate or not self.private_key:
                raise DriverError("OPC UA 加密连接需要证书和私钥")
            mode = (
                ua.MessageSecurityMode.None_
                if self.security_mode == "None"
                else getattr(ua.MessageSecurityMode, self.security_mode, None)
            )
            if mode is None:
                raise DriverError(
                    f"unsupported OPC UA security mode: {self.security_mode}"
                )
            client.set_security(
                getattr(security_policies, policy_name),
                self.certificate,
                self.private_key,
                mode=mode,
            )
        try:
            await client.connect()
        except Exception as exc:
            raise DriverError(f"OPC UA connect failed: {exc}") from exc
        self._client = client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        async with self._lock:
            return await self._read(tags)

    async def _read(self, tags: list[TagConfig]) -> list[Reading]:
        if self._client is None:
            raise DriverError("OPC UA connection is not open")
        now = datetime.now(UTC)
        readings: list[Reading] = []
        for tag in tags:
            node = self._client.get_node(tag.address)
            try:
                data = await node.read_data_value()
            except Exception as exc:
                raise DriverError(f"OPC UA read {tag.address} failed: {exc}") from exc
            value = data.Value.Value if data.Value is not None else None
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = value * tag.scale + tag.offset
            quality = _quality(data.StatusCode)
            source_ts = now
            if tag.timestamp_source == "source":
                source_ts = parse_timestamp(data.SourceTimestamp, now)
            readings.append(
                Reading(
                    point_code=tag.point_code,
                    value=value,
                    quality=quality,
                    source_ts=source_ts,
                    raw={"address": tag.address},
                )
            )
            self.frames.append(
                Frame(
                    direction="up",
                    protocol=self.protocol,
                    data=f"read {tag.address} -> {value!r}",
                )
            )
        return readings

    async def write(self, writes: list[dict]) -> list[dict]:
        async with self._lock:
            if self._client is None:
                raise DriverError("OPC UA connection is not open")
            results: list[dict] = []
            for item in writes:
                address = str(item.get("address") or "")
                value = item.get("value")
                node = self._client.get_node(address)
                try:
                    await node.write_value(value)
                except Exception as exc:
                    raise DriverError(
                        f"OPC UA write {address} failed: {exc}"
                    ) from exc
                self.frames.append(
                    Frame(
                        direction="down",
                        protocol=self.protocol,
                        data=f"write {address} = {value!r}",
                    )
                )
                results.append({"address": address, "ok": True})
            return results

    async def subscribe(
        self, tags: list[TagConfig]
    ) -> AsyncIterator[list[Reading]]:
        if self._client is None:
            raise DriverError("OPC UA connection is not open")
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        by_node: dict[str, TagConfig] = {
            str(self._client.get_node(tag.address).nodeid): tag for tag in tags
        }

        class Handler:
            def datachange_notification(self, node, val, data) -> None:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                queue.put_nowait((node, val, data))

        nodes = [self._client.get_node(tag.address) for tag in tags]
        subscription = await self._client.create_subscription(1000, Handler())
        await subscription.subscribe_data_change(nodes)
        try:
            while True:
                node, value, data = await queue.get()
                key = str(node.nodeid)
                tag = by_node.get(key)
                if tag is None:
                    continue
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    value = value * tag.scale + tag.offset
                status = None
                try:
                    status = data.monitored_item.Value.StatusCode
                except Exception:
                    pass
                yield [
                    Reading(
                        point_code=tag.point_code,
                        value=value,
                        quality=_quality(status),
                        source_ts=datetime.now(UTC),
                        raw={"address": tag.address, "subscription": True},
                    )
                ]
        finally:
            try:
                await subscription.delete()
            except Exception:
                pass


def _quality(status) -> str:
    if status is None:
        return QUALITY_GOOD
    try:
        from asyncua import ua

        if ua.StatusCode(status).is_good():
            return QUALITY_GOOD
    except Exception:
        pass
    return QUALITY_BAD
