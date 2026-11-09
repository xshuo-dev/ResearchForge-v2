#!/usr/bin/env bash
# One-shot monitoring probe. Prints one JSON line; exits non-zero when a threshold is crossed.
#
#   API_URL=http://127.0.0.1:8787 PGDATABASE=researchforge deploy/scripts/monitor.sh
#
# Designed for a 15-minute systemd timer or cron entry: OnFailure= (or cron mail) is the alert
# channel. There is deliberately no external metrics service, so nothing leaves the host.
set -euo pipefail

API_URL="${API_URL:-http://127.0.0.1:8787}"
PGHOST="${PGHOST:-127.0.0.1}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:-postgres}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/researchforge}"
WARN_RSS_MB="${WARN_RSS_MB:-400}"
FAIL_RSS_MB="${FAIL_RSS_MB:-480}"
WARN_DISK_GB="${WARN_DISK_GB:-2}"
FAIL_DISK_GB="${FAIL_DISK_GB:-0.5}"
WARN_BACKUP_H="${WARN_BACKUP_H:-36}"
FAIL_BACKUP_H="${FAIL_BACKUP_H:-72}"
CURL="${CURL:-curl}"

status=0
notes=()

api_ok=false
if command -v "$CURL" >/dev/null 2>&1 && "$CURL" -fsS --max-time 5 "$API_URL/healthz" >/dev/null 2>&1; then
    api_ok=true
else
    status=2
    notes+=("api_unreachable")
fi

rss_mb=null
pid=""
if command -v pgrep >/dev/null 2>&1; then
    pid="$(pgrep -f 'uvicorn apps.api.main:app' 2>/dev/null | head -n1 || true)"
fi
if [ -n "${pid:-}" ] && [ -r "/proc/$pid/status" ]; then
    rss_mb=$(( $(awk '/VmRSS/ {print $2}' "/proc/$pid/status") / 1024 ))
    [ "$rss_mb" -ge "$FAIL_RSS_MB" ] && { status=2; notes+=("rss_over_${FAIL_RSS_MB}mb"); }
    [ "$rss_mb" -ge "$WARN_RSS_MB" ] && [ "$rss_mb" -lt "$FAIL_RSS_MB" ] && notes+=("rss_over_${WARN_RSS_MB}mb")
fi

db_mb=null
rows_pending=null
db_ok=false
PSQL="${PSQL:-psql}"
if [ -n "${PGDATABASE:-}" ] && command -v "$PSQL" >/dev/null 2>&1; then
    if size="$("$PSQL" -Atqc 'select pg_database_size(current_database())/1048576' "$PGDATABASE" 2>/dev/null)"; then
        db_mb="${size:-0}"; db_ok=true
    else
        status=2; notes+=("db_query_failed")
    fi
fi

disk_gb=null
if command -v df >/dev/null 2>&1; then
    disk_gb="$(df -Pk "$BACKUP_DIR" 2>/dev/null | awk 'NR==2 {printf "%.1f", $4/1048576}' || echo null)"
    if [ "$disk_gb" != "null" ]; then
        awk -v v="$disk_gb" -v w="$WARN_DISK_GB" -v f="$FAIL_DISK_GB" 'BEGIN {
            if (v+0 <= f+0) exit 2; if (v+0 <= w+0) exit 1; exit 0 }' || {
            rc=$?
            [ "$rc" = 2 ] && { status=2; notes+=("disk_below_${FAIL_DISK_GB}gb"); }
            [ "$rc" = 1 ] && notes+=("disk_below_${WARN_DISK_GB}gb")
        }
    fi
fi

backup_age_h=null
if [ -d "$BACKUP_DIR" ]; then
    newest="$(ls -1t "$BACKUP_DIR"/researchforge-*.dump* 2>/dev/null | head -n1 || true)"
    if [ -n "$newest" ]; then
        mtime="$(stat -c %Y "$newest" 2>/dev/null || stat -f %m "$newest" 2>/dev/null || echo 0)"
        backup_age_h=$(( ( $(date +%s) - mtime ) / 3600 ))
        [ "$backup_age_h" -ge "$FAIL_BACKUP_H" ] && { status=2; notes+=("backup_older_than_${FAIL_BACKUP_H}h"); }
        [ "$backup_age_h" -ge "$WARN_BACKUP_H" ] && [ "$backup_age_h" -lt "$FAIL_BACKUP_H" ] && \
            notes+=("backup_older_than_${WARN_BACKUP_H}h")
    else
        status=2; notes+=("no_backup_found")
    fi
fi

ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
joined=""
for note in ${notes[@]+"${notes[@]}"}; do
    if [ -z "$joined" ]; then joined="\"$note\""; else joined="$joined,\"$note\""; fi
done
printf '{"ts":"%s","api_ok":%s,"api_rss_mb":%s,"db_ok":%s,"db_size_mb":%s,"disk_free_gb":%s,"backup_age_hours":%s,"status":%s,"notes":[%s]}\n' \
    "$ts" "$api_ok" "$rss_mb" "$db_ok" "$db_mb" "$disk_gb" "$backup_age_h" "$status" "$joined"

exit "$status"
