#!/bin/sh
#
# Bundle mode entrypoint: pull generated certified flows from the platform and
# run headless Node-RED. The editor and HTTP endpoints stay disabled.
set -eu

umask 077

DATA_DIR=${DRIVER_HOST_DATA_DIR:-/data}
HOST_DIR=${DRIVER_HOST_SETTINGS_DIR:-/opt/driver-host}
SETTINGS_TARGET=${DATA_DIR}/settings.js
CREDS_TARGET=${DATA_DIR}/flows_cred.json
MQTT_CREDS_TARGET=${DATA_DIR}/mqtt_creds.json
BROKER_NODE_ID=675a300c5387ef38

log() { printf '%s\n' "collector-host: $*" >&2; }
die() { log "$*"; exit 1; }

require_env() {
    if [ -z "$(printenv "$1" 2>/dev/null)" ]; then
        die "required environment variable $1 is not set"
    fi
}

require_env INDUHUB_API_URL
require_env INDUHUB_COLLECTOR_TOKEN
require_env INDUHUB_INTERNAL_MQTT_BROKER
require_env INDUHUB_INTERNAL_MQTT_USERNAME
require_env INDUHUB_INTERNAL_MQTT_PASSWORD

mkdir -p "$DATA_DIR"
cp "$HOST_DIR/settings.js" "$SETTINGS_TARGET"
chmod 600 "$SETTINGS_TARGET"

INDUHUB_INTERNAL_MQTT_PORT=${INDUHUB_INTERNAL_MQTT_PORT:-1883}
INDUHUB_INTERNAL_MQTT_CLIENT_ID=${INDUHUB_INTERNAL_MQTT_CLIENT_ID:-induhub-collector-host}
export INDUHUB_INTERNAL_MQTT_PORT INDUHUB_INTERNAL_MQTT_CLIENT_ID
export DRIVER_HOST_DATA_DIR="$DATA_DIR"

DRIVER_HOST_DATA_DIR="$DATA_DIR" \
DRIVER_HOST_CREDS_FILE="$CREDS_TARGET" \
DRIVER_HOST_INTERNAL_BROKER_NODE_ID="$BROKER_NODE_ID" \
DRIVER_HOST_PACKAGE="bundle" \
node - <<'NODE'
const fs = require("fs");
const file = process.env.DRIVER_HOST_CREDS_FILE;
const credentials = {};
credentials[process.env.DRIVER_HOST_INTERNAL_BROKER_NODE_ID] = {
    user: process.env.INDUHUB_INTERNAL_MQTT_USERNAME,
    password: process.env.INDUHUB_INTERNAL_MQTT_PASSWORD,
};
fs.writeFileSync(file, JSON.stringify(credentials, null, 2) + "\n", { mode: 0o600 });
NODE
chmod 600 "$CREDS_TARGET"

DRIVER_HOST_MQTT_CREDS_FILE="$MQTT_CREDS_TARGET" \
node - <<'NODE'
const fs = require("fs");
fs.writeFileSync(
    process.env.DRIVER_HOST_MQTT_CREDS_FILE,
    JSON.stringify({
        user: process.env.INDUHUB_INTERNAL_MQTT_USERNAME,
        password: process.env.INDUHUB_INTERNAL_MQTT_PASSWORD,
    }, null, 2) + "\n",
    { mode: 0o600 },
);
NODE
chmod 600 "$MQTT_CREDS_TARGET"
export DRIVER_HOST_MQTT_CREDS_FILE="$MQTT_CREDS_TARGET"

unset INDUHUB_INTERNAL_MQTT_USERNAME INDUHUB_INTERNAL_MQTT_PASSWORD

NODE_RED_BIN=${DRIVER_HOST_NODE_RED_BIN:-}
if [ -z "$NODE_RED_BIN" ]; then
    if command -v node-red >/dev/null 2>&1; then
        NODE_RED_BIN=node-red
    elif [ -x /usr/src/node-red/node_modules/.bin/node-red ]; then
        NODE_RED_BIN=/usr/src/node-red/node_modules/.bin/node-red
    else
        die "node-red executable not found"
    fi
fi

log "bundle mode starting against ${INDUHUB_API_URL}"
export NODE_RED_BIN
exec node "$HOST_DIR/bundle-runner.js"
