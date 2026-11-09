#!/usr/bin/env bash
# Restore a dump into a NEW database and prove it is complete. The live database is untouched.
#
#   PGDATABASE=researchforge RESTORE_DB=researchforge_restore CHECK_TABLES=29 \
#       deploy/scripts/restore.sh /var/backups/researchforge/researchforge-....dump
#
# Exits non-zero if the restored database has fewer tables than CHECK_TABLES or the
# migrations bookkeeping is missing.
set -euo pipefail

dump="${1:?usage: restore.sh <dump file>}"
: "${PGDATABASE:?PGDATABASE is required}"
PGHOST="${PGHOST:-127.0.0.1}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:-postgres}"
RESTORE_DB="${RESTORE_DB:-${PGDATABASE}_restore_$(date -u +%Y%m%dT%H%M%S)}"
CHECK_TABLES="${CHECK_TABLES:-${EXPECTED_TABLES:-29}}"
PG_BIN="${PG_BIN:-}"
PSQL="${PSQL:-${PG_BIN:+$PG_BIN/}psql}"
PG_RESTORE="${PG_RESTORE:-${PG_BIN:+$PG_BIN/}pg_restore}"
CREATEDB="${CREATEDB:-${PG_BIN:+$PG_BIN/}createdb}"

[ -f "$dump" ] || { printf 'RESTORE FAILED: %s does not exist\n' "$dump" >&2; exit 1; }
if [ -f "$dump.sha256" ]; then
    expected="$(cut -d' ' -f1 <"$dump.sha256")"
    actual="$(sha256sum "$dump" | cut -d' ' -f1)"
    [ "$expected" = "$actual" ] || { printf 'RESTORE FAILED: checksum mismatch\n' >&2; exit 1; }
fi

export PGHOST PGPORT PGUSER
"$CREATEDB" "$RESTORE_DB"
"$PG_RESTORE" --no-owner --no-privileges --dbname="$RESTORE_DB" "$dump"

tables="$("$PSQL" -Atqc \
    "select count(*) from information_schema.tables where table_schema='public'" "$RESTORE_DB")"
migrations="$("$PSQL" -Atqc 'select count(*) from schema_migrations' "$RESTORE_DB" 2>/dev/null || echo 0)"
if [ "${tables:-0}" -lt "$CHECK_TABLES" ]; then
    printf 'RESTORE FAILED: %s tables restored, expected %s\n' "$tables" "$CHECK_TABLES" >&2
    exit 1
fi
if [ "${migrations:-0}" -lt 1 ]; then
    printf 'RESTORE FAILED: schema_migrations is empty\n' >&2
    exit 1
fi

printf 'restore ok: db=%s tables=%s migrations=%s source=%s\n' \
    "$RESTORE_DB" "$tables" "$migrations" "$dump"
