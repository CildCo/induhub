#!/usr/bin/env bash
# Restore a pg_dump into a scratch database and verify it is usable.
#
# Usage: scripts/restore_drill.sh <dump-file> [scratch-db]
# Requires: pg_restore, psql, and PGHOST/PGUSER/PGPASSWORD as usual.
# The scratch database name must contain "restore" or "drill"; the source
# database is never touched.
set -euo pipefail

DUMP=${1:?usage: restore_drill.sh <dump-file> [scratch-db]}
SCRATCH=${2:-induhub_restore_drill}
SOURCE=${PGDATABASE:-induhub}
KEEP=${KEEP:-0}

if [[ ! -f "$DUMP" ]]; then
    echo "dump not found: $DUMP" >&2
    exit 1
fi
if [[ "$SCRATCH" == "$SOURCE" ]]; then
    echo "refusing to restore over the source database" >&2
    exit 1
fi
if [[ "$SCRATCH" != *restore* && "$SCRATCH" != *drill* ]]; then
    echo "scratch database name must contain 'restore' or 'drill'" >&2
    exit 1
fi
if ! pg_restore -l "$DUMP" >/dev/null; then
    echo "dump is not readable by pg_restore" >&2
    exit 1
fi

cleanup() {
    if [[ "$KEEP" != "1" ]]; then
        psql -d postgres -v ON_ERROR_STOP=1 \
            -c "DROP DATABASE IF EXISTS \"$SCRATCH\"" >/dev/null
    fi
}
trap cleanup EXIT

psql -d postgres -v ON_ERROR_STOP=1 \
    -c "DROP DATABASE IF EXISTS \"$SCRATCH\"" >/dev/null
psql -d postgres -v ON_ERROR_STOP=1 \
    -c "CREATE DATABASE \"$SCRATCH\"" >/dev/null
pg_restore --no-owner --no-privileges --exit-on-error \
    -d "$SCRATCH" "$DUMP"

psql -d "$SCRATCH" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'alembic=' || version_num FROM alembic_version;
SELECT 'tenants=' || count(*) FROM tenant;
SELECT 'devices=' || count(*) FROM device;
SELECT 'readings=' || count(*) FROM reading;
SELECT 'alarms=' || count(*) FROM alarm;
SQL

echo "restore drill passed: $DUMP -> $SCRATCH"
