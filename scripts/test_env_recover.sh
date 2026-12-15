#!/usr/bin/env bash
# Recreate the test-environment port-forwards on the Kubernetes host.
#
# Run on the machine that holds the kubectl context (the test VM):
#   scripts/test_env_recover.sh
#
# Forwards target a specific Ready pod instead of a Service, because a Service
# forward can land on a terminating pod whose network namespace is already
# closed. Re-running is safe: old forwards for these ports are replaced.
set -euo pipefail

NAMESPACE=${INDUHUB_NAMESPACE:-induhub}
WEB_PORT=${INDUHUB_WEB_FORWARD_PORT:-18080}
MQTT_PORT=${INDUHUB_MQTT_FORWARD_PORT:-11883}
WEB_SELECTOR=${INDUHUB_WEB_SELECTOR:-app=induhub-web}
MQTT_SELECTOR=${INDUHUB_MQTT_SELECTOR:-app=induhub-mosquitto}

command -v kubectl >/dev/null 2>&1 || {
  echo "kubectl is required" >&2
  exit 1
}

find_pod() {
  local selector=$1
  kubectl -n "$NAMESPACE" get pods -l "$selector" \
    --field-selector=status.phase=Running \
    -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' \
    | head -n 1
}

start_forward() {
  local pod=$1 local_port=$2 remote_port=$3 log=$4
  nohup setsid kubectl -n "$NAMESPACE" port-forward \
    --address 0.0.0.0 "pod/$pod" "$local_port:$remote_port" \
    >"$log" 2>&1 </dev/null &
}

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

web_pod=$(find_pod "$WEB_SELECTOR")
mqtt_pod=$(find_pod "$MQTT_SELECTOR")
if [ -z "$web_pod" ] || [ -z "$mqtt_pod" ]; then
  echo "no running pod for $WEB_SELECTOR or $MQTT_SELECTOR" >&2
  exit 1
fi

pkill -f "kubectl.*port-forward.*:${WEB_PORT}" 2>/dev/null || true
pkill -f "kubectl.*port-forward.*:${MQTT_PORT}" 2>/dev/null || true
sleep 1

start_forward "$web_pod" "$WEB_PORT" 80 /tmp/induhub-web-forward.log
start_forward "$mqtt_pod" "$MQTT_PORT" 1883 /tmp/induhub-mqtt-forward.log

if ! wait_http "$WEB_PORT"; then
  echo "web forward failed; log:" >&2
  tail -n 20 /tmp/induhub-web-forward.log >&2 || true
  exit 1
fi
if ! wait_tcp "$MQTT_PORT"; then
  echo "mqtt forward failed; log:" >&2
  tail -n 20 /tmp/induhub-mqtt-forward.log >&2 || true
  exit 1
fi

echo "web:  pod/$web_pod -> 127.0.0.1:$WEB_PORT"
echo "mqtt: pod/$mqtt_pod -> 127.0.0.1:$MQTT_PORT"
