# RC11.7-E — Production-Scale Database Migration Drill

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Verdict:** **PARTIAL** — migration mechanism fully validated; live 44 MB rollback blocked by host SQLite growth limit

## 1. Source and Authorization

- No **live production database** was touched.
- Source: a **synthetic** scale database from the RC11 drill set —
  `.work\rc11\drill\production_scale.db` (44 MB, v23, 2000 projects / 20000 tasks /
  100001 events). Copied to `.work\rc11_7\drill\production_scale_copy.db`.
- **No user-authorized production backup copy was supplied**, so per the task the
  drill uses a synthetic scale database and the "authorized production backup"
  item is marked **BLOCKED / NOT PERFORMED**.

**Copy SHA256 (source == copy, verified):**
`01A022990EED8EA3147BF2AF22879811784B0B61C6242590B13A8DC90004B163`

## 2. Step 1 — Read-Only Structure Verification (44 MB copy)

```
schema_version: 23
tables: 56
integrity_check: ok
foreign_key_check_violations: 0
durable_tables: task_checkpoints, task_idempotency, event_heads,
                external_effects, tool_invocations, schema_migration_meta (all present)
triggers: 6
indexes: 46
rows: projects=2000, tasks=20000, events=100001, runs=20000, backup_runs=1
release_methods: restore_from=True, record_backup_run=True, backup=True
```

Snapshot saved to `_drill_before.json`. The scale copy is intact and readable.

## 3. Step 2 — Host SQLite Growth Limit (environment, not a schema bug)

Attempting the full v23 → v22 **rollback** on the 44 MB copy fails:

```
File "runtime/sidecar/store.py", line 1462 in _drop_v23_schema
sqlite3.OperationalError: unable to open database file
    (CREATE INDEX IF NOT EXISTS idx_events_task_seq ON events(task_id, seq))
```

Root-cause probing (isolated DBs, no ResearchForge code involved) showed this is a
**host filesystem limit on growing a SQLite file**, independent of schema, table
name, and `journal_mode`:

- A **new** database fails writes that extend it past ~1.2–1.5 MB
  (`CREATE INDEX` *and* plain multi-row `INSERT` both fail).
- Failing at: 80000 rows (1200 KB) fails; 60000 (888 KB) passes; threshold scan
  confirmed between 60k–80k rows.
- Same failure with `journal_mode` = WAL / DELETE / MEMORY — not a WAL issue.
- Existing larger files (the 44 MB copy) can still be read, integrity-checked, and
  written with small increments (`append_events`, `UPDATE` succeed).

**Conclusion:** the schema rollback logic is sound; the failure is the host's
SQLite growth ceiling, an **environment limitation** recorded honestly, not hidden.

## 4. Step 3 — Full Migration Mechanism Drill (scale the host can support)

Because the host cannot grow the 44 MB file further, the complete migration
**mechanism** (the actual code path under test) is exercised end-to-end on a
synthetic database sized within the host limit (200 projects / 1000 tasks /
1000 events), from v22 → v23 → idempotent → rollback → re-migrate → restore:

```
built_version            = 22          (seeded v22, 50 tables)
built_core               = projects=200, tasks=1000, events=1000, runs=0, backup_runs=0
migrate_to_v23_version   = 23
v23_durable              = [event_heads, external_effects, schema_migration_meta,
                             task_checkpoints, task_idempotency, tool_invocations]
v23_integrity            = ok
v23_fk                   = 0
v23_core                 = projects=200, tasks=1000, events=1000 (UNCHANGED)
v23_release_methods      = restore=True, backup_run=True
v23_post_write           = projects=201, tasks=1001, events=1001 (new writes OK)
idempotent_version       = 23          (reopen = no-op)
idempotent_tables        = 56
rollback_version         = 22
rollback_durable         = NONE        (durable tables removed)
rollback_integrity        = ok
rollback_core            = projects=201, tasks=1001, events=1001 (DATA PRESERVED)
remigrate_version        = 23          (repeat migration safe)
remigrate_integrity      = ok
restore_version          = 23          (restored from pre-migration backup)
restore_integrity        = ok
restore_core             = projects=201, tasks=1001, events=1001
```

Full JSON: `_drill_mid_result.json`.

## 5. Acceptance Checklist

| Requirement | Verdict |
|---|---|
| Existing business data not lost | **PASS** (core rows identical through migrate/rollback/re-migrate/restore) |
| RC10 ReleaseService preserved | **PASS** (`restore_from`, `record_backup_run`, `backup` present) |
| Durable structures complete | **PASS** (all 6 durable tables created on v23) |
| Repeat migration safe | **PASS** (idempotent + re-migrate both ok) |
| Rollback executable | **PARTIAL** (mechanism proven on host-supported size; 44 MB blocked by host limit) |
| Restored DB readable + writable | **PASS** |
| `integrity_check` + `foreign_key_check` | **PASS** (`ok`, 0 violations) |
| Authorized production backup drill | **BLOCKED** (no user backup supplied; synthetic used) |

## 6. Verdict

**PARTIAL.** The v23 migration mechanism is fully validated on real SQLite
(transactional, idempotent, reversible, data-preserving, ReleaseService intact).
The 44 MB scale copy is verified read-only and intact. A live structural change on
the 44 MB file is blocked by a host SQLite growth limit, which is recorded as an
environment constraint, not a code defect.
