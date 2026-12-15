#!/usr/bin/env bash
# Run the non-live Playwright suite against a local Compose stack.
#
#   scripts/e2e_local.sh                          # whole suite
#   scripts/e2e_local.sh e2e/d2-product-device.spec.ts
#   KEEP=1 scripts/e2e_local.sh                   # leave the stack running
#   INSTALL_BROWSER=1 scripts/e2e_local.sh        # install Chromium first
#
# Live suites stay opt-in: they skip themselves unless INDUHUB_LIVE_E2E=1.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
COMPOSE_DIR="$ROOT/deploy/compose"
COMPOSE_FILE="$COMPOSE_DIR/docker-compose.yml"
WEB_URL=${INDUHUB_WEB_URL:-http://127.0.0.1:8080}

command -v docker >/dev/null 2>&1 || {
  echo "docker with Compose v2 is required" >&2
  exit 1
}

cleanup() {
  if [ "${KEEP:-0}" = "1" ]; then
    echo "stack kept: cd deploy/compose && docker compose down -v"
    return
  fi
  docker compose -f "$COMPOSE_FILE" down -v
}
trap cleanup EXIT

cd "$COMPOSE_DIR"
if [ ! -f .env ]; then
  cp .env.example .env
fi

echo "starting the evaluation stack…"
docker compose -f "$COMPOSE_FILE" up -d --build

echo "waiting for the API…"
for attempt in $(seq 1 100); do
  if curl -fsS "$WEB_URL/api/v1/system/health" >/dev/null; then
    break
  fi
  if [ "$attempt" -eq 100 ]; then
    echo "API did not become healthy" >&2
    docker compose -f "$COMPOSE_FILE" logs --tail=200
    exit 1
  fi
  sleep 3
done

echo "waiting for the seed job…"
seed_id=$(docker compose -f "$COMPOSE_FILE" ps -aq seed)
for attempt in $(seq 1 100); do
  state=$(docker inspect -f '{{.State.Status}}:{{.State.ExitCode}}' "$seed_id")
  case "$state" in
    exited:0)
      break
      ;;
    exited:*)
      echo "seed exited with $state" >&2
      docker compose -f "$COMPOSE_FILE" logs --tail=200 seed
      exit 1
      ;;
  esac
  if [ "$attempt" -eq 100 ]; then
    echo "seed did not finish" >&2
    exit 1
  fi
  sleep 3
done

cd "$ROOT/frontend"
if [ "${INSTALL_BROWSER:-0}" = "1" ]; then
  npx playwright install --with-deps chromium
fi

echo "running Playwright against $WEB_URL"
INDUHUB_WEB_URL="$WEB_URL" npx playwright test "$@"
