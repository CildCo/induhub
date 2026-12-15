"""Entry point: python -m induhub.collector."""

from __future__ import annotations

import asyncio
import logging
import os
import signal

from induhub.collector.config import RuntimeSettings, supervisor_instances
from induhub.collector.runtime import CollectorRuntime
from induhub.collector.supervisor import fetch_instance_token, run_supervisor


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if supervisor_instances():
        run_supervisor()
        return
    raw_instance = (os.environ.get("INDUHUB_DRIVER_INSTANCE_ID") or "").strip()
    if raw_instance.isdigit():
        token = fetch_instance_token(int(raw_instance))
        if token:
            os.environ["INDUHUB_COLLECTOR_TOKEN"] = token
    settings = RuntimeSettings.from_env()
    runtime = CollectorRuntime(settings)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(signum, runtime.stop)
        except NotImplementedError:
            signal.signal(signum, lambda *_args: runtime.stop())
    try:
        loop.run_until_complete(runtime.run())
    finally:
        loop.close()


if __name__ == "__main__":
    main()
