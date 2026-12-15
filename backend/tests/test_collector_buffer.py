"""SQLite WAL buffer and replay behavior."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from induhub.collector.buffer import ReadingBuffer
from induhub.collector.config import RuntimeSettings
from induhub.collector.models import InstanceConfig, Reading, RuntimeConfig, TagConfig
from induhub.collector.runtime import CollectorRuntime


def test_buffer_trims_oldest_rows_and_deduplicates(tmp_path):
    buffer = ReadingBuffer(
        str(tmp_path / "buffer.sqlite3"), max_bytes=10**6, max_rows=2
    )
    try:
        assert buffer.enqueue("b1", "topic", {"batch_id": "b1", "n": 1})
        assert buffer.enqueue("b2", "topic", {"batch_id": "b2", "n": 2})
        assert buffer.enqueue("b3", "topic", {"batch_id": "b3", "n": 3})
        stats = buffer.stats()
        assert stats["depth"] == 2
        assert stats["dropped"] == 1
        rows = buffer.peek(10)
        assert [row[1] for row in rows] == ["b2", "b3"]

        assert buffer.enqueue("b3", "topic", {"batch_id": "b3", "n": 3}) is True
        assert buffer.stats()["depth"] == 2
    finally:
        buffer.close()


def test_buffer_ack_releases_rows(tmp_path):
    buffer = ReadingBuffer(str(tmp_path / "buffer.sqlite3"))
    try:
        buffer.enqueue("b1", "topic", {"n": 1})
        row = buffer.peek(1)[0]
        buffer.ack([row[0]])
        assert buffer.stats()["depth"] == 0
    finally:
        buffer.close()


class _FlakyPublisher:
    def __init__(self, fail: bool = True):
        self.fail = fail
        self.published: list[tuple[str, dict]] = []

    async def publish(self, topic, payload):
        if self.fail:
            raise RuntimeError("broker down")
        self.published.append((topic, payload))


def _runtime(tmp_path, publisher):
    settings = RuntimeSettings(
        api_url="http://api/api/v1",
        collector_token="token",
        instance_id=1,
        mqtt_host="mqtt",
        buffer_path=str(tmp_path / "buffer.sqlite3"),
    )
    runtime = CollectorRuntime(settings)
    runtime.mqtt = publisher
    runtime.buffer = ReadingBuffer(settings.buffer_path)
    runtime._config = RuntimeConfig(
        revision="rev",
        instance=InstanceConfig(
            id=1,
            tenant_id=1,
            name="PLC",
            driver_code="modbus-tcp",
            protocol="modbus-tcp",
            device_code="PLC-1",
            config={},
            status="running",
            trace_enabled=False,
            deploy_revision=1,
        ),
        tags=[
            TagConfig(
                id=1,
                name="T01",
                address="HR:0",
                data_type="uint16",
                cycle_ms=1000,
                acquisition_mode="cyclic",
                access="read",
                point_code="T01",
            )
        ],
    )
    return runtime


def test_failed_publish_is_buffered_and_replayed(tmp_path):
    publisher = _FlakyPublisher(fail=True)
    runtime = _runtime(tmp_path, publisher)

    async def run():
        readings = [
            Reading(
                point_code="T01",
                value=42,
                quality="good",
                source_ts=datetime.now(UTC),
            )
        ]
        await runtime._publish_readings(readings)
        assert runtime.buffer.stats()["depth"] == 1
        publisher.fail = False
        task = asyncio.create_task(runtime._replay_loop())
        try:
            for _ in range(50):
                await asyncio.sleep(0.05)
                if runtime.buffer.stats()["depth"] == 0:
                    break
            assert runtime.buffer.stats()["depth"] == 0
            assert publisher.published[0][0] == "iot.internal.readings.batch"
            assert publisher.published[0][1]["batch_id"]
        finally:
            runtime.stop()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        runtime.buffer.close()

    asyncio.run(run())
