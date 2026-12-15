"""IEC 60870-5-104 client driver using c104."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_BAD, QUALITY_GOOD, Frame, Reading, TagConfig

_TYPE_BY_DATA = {
    "bool": "M_SP_NA_1",
    "int": "M_ME_NA_1",
    "int16": "M_ME_NA_1",
    "uint16": "M_ME_NA_1",
    "real": "M_ME_NC_1",
    "float32": "M_ME_NC_1",
    "float64": "M_ME_NC_1",
}


def parse_iec104_address(address: str, data_type: str = "") -> tuple[str, int]:
    """Return ``(type_name, io_address)`` from ``TYPE:IOA`` or ``IOA``."""
    import c104

    raw = (address or "").strip()
    if not raw:
        raise DriverError("IEC104 地址不能为空")
    if ":" in raw:
        type_name, ioa = raw.rsplit(":", 1)
        type_name = type_name.strip().upper()
    else:
        type_name, ioa = _TYPE_BY_DATA.get(data_type.lower(), "M_ME_NC_1"), raw
    if not type_name.startswith(("M_", "C_")) or not hasattr(c104.Type, type_name):
        raise DriverError(f"IEC104 类型不合法: {type_name}")
    try:
        return type_name, int(ioa.strip())
    except ValueError as exc:
        raise DriverError(f"IEC104 信息对象地址不合法: {ioa}") from exc


class Iec104Driver(Driver):
    protocol = "iec104"

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.host = str(config.get("host") or "").strip()
        self.port = int(config.get("port") or 2404)
        self.common_address = int(config.get("common_address") or 1)
        self.timeout = float(config.get("timeout") or 10)
        if not self.host:
            raise DriverError("IEC104 数据源缺少 host")
        self._client = None
        self._station = None
        self._points: dict[int, object] = {}
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        import c104

        client = c104.Client()
        connection = client.add_connection(
            ip=self.host, port=self.port, init=c104.Init.NONE
        )
        station = connection.add_station(common_address=self.common_address)
        self._client = client
        self._station = station
        client.start()
        await asyncio.sleep(0.2)
        try:
            connection.interrogation(
                common_address=self.common_address,
                qualifier=c104.Qoi.station,
            )
        except Exception:
            # Interrogation is optional; spontaneous values still arrive.
            pass
        await asyncio.sleep(0.5)

    async def close(self) -> None:
        if self._client is not None:
            self._client.stop()
            self._client = None
            self._station = None
            self._points.clear()

    def _point(self, tag: TagConfig):
        import c104

        type_name, ioa = parse_iec104_address(tag.address, tag.data_type)
        point = self._points.get(ioa)
        if point is None:
            point = self._station.add_point(
                io_address=ioa, type=getattr(c104.Type, type_name)
            )
            self._points[ioa] = point
        return point

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        if self._client is None:
            raise DriverError("IEC104 connection is not open")
        async with self._lock:
            started_at = time.monotonic()
            readings: list[Reading] = []
            for tag in tags:
                started = datetime.now(UTC)
                try:
                    point = self._point(tag)
                    value = point.value
                    readings.append(
                        Reading(tag.point_code, value, QUALITY_GOOD, started)
                    )
                    self.frames.append(
                        Frame(
                            direction="rx",
                            protocol=self.protocol,
                            data=f"{tag.address}={value!r}",
                            duration_ms=round(
                                (time.monotonic() - started_at) * 1000, 1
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
