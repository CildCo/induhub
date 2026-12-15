"""Throwaway Phase 0 spike: Modbus TCP read/write, coalescing, raw frames.

Not production code. Run with: python -I backend/tests/spikes/modbus_spike.py
"""

from __future__ import annotations

import socket
import struct
import threading
import time
from dataclasses import dataclass

HOST = "127.0.0.1"
PORT = 15020
REGISTERS = 2000


class ModbusServer(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.registers = [0] * REGISTERS
        self.ready = threading.Event()
        self._sock: socket.socket | None = None

    def run(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOST, PORT))
        server.listen(8)
        self._sock = server
        self.ready.set()
        while True:
            conn, _ = server.accept()
            threading.Thread(
                target=self._serve, args=(conn,), daemon=True
            ).start()

    def stop(self) -> None:
        if self._sock is not None:
            self._sock.close()

    def _serve(self, conn: socket.socket) -> None:
        with conn:
            while True:
                header = conn.recv(7)
                if len(header) < 7:
                    return
                tx, proto, length, unit = struct.unpack(">HHHB", header)
                if proto != 0:
                    return
                pdu = conn.recv(length - 1)
                if not pdu:
                    return
                func = pdu[0]
                if func == 3:
                    start, qty = struct.unpack(">HH", pdu[1:5])
                    values = self.registers[start : start + qty]
                    body = struct.pack(">B", qty * 2) + b"".join(
                        struct.pack(">H", value) for value in values
                    )
                    resp = bytes([3]) + body
                elif func == 6:
                    addr, value = struct.unpack(">HH", pdu[1:5])
                    self.registers[addr] = value
                    resp = bytes([6]) + pdu[1:5]
                elif func == 16:
                    addr, qty = struct.unpack(">HH", pdu[1:5])
                    count = pdu[5]
                    values = [
                        struct.unpack(">H", pdu[6 + i : 8 + i])[0]
                        for i in range(0, count, 2)
                    ]
                    self.registers[addr : addr + qty] = values[:qty]
                    resp = bytes([16]) + pdu[1:5]
                else:
                    resp = bytes([func | 0x80, 1])
                payload = struct.pack(
                    ">HHHB", tx, 0, len(resp) + 1, unit
                ) + resp
                conn.sendall(payload)


@dataclass
class Frame:
    direction: str
    data: bytes

    def hex(self) -> str:
        return self.data.hex(" ").upper()


class ModbusClient:
    def __init__(self) -> None:
        self.sock = socket.create_connection((HOST, PORT), timeout=5)
        self.tx = 0
        self.frames: list[Frame] = []

    def close(self) -> None:
        self.sock.close()

    def _request(self, pdu: bytes) -> bytes:
        self.tx = (self.tx + 1) & 0xFFFF
        packet = struct.pack(">HHHB", self.tx, 0, len(pdu) + 1, 1) + pdu
        self.frames.append(Frame("tx", packet))
        self.sock.sendall(packet)
        header = self._recv(7)
        _tx, _proto, length, _unit = struct.unpack(">HHHB", header)
        body = self._recv(length - 1)
        self.frames.append(Frame("rx", header + body))
        if body[0] & 0x80:
            raise RuntimeError(f"modbus exception {body[1]}")
        return body

    def _recv(self, size: int) -> bytes:
        chunks = []
        remaining = size
        while remaining > 0:
            chunk = self.sock.recv(remaining)
            if not chunk:
                raise RuntimeError("connection closed")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def read_holding(self, start: int, quantity: int) -> list[int]:
        body = self._request(struct.pack(">BHH", 3, start, quantity))
        count = body[1]
        return [
            struct.unpack(">H", body[2 + i : 4 + i])[0]
            for i in range(0, count, 2)
        ]

    def write_single(self, address: int, value: int) -> None:
        self._request(struct.pack(">BHH", 6, address, value))

    def write_multiple(self, start: int, values: list[int]) -> None:
        payload = b"".join(struct.pack(">H", value) for value in values)
        pdu = struct.pack(">BHHB", 16, start, len(values), len(payload)) + payload
        self._request(pdu)


def coalesce(addresses: list[int], max_registers: int = 125) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for address in sorted(set(addresses)):
        if ranges and address == ranges[-1][0] + ranges[-1][1] and ranges[-1][1] < max_registers:
            start, count = ranges[-1]
            ranges[-1] = (start, count + 1)
        else:
            ranges.append((address, 1))
    return ranges


def run() -> None:
    server = ModbusServer()
    server.start()
    server.ready.wait(5)
    for index in range(REGISTERS):
        server.registers[index] = index % 1000

    client = ModbusClient()
    tags = list(range(1000))
    ranges = coalesce(tags)
    print(f"tags={len(tags)} ranges={len(ranges)}")

    started = time.perf_counter()
    cycles = 20
    read_values = 0
    for _ in range(cycles):
        for start, count in ranges:
            read_values += len(client.read_holding(start, count))
    elapsed = time.perf_counter() - started
    print(
        f"read_cycles={cycles} values={read_values} elapsed={elapsed:.3f}s "
        f"tags_per_second={read_values / elapsed:.0f}"
    )

    client.write_single(10, 4321)
    assert client.read_holding(10, 1) == [4321], "single write readback failed"
    client.write_multiple(20, [11, 22, 33])
    assert client.read_holding(20, 3) == [11, 22, 33], "multi write readback failed"
    print("write_readback=ok")

    print("raw_frames:")
    for frame in client.frames[:4]:
        print(f"  {frame.direction} {frame.hex()}")

    # Two independent workers: one fails, the other keeps reading.
    results: list[int] = []
    errors: list[str] = []

    def worker(name: str, fail: bool) -> None:
        reader = ModbusClient()
        try:
            for _ in range(5):
                if fail:
                    raise RuntimeError(f"{name} simulated failure")
                results.append(reader.read_holding(0, 10)[0])
                time.sleep(0.01)
        except Exception as exc:
            errors.append(str(exc))
        finally:
            reader.close()

    first = threading.Thread(target=worker, args=("a", True))
    second = threading.Thread(target=worker, args=("b", False))
    first.start()
    second.start()
    first.join()
    second.join()
    print(f"isolation=failed_workers:{len(errors)} healthy_reads:{len(results)}")

    client.close()
    server.stop()


if __name__ == "__main__":
    run()
