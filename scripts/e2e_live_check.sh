#!/usr/bin/env bash
# Read-only preflight for the live acceptance suites.
#
#   scripts/e2e_live_check.sh
#
# Checks the deployed console, the MQTT and mock endpoints, the d10 fixtures
# and (when configured) the platform account. It never writes to the target.
set -uo pipefail

WEB_URL=${INDUHUB_WEB_URL:-http://127.0.0.1:8080}
ADMIN_USER=${INDUHUB_ADMIN_USER:-admin}
ADMIN_PASSWORD=${INDUHUB_ADMIN_PASSWORD:-admin123}
MQTT_HOST=${INDUHUB_E2E_MQTT_HOST:-127.0.0.1}
MQTT_PORT=${INDUHUB_E2E_MQTT_PORT:-18091}
MOCK_HOST=${INDUHUB_MOCK_HOST:-127.0.0.1}
MODBUS_PORT=${INDUHUB_MOCK_MODBUS_PORT:-15020}
HTTP_PORT=${INDUHUB_MOCK_HTTP_PORT:-15021}

failures=0
pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; failures=$((failures + 1)); }
skip() { printf 'SKIP  %s\n' "$1"; }

check_tcp() {
  local label=$1 host=$2 port=$3
  if timeout 3 bash -c "exec 3<>/dev/tcp/$host/$port" 2>/dev/null; then
    pass "$label ($host:$port)"
  else
    fail "$label ($host:$port)"
  fi
}

check_http() {
  local label=$1 url=$2
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 "$url")
  if [ "$code" = "200" ]; then
    pass "$label ($url)"
  else
    fail "$label ($url) -> $code"
  fi
}

echo "web"
check_http "login page" "$WEB_URL/login"
check_http "api health" "$WEB_URL/api/v1/system/health"

token=$(curl -s --max-time 8 -X POST "$WEB_URL/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"$ADMIN_USER\",\"password\":\"$ADMIN_PASSWORD\"}" \
  | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')

if [ -z "$token" ]; then
  fail "admin login"
else
  pass "admin login"
  auth=(-H "Authorization: Bearer $token")

  echo "fixtures (run d10 first)"
  if curl -s --max-time 8 "${auth[@]}" "$WEB_URL/api/v1/products" | grep -q 'E2E 验收产品'; then
    pass "product E2E 验收产品"
  else
    fail "product E2E 验收产品"
  fi
  if curl -s --max-time 8 "${auth[@]}" "$WEB_URL/api/v1/devices" | grep -q 'E2E-SITE-A-DEV'; then
    pass "device E2E-SITE-A-DEV"
  else
    fail "device E2E-SITE-A-DEV"
  fi
  if curl -s --max-time 8 "${auth[@]}" "$WEB_URL/api/v1/roles?page=1&page_size=100" | grep -q 'e2e_operator'; then
    pass "role e2e_operator"
  else
    fail "role e2e_operator"
  fi
  if curl -s --max-time 8 "${auth[@]}" "$WEB_URL/api/v1/users?page=1&page_size=100" | grep -q 'e2e_siteop'; then
    pass "user e2e_siteop"
  else
    fail "user e2e_siteop"
  fi
fi

echo "data plane"
check_tcp "MQTT forward" "$MQTT_HOST" "$MQTT_PORT"
# The mock endpoints are consumed by the platform on the test VM, not by the
# machine running this script; unreachable here is reported, not failed.
if timeout 3 bash -c "exec 3<>/dev/tcp/$MOCK_HOST/$MODBUS_PORT" 2>/dev/null; then
  pass "Modbus mock ($MOCK_HOST:$MODBUS_PORT)"
else
  skip "Modbus mock is not reachable from this host (platform-side check only)"
fi
if curl -fsS --max-time 8 "http://$MOCK_HOST:$HTTP_PORT/" >/dev/null 2>&1; then
  pass "HTTP Pull mock (http://$MOCK_HOST:$HTTP_PORT/)"
else
  skip "HTTP Pull mock is not reachable from this host (platform-side check only)"
fi

echo "platform account"
if [ -n "${INDUHUB_PLATFORM_USER:-}" ] && [ -n "${INDUHUB_PLATFORM_PASSWORD:-}" ]; then
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 -X POST "$WEB_URL/api/v1/auth/login" \
    -H 'Content-Type: application/json' \
    -d "{\"username\":\"$INDUHUB_PLATFORM_USER\",\"password\":\"$INDUHUB_PLATFORM_PASSWORD\"}")
  if [ "$code" = "200" ]; then
    pass "platform login"
  else
    fail "platform login -> $code"
  fi
else
  skip "platform credentials are not configured"
fi

echo
if [ "$failures" -gt 0 ]; then
  echo "$failures check(s) failed" >&2
  exit 1
fi
echo "live preflight is ready"
