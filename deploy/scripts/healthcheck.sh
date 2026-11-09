#!/usr/bin/env bash
# Health check for the ResearchForge control plane. Exit 0 = healthy.
#
#   API_URL=http://127.0.0.1:8787 deploy/scripts/healthcheck.sh
#
# Checks, in order: the process answers, the database is reachable through the API,
# the schema is at the expected table count, and (when a local psql is configured)
# the database accepts a query directly.
set -euo pipefail

API_URL="${API_URL:-http://127.0.0.1:8787}"
EXPECTED_TABLES="${EXPECTED_TABLES:-29}"
CURL="${CURL:-curl}"

fail() { printf 'UNHEALTHY: %s\n' "$1" >&2; exit 1; }

command -v "$CURL" >/dev/null 2>&1 || fail "curl is not installed"

health="$("$CURL" -fsS --max-time 5 "$API_URL/healthz" 2>/dev/null)" || fail "$API_URL/healthz did not answer"
printf '%s' "$health" | grep -Eq '"ok"[[:space:]]*:[[:space:]]*true' || fail "healthz is not ok: $health"

ready="$("$CURL" -fsS --max-time 10 "$API_URL/readyz" 2>/dev/null)" || fail "$API_URL/readyz did not answer"
printf '%s' "$ready" | grep -Eq '"ok"[[:space:]]*:[[:space:]]*true' || fail "readiness is not ok: $ready"

# /readyz reports the table names, e.g. {"ok":true,"tables":["app_user",...]}; count them.
array="$(printf '%s' "$ready" | sed -n 's/.*"tables"[[:space:]]*:[[:space:]]*\[\([^]]*\)\].*/\1/p')"
tables="$(printf '%s' "$array" | grep -o '"' | wc -l | tr -d ' ')"
tables=$(( tables / 2 ))
if [ "${tables:-0}" -lt "$EXPECTED_TABLES" ]; then
    fail "only $tables tables visible, expected at least $EXPECTED_TABLES (migrations missing?)"
fi

if [ -n "${PGDATABASE:-}" ]; then
    : "${PGHOST:=127.0.0.1}"
    : "${PGPORT:=5432}"
    PSQL="${PSQL:-psql}"
    if command -v "$PSQL" >/dev/null 2>&1; then
        one="$("$PSQL" -Atqc 'select 1' 2>/dev/null)" || fail "psql cannot reach $PGHOST:$PGPORT/$PGDATABASE"
        [ "$one" = "1" ] || fail "psql returned '$one' instead of 1"
    fi
fi

printf 'healthy: tables=%s url=%s\n' "${tables:-unknown}" "$API_URL"
