#!/bin/sh
#
# Headless Node-RED driver host entrypoint.
#
# Consumes the container environment/Secret, materializes the packaged driver
# flow and its broker credential file under /data, then starts Node-RED with the
# editor and HTTP endpoints disabled. It never prints credential values.
set -eu

umask 077

if [ "${INDUHUB_HOST_MODE:-static}" = "bundle" ]; then
    exec /opt/driver-host/bundle-entrypoint.sh
fi

# Defaults match the image layout; the overrides exist for tests and custom mounts.
PACKAGE_DIR=${DRIVER_HOST_PACKAGE_DIR:-/opt/driver-package}
HOST_DIR=${DRIVER_HOST_SETTINGS_DIR:-/opt/driver-host}
DATA_DIR=${DRIVER_HOST_DATA_DIR:-/data}
FLOW_SOURCE=${PACKAGE_DIR}/flow.json
SETTINGS_SOURCE=${HOST_DIR}/settings.js
SETTINGS_TARGET=${DATA_DIR}/settings.js
FLOW_TARGET=${DATA_DIR}/flows.json
CREDS_TARGET=${DATA_DIR}/flows_cred.json
INTERNAL_BROKER_NODE_ID=0f1e2d3c4b5a6977
EXTERNAL_BROKER_NODE_ID=0f1e2d3c4b5a6988
MODBUS_CLIENT_NODE_ID=0f1e2d3c4b5a6990
OPCUA_ENDPOINT_NODE_ID=0f1e2d3c4b5a6991

# The image bakes DRIVER_PACKAGE (default http-pull); tests may override it.
DRIVER_PACKAGE=${DRIVER_HOST_PACKAGE:-${DRIVER_PACKAGE:-http-pull}}

log() {
    printf '%s\n' "driver-host: $*" >&2
}

die() {
    log "$*"
    exit 1
}

require_env() {
    if [ -z "$(printenv "$1" 2>/dev/null)" ]; then
        die "required environment variable $1 is not set"
    fi
}

# Canonical positive decimal only: no empty value, no zero, no leading zeros,
# no sign, no decimal point. This keeps the generated JSON numeric and valid.
is_canonical_positive_int() {
    case "$1" in
        ''|0*|*[!0-9]*)
            return 1
            ;;
    esac
    [ "$1" -gt 0 ] 2>/dev/null
}

# Canonical non-negative decimal: either exactly "0" or a positive canonical
# integer. Used for the Modbus unit id and start address, which allow zero.
is_canonical_non_negative_int() {
    case "$1" in
        '')
            return 1
            ;;
        0)
            return 0
            ;;
        0*|*[!0-9]*)
            return 1
            ;;
    esac
    return 0
}

for name in \
    INDUHUB_TENANT_ID \
    INDUHUB_DRIVER_INSTANCE_ID \
    INDUHUB_INTERNAL_MQTT_BROKER \
    INDUHUB_INTERNAL_MQTT_USERNAME \
    INDUHUB_INTERNAL_MQTT_PASSWORD
do
    require_env "$name"
done

# Each packaged flow declares the configuration it cannot derive. The HTTP Pull
# default keeps its original URL requirement; the MQTT bridge needs its
# external broker and subscription topic instead.
case "$DRIVER_PACKAGE" in
    http-pull)
        require_env INDUHUB_HTTP_PULL_URL
        ;;
    mqtt-bridge)
        require_env INDUHUB_MQTT_BRIDGE_BROKER
        require_env INDUHUB_MQTT_BRIDGE_TOPIC
        ;;
    modbus-tcp)
        require_env INDUHUB_MODBUS_HOST
        require_env INDUHUB_MODBUS_DEVICE_CODE
        ;;
    opcua)
        require_env INDUHUB_OPCUA_ENDPOINT
        require_env INDUHUB_OPCUA_DEVICE_CODE
        require_env INDUHUB_OPCUA_NODE_IDS
        ;;
esac

INDUHUB_HTTP_PULL_INTERVAL=${INDUHUB_HTTP_PULL_INTERVAL:-60}
if ! is_canonical_positive_int "$INDUHUB_HTTP_PULL_INTERVAL"; then
    die "INDUHUB_HTTP_PULL_INTERVAL must be a positive integer without leading zeros"
fi

# The effective poll/heartbeat interval written into every inject ``repeat``.
# HTTP Pull, MQTT Bridge and future packages keep the original variable; the
# Modbus package may override it below with INDUHUB_POLL_INTERVAL.
FLOW_INTERVAL=$INDUHUB_HTTP_PULL_INTERVAL

INDUHUB_INTERNAL_MQTT_PORT=${INDUHUB_INTERNAL_MQTT_PORT:-1883}
if ! is_canonical_positive_int "$INDUHUB_INTERNAL_MQTT_PORT"; then
    die "INDUHUB_INTERNAL_MQTT_PORT must be a positive integer without leading zeros"
fi
if [ "$INDUHUB_INTERNAL_MQTT_PORT" -gt 65535 ]; then
    die "INDUHUB_INTERNAL_MQTT_PORT must be between 1 and 65535"
fi

INDUHUB_INTERNAL_MQTT_CLIENT_ID=${INDUHUB_INTERNAL_MQTT_CLIENT_ID:-induhub-driver-${INDUHUB_TENANT_ID}-${INDUHUB_DRIVER_INSTANCE_ID}}
# The packaged flows read the tenant id under its historical name.
INDUHUB_DRIVER_TENANT_ID=${INDUHUB_DRIVER_TENANT_ID:-${INDUHUB_TENANT_ID}}

export INDUHUB_HTTP_PULL_INTERVAL
export INDUHUB_INTERNAL_MQTT_PORT
export INDUHUB_INTERNAL_MQTT_CLIENT_ID
export INDUHUB_DRIVER_TENANT_ID

# Optional external MQTT broker (MQTT bridge package). The port and client id
# have defaults; the topic and broker host are required by the flow above. The
# shared INDUHUB_POLL_INTERVAL drives the heartbeat rewrite and health metrics.
if [ "$DRIVER_PACKAGE" = "mqtt-bridge" ]; then
    INDUHUB_POLL_INTERVAL=${INDUHUB_POLL_INTERVAL:-$INDUHUB_HTTP_PULL_INTERVAL}
    if ! is_canonical_positive_int "$INDUHUB_POLL_INTERVAL"; then
        die "INDUHUB_POLL_INTERVAL must be a positive integer without leading zeros"
    fi
    FLOW_INTERVAL=$INDUHUB_POLL_INTERVAL
    export INDUHUB_POLL_INTERVAL

    INDUHUB_MQTT_BRIDGE_PORT=${INDUHUB_MQTT_BRIDGE_PORT:-1883}
    if ! is_canonical_positive_int "$INDUHUB_MQTT_BRIDGE_PORT"; then
        die "INDUHUB_MQTT_BRIDGE_PORT must be a positive integer without leading zeros"
    fi
    if [ "$INDUHUB_MQTT_BRIDGE_PORT" -gt 65535 ]; then
        die "INDUHUB_MQTT_BRIDGE_PORT must be between 1 and 65535"
    fi
    INDUHUB_MQTT_BRIDGE_CLIENT_ID=${INDUHUB_MQTT_BRIDGE_CLIENT_ID:-induhub-driver-${INDUHUB_TENANT_ID}-${INDUHUB_DRIVER_INSTANCE_ID}-mqtt}
    export INDUHUB_MQTT_BRIDGE_PORT
    export INDUHUB_MQTT_BRIDGE_CLIENT_ID
fi

# External broker credentials are optional for the MQTT bridge package; if
# either half is supplied, the other must be too. The check is scoped to the
# bridge package so a stray bridge variable cannot break HTTP Pull.
if [ "$DRIVER_PACKAGE" = "mqtt-bridge" ]; then
    if [ -n "${INDUHUB_MQTT_BRIDGE_USERNAME:-}" ] && [ -z "${INDUHUB_MQTT_BRIDGE_PASSWORD:-}" ]; then
        die "INDUHUB_MQTT_BRIDGE_USERNAME and INDUHUB_MQTT_BRIDGE_PASSWORD must be set together"
    fi
    if [ -z "${INDUHUB_MQTT_BRIDGE_USERNAME:-}" ] && [ -n "${INDUHUB_MQTT_BRIDGE_PASSWORD:-}" ]; then
        die "INDUHUB_MQTT_BRIDGE_USERNAME and INDUHUB_MQTT_BRIDGE_PASSWORD must be set together"
    fi
fi

# Modbus TCP package: PLC endpoint and register window. The contrib nodes do
# not evaluate ${ENV} placeholders for these fields, so the values are
# validated here and written into the materialized flow below.
if [ "$DRIVER_PACKAGE" = "modbus-tcp" ]; then
    INDUHUB_MODBUS_PORT=${INDUHUB_MODBUS_PORT:-502}
    if ! is_canonical_positive_int "$INDUHUB_MODBUS_PORT"; then
        die "INDUHUB_MODBUS_PORT must be a positive integer without leading zeros"
    fi
    if [ "$INDUHUB_MODBUS_PORT" -gt 65535 ]; then
        die "INDUHUB_MODBUS_PORT must be between 1 and 65535"
    fi

    INDUHUB_MODBUS_UNIT=${INDUHUB_MODBUS_UNIT:-1}
    if ! is_canonical_non_negative_int "$INDUHUB_MODBUS_UNIT"; then
        die "INDUHUB_MODBUS_UNIT must be a non-negative integer without leading zeros"
    fi
    if [ "$INDUHUB_MODBUS_UNIT" -gt 247 ]; then
        die "INDUHUB_MODBUS_UNIT must be between 0 and 247"
    fi

    INDUHUB_MODBUS_START=${INDUHUB_MODBUS_START:-0}
    if ! is_canonical_non_negative_int "$INDUHUB_MODBUS_START"; then
        die "INDUHUB_MODBUS_START must be a non-negative integer without leading zeros"
    fi
    if [ "$INDUHUB_MODBUS_START" -gt 65535 ]; then
        die "INDUHUB_MODBUS_START must be between 0 and 65535"
    fi

    INDUHUB_MODBUS_QUANTITY=${INDUHUB_MODBUS_QUANTITY:-2}
    if ! is_canonical_positive_int "$INDUHUB_MODBUS_QUANTITY"; then
        die "INDUHUB_MODBUS_QUANTITY must be a positive integer without leading zeros"
    fi
    if [ "$INDUHUB_MODBUS_QUANTITY" -gt 125 ]; then
        die "INDUHUB_MODBUS_QUANTITY must be between 1 and 125"
    fi
    if [ $((INDUHUB_MODBUS_START + INDUHUB_MODBUS_QUANTITY)) -gt 65536 ]; then
        die "INDUHUB_MODBUS_START + INDUHUB_MODBUS_QUANTITY must not exceed 65536"
    fi

    INDUHUB_MODBUS_BYTE_ORDER=${INDUHUB_MODBUS_BYTE_ORDER:-big}
    case "$INDUHUB_MODBUS_BYTE_ORDER" in
        big|little)
            ;;
        *)
            die "INDUHUB_MODBUS_BYTE_ORDER must be big or little"
            ;;
    esac

    INDUHUB_POLL_INTERVAL=${INDUHUB_POLL_INTERVAL:-$INDUHUB_HTTP_PULL_INTERVAL}
    if ! is_canonical_positive_int "$INDUHUB_POLL_INTERVAL"; then
        die "INDUHUB_POLL_INTERVAL must be a positive integer without leading zeros"
    fi

    FLOW_INTERVAL=$INDUHUB_POLL_INTERVAL
    export INDUHUB_MODBUS_PORT INDUHUB_MODBUS_UNIT INDUHUB_MODBUS_START \
        INDUHUB_MODBUS_QUANTITY INDUHUB_MODBUS_BYTE_ORDER INDUHUB_POLL_INTERVAL
fi

# OPC UA package: the endpoint config node does not evaluate ${ENV}
# placeholders, so the endpoint string is validated here and written into the
# materialized flow below. The node id map is parsed and validated by the node
# script in that step. No numeric flow substitution is needed beyond the inject
# repeat rewrite that already happened above.
if [ "$DRIVER_PACKAGE" = "opcua" ]; then
    case "${INDUHUB_OPCUA_ENDPOINT:-}" in
        opc.tcp://*)
            ;;
        *)
            die "INDUHUB_OPCUA_ENDPOINT must start with opc.tcp://"
            ;;
    esac
    OPCUA_ENDPOINT_HOST=${INDUHUB_OPCUA_ENDPOINT#opc.tcp://}
    OPCUA_ENDPOINT_HOST=${OPCUA_ENDPOINT_HOST%%/*}
    OPCUA_ENDPOINT_HOST=${OPCUA_ENDPOINT_HOST%%:*}
    case "$OPCUA_ENDPOINT_HOST" in
        *[[:space:]]*)
            die "INDUHUB_OPCUA_ENDPOINT host must not contain whitespace"
            ;;
    esac
    if [ -z "$OPCUA_ENDPOINT_HOST" ]; then
        die "INDUHUB_OPCUA_ENDPOINT must include a non-empty host"
    fi

    INDUHUB_POLL_INTERVAL=${INDUHUB_POLL_INTERVAL:-$INDUHUB_HTTP_PULL_INTERVAL}
    if ! is_canonical_positive_int "$INDUHUB_POLL_INTERVAL"; then
        die "INDUHUB_POLL_INTERVAL must be a positive integer without leading zeros"
    fi

    FLOW_INTERVAL=$INDUHUB_POLL_INTERVAL
    export INDUHUB_POLL_INTERVAL
fi

mkdir -p "$DATA_DIR"

[ -f "$FLOW_SOURCE" ] || die "flow package missing: $FLOW_SOURCE"
[ -f "$SETTINGS_SOURCE" ] || die "settings missing: $SETTINGS_SOURCE"
grep -q "$INTERNAL_BROKER_NODE_ID" "$FLOW_SOURCE" \
    || die "broker node $INTERNAL_BROKER_NODE_ID not found in packaged flow"

# Apply the effective interval to every inject node's numeric repeat.
sed "s/\"repeat\"[[:space:]]*:[[:space:]]*[0-9][0-9]*/\"repeat\": ${FLOW_INTERVAL}/" \
    "$FLOW_SOURCE" > "$FLOW_TARGET"
grep -Eq "\"repeat\"[[:space:]]*:[[:space:]]*${FLOW_INTERVAL}([^0-9]|$)" "$FLOW_TARGET" \
    || die "failed to apply ${FLOW_INTERVAL} to the inject node"
chmod 600 "$FLOW_TARGET"

# The Modbus contrib nodes do not substitute ${ENV} placeholders, so write the
# validated endpoint/register values into the materialized flow and re-parse it
# to prove the file is valid JSON before Node-RED starts.
if [ "$DRIVER_PACKAGE" = "modbus-tcp" ]; then
    command -v node >/dev/null 2>&1 || die "node executable not found"
    DRIVER_HOST_FLOW_FILE="$FLOW_TARGET" \
    DRIVER_HOST_MODBUS_CLIENT_NODE_ID="$MODBUS_CLIENT_NODE_ID" \
    node - <<'NODE'
const fs = require("fs");
const file = process.env.DRIVER_HOST_FLOW_FILE;
const clientId = process.env.DRIVER_HOST_MODBUS_CLIENT_NODE_ID;
const flow = JSON.parse(fs.readFileSync(file, "utf8"));
const client = flow.find((node) => node.id === clientId);
if (!client) {
    throw new Error("modbus-client node " + clientId + " not found");
}
client.clienttype = "tcp";
client.tcpHost = process.env.INDUHUB_MODBUS_HOST;
client.tcpPort = Number(process.env.INDUHUB_MODBUS_PORT);
client.unit_id = Number(process.env.INDUHUB_MODBUS_UNIT);
const read = flow.find((node) => node.type === "modbus-read");
if (!read) {
    throw new Error("modbus-read node not found");
}
read.unitid = Number(process.env.INDUHUB_MODBUS_UNIT);
read.adr = Number(process.env.INDUHUB_MODBUS_START);
read.quantity = Number(process.env.INDUHUB_MODBUS_QUANTITY);
read.rate = Number(process.env.INDUHUB_POLL_INTERVAL);
read.rateUnit = "s";
fs.writeFileSync(file, JSON.stringify(flow, null, 4) + "\n", { mode: 0o600 });
JSON.parse(fs.readFileSync(file, "utf8"));
NODE
    chmod 600 "$FLOW_TARGET"
fi

# The OPC UA endpoint config node does not substitute ${ENV}, so write the
# validated endpoint string into the materialized flow. The same script parses
# INDUHUB_OPCUA_NODE_IDS to fail fast on a malformed node map before Node-RED
# starts: it must be a non-empty JSON array of objects with unique string
# point keys and string nodeId/datatype values, and its point names must equal
# the compiled mapping. Request payloads carry bare node ids (no ;datatype=
# suffix); datatype is metadata only.
if [ "$DRIVER_PACKAGE" = "opcua" ]; then
    command -v node >/dev/null 2>&1 || die "node executable not found"
    DRIVER_HOST_FLOW_FILE="$FLOW_TARGET" \
    DRIVER_HOST_OPCUA_ENDPOINT_NODE_ID="$OPCUA_ENDPOINT_NODE_ID" \
    node - <<'NODE'
const fs = require("fs");
const file = process.env.DRIVER_HOST_FLOW_FILE;
const endpointId = process.env.DRIVER_HOST_OPCUA_ENDPOINT_NODE_ID;
const raw = process.env.INDUHUB_OPCUA_NODE_IDS;
let config;
try {
    config = JSON.parse(raw);
} catch (err) {
    throw new Error("INDUHUB_OPCUA_NODE_IDS is not valid JSON");
}
if (!Array.isArray(config) || config.length === 0) {
    throw new Error("INDUHUB_OPCUA_NODE_IDS must be a non-empty JSON array");
}
const seen = new Set();
config.forEach(function (entry, index) {
    if (entry === null || typeof entry !== "object" || Array.isArray(entry)) {
        throw new Error("OPC UA node entry " + index + " must be an object");
    }
    const point = entry.point;
    const nodeId = entry.nodeId;
    const datatype = entry.datatype;
    if (typeof point !== "string" || !point.trim()) {
        throw new Error("OPC UA node entry " + index + " missing point");
    }
    if (typeof nodeId !== "string" || !nodeId.trim()) {
        throw new Error("OPC UA node entry " + index + " missing nodeId");
    }
    if (typeof datatype !== "string" || !datatype.trim()) {
        throw new Error("OPC UA node entry " + index + " missing datatype");
    }
    if (seen.has(point)) {
        throw new Error("duplicate OPC UA point " + point);
    }
    seen.add(point);
});
const flow = JSON.parse(fs.readFileSync(file, "utf8"));
const mapNode = flow.find((node) => node.type === "function" && node.name === "Map OPC UA values");
if (!mapNode) {
    throw new Error("Map OPC UA values node not found");
}
const match = /const nodePoints\s*=\s*(\{[\s\S]*?\});/.exec(mapNode.func || "");
if (!match) {
    throw new Error("compiled node map not found in Map OPC UA values");
}
const compiled = JSON.parse(match[1]);
const compiledPoints = Object.keys(compiled).sort();
const requestPoints = Array.from(seen).sort();
if (compiledPoints.length !== requestPoints.length || compiledPoints.some(function (point, index) {
    return point !== requestPoints[index];
})) {
    throw new Error(
        "INDUHUB_OPCUA_NODE_IDS point names must match the compiled mapping: " +
        compiledPoints.join(",")
    );
}
const endpoint = flow.find((node) => node.id === endpointId);
if (!endpoint) {
    throw new Error("OpcUa-Endpoint node " + endpointId + " not found");
}
endpoint.endpoint = process.env.INDUHUB_OPCUA_ENDPOINT;
fs.writeFileSync(file, JSON.stringify(flow, null, 4) + "\n", { mode: 0o600 });
JSON.parse(fs.readFileSync(file, "utf8"));
NODE
    chmod 600 "$FLOW_TARGET"
fi

cp "$SETTINGS_SOURCE" "$SETTINGS_TARGET"
chmod 600 "$SETTINGS_TARGET"

# flows_cred.json is keyed by broker node id and remains readable only by the
# node-red user (umask 077 plus an explicit chmod 600). Node writes it so values
# with quotes or backslashes are escaped correctly without shell tricks. The
# internal broker entry is always written; the external bridge entry is added
# only for the mqtt-bridge package when its optional credential pair is present,
# so stray bridge variables cannot inject a credential for another package.
command -v node >/dev/null 2>&1 || die "node executable not found"
DRIVER_HOST_PACKAGE="$DRIVER_PACKAGE" \
DRIVER_HOST_INTERNAL_BROKER_NODE_ID="$INTERNAL_BROKER_NODE_ID" \
DRIVER_HOST_EXTERNAL_BROKER_NODE_ID="$EXTERNAL_BROKER_NODE_ID" \
DRIVER_HOST_CREDS_FILE="$CREDS_TARGET" \
node - <<'NODE'
const fs = require("fs");
const packageName = process.env.DRIVER_HOST_PACKAGE;
const internalId = process.env.DRIVER_HOST_INTERNAL_BROKER_NODE_ID;
const externalId = process.env.DRIVER_HOST_EXTERNAL_BROKER_NODE_ID;
const file = process.env.DRIVER_HOST_CREDS_FILE;
const credentials = {};
credentials[internalId] = {
    user: process.env.INDUHUB_INTERNAL_MQTT_USERNAME,
    password: process.env.INDUHUB_INTERNAL_MQTT_PASSWORD
};
const externalUser = process.env.INDUHUB_MQTT_BRIDGE_USERNAME;
const externalPass = process.env.INDUHUB_MQTT_BRIDGE_PASSWORD;
if (packageName === "mqtt-bridge" && externalUser && externalPass) {
    credentials[externalId] = {
        user: externalUser,
        password: process.env.INDUHUB_MQTT_BRIDGE_PASSWORD
    };
}
fs.writeFileSync(file, JSON.stringify(credentials, null, 2) + "\n", { mode: 0o600 });
NODE
chmod 600 "$CREDS_TARGET"

# Credentials are now on disk; do not expose them to function nodes via env.
unset INDUHUB_INTERNAL_MQTT_USERNAME INDUHUB_INTERNAL_MQTT_PASSWORD
unset INDUHUB_MQTT_BRIDGE_USERNAME INDUHUB_MQTT_BRIDGE_PASSWORD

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

log "starting package ${DRIVER_PACKAGE} tenant ${INDUHUB_TENANT_ID} instance ${INDUHUB_DRIVER_INSTANCE_ID} interval ${FLOW_INTERVAL}s"
exec "$NODE_RED_BIN" --settings "$SETTINGS_TARGET" --userDir "$DATA_DIR"
