# Install / Upgrade / Rollback Report

Date: 2026-12-01. All exercises used isolated copies; no production database was touched.

## 1. Real user database upgrade (v5 → v33)

The desktop app data database (`%APPDATA%\com.researchforge.desktop\sidecar\researchforge.db`)
was copied to `.work/_appdata_upgrade/` and opened with the current `Store`.

| Metric | Before | After |
|---|---|---|
| schema version | 5 | 33 |
| tables | 15 | 85 |
| tables missing | — | **0** |
| rows lost | — | **0** |

New tables include the full RC6–RC21 set (`evidence_*`, `quality_*`, `collab_*`,
`research_loop_*`, `users`, `project_members`, `permission_audit`, …).

This is the strongest available evidence that an existing installation upgrades without data
loss.

## 2. Migration contract tests

`tests/integration/test_rc21_migration_v33.py` — **4 passed**:

1. v24 → v33 preserves project/thesis/claim/source rows and backfills `local-owner` as owner.
2. Running `migrate()` twice is idempotent (one `schema_migrations` row for v33).
3. Rolling back to v32 drops only v33 objects; data survives; re-upgrade works.
4. A deliberately broken v33 migration leaves the schema at 32 and creates **no** partial
   table (transaction rollback verified).

## 3. Backup / restore

Full trees + `.git` + app data backed up and verified; independent restore drill executed
restored code and passed 18/18 reliability tests. See `BACKUP_AND_RECOVERY_REPORT.md`.

## 4. Release service

```
$ pytest tests/integration/test_release_ops_routes.py -q
...  (part of the 29 passed batch with durable/recovery)
```

The release service exposes manifest, health/metrics, preflight and verified backup/restore.

## 5. Rollback procedure (documented)

1. Stop the sidecar.
2. Restore `rf.db` from `backups/` (or the P1 backup tree).
3. If only the code regressed, `migrate(to=<previous version>)` runs the `down` lists inside a
   transaction; v33 removes only RBAC tables.
4. Restart and verify `/v1/health` + `PRAGMA integrity_check`.

## 6. Not verified

| Item | Status |
|---|---|
| Windows installer build/run | NOT VERIFIED (no Rust toolchain) |
| Upgrade from a v1–v4 database | NOT VERIFIED (only v5 sample available) |
| Production deployment | out of scope |
