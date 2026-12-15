"""Collector runtime driver tests (1.0)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import socket
import struct
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from induhub.collector.api import _parse_config
from induhub.collector.config import RuntimeSettings, supervisor_instances
from induhub.collector.drivers import create_driver
from induhub.collector.drivers.http_pull import HttpPullDriver
from induhub.collector.drivers.modbus import ModbusTcpDriver, _group_ranges
from induhub.collector.drivers.mqtt_bridge import MqttBridgeDriver
from induhub.collector.drivers.opcua import OpcUaDriver
from induhub.collector.drivers.s7 import S7Driver, _decode, _encode, parse_s7_address
from induhub.collector.models import (
    InstanceConfig,
    Reading,
    RuntimeConfig,
    TagConfig,
)
from induhub.collector.paths import resolve_path
from induhub.collector.runtime import CollectorRuntime
from induhub.collector.supervisor import (
    fetch_active_instances,
    fetch_instance_token,
    instance_buffer_path,
)


class FakeModbusServer(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.registers = [0] * 200
        self.ready = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(4)

    def run(self) -> None:
        self.ready.set()
        while True:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(
                target=self._serve, args=(conn,), daemon=True
            ).start()

    def _serve(self, conn: socket.socket) -> None:
        with conn:
            while True:
                header = conn.recv(7)
                if len(header) < 7:
                    return
                tx, _proto, length, unit = struct.unpack(">HHHB", header)
                pdu = conn.recv(length - 1)
                if not pdu:
                    return
                func = pdu[0]
                if func == 3:
                    start, count = struct.unpack(">HH", pdu[1:5])
                    body = bytes([3, count * 2]) + b"".join(
                        struct.pack(">H", self.registers[start + i])
                        for i in range(count)
                    )
                elif func == 6:
                    addr, value = struct.unpack(">HH", pdu[1:5])
                    self.registers[addr] = value
                    body = bytes([6]) + pdu[1:5]
                elif func == 16:
                    addr, count = struct.unpack(">HH", pdu[1:5])
                    byte_count = pdu[5]
                    values = [
                        struct.unpack(">H", pdu[6 + i : 8 + i])[0]
                        for i in range(0, byte_count, 2)
                    ]
                    self.registers[addr : addr + count] = values[:count]
                    body = bytes([16]) + pdu[1:5]
                else:
                    body = bytes([func | 0x80, 1])
                conn.sendall(
                    struct.pack(">HHHB", tx, 0, len(body) + 1, unit) + body
                )

    def stop(self) -> None:
        self._sock.close()


def _tag(
    address: str,
    data_type: str,
    point_code: str,
    scale: float = 1.0,
    offset: float = 0.0,
) -> TagConfig:
    return TagConfig(
        id=1,
        name=point_code,
        address=address,
        data_type=data_type,
        cycle_ms=1000,
        acquisition_mode="cyclic",
        access="read",
        point_code=point_code,
        scale=scale,
        offset=offset,
    )


def test_modbus_driver_reads_batches_and_writes():
    server = FakeModbusServer()
    server.registers[0] = 42
    server.registers[1] = 0xFFFF
    server.registers[2:4] = [0x4148, 0x0000]
    server.start()
    server.ready.wait(2)

    async def run():
        driver = ModbusTcpDriver(
            {"host": "127.0.0.1", "port": server.port, "unit_id": 1}
        )
        await driver.connect()
        try:
            readings = await driver.read(
                [
                    _tag("HR:0", "uint16", "U16"),
                    _tag("HR:1", "int16", "I16"),
                    _tag("HR:2", "float32", "F32"),
                ]
            )
            values = {item.point_code: item.value for item in readings}
            assert values["U16"] == 42
            assert values["I16"] == -1
            assert abs(values["F32"] - 12.5) < 0.001
            assert all(item.quality == "good" for item in readings)
            assert len(driver.frames) >= 2
            result = await driver.write(
                [{"address": "HR:5", "data_type": "uint16", "value": 7}]
            )
            assert result[0]["ok"] is True
            assert (await driver.read([_tag("HR:5", "uint16", "W")]))[0].value == 7
            await driver.write(
                [
                    {
                        "address": "HR:6",
                        "data_type": "uint16",
                        "value": 23.5,
                        "scale": 0.1,
                    }
                ]
            )
            scaled = await driver.read(
                [_tag("HR:6", "uint16", "S", scale=0.1)]
            )
            assert abs(scaled[0].value - 23.5) < 0.001
        finally:
            await driver.close()

    try:
        asyncio.run(run())
    finally:
        server.stop()


def test_modbus_ranges_coalesce_contiguous_addresses():
    ranges = _group_ranges(
        [
            _tag("HR:0", "uint16", "A"),
            _tag("HR:1", "uint16", "B"),
            _tag("HR:2", "uint16", "C"),
            _tag("HR:10", "uint16", "D"),
        ]
    )
    assert [(item.start, item.count) for item in ranges] == [(0, 3), (10, 1)]


def test_s7_addresses_and_decoding():
    assert parse_s7_address("DB1.DBD0") == ("DB", 1, 0, "D", None)
    assert parse_s7_address("DB2.DBW4") == ("DB", 2, 4, "W", None)
    assert parse_s7_address("DB3.DBX1.5") == ("DB", 3, 1, "X", 5)
    assert parse_s7_address("M0.3") == ("M", None, 0, "X", 3)
    assert _decode(b"\x41\x48\x00\x00", "D", "real", None) == 12.5
    assert _decode(b"\x00\x2a", "W", "uint16", None) == 42
    assert _decode(b"\x01", "X", "bool", 0) is True


def test_runtime_config_payload_parsing():
    config = _parse_config(
        {
            "revision": "abc",
            "instance": {
                "id": 1,
                "tenant_id": 2,
                "name": "PLC",
                "driver_code": "s7",
                "protocol": "s7",
                "device_code": "PLC-1",
                "config": {"ip_address": "127.0.0.1"},
                "status": "running",
                "trace_enabled": True,
                "deploy_revision": 3,
            },
            "tags": [
                {
                    "id": 7,
                    "name": "T01",
                    "address": "DB1.DBD0",
                    "data_type": "real",
                    "cycle_ms": 1000,
                    "acquisition_mode": "cyclic",
                    "access": "read",
                    "point_code": "T01",
                    "scale": 1,
                    "offset": 0,
                    "enabled": True,
                }
            ],
        }
    )
    assert config.revision == "abc"
    assert config.instance.trace_enabled is True
    assert config.tags[0].point_code == "T01"


def test_supervisor_instances_are_deduplicated():
    assert supervisor_instances({"INDUHUB_COLLECTOR_INSTANCES": "1,2,1"}) == (
        1,
        2,
    )
    assert supervisor_instances({}) == ()


def test_supervisor_scopes_buffer_files_per_instance():
    from pathlib import Path

    result = instance_buffer_path("/data/buffer.sqlite3", 45)
    assert Path(result).name == "buffer-45.sqlite3"
    assert instance_buffer_path("", 45) == ""


def test_runtime_class_imports():
    assert CollectorRuntime is not None


def test_runtime_settings_from_env():
    settings = RuntimeSettings.from_env(
        {
            "INDUHUB_API_URL": "http://api/api/v1",
            "INDUHUB_COLLECTOR_TOKEN": "token",
            "INDUHUB_DRIVER_INSTANCE_ID": "9",
            "INDUHUB_INTERNAL_MQTT_BROKER": "mqtt",
        }
    )
    assert settings.instance_id == 9
    assert settings.mqtt_client_id == "induhub-collector-9"
    assert "token" not in repr(settings)


def test_supervisor_fetches_the_instance_token_with_the_bootstrap():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/api/v1/internal/collector-credential?instance_id=9":
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps({"token": "oc_instance"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        token = fetch_instance_token(
            9,
            {
                "INDUHUB_API_URL": f"http://127.0.0.1:{server.server_port}/api/v1",
                "INDUHUB_COLLECTOR_BOOTSTRAP_TOKEN": "bootstrap",
            },
        )
        assert token == "oc_instance"
    finally:
        server.shutdown()
        thread.join(timeout=2)


class FakeS7Client:
    def __init__(self) -> None:
        self.memory = bytearray(16)
        self.writes: list[tuple[int, int, bytes]] = []

    def db_read(self, db, start, size):
        return bytes(self.memory[start : start + size])

    def db_write(self, db, start, data):
        self.writes.append((db, start, bytes(data)))
        self.memory[start : start + len(data)] = data

    def read_area(self, area, db, start, size):
        return bytes(self.memory[start : start + size])

    def write_area(self, area, db, start, data):
        self.writes.append((0, start, bytes(data)))
        self.memory[start : start + len(data)] = data


def test_s7_write_encodes_values_and_bits():
    driver = S7Driver({"ip_address": "127.0.0.1"})
    driver._client = FakeS7Client()
    driver._write_sync(
        [
            {"address": "DB1.DBW4", "data_type": "uint16", "value": 42},
            {"address": "DB1.DBX0.2", "data_type": "bool", "value": True},
        ]
    )
    assert driver._client.memory[4:6] == b"\x00\x2a"
    assert driver._client.memory[0] & 0b100
    assert _decode(driver._client.memory[4:6], "W", "uint16", None) == 42
    assert _encode(-1, "W", "int16") == b"\xff\xff"


class FakeOpcNode:
    def __init__(self, value=42):
        self.value = value
        self.written = None

    async def read_data_value(self):
        from types import SimpleNamespace

        return SimpleNamespace(
            Value=SimpleNamespace(Value=self.value), StatusCode=None
        )

    async def write_value(self, value):
        self.written = value
        self.value = value


class FakeOpcClient:
    def __init__(self):
        self.nodes = {}

    def get_node(self, address):
        return self.nodes.setdefault(address, FakeOpcNode())


def test_opcua_driver_reads_and_writes():
    driver = OpcUaDriver({"endpoint": "opc.tcp://127.0.0.1:4840"})
    driver._client = FakeOpcClient()

    async def run():
        readings = await driver.read([_tag("ns=2;s=T1", "uint16", "T1")])
        assert readings[0].value == 42
        assert readings[0].quality == "good"
        await driver.write(
            [{"address": "ns=2;s=T1", "data_type": "uint16", "value": 7}]
        )
        assert driver._client.get_node("ns=2;s=T1").written == 7
        readings = await driver.read([_tag("ns=2;s=T1", "uint16", "T1")])
        assert readings[0].value == 7

    asyncio.run(run())


def _serve_opcua_for_driver(port, ready, node_ids, stop):
    import asyncio

    from asyncua import Server

    async def run():
        server = Server()
        await server.init()
        server.set_endpoint(f"opc.tcp://127.0.0.1:{port}")
        index = await server.register_namespace("http://induhub.driver.test")
        obj = await server.nodes.objects.add_object(index, "Plant")
        variable = await obj.add_variable(index, "Temperature", 21.5)
        await variable.set_writable()
        node_ids.put(variable.nodeid.to_string())
        await server.start()
        ready.set()
        while not stop.is_set():
            await asyncio.sleep(0.1)
        await server.stop()

    asyncio.run(run())


def test_opcua_driver_reads_writes_and_subscribes():
    import queue

    port = socket.socket()
    port.bind(("127.0.0.1", 0))
    port_number = port.getsockname()[1]
    port.close()
    ready = threading.Event()
    stop = threading.Event()
    node_ids = queue.Queue()
    thread = threading.Thread(
        target=_serve_opcua_for_driver,
        args=(port_number, ready, node_ids, stop),
        daemon=True,
    )
    thread.start()
    assert ready.wait(10), "OPC UA test server did not start"
    address = node_ids.get(timeout=5)
    driver = OpcUaDriver(
        {"endpoint": f"opc.tcp://127.0.0.1:{port_number}", "timeout": 5}
    )
    tag = TagConfig(
        id=1,
        name="Temperature",
        address=address,
        data_type="float64",
        cycle_ms=1000,
        acquisition_mode="subscribe",
        access="readwrite",
        point_code="Temperature",
    )

    async def run():
        await driver.connect()
        try:
            readings = await driver.read([tag])
            assert abs(float(readings[0].value) - 21.5) < 0.001
            await driver.write(
                [{"address": address, "data_type": "float64", "value": 42.0}]
            )
            readings = await driver.read([tag])
            assert abs(float(readings[0].value) - 42.0) < 0.001

            node = driver._client.get_node(address)

            async def bump():
                await asyncio.sleep(0.5)
                await node.write_value(55.0)

            bump_task = asyncio.create_task(bump())
            seen = None
            try:
                async for batch in driver.subscribe([tag]):
                    if batch and abs(float(batch[0].value) - 55.0) < 0.001:
                        seen = batch[0].value
                        break
            finally:
                bump_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await bump_task
            assert seen is not None
        finally:
            await driver.close()

    try:
        asyncio.run(run())
    finally:
        stop.set()
        thread.join(timeout=5)


def test_json_path_resolution_handles_arrays():
    data = {"line": [{"value": 7}], "plant": {"name": "A"}}
    assert resolve_path(data, "line[0].value") == 7
    assert resolve_path(data, "plant.name") == "A"
    assert resolve_path(data, "missing") is None


def test_http_pull_driver_reads_json_paths():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(
                {"temperature": 21.5, "line": [{"value": 7}]}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        driver = HttpPullDriver(
            {"url": f"http://127.0.0.1:{server.server_port}/data"}
        )

        async def run():
            await driver.connect()
            try:
                readings = await driver.read(
                    [
                        _tag("temperature", "float32", "T"),
                        _tag("line[0].value", "uint16", "V"),
                    ]
                )
                values = {item.point_code: item.value for item in readings}
                assert values == {"T": 21.5, "V": 7}
            finally:
                await driver.close()

        asyncio.run(run())
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_mqtt_bridge_maps_payload_paths_and_plain_text():
    tags = [
        _tag("temperature", "float32", "T"),
        _tag("line[0].value", "uint16", "V"),
    ]
    readings = MqttBridgeDriver._readings_from_payload(
        b'{"temperature": 21.5, "line": [{"value": 7}]}', tags
    )
    assert {item.point_code: item.value for item in readings} == {
        "T": 21.5,
        "V": 7,
    }
    text = MqttBridgeDriver._readings_from_payload(
        b"plain", [_tag("payload", "string", "P")]
    )
    assert text[0].value == "plain"


def test_factory_builds_all_python_drivers():
    assert create_driver("http", {"url": "http://127.0.0.1/x"}).protocol == "http"
    assert (
        create_driver("mqtt", {"broker": "127.0.0.1", "topic": "t"}).protocol
        == "mqtt"
    )


def test_runtime_executes_write_and_publishes_readback():
    from datetime import UTC, datetime, timedelta

    class FakePublisher:
        def __init__(self):
            self.messages = []

        async def publish(self, topic, payload):
            self.messages.append((topic, payload))

    class FakeDriver:
        protocol = "modbus-tcp"

        def __init__(self):
            self.written = None
            self.frames = []

        async def write(self, writes):
            self.written = writes
            return [{"address": writes[0]["address"], "ok": True}]

        async def read(self, tags):
            return [
                Reading(
                    point_code=tags[0].point_code,
                    value=42,
                    quality="good",
                    source_ts=datetime.now(UTC),
                )
            ]

        def drain_frames(self):
            frames, self.frames = self.frames, []
            return frames

    settings = RuntimeSettings(
        api_url="http://api/api/v1",
        collector_token="token",
        instance_id=1,
        mqtt_host="mqtt",
    )
    runtime = CollectorRuntime(settings)
    runtime.mqtt = FakePublisher()
    runtime._driver = FakeDriver()
    runtime._config = RuntimeConfig(
        revision="rev",
        instance=InstanceConfig(
            id=1,
            tenant_id=1,
            name="PLC",
            driver_code="modbus-tcp",
            protocol="modbus-tcp",
            device_code="PLC-1",
            config={"host": "127.0.0.1"},
            status="running",
            trace_enabled=False,
            deploy_revision=1,
        ),
        tags=[
            TagConfig(
                id=7,
                name="T01",
                address="HR:0",
                data_type="uint16",
                cycle_ms=1000,
                acquisition_mode="cyclic",
                access="readwrite",
                point_code="T01",
            )
        ],
    )
    payload = {
        "write_id": "wr_1",
        "tenant_id": 1,
        "driver_instance_id": 1,
        "tag_id": 7,
        "point_code": "T01",
        "address": "HR:0",
        "data_type": "uint16",
        "value": 42,
        "expires_at": (datetime.now(UTC) + timedelta(seconds=10)).isoformat(),
    }
    asyncio.run(
        runtime._handle_write_message(json.dumps(payload).encode())
    )
    assert runtime._driver.written[0]["value"] == 42
    results = [
        body
        for topic, body in runtime.mqtt.messages
        if topic == "iot.internal.write-result"
    ]
    assert results
    assert results[-1]["status"] == "verified"
    assert results[-1]["readback"] == 42



def test_supervisor_discovers_active_instances_from_the_api():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/api/v1/internal/collector-instances":
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps({"items": [3, 7, 7]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        instances = fetch_active_instances(
            {
                "INDUHUB_API_URL": f"http://127.0.0.1:{server.server_port}/api/v1",
                "INDUHUB_COLLECTOR_BOOTSTRAP_TOKEN": "bootstrap",
            }
        )
        assert instances == {3, 7}
    finally:
        server.shutdown()
        thread.join(timeout=2)


def test_supervisor_discovery_falls_back_when_the_api_is_unreachable():
    assert (
        fetch_active_instances(
            {
                "INDUHUB_API_URL": "http://127.0.0.1:9/api/v1",
                "INDUHUB_COLLECTOR_BOOTSTRAP_TOKEN": "bootstrap",
            }
        )
        is None
    )
