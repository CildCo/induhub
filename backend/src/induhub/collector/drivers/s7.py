"""Siemens S7 read driver for the 1.0 collector runtime."""

from __future__ import annotations

import asyncio
import re
import struct
from datetime import UTC, datetime

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_GOOD, Frame, Reading, TagConfig

_DB = re.compile(r"^(?:DB(?P<db>\d+)\.)?DB(?P<kind>[XBWD])(?P<offset>\d+)(?:\.(?P<bit>[0-7]))?$")
_AREA = re.compile(r"^(?P<area>[MIQ])(?P<offset>\d+)\.(?P<bit>[0-7])$")


def parse_s7_address(address: str) -> tuple[str, int | None, int, str, int | None]:
    """Return (area, db_number, offset, kind, bit)."""
    raw = (address or "").strip().upper().replace(" ", "")
    match = _DB.fullmatch(raw)
    if match:
        kind = match.group("kind")
        db = int(match.group("db")) if match.group("db") else 0
        offset = int(match.group("offset"))
        bit = int(match.group("bit")) if match.group("bit") is not None else None
        return "DB", db, offset, kind, bit
    match = _AREA.fullmatch(raw)
    if match:
        return match.group("area"), None, int(match.group("offset")), "X", int(match.group("bit"))
    raise DriverError(f"unsupported S7 address: {address}")


def _size(kind: str, data_type: str) -> int:
    if kind == "X":
        return 1
    if kind == "B":
        return 1
    if kind == "W":
        return 2
    if kind == "D":
        return 4
    normalized = data_type.lower()
    if normalized in {"int16", "uint16", "word", "int"}:
        return 2
    if normalized in {"int32", "uint32", "dword", "dint", "real", "float32"}:
        return 4
    raise DriverError(f"unsupported S7 data type: {data_type}")


class S7Driver(Driver):
    protocol = "s7"

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.address = str(config.get("ip_address") or config.get("host") or "").strip()
        if not self.address:
            raise DriverError("S7 数据源缺少 IP 地址")
        self.rack = int(config.get("rack_number", 0))
        self.slot = int(config.get("slot_number", 1))
        self._client = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect_sync)

    async def close(self) -> None:
        await asyncio.to_thread(self._close_sync)

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        async with self._lock:
            return await asyncio.to_thread(self._read_sync, tags)

    async def write(self, writes: list[dict]) -> list[dict]:
        async with self._lock:
            return await asyncio.to_thread(self._write_sync, writes)

    def _connect_sync(self) -> None:
        import snap7

        self._close_sync()
        client = snap7.client.Client()
        try:
            client.connect(self.address, self.rack, self.slot)
        except Exception as exc:
            raise DriverError(f"S7 connect failed: {exc}") from exc
        self._client = client

    def _close_sync(self) -> None:
        if self._client is not None:
            try:
                self._client.disconnect()
            except Exception:
                pass
            finally:
                self._client = None

    def _read_sync(self, tags: list[TagConfig]) -> list[Reading]:
        if self._client is None:
            raise DriverError("S7 connection is not open")
        now = datetime.now(UTC)
        readings: list[Reading] = []
        for area, db, start, end, group in _group_s7(tags):
            began = datetime.now(UTC)
            size = end - start
            try:
                if area == "DB":
                    data = self._client.db_read(db, start, size)
                else:
                    import snap7.types

                    area_map = {
                        "M": snap7.types.Areas.MK,
                        "I": snap7.types.Areas.PE,
                        "Q": snap7.types.Areas.PA,
                    }
                    data = self._client.read_area(area_map[area], 0, start, size)
            except Exception as exc:
                raise DriverError(
                    f"S7 read {area}{db or ''}:{start}+{size} failed: {exc}"
                ) from exc
            elapsed = (datetime.now(UTC) - began).total_seconds() * 1000
            self.frames.append(
                Frame(
                    direction="up",
                    protocol=self.protocol,
                    data=(
                        f"{area}{db or ''}:{start}+{size}B -> "
                        f"{data[:32].hex()}{'...' if len(data) > 32 else ''}"
                    ),
                    duration_ms=round(elapsed, 3),
                )
            )
            for tag in group:
                _, _, offset, kind, bit = parse_s7_address(tag.address)
                tag_size = _size(kind, tag.data_type)
                relative = offset - start
                value = _decode(
                    data[relative : relative + tag_size],
                    kind,
                    tag.data_type,
                    bit,
                )
                if isinstance(value, (int, float)):
                    value = value * tag.scale + tag.offset
                readings.append(
                    Reading(
                        point_code=tag.point_code,
                        value=value,
                        quality=QUALITY_GOOD,
                        source_ts=now,
                        raw={
                            "address": tag.address,
                            "bytes": data[relative : relative + tag_size].hex(),
                        },
                    )
                )
        return readings


    def _write_sync(self, writes: list[dict]) -> list[dict]:
        if self._client is None:
            raise DriverError("S7 connection is not open")
        results: list[dict] = []
        for item in writes:
            address = str(item.get("address") or "")
            data_type = str(item.get("data_type") or "")
            value = item.get("value")
            area, db, offset, kind, bit = parse_s7_address(address)
            if kind == "X" or str(data_type).lower() == "bool":
                current = self._read_bytes(area, db, offset, 1)
                byte = current[0]
                if bit is None:
                    raise DriverError("bit address requires a bit index")
                byte = (byte | (1 << bit)) if bool(value) else (byte & ~(1 << bit))
                payload = bytes([byte])
            else:
                scale = float(item.get("scale") or 1.0)
                shift = float(item.get("offset") or 0.0)
                if scale:
                    value = (float(value) - shift) / scale
                payload = _encode(value, kind, data_type)
            self._write_bytes(area, db, offset, payload)
            self.frames.append(
                Frame(
                    direction="down",
                    protocol=self.protocol,
                    data=f"{area}{db or ''}:{offset}+{len(payload)}B {payload.hex()}",
                )
            )
            self.frames.append(
                Frame(
                    direction="up",
                    protocol=self.protocol,
                    data=f"{area}{db or ''}:{offset} write ok",
                )
            )
            results.append({"address": address, "ok": True})
        return results

    def _read_bytes(self, area: str, db: int | None, start: int, size: int) -> bytes:
        assert self._client is not None
        if area == "DB":
            return bytes(self._client.db_read(db, start, size))
        import snap7.types

        area_map = {
            "M": snap7.types.Areas.MK,
            "I": snap7.types.Areas.PE,
            "Q": snap7.types.Areas.PA,
        }
        return bytes(self._client.read_area(area_map[area], 0, start, size))

    def _write_bytes(
        self, area: str, db: int | None, start: int, data: bytes
    ) -> None:
        assert self._client is not None
        if area == "DB":
            self._client.db_write(db, start, data)
            return
        import snap7.types

        area_map = {
            "M": snap7.types.Areas.MK,
            "I": snap7.types.Areas.PE,
            "Q": snap7.types.Areas.PA,
        }
        self._client.write_area(area_map[area], 0, start, data)


def _group_s7(tags: list[TagConfig]):
    """Group tags into contiguous DB/area byte ranges (max 512 bytes)."""
    grouped: dict[tuple[str, int | None], list[tuple[int, int, TagConfig]]] = {}
    for tag in tags:
        area, db, offset, kind, _bit = parse_s7_address(tag.address)
        size = _size(kind, tag.data_type)
        grouped.setdefault((area, db), []).append((offset, offset + size, tag))
    result = []
    for (area, db), items in grouped.items():
        items.sort(key=lambda item: item[0])
        start, end, group = items[0][0], items[0][1], [items[0][2]]
        for offset, tag_end, tag in items[1:]:
            if tag_end - start <= 512 and offset <= end + 32:
                end = max(end, tag_end)
                group.append(tag)
            else:
                result.append((area, db, start, end, group))
                start, end, group = offset, tag_end, [tag]
        result.append((area, db, start, end, group))
    return result


def _encode(value, kind: str, data_type: str) -> bytes:
    if kind == "X" or data_type.lower() == "bool":
        return bytes([1 if value else 0])
    if kind == "B":
        return struct.pack(">B", int(value) & 0xFF)
    if kind == "W":
        if data_type.lower() == "int16":
            return struct.pack(">h", int(value))
        return struct.pack(">H", int(value) & 0xFFFF)
    if kind == "D":
        normalized = data_type.lower()
        if normalized in {"real", "float32"}:
            return struct.pack(">f", float(value))
        if normalized in {"int32", "dint"}:
            return struct.pack(">i", int(value))
        return struct.pack(">I", int(value) & 0xFFFFFFFF)
    raise DriverError(f"unsupported S7 write type: {data_type}")


def _decode(data: bytes, kind: str, data_type: str, bit: int | None):
    if kind == "X" or data_type.lower() == "bool":
        if bit is None:
            raise DriverError("bit address requires a bit index")
        return bool(data[0] & (1 << bit))
    normalized = data_type.lower()
    if len(data) == 1:
        return struct.unpack(">B", data)[0]
    if len(data) == 2:
        if normalized == "int16":
            return struct.unpack(">h", data)[0]
        if normalized in {"uint16", "word"}:
            return struct.unpack(">H", data)[0]
        return struct.unpack(">H", data)[0]
    if normalized in {"real", "float32"}:
        return struct.unpack(">f", data)[0]
    if normalized in {"int32", "dint"}:
        return struct.unpack(">i", data)[0]
    return struct.unpack(">I", data)[0]
