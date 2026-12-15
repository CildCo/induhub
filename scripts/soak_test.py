"""MQTT telemetry soak/load generator with reconnect and periodic progress."""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import UTC, datetime

import paho.mqtt.client as mqtt


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--device", required=True)
    parser.add_argument("--secret", required=True)
    parser.add_argument("--duration", type=int, default=3600, help="seconds")
    parser.add_argument("--rate", type=float, default=1.0, help="batches/second")
    parser.add_argument("--points", type=int, default=1)
    parser.add_argument("--prefix", default="T")
    args = parser.parse_args()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id=f"soak-{args.device}"
    )
    client.username_pw_set(args.device, args.secret)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect(args.host, args.port)
    client.loop_start()
    started = time.monotonic()
    sent = 0
    failed = 0
    interval = 1.0 / max(0.1, args.rate)
    try:
        while time.monotonic() - started < args.duration:
            payload = {
                "ts": datetime.now(UTC).isoformat(),
                "points": {
                    f"{args.prefix}{index:02d}": round(
                        random.uniform(0, 100), 3
                    )
                    for index in range(1, args.points + 1)
                },
            }
            info = client.publish(
                f"iot/v1/{args.device}/telemetry",
                json.dumps(payload),
                qos=1,
            )
            if info.rc == mqtt.MQTT_ERR_SUCCESS:
                sent += 1
            else:
                failed += 1
            if sent % 1000 == 0 and sent:
                elapsed = max(1.0, time.monotonic() - started)
                print(
                    f"sent={sent} failed={failed} "
                    f"rate={sent / elapsed:.1f}/s",
                    flush=True,
                )
            time.sleep(interval)
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()
    print(f"done sent={sent} failed={failed}", flush=True)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
