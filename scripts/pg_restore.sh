#!/usr/bin/env bash
# Restore an InduHub PostgreSQL custom-format dump created by the
# `induhub-backup` CronJob (pg_dump -Fc).
#
# The script never embeds credentials. Connection settings come from the
# standard libpq environment variables (PGHOST, PGPORT, PGUSER, PGDATABASE);
# put the password in PGPASSWORD or, preferably, ~/.pgpass.
#
# Without --yes the script only runs `pg_restore --list` and explains what a
# real restore would do. With --yes it requires INDUHUB_RESTORE_CONFIRM=restore
# and then runs a destructive `pg_restore --clean --if-exists`.
#
# Usage: pg_restore.sh <dump> [--yes]

set -euo pipefail

usage() {
    cat <<'EOF'
Usage: pg_restore.sh <dump> [--yes]

  <dump>    Path to a pg_dump custom-format archive (-Fc).
  --yes     Perform the restore. Without it, only list the archive contents.
  -h, --help
            Show this message.

Required environment for --yes:
  PGHOST      PostgreSQL host or Service name
  PGPORT      PostgreSQL port
  PGUSER      Database user
  PGDATABASE  Target database
  PGPASSWORD  Optional; prefer ~/.pgpass or another libpq password source

Required with --yes:
  INDUHUB_RESTORE_CONFIRM=restore

The restore is destructive: pg_restore --clean --if-exists drops objects in
the target database before recreating them. Restore to a scratch database
first (for example induhub_restore_check), verify the contents, and only then
point PGDATABASE at the production database.
EOF
}

die() {
    printf 'pg_restore.sh: %s\n' "$*" >&2
    exit 1
}

confirm=0
dump=""

while [ "$#" -gt 0 ]; do
    case "$1" in
        --yes)
            confirm=1
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        -*)
            die "unknown option: $1 (use --help)"
            ;;
        *)
            if [ -n "$dump" ]; then
                die "only one dump path is accepted (got '$dump' and '$1')"
            fi
            dump=$1
            ;;
    esac
    shift
done

if [ -z "$dump" ]; then
    usage >&2
    die "missing <dump> path"
fi

if [ ! -f "$dump" ]; then
    die "dump file not found: $dump"
fi

if ! command -v pg_restore >/dev/null 2>&1; then
    die "pg_restore was not found on PATH"
fi

if [ "$confirm" -eq 0 ]; then
    printf 'Dry run: the restore was NOT performed.\n' >&2
    printf 'Archive contents (pg_restore --list):\n' >&2
    pg_restore --list "$dump"
    printf '\nDry run only. To restore, set INDUHUB_RESTORE_CONFIRM=restore and re-run with --yes.\n' >&2
    exit 0
fi

if [ "${INDUHUB_RESTORE_CONFIRM:-}" != "restore" ]; then
    die "refusing to restore: set INDUHUB_RESTORE_CONFIRM=restore to confirm"
fi

for variable in PGHOST PGPORT PGUSER PGDATABASE; do
    if [ -z "${!variable:-}" ]; then
        die "refusing to restore: $variable must be set"
    fi
done

printf 'Restoring %s into %s@%s:%s/%s ...\n' \
    "$dump" "$PGUSER" "$PGHOST" "$PGPORT" "$PGDATABASE" >&2

pg_restore --clean --if-exists --no-owner \
    -h "$PGHOST" \
    -p "$PGPORT" \
    -U "$PGUSER" \
    -d "$PGDATABASE" \
    "$dump"

printf 'Restore finished. Verify the schema and row counts before directing traffic at %s.\n' \
    "$PGDATABASE" >&2
