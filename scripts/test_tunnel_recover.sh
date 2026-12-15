#!/usr/bin/env bash
# Recreate the bastion tunnels that expose the test environment.
#
# Run on the bastion host:
#   scripts/test_tunnel_recover.sh
#
# It replaces the listeners and forwards them to the test VM's port-forwards.
# Upstream addresses and ports are configurable; no credentials live here.
set -euo pipefail

VM_HOST=${INDUHUB_VM_HOST:-192.0.2.10}
WEB_PORT=${INDUHUB_WEB_TUNNEL_PORT:-18090}
WEB_UPSTREAM=${INDUHUB_WEB_UPSTREAM_PORT:-18080}
MQTT_PORT=${INDUHUB_MQTT_TUNNEL_PORT:-18091}
MQTT_UPSTREAM=${INDUHUB_MQTT_UPSTREAM_PORT:-11883}

command -v ncat >/dev/null 2>&1 || {
  echo "ncat is required" >&2
  exit 1
}

pkill -f "ncat -l ${WEB_PORT}" 2>/dev/null || true
pkill -f "ncat -l ${MQTT_PORT}" 2>/dev/null || true
pkill -f "ncat ${VM_HOST} ${WEB_UPSTREAM}" 2>/dev/null || true
pkill -f "ncat ${VM_HOST} ${MQTT_UPSTREAM}" 2>/dev/null || true
sleep 1

nohup ncat -l "$WEB_PORT" --keep-open \
  --sh-exec "ncat $VM_HOST $WEB_UPSTREAM" \
  >/tmp/induhub-web-tunnel.log 2>&1 </dev/null &
nohup ncat -l "$MQTT_PORT" --keep-open \
  --sh-exec "ncat $VM_HOST $MQTT_UPSTREAM" \
  >/tmp/induhub-mqtt-tunnel.log 2>&1 </dev/null &

wait_http() {
  local port=$1
  for _ in $(seq 1 20); do
    if curl -fsS -o /dev/null --max-time 3 "http://127.0.0.1:$port/"; then
      return 0
    fi
    sleep 1
  done
  return 1
}

wait_tcp() {
  local port=$1
  for _ in $(seq 1 20); do
    if timeout 2 bash -c "exec 3<>/dev/tcp/127.0.0.1/$port" 2>/dev/null; then
      return 0
    fi
    sleep 1
  done
  return 1
}

if ! wait_http "$WEB_PORT"; then
  echo "web tunnel failed; log:" >&2
  tail -n 20 /tmp/induhub-web-tunnel.log >&2 || true
  exit 1
fi
if ! wait_tcp "$MQTT_PORT"; then
  echo "mqtt tunnel failed; log:" >&2
  tail -n 20 /tmp/induhub-mqtt-tunnel.log >&2 || true
  exit 1
fi

echo "web:  $WEB_PORT -> $VM_HOST:$WEB_UPSTREAM"
echo "mqtt: $MQTT_PORT -> $VM_HOST:$MQTT_UPSTREAM"
