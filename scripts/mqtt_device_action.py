"""Publish a device command reply or shadow report over MQTT.

Data-plane simulator for acceptance: it authenticates as the device and sends
the same messages a real device would send. It never calls admin APIs.

Usage:
  python scripts/mqtt_device_action.py reply --host H --port P \
      --device CODE --secret S --command-id ID [--status success|failed]
  python scripts/mqtt_device_action.py shadow --host H --port P \
      --device CODE --secret S --reported '{"mode":"auto"}'
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime

import paho.mqtt.client as mqtt


def _client(host: str, port: int, device: str, secret: str) -> mqtt.Client:
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id=f"accept-{device}-{time.time()}"
    )
    client.username_pw_set(device, secret)
    client.connect(host, port, keepalive=15)
    client.loop_start()
    return client


def _publish(client: mqtt.Client, topic: str, payload: dict) -> None:
    info = client.publish(topic, json.dumps(payload), qos=1)
    info.wait_for_publish(timeout=10)
    if info.rc != mqtt.MQTT_ERR_SUCCESS or not info.is_published():
        raise SystemExit(
            f"publish failed: rc={info.rc} published={info.is_published()}; "
            "check the device credential and broker reachability"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["reply", "shadow"])
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--device", required=True)
    parser.add_argument("--secret", required=True)
    parser.add_argument("--tenant", default="")
    parser.add_argument("--command-id")
    parser.add_argument("--status", default="success")
    parser.add_argument("--result", default="{}")
    parser.add_argument("--reported", default="{}")
    args = parser.parse_args(argv)

    prefix = f"iot/v1/{args.tenant}/{args.device}" if args.tenant else f"iot/v1/{args.device}"
    client = _client(args.host, args.port, args.device, args.secret)
    try:
        if args.action == "reply":
            if not args.command_id:
                parser.error("--command-id is required for reply")
            _publish(
                client,
                f"{prefix}/command_reply",
                {
                    "command_id": args.command_id,
                    "status": args.status,
                    "result": json.loads(args.result),
                },
            )
        else:
            _publish(
                client,
                f"{prefix}/shadow/reported",
                {
                    **json.loads(args.reported),
                    "ts": datetime.now(UTC).isoformat(),
                },
            )
        time.sleep(0.5)
        print("published")
        return 0
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    sys.exit(main())
