"""Modbus TCP driver for the 1.0 collector runtime."""

from __future__ import annotations

import asyncio
import socket
import struct
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_GOOD, Frame, Reading, TagConfig
from induhub.modules.driver.flow_builder import parse_modbus_address


@dataclass
class _Range:
    area: str
    start: int
    count: int
    tags: list[TagConfig]


class ModbusTcpDriver(Driver):
    protocol = "modbus-tcp"

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.host = str(config.get("host") or "").strip()
        self.port = int(config.get("port") or 502)
        self.unit_id = int(config.get("unit_id") or 1)
        if not self.host:
            raise DriverError("Modbus 数据源缺少 host")
        self._sock: socket.socket | None = None
        self._tx = 0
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
        self._close_sync()
        self._sock = socket.create_connection(
            (self.host, self.port), timeout=5
        )
        self._sock.settimeout(5)

    def _close_sync(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def _request(self, pdu: bytes, *, expect_read: bool) -> bytes:
        if self._sock is None:
            raise DriverError("Modbus connection is not open")
        self._tx = (self._tx + 1) & 0xFFFF
        packet = struct.pack(">HHHB", self._tx, 0, len(pdu) + 1, self.unit_id) + pdu
        started = time.perf_counter()
        try:
            self._sock.sendall(packet)
            header = self._recv(7)
            tx, proto, length, _unit = struct.unpack(">HHHB", header)
            if proto != 0 or tx != self._tx:
                raise DriverError("Modbus response header mismatch")
            body = self._recv(length - 1)
        except OSError as exc:
            self._frames_append(
                "tx", packet, time.perf_counter() - started, str(exc)
            )
            self._close_sync()
            raise DriverError(f"Modbus I/O error: {exc}") from exc
        elapsed = (time.perf_counter() - started) * 1000
        self._frames_append("tx", packet, elapsed)
        self._frames_append("rx", header + body, elapsed)
        if not body:
            raise DriverError("Modbus empty response")
        if body[0] & 0x80:
            raise DriverError(f"Modbus exception {body[1]}")
        return body

    def _recv(self, size: int) -> bytes:
        assert self._sock is not None
        chunks: list[bytes] = []
        remaining = size
        while remaining > 0:
            chunk = self._sock.recv(remaining)
            if not chunk:
                raise DriverError("Modbus connection closed")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _frames_append(
        self,
        direction: str,
        data: bytes,
        duration_ms: float,
        error: str | None = None,
    ) -> None:
        self.frames.append(
            Frame(
                direction=direction,
                protocol=self.protocol,
                data=data.hex(" ").upper(),
                duration_ms=round(duration_ms, 3),
                error=error,
            )
        )

    def _read_sync(self, tags: list[TagConfig]) -> list[Reading]:
        grouped = _group_ranges(tags)
        readings: list[Reading] = []
        now = datetime.now(UTC)
        for item in grouped:
            if item.area in {"Coil", "Input"}:
                body = self._request(
                    struct.pack(">BHH", 1 if item.area == "Coil" else 2, item.start, item.count),
                    expect_read=True,
                )
                bits = _decode_bits(body)
                for tag in item.tags:
                    _, offset, _, _ = parse_modbus_address(
                        tag.address, tag.data_type
                    )
                    value = bits[offset - item.start]
                    readings.append(
                        _reading(tag, value, now, {"bit": offset})
                    )
            else:
                function = 3 if item.area == "HoldingRegister" else 4
                body = self._request(
                    struct.pack(">BHH", function, item.start, item.count),
                    expect_read=True,
                )
                registers = _decode_registers(body, item.count)
                for tag in item.tags:
                    _, offset, quantity, decode = parse_modbus_address(
                        tag.address, tag.data_type
                    )
                    value = _decode_value(
                        registers[offset - item.start : offset - item.start + quantity],
                        decode,
                        tag.byte_order,
                        tag.word_order,
                        tag.bit,
                    )
                    if tag.bit is None:
                        value = value * tag.scale + tag.offset
                    start = offset - item.start
                    readings.append(
                        _reading(
                            tag,
                            value,
                            now,
                            {"registers": registers[start : start + quantity]},
                        )
                    )
        return readings

    def _write_sync(self, writes: list[dict]) -> list[dict]:
        results: list[dict] = []
        for item in writes:
            address = item.get("address")
            value = item.get("value")
            if not isinstance(address, str) or value is None:
                raise DriverError("write requires address and value")
            _node, offset, quantity, decode = parse_modbus_address(
                address, item.get("data_type") or "uint16"
            )
            if decode != "bool":
                scale = float(item.get("scale") or 1.0)
                shift = float(item.get("offset") or 0.0)
                if scale:
                    value = (float(value) - shift) / scale
            if decode == "bool":
                pdu = struct.pack(
                    ">BHH", 5, offset, 0xFF00 if bool(value) else 0x0000
                )
            else:
                raw = _encode_value(
                    value,
                    decode,
                    item.get("byte_order") or "big",
                    item.get("word_order") or "big",
                )
                if quantity == 1:
                    pdu = struct.pack(">BHH", 6, offset, struct.unpack(">H", raw)[0])
                else:
                    pdu = struct.pack(">BHHB", 16, offset, quantity, len(raw)) + raw
            self._request(pdu, expect_read=False)
            results.append({"address": address, "ok": True})
        return results


def _group_ranges(tags: list[TagConfig]) -> list[_Range]:
    ordered = sorted(
        tags,
        key=lambda tag: (
            parse_modbus_address(tag.address, tag.data_type)[0],
            parse_modbus_address(tag.address, tag.data_type)[1],
        ),
    )
    ranges: list[_Range] = []
    for tag in ordered:
        area, offset, quantity, _ = parse_modbus_address(tag.address, tag.data_type)
        if (
            ranges
            and ranges[-1].area == area
            and offset >= ranges[-1].start
            and offset + quantity <= ranges[-1].start + 125
            and offset <= ranges[-1].start + ranges[-1].count
        ):
            end = max(ranges[-1].start + ranges[-1].count, offset + quantity)
            ranges[-1].count = end - ranges[-1].start
            ranges[-1].tags.append(tag)
        else:
            ranges.append(_Range(area, offset, quantity, [tag]))
    return ranges


def _decode_registers(body: bytes, count: int) -> list[int]:
    byte_count = body[1]
    if byte_count != count * 2 or len(body) < 2 + byte_count:
        raise DriverError("Modbus register response has the wrong length")
    return [
        struct.unpack(">H", body[2 + index : 4 + index])[0]
        for index in range(0, byte_count, 2)
    ]


def _decode_bits(body: bytes) -> list[bool]:
    byte_count = body[1]
    bits: list[bool] = []
    for byte in body[2 : 2 + byte_count]:
        for bit in range(8):
            bits.append(bool(byte & (1 << bit)))
    return bits


def _decode_value(
    registers: list[int],
    decode: str,
    byte_order: str = "big",
    word_order: str = "big",
    bit: int | None = None,
):
    if decode == "bool":
        return bool(registers[0])
    chunks = [struct.pack(">H", item) for item in registers]
    if byte_order == "little":
        chunks = [chunk[::-1] for chunk in chunks]
    if word_order == "little":
        chunks = list(reversed(chunks))
    raw = b"".join(chunks)
    if decode == "uint16":
        value = struct.unpack(">H", raw[:2])[0]
    elif decode == "int16":
        value = struct.unpack(">h", raw[:2])[0]
    elif decode == "uint32":
        value = struct.unpack(">I", raw[:4])[0]
    elif decode == "int32":
        value = struct.unpack(">i", raw[:4])[0]
    elif decode == "float32":
        value = struct.unpack(">f", raw[:4])[0]
    elif decode == "float64":
        value = struct.unpack(">d", raw[:8])[0]
    else:
        raise DriverError(f"unsupported Modbus type {decode}")
    if bit is not None:
        return bool(int(value) & (1 << bit))
    return value


def _encode_value(
    value: object,
    decode: str,
    byte_order: str = "big",
    word_order: str = "big",
) -> bytes:
    if decode == "uint16":
        raw = struct.pack(">H", int(value) & 0xFFFF)
    elif decode == "int16":
        raw = struct.pack(">h", int(value))
    elif decode == "uint32":
        raw = struct.pack(">I", int(value) & 0xFFFFFFFF)
    elif decode == "int32":
        raw = struct.pack(">i", int(value))
    elif decode == "float32":
        raw = struct.pack(">f", float(value))
    elif decode == "float64":
        raw = struct.pack(">d", float(value))
    else:
        raise DriverError(f"unsupported Modbus type {decode}")
    chunks = [raw[index : index + 2] for index in range(0, len(raw), 2)]
    if byte_order == "little":
        chunks = [chunk[::-1] for chunk in chunks]
    if word_order == "little":
        chunks = list(reversed(chunks))
    return b"".join(chunks)


def _reading(
    tag: TagConfig,
    value: object,
    now: datetime,
    raw: dict,
) -> Reading:
    return Reading(
        point_code=tag.point_code,
        value=value,
        quality=QUALITY_GOOD,
        source_ts=now,
        raw=raw,
    )
