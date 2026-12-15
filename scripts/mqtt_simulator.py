import argparse
import json
import time
from datetime import UTC, datetime

import paho.mqtt.client as mqtt

parser = argparse.ArgumentParser()
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=1883)
parser.add_argument("--device", required=True)
parser.add_argument("--secret", required=True)
args = parser.parse_args()

client = mqtt.Client(
    mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{args.device}"
)
client.username_pw_set(args.device, args.secret)
client.connect(args.host, args.port)
client.loop_start()
while True:
    payload = {
        "ts": datetime.now(UTC).isoformat(),
        "points": {"T01": 20.0 + (time.time() % 5)},
    }
    client.publish(
        f"iot/v1/{args.device}/telemetry", json.dumps(payload), qos=1
    )
    time.sleep(1)
