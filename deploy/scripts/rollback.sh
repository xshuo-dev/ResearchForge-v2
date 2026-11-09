#!/usr/bin/env bash
# Swap the live database for a restored dump. This is the data half of a rollback.
#
#   PGDATABASE=researchforge deploy/scripts/rollback.sh /var/backups/.../researchforge-....dump
#
# Steps: restore into a new database, verify it, terminate connections to the live one,
# rename live -> <name>_pre_<stamp>, rename restored -> <name>. The old database is kept
# (not dropped) so an incident review can inspect it; dropping it is a manual step.
#
# Requires the API to be stopped (or it will reconnect to the renamed database and fail).
# Refuses to run while the API answers /healthz.
set -euo pipefail

dump="${1:?usage: rollback.sh <dump file>}"
: "${PGDATABASE:?PGDATABASE is required}"
PGHOST="${PGHOST:-127.0.0.1}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:-postgres}"
API_URL="${API_URL:-http://127.0.0.1:8787}"
PG_BIN="${PG_BIN:-}"
PSQL="${PSQL:-${PG_BIN:+$PG_BIN/}psql}"
CURL="${CURL:-curl}"
HERE="$(cd "$(dirname "$0")" && pwd)"

if command -v "$CURL" >/dev/null 2>&1 && "$CURL" -fsS --max-time 3 "$API_URL/healthz" >/dev/null 2>&1; then
    printf 'ROLLBACK REFUSED: the API at %s is still running. Stop it first.\n' "$API_URL" >&2
    exit 1
fi

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
restored="${PGDATABASE}_rollback_$stamp"
RESTORE_DB="$restored" "$HERE/restore.sh" "$dump"

export PGHOST PGPORT PGUSER
"$PSQL" -Atqc \
    "select pg_terminate_backend(pid) from pg_stat_activity where datname = '$PGDATABASE' and pid <> pg_backend_pid()" \
    postgres

previous="${PGDATABASE}_pre_$stamp"
"$PSQL" -Atqc "alter database \"$PGDATABASE\" rename to \"$previous\"" postgres
"$PSQL" -Atqc "alter database \"$restored\" rename to \"$PGDATABASE\"" postgres

printf 'rollback ok: live=%s previous=%s start the API and run healthcheck.sh\n' "$PGDATABASE" "$previous"
