#!/usr/bin/env bash
# Dump the ResearchForge database, verify the dump, and rotate old copies.
#
#   PGDATABASE=researchforge BACKUP_DIR=/var/backups/researchforge deploy/scripts/backup.sh
#
# Optional: BACKUP_GPG_RECIPIENT=<key id> encrypts the dump with gpg.
set -euo pipefail

: "${PGDATABASE:?PGDATABASE is required}"
PGHOST="${PGHOST:-127.0.0.1}"
PGPORT="${PGPORT:-5432}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/researchforge}"
KEEP_DAYS="${KEEP_DAYS:-7}"
PG_BIN="${PG_BIN:-}"
PG_DUMP="${PG_DUMP:-${PG_BIN:+$PG_BIN/}pg_dump}"
PG_RESTORE="${PG_RESTORE:-${PG_BIN:+$PG_BIN/}pg_restore}"

mkdir -p "$BACKUP_DIR"
chmod 0700 "$BACKUP_DIR" 2>/dev/null || true

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$BACKUP_DIR/researchforge-$stamp.dump"

"$PG_DUMP" --format=custom --no-owner --no-privileges \
    --host="$PGHOST" --port="$PGPORT" --dbname="$PGDATABASE" --file="$target"

bytes="$(wc -c <"$target" | tr -d ' ')"
if [ "${bytes:-0}" -lt 1024 ]; then
    printf 'BACKUP FAILED: %s is only %s bytes\n' "$target" "$bytes" >&2
    rm -f "$target"
    exit 1
fi

# A dump that cannot even be listed is not a backup.
"$PG_RESTORE" --list "$target" >/dev/null

read -r tables < <("$PG_RESTORE" --list "$target" | grep -c 'TABLE DATA' || true)
sha="$(sha256sum "$target" | cut -d' ' -f1)"
printf '%s  %s\n' "$sha" "$(basename "$target")" >"$target.sha256"

final="$target"
if [ -n "${BACKUP_GPG_RECIPIENT:-}" ]; then
    command -v gpg >/dev/null 2>&1 || { printf 'BACKUP FAILED: gpg requested but missing\n' >&2; exit 1; }
    gpg --batch --yes --encrypt --recipient "$BACKUP_GPG_RECIPIENT" --output "$target.gpg" "$target"
    rm -f "$target" "$target.sha256"
    final="$target.gpg"
    sha256sum "$final" | cut -d' ' -f1 >"$final.sha256"
fi
chmod 0600 "$final" "$final.sha256" 2>/dev/null || true

find "$BACKUP_DIR" -maxdepth 1 -type f -name 'researchforge-*.dump*' -mtime "+$KEEP_DAYS" -delete

printf 'backup ok: %s bytes=%s tables_with_data=%s sha256=%s\n' "$final" "$bytes" "${tables:-?}" "$sha"
