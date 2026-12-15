"""Short soak harness for the offline buffer and replay loop.

Run from the repository root:

    python -m tests.spikes.collector_soak --cycles 5000

This is a development helper, not part of the product runtime. It simulates
repeated broker outages against the real CollectorRuntime publish/replay code
without requiring a broker.
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from induhub.collector.buffer import ReadingBuffer
from induhub.collector.config import RuntimeSettings
from induhub.collector.models import (
    InstanceConfig,
    Reading,
    RuntimeConfig,
    TagConfig,
)
from induhub.collector.runtime import CollectorRuntime


class FlakyPublisher:
    def __init__(self) -> None:
        self.fail = False
        self.published = 0

    async def publish(self, _topic: str, _payload: dict) -> None:
        if self.fail:
            raise RuntimeError("simulated broker outage")
        self.published += 1


def _runtime(path: Path, publisher: FlakyPublisher) -> CollectorRuntime:
    runtime = CollectorRuntime(
        RuntimeSettings(
            api_url="http://127.0.0.1:1/api/v1",
            collector_token="token",
            instance_id=1,
            mqtt_host="127.0.0.1",
            buffer_path=str(path),
        )
    )
    runtime.mqtt = publisher
    runtime.buffer = ReadingBuffer(str(path))
    runtime._config = RuntimeConfig(
        revision="soak",
        instance=InstanceConfig(
            id=1,
            tenant_id=1,
            name="Soak",
            driver_code="modbus-tcp",
            protocol="modbus-tcp",
            device_code="SOAK-1",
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


async def run(cycles: int, outage_every: int, outage_length: int) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        publisher = FlakyPublisher()
        runtime = _runtime(Path(directory) / "buffer.sqlite3", publisher)
        replay = asyncio.create_task(runtime._replay_loop())
        try:
            for cycle in range(cycles):
                publisher.fail = (cycle % max(1, outage_every)) < outage_length
                await runtime._publish_readings(
                    [
                        Reading(
                            point_code="T01",
                            value=cycle,
                            quality="good",
                            source_ts=datetime.now(UTC),
                        )
                    ]
                )
                await asyncio.sleep(0)
            publisher.fail = False
            for _ in range(200):
                if runtime.buffer.stats()["depth"] == 0:
                    break
                await asyncio.sleep(0.05)
            return {
                "cycles": cycles,
                "published": publisher.published,
                "depth": runtime.buffer.stats()["depth"],
                "dropped": runtime.buffer.stats()["dropped"],
                "reconnects": runtime._reconnects,
            }
        finally:
            runtime.stop()
            replay.cancel()
            try:
                await replay
            except asyncio.CancelledError:
                pass
            runtime.buffer.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=5000)
    parser.add_argument("--outage-every", type=int, default=500)
    parser.add_argument("--outage-length", type=int, default=20)
    args = parser.parse_args()
    result = asyncio.run(
        run(args.cycles, args.outage_every, args.outage_length)
    )
    print(result)
    if result["depth"] != 0 or result["dropped"] != 0:
        raise SystemExit("buffer did not drain or dropped batches")


if __name__ == "__main__":
    main()
