"""BACnet/IP client driver using bacpypes3 ReadProperty."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_BAD, QUALITY_GOOD, Frame, Reading, TagConfig


def parse_bacnet_address(address: str) -> tuple[str, str]:
    """Return ``(object_identifier, property_identifier)``."""
    raw = (address or "").strip()
    if not raw:
        raise DriverError("BACnet 地址不能为空")
    if ":" in raw:
        object_id, prop = raw.rsplit(":", 1)
        if not object_id or not prop:
            raise DriverError(f"BACnet 地址不合法: {address}")
        return object_id.strip(), prop.strip()
    return raw, "present-value"


class BacnetDriver(Driver):
    protocol = "bacnet"

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.host = str(config.get("host") or "").strip()
        self.port = int(config.get("port") or 47808)
        self.local_address = str(config.get("local_address") or "0.0.0.0")
        self.local_port = int(config.get("local_port") or 0)
        self.timeout = float(config.get("timeout") or 5)
        if not self.host:
            raise DriverError("BACnet 数据源缺少 host")
        self._app = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        from bacpypes3.app import Application
        from bacpypes3.local.device import DeviceObject
        from bacpypes3.local.networkport import NetworkPortObject
        from bacpypes3.pdu import IPv4Address

        device = DeviceObject(
            objectIdentifier="device,999",
            objectName="InduHub Collector",
            vendorIdentifier=999,
        )
        port = NetworkPortObject(
            IPv4Address(f"{self.local_address}:{self.local_port}"),
            objectIdentifier="network-port,1",
            objectName="InduHub BACnet Port",
        )
        self._app = Application.from_object_list([device, port])
        # Let the UDP endpoint finish binding before the first request.
        await asyncio.sleep(0.1)

    async def close(self) -> None:
        if self._app is not None:
            self._app.close()
            self._app = None

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        if self._app is None:
            raise DriverError("BACnet connection is not open")
        async with self._lock:
            readings: list[Reading] = []
            for tag in tags:
                started = datetime.now(UTC)
                try:
                    object_id, prop = parse_bacnet_address(tag.address)
                    value = await asyncio.wait_for(
                        self._app.read_property(
                            f"{self.host}:{self.port}", object_id, prop
                        ),
                        timeout=self.timeout,
                    )
                    readings.append(
                        Reading(tag.point_code, value, QUALITY_GOOD, started)
                    )
                    self.frames.append(
                        Frame(
                            direction="rx",
                            protocol=self.protocol,
                            data=f"{tag.address}={value!r}",
                            duration_ms=round(
                                (datetime.now(UTC) - started).total_seconds()
                                * 1000,
                                1,
                            ),
                        )
                    )
                except Exception as exc:
                    readings.append(
                        Reading(tag.point_code, None, QUALITY_BAD, started)
                    )
                    self.frames.append(
                        Frame(
                            direction="rx",
                            protocol=self.protocol,
                            data=tag.address,
                            error=str(exc)[:200],
                        )
                    )
            return readings
