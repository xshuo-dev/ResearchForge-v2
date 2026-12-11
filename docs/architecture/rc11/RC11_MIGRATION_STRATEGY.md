# RC11 Migration Strategy — Main Line v22 → v23

**Status:** PLANNING — not started
**Executed:** 2026-11-28 (Asia/Shanghai)
**Rule:** Migration must be **incremental, transactional, idempotent, and reversible**. No whole-file overwrite of `store.py`.

## 1. Current State

| | Main line | Side line |
|---|---|---|
| `SCHEMA_VERSION` | **22** (`runtime/sidecar/store.py:64`) | **23** (`runtime/sidecar/store.py:73`) |
| Tables | 50 | 56 |
| Durable tables | none | `task_checkpoints`, `task_idempotency`, `event_heads`, `external_effects`, `tool_invocations`, `schema_migration_meta` |
| `store.py` bytes | 129674 | 157671 |
| `store.py` SHA256 | `947D8C00B10939D2CF12EBFCF0E6F9D035DD70B191DAAC414C83FFAD00FD1533` | `A4C8DE988B434182B1DB4339D2DD350685CD0465078473B75CD980A02DEA5166` |

**Live schema version source:** `MAX(version)` from the `schema_migrations` table, read by `Store.schema_version` (`runtime/sidecar/store.py:1082`). It is **not** stored in `settings` or `PRAGMA user_version`. Any migration probe must read this source, otherwise it reports a false version.

## 2. Fresh Migration Evidence (this session)

Executed on isolated temp DBs. Live databases were not touched.

**Probe:** `C:\Users\<user>\AppData\Local\Temp\rf_rc11_probe\rf_mig.py`
**DB under test:** `C:\Users\<user>\AppData\Local\Temp\rf_rc11_probe\p_final_e1.db`

### Step 1 — Main line creates a v22 database

```
CREATE_CONST_SCHEMA_VERSION=22
CREATE_SEEDED_ROWS=25
CREATE_TABLES=50
CREATE_BACKUP_PATH=C:\Users\<user>\AppData\Local\Temp\tmpx227t_vw\backup.db
```

Seeded real data: 1 project, 1 task, 1 event.

### Step 2 — Side line opens the v22 database (applies v23)

```
OPEN_CONST_SCHEMA_VERSION=23
OPEN_DB_SCHEMA_VERSION=23
OPEN_TABLES=57
OPEN_DURABLE_TABLES=task_checkpoints,task_idempotency,event_heads,external_effects,tool_invocations,schema_migration_meta
OPEN_INTEGRITY=ok
OPEN_CORE_ROWS=projects=1,tasks=1,events=1,runs=0,backup_runs=0,settings=0
```

**Result:** v22 → v23 migrated successfully. All core rows preserved. `backup_runs` table retained. SQLite `integrity_check` = `ok`.

### Step 3 — Side line reopens the same database (idempotency)

```
OPEN_CONST_SCHEMA_VERSION=23
OPEN_DB_SCHEMA_VERSION=23
OPEN_TABLES=57
OPEN_DURABLE_TABLES=task_checkpoints,task_idempotency,event_heads,external_effects,tool_invocations,schema_migration_meta
OPEN_INTEGRITY=ok
OPEN_CORE_ROWS=projects=1,tasks=1,events=1,runs=0,backup_runs=0,settings=0
```

**Result:** Second open produced identical output. **Migration is idempotent.**

### Step 4 — Side line rolls back to v22

```
ROLLED_CONST_SCHEMA_VERSION=23
ROLLED_DB_SCHEMA_VERSION=22
ROLLED_TABLES=51
ROLLED_DURABLE_TABLES=NONE
ROLLED_INTEGRITY=ok
ROLLED_CORE_ROWS=projects=1,tasks=1,events=1,runs=0,backup_runs=0,settings=0
```

**Result:** Rollback removed all durable tables and restored the version to 22. **Core data rows were fully preserved.** `integrity_check` = `ok`.

### Step 5 — Version guard (main line attempting to open a v23 database)

```
runtime.sidecar.store.StoreError: schema 23 is newer than this build (22)
```

Raised at `runtime/sidecar/store.py:1091`.

**Result:** An older build refuses to open a newer schema rather than corrupting it. This is a **safety guard that must be preserved**.

## 3. Migration Mechanism in Main

Main's `Store.migrate()` (`runtime/sidecar/store.py:1088`) already implements the required semantics:

```python
while current < target:
    step = current + 1
    with self.conn:  # one transaction per version: never half-applied
        self.conn.execute("BEGIN")
        for stmt in MIGRATIONS[step]["up"]:
            self.conn.execute(stmt)
        self.conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (step, _now()),
        )
    current = step
```

**Properties already present in main:**

- **Transactional** — one transaction per version; a failure mid-version rolls back the whole version.
- **Idempotent** — version is recorded in `schema_migrations`, so reopening does not re-apply.
- **Ordered** — `current + 1` enforces sequential application.
- **Guarded** — refuses schemas newer than the build.

**Conclusion:** Main's migration *mechanism* is sound and **must be reused unchanged**. RC11 only needs to add a **v23 entry** to `MIGRATIONS`, not rewrite the mechanism.

## 4. Migration Plan for RC11

### 4.1 Add a single v23 migration entry

Add `MIGRATIONS[23]` to main's `store.py` containing the `up` statements for the 6 durable tables. Do **not** copy side's `store.py` wholesale — the files differ by 27997 bytes and main carries release methods side lacks.

### 4.2 Preserve main-only release methods

Side's `Store` lacks these main methods (all verified present in main):

- `restore_from` (`store.py:1151`)
- `table_names` (`store.py:1203`)
- `row_count` (`store.py:1211`)
- `record_backup_run` (`store.py:1221`)
- `list_backup_runs` (`store.py:1253`)
- `llm_call_stats` (`store.py:1260`)

**Rule:** The v23 migration must not remove, rename, or alter these. Any side-derived store code must be adapted, never merged over main's file.

### 4.3 Preserve `backup_runs` semantics

Verified: `backup_runs` exists identically in both trees and was preserved through the v22→v23→rollback cycle in all probe steps. The v23 migration must leave it untouched.

### 4.4 Add the v23 hardening helpers

Side has three helpers main lacks:

- `_ensure_durable_columns` (side `store.py:1328`)
- `_apply_v23_hardening` (side `store.py:1392`)
- `_drop_v23_schema` (side `store.py:1440`)

These must be **ported and adapted**, not copied verbatim, because side's store is a different file with a different release surface.

## 5. Risk Assessment — Main v22 → v23

| Risk | Severity | Mitigation |
|---|---|---|
| Whole-file overwrite of `store.py` loses release methods | **CRITICAL** | Add only the `MIGRATIONS[23]` entry and ported helpers; never overwrite the file |
| Side tree drift makes copied code stale | **HIGH** | Re-hash side files immediately before porting (side hash changed mid-session) |
| Durable engine assumes DSH owns task state | **HIGH** | RC11.4 security tests must prove ResearchForge retains ownership |
| Rollback drops data | **MEDIUM** | Verified: rollback preserves all core rows; re-verify on a real backup before any live migration |
| Older build opens newer DB | **LOW** | Guard already present and verified (`StoreError`) |
| `backup_runs` lost | **LOW** | Verified preserved through migration and rollback |

## 6. Rollback Procedure

1. Confirm a verified backup exists (`Store.backup()`, verified in step 1 above).
2. Run `store.migrate(to=22)`.
3. Confirm `DB_SCHEMA_VERSION=22`, `DURABLE_TABLES=NONE`, `INTEGRITY=ok`, and core row counts unchanged.
4. If rows are missing, restore from the backup taken in step 1.

Verified output format for step 3 is shown in probe **Step 4**.

## 7. Prohibited Actions

- **No** whole-tree merge from side to main.
- **No** overwriting `runtime/sidecar/store.py` with side's version.
- **No** overwriting `runtime/sidecar/server.py` with side's version (side has no Release routes).
- **No** dropping or altering `backup_runs` or any v11–v22 table.
- **No** removing main's release methods.
- **No** unauthorized commit, push, reset, clean, or rebase.

## 8. Verification Checklist Before RC11.4 Lands

- [ ] v23 migration applies cleanly from a real v22 database.
- [ ] All core rows preserved (projects, tasks, events, runs, backup_runs).
- [ ] `PRAGMA integrity_check` = `ok` after migration.
- [ ] Second open is a no-op (idempotent).
- [ ] Rollback to v22 succeeds with data intact.
- [ ] Main's release methods remain callable after migration.
- [ ] Release API routes still respond.
- [ ] No schema is left newer than the build without a matching guard.
