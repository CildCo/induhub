"""EtherNet/IP (Allen-Bradley / Logix) poll driver."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from pycomm3 import LogixDriver

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_BAD, QUALITY_GOOD, Frame, Reading, TagConfig


class EtherNetIpDriver(Driver):
    protocol = "ethernet-ip"

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.host = str(config.get("host") or "").strip()
        self.port = int(config.get("port") or 44818)
        self.slot = int(config.get("slot") or 0)
        self.timeout = float(config.get("timeout") or 5)
        if not self.host:
            raise DriverError("EtherNet/IP 数据源缺少 host")
        self.path = f"{self.host}/{self.slot}"
        self._plc: LogixDriver | None = None
        self._lock = asyncio.Lock()

    def _open(self) -> LogixDriver:
        plc = LogixDriver(self.path, timeout=self.timeout, init_tags=False)
        plc.open()
        return plc

    async def connect(self) -> None:
        self._plc = await asyncio.to_thread(self._open)

    async def close(self) -> None:
        if self._plc is not None:
            await asyncio.to_thread(self._plc.close)
            self._plc = None

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        async with self._lock:
            return await asyncio.to_thread(self._read_sync, tags)

    def _read_sync(self, tags: list[TagConfig]) -> list[Reading]:
        if self._plc is None:
            raise DriverError("EtherNet/IP connection is not open")
        now = datetime.now(UTC)
        try:
            results = self._plc.read(*[tag.address for tag in tags])
        except Exception as exc:
            self.frames.append(
                Frame(
                    direction="rx",
                    protocol=self.protocol,
                    data=",".join(tag.address for tag in tags),
                    error=str(exc)[:200],
                )
            )
            return [
                Reading(tag.point_code, None, QUALITY_BAD, now) for tag in tags
            ]
        if not isinstance(results, list):
            results = [results]
        readings: list[Reading] = []
        for tag, result in zip(tags, results, strict=False):
            if getattr(result, "error", None):
                readings.append(
                    Reading(tag.point_code, None, QUALITY_BAD, now)
                )
                self.frames.append(
                    Frame(
                        direction="rx",
                        protocol=self.protocol,
                        data=tag.address,
                        error=str(result.error)[:200],
                    )
                )
            else:
                readings.append(
                    Reading(tag.point_code, result.value, QUALITY_GOOD, now)
                )
                self.frames.append(
                    Frame(
                        direction="rx",
                        protocol=self.protocol,
                        data=f"{tag.address}={result.value!r}",
                    )
                )
        return readings

    async def write(self, writes: list[dict]) -> list[dict]:
        async with self._lock:
            return await asyncio.to_thread(self._write_sync, writes)

    def _write_sync(self, writes: list[dict]) -> list[dict]:
        if self._plc is None:
            raise DriverError("EtherNet/IP connection is not open")
        results: list[dict] = []
        for item in writes:
            try:
                result = self._plc.write(
                    (str(item.get("address")), item.get("value"))
                )
                ok = not getattr(result, "error", None)
                results.append(
                    {
                        "write_id": item.get("write_id"),
                        "status": "verified" if ok else "failed",
                        "readback": getattr(result, "value", None),
                        "error": getattr(result, "error", None),
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        "write_id": item.get("write_id"),
                        "status": "failed",
                        "error": str(exc)[:200],
                    }
                )
        return results
