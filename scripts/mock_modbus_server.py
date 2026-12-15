"""Local Modbus TCP mock server for the InduHub Modbus driver package.

The server implements function code 3 for reads plus 6/16 for writes as a
single-unit responder. It is a standard-library-only development helper: it
does not claim protocol completeness, authentication, or hardware parity, and
it must never be exposed outside a loopback development environment.

Each request is logged on one line. Unsupported function codes are rejected with
exception code 1 (illegal function); malformed PDUs or quantities outside
1–125 are rejected with exception code 3 (illegal data value); reads whose
window exceeds the two configured registers are rejected with exception code 2
(illegal data address).

The server exposes two registers, so a read window must satisfy
``start + quantity <= 2``. The driver package maps the largest register offset
it needs; ``INDUHUB_MODBUS_QUANTITY`` must therefore exceed that offset.

    python scripts/mock_modbus_server.py
    python scripts/mock_modbus_server.py --port 15020 --temperature 23.5 --humidity 45

The default temperature (23.5) and humidity (45.0) are published as two
big-endian registers scaled by 10, matching ``drivers/modbus-tcp/registers.json``
(``temperature`` offset 0 scale 0.1, ``humidity`` offset 1 scale 0.1).
"""

from __future__ import annotations

import argparse
import socketserver
import struct

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 15020
DEFAULT_TEMPERATURE = 23.5
DEFAULT_HUMIDITY = 45.0
MAX_QUANTITY = 125

FUNCTION_READ_HOLDING_REGISTERS = 3
EXCEPTION_ILLEGAL_FUNCTION = 1
EXCEPTION_ILLEGAL_DATA_ADDRESS = 2
EXCEPTION_ILLEGAL_DATA_VALUE = 3

DEFAULT_REGISTERS = (
    round(DEFAULT_TEMPERATURE * 10),
    round(DEFAULT_HUMIDITY * 10),
)


def _recv_exact(sock, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("client closed the connection")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class MockModbusHandler(socketserver.BaseRequestHandler):
    """Serve one TCP connection, handling any number of function 3 requests."""

    def handle(self) -> None:
        self.request.settimeout(10)
        while True:
            try:
                header = _recv_exact(self.request, 7)
            except (ConnectionError, OSError):
                return
            transaction_id, protocol_id, length, unit_id = struct.unpack(
                ">HHHB", header
            )
            if protocol_id != 0 or length < 2:
                return
            try:
                pdu = _recv_exact(self.request, length - 1)
            except (ConnectionError, OSError):
                return

            function = pdu[0]
            if function == 3:
                if len(pdu) != 5:
                    self._log(unit_id, function, None, None, "exception 3")
                    self.request.sendall(
                        self._exception(
                            transaction_id, unit_id, function, EXCEPTION_ILLEGAL_DATA_VALUE
                        )
                    )
                    continue
                start, quantity = struct.unpack(">HH", pdu[1:5])
                registers = self.server.registers
                if quantity < 1 or quantity > MAX_QUANTITY:
                    self._log(unit_id, function, start, quantity, "exception 3")
                    self.request.sendall(
                        self._exception(
                            transaction_id, unit_id, function, EXCEPTION_ILLEGAL_DATA_VALUE
                        )
                    )
                    continue
                if start + quantity > len(registers):
                    self._log(unit_id, function, start, quantity, "exception 2")
                    self.request.sendall(
                        self._exception(
                            transaction_id,
                            unit_id,
                            function,
                            EXCEPTION_ILLEGAL_DATA_ADDRESS,
                        )
                    )
                    continue
                data = b"".join(
                    struct.pack(">H", registers[index])
                    for index in range(start, start + quantity)
                )
                body = struct.pack(">BB", function, len(data)) + data
                self.request.sendall(
                    struct.pack(">HHHB", transaction_id, 0, 1 + len(body), unit_id)
                    + body
                )
                self._log(unit_id, function, start, quantity, "ok")
                continue

            if function == 6:
                if len(pdu) != 5:
                    self._log(unit_id, function, None, None, "exception 3")
                    self.request.sendall(
                        self._exception(
                            transaction_id, unit_id, function, EXCEPTION_ILLEGAL_DATA_VALUE
                        )
                    )
                    continue
                start, value = struct.unpack(">HH", pdu[1:5])
                if start >= len(self.server.registers):
                    self._log(unit_id, function, start, 1, "exception 2")
                    self.request.sendall(
                        self._exception(
                            transaction_id,
                            unit_id,
                            function,
                            EXCEPTION_ILLEGAL_DATA_ADDRESS,
                        )
                    )
                    continue
                self.server.registers[start] = value
                body = bytes([function]) + pdu[1:5]
                self.request.sendall(
                    struct.pack(">HHHB", transaction_id, 0, 1 + len(body), unit_id)
                    + body
                )
                self._log(unit_id, function, start, 1, "ok")
                continue

            if function == 16:
                if len(pdu) < 6:
                    self._log(unit_id, function, None, None, "exception 3")
                    self.request.sendall(
                        self._exception(
                            transaction_id, unit_id, function, EXCEPTION_ILLEGAL_DATA_VALUE
                        )
                    )
                    continue
                start, quantity, byte_count = struct.unpack(">HHB", pdu[1:6])
                if byte_count != quantity * 2 or len(pdu) != 6 + byte_count:
                    self._log(unit_id, function, start, quantity, "exception 3")
                    self.request.sendall(
                        self._exception(
                            transaction_id, unit_id, function, EXCEPTION_ILLEGAL_DATA_VALUE
                        )
                    )
                    continue
                if start + quantity > len(self.server.registers):
                    self._log(unit_id, function, start, quantity, "exception 2")
                    self.request.sendall(
                        self._exception(
                            transaction_id,
                            unit_id,
                            function,
                            EXCEPTION_ILLEGAL_DATA_ADDRESS,
                        )
                    )
                    continue
                values = [
                    struct.unpack(">H", pdu[6 + index : 8 + index])[0]
                    for index in range(0, byte_count, 2)
                ]
                self.server.registers[start : start + quantity] = values
                body = bytes([function]) + pdu[1:5]
                self.request.sendall(
                    struct.pack(">HHHB", transaction_id, 0, 1 + len(body), unit_id)
                    + body
                )
                self._log(unit_id, function, start, quantity, "ok")
                continue

            if function != FUNCTION_READ_HOLDING_REGISTERS:
                self._log(unit_id, function, None, None, "exception 1")
                self.request.sendall(
                    self._exception(
                        transaction_id, unit_id, function, EXCEPTION_ILLEGAL_FUNCTION
                    )
                )
                continue

    @staticmethod
    def _exception(
        transaction_id: int, unit_id: int, function: int, code: int
    ) -> bytes:
        body = struct.pack(">BB", function | 0x80, code)
        return struct.pack(">HHHB", transaction_id, 0, 1 + len(body), unit_id) + body

    @staticmethod
    def _log(
        unit_id: int,
        function: int,
        start: int | None,
        quantity: int | None,
        outcome: str,
    ) -> None:
        if start is None:
            detail = f"unit={unit_id} fc={function} {outcome}"
        else:
            detail = (
                f"unit={unit_id} fc={function} start={start} "
                f"quantity={quantity} {outcome}"
            )
        print(f"mock-modbus: {detail}", flush=True)


class MockModbusServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], registers: tuple[int, ...]):
        self.registers = list(registers)
        super().__init__(address, MockModbusHandler)


def build_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    temperature: float = DEFAULT_TEMPERATURE,
    humidity: float = DEFAULT_HUMIDITY,
) -> MockModbusServer:
    registers = (
        round(temperature * 10) & 0xFFFF,
        round(humidity * 10) & 0xFFFF,
    )
    return MockModbusServer((host, port), registers)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Loopback Modbus TCP function 3 mock server (development only)."
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="bind address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="TCP port")
    parser.add_argument(
        "--temperature",
        type=float,
        default=DEFAULT_TEMPERATURE,
        help="first register value in engineering units (scaled by 10)",
    )
    parser.add_argument(
        "--humidity",
        type=float,
        default=DEFAULT_HUMIDITY,
        help="second register value in engineering units (scaled by 10)",
    )
    args = parser.parse_args(argv)

    server = build_server(args.host, args.port, args.temperature, args.humidity)
    host, port = server.server_address[:2]
    print(
        f"mock-modbus: listening on {host}:{port} "
        f"temperature={args.temperature} humidity={args.humidity}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
