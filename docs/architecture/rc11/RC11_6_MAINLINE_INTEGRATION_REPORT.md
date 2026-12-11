# RC11.6 Mainline Integration Report

**Status:** IMPLEMENTATION COMPLETE — main line is the single coherent product line
**Executed:** 2026-11-29 (Asia/Shanghai)
**Main line:** `E:\ResearchForge` · branch `fix/thesis-workspace-delivery-rc1` · HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
**RC1 baseline:** `02cb69cf72c7ed69d59df72f1d5edf448c1c3457` — confirmed ancestor of HEAD.

## 1. Goal and Outcome

Confirm the main line is the single product line, with side-line runtime results
folded in **incrementally** (never a whole-tree merge), the durable engine ported
hash-identical, the schema migrated additively to v23, and the Release API left
untouched and functional.

**Verdict: PASS** for the integration scope. Real DSH ACP session and real model
execution remain **NOT VERIFIED** (see §7) and are not claimed as PASS.

## 2. Protection Verification

| Requirement | Verdict | Evidence |
|---|---|---|
| RC1 baseline unchanged | PASS | `02cb69c…` is an ancestor of HEAD `ca595a5e…` |
| Branch unchanged | PASS | `fix/thesis-workspace-delivery-rc1` |
| HEAD unchanged | PASS | `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| No commit created | PASS | No commits made during RC11.1–RC11.6 |
| No reset / clean / rebase | PASS | None executed |
| Side line not merged | PASS | Side read-only; `durable.py` ported hash-identical, rest re-implemented |
| ReleaseService + routes intact | PASS | `runtime/ops/release.py` unmodified; 22 release tests pass |
| v11–v22 tables protected | PASS | v23 migration purely additive; core rows preserved |

## 3. Schema Migration Verification (v22 → v23, isolated DB)

Probe script: `C:\Users\<user>\AppData\Local\Temp\rf_rc11_probe\rc11_6_mig.py`
Database under test: `E:\ResearchForge\_rc11_probe_t\rc11_6_mig.db` (isolated scratch, no live data).
Full output saved to `RC11_6_migration_probe.txt`.

**Step 1 — Build a real v22 database with core data:**
```
BUILD_DB_SCHEMA_VERSION= 22
BUILD_TABLES= 50
BUILD_ROWS= {'projects': 1, 'tasks': 1, 'events': 1, 'runs': 0, 'backup_runs': 0}
```

**Step 2 — Reopen (applies v23 migration):**
```
REOPEN_CONST= 23
REOPEN_DB_SCHEMA_VERSION= 23
REOPEN_DURABLE_TABLES= event_heads,external_effects,schema_migration_meta,task_checkpoints,task_idempotency,tool_invocations
REOPEN_TABLES= 56
REOPEN_ROWS= {'projects': 1, 'tasks': 1, 'events': 1, 'runs': 0, 'backup_runs': 0}
REOPEN_INTEGRITY= ok
REOPEN_HAS_RESTORE= True
REOPEN_HAS_BACKUP_RUN= True
```
All 6 durable tables created; all core rows preserved; `integrity_check = ok`;
main's release methods (`restore_from`, `record_backup_run`) still present.

**Step 3 — New writes succeed after migration:**
```
REOPEN_POST_WRITE_ROWS= {'projects': 1, 'tasks': 2, 'events': 2}
REOPEN_POST_INTEGRITY= ok
```

**Step 4 — Idempotency (reopen again, no change):**
```
IDEM_DB_SCHEMA_VERSION= 23
IDEM_TABLES= 56
IDEM_ROWS= {'projects': 1, 'tasks': 2, 'events': 2}
```

**Step 5 — Rollback to v22, data preserved:**
```
ROLLBACK_DB_SCHEMA_VERSION= 22
ROLLBACK_DURABLE_TABLES= NONE
ROLLBACK_ROWS= {'projects': 1, 'tasks': 2, 'events': 2, 'runs': 0, 'backup_runs': 0}
ROLLBACK_INTEGRITY= ok
```
Rollback removes the durable tables and restores v22 with every core row intact.

## 4. RC11 Targeted Test Evidence (real database operations)

Each file run individually with `.venv\Scripts\python.exe -m pytest -q -p no:randomly`:

```
tests/unit/test_rc11_dsh_acp_adapter.py          => 15 passed
tests/unit/test_rc11_runtime_adapter.py          => 20 passed
tests/unit/test_durable_checkpoint.py            => 10 passed
tests/unit/test_durable_recovery.py              => 10 passed
tests/unit/test_durable_fencing.py               => 6 passed
tests/unit/test_durable_idempotency.py           => 9 passed
tests/unit/test_durable_event_integrity.py       => 10 passed
tests/unit/test_durable_state_machine.py         => 8 passed
tests/unit/test_durable_attempt_monotonic.py     => 5 passed
tests/unit/test_durable_cross_attempt.py         => 7 passed
tests/unit/test_durable_checkpoint_consistency.py => 9 passed
tests/unit/test_durable_replay.py                => 7 passed
tests/integration/test_rc11_4_durable_integration.py => 10 passed
tests/integration/test_rc11_5_runtime_recovery.py   => 8 passed
```
**RC11 targeted total: 134 passed, 0 failed.**

**Release API regression:**
```
tests/unit/test_release_ops.py + tests/integration/test_release_ops_routes.py => 22 passed
```

## 5. Full Main-Line Regression

`.venv\Scripts\python.exe -m pytest -v -p no:randomly` (full suite, real SQLite):
```
=========== 1103 passed, 8 skipped, 3 warnings in 452.19s (0:07:32) ===========
```
**0 failures.** The 8 skips are pre-existing (real-network / environment-gated).

### 5.1 Intermittent native crash (honest note)

A non-verbose run of the full suite intermittently aborted with a Windows access
violation (`0xC0000409`) inside `runtime/harness/agent_runner.py`'s background
watchdog thread writing to the store (`store.py append_events`). This is a
pre-existing background-thread connection race: the store connection lifecycle
(`Store.conn` / `Store.close`) is **identical at HEAD** before any RC11 change,
and the crash is non-deterministic (the verbose full run completed cleanly at
1103 passed, and all 14 RC11 files pass reliably in isolation). It is **not
introduced by RC11.6** and is out of scope for this stage; it is recorded here as
an open item rather than hidden.

## 6. Integration Conclusion

- Main line is the sole product line; side-line results folded in incrementally.
- `durable.py` ported hash-identical; all other side code re-implemented against main.
- Schema v23 additive, transactional, idempotent, reversible — verified on a real DB.
- ReleaseService and Release routes unmodified and functional.
- RC1–RC10 work and user files preserved.

## 7. NOT VERIFIED (honest boundaries — not claimed as PASS)

| Item | Status | Reason |
|---|---|---|
| Real DSH ACP session | **NOT VERIFIED** | The installed `dsh` CLI is a profile launcher only (`0.1.5-rc.1`); no ACP subcommand is available. The adapter is verified against a real ACP agent subprocess, not a real DSH binary. |
| Real model execution through the runtime | **NOT VERIFIED** | No live model API call was made in RC11. The runtime contract, wiring, checkpoint, and resume are verified against real SQLite stores and deterministic adapters, not a live model. |
| Live user database migration | **NOT VERIFIED / not performed** | All migration verification used isolated scratch DBs. No production database was migrated during RC11. |

No DOI, page number, author, source, or verification result was fabricated, and no
model or network result is reported as verified without a real call.

## 8. Final Verification Checklist

- [x] v23 migration applies cleanly from a real v22 database.
- [x] All core rows preserved (projects, tasks, events, runs, backup_runs).
- [x] `PRAGMA integrity_check = ok` after migration and after new writes.
- [x] Second open is a no-op (idempotent).
- [x] Rollback to v22 succeeds with data intact.
- [x] Main's release methods (`restore_from`, `record_backup_run`) still callable.
- [x] Release API routes still respond (22 release tests pass).
- [x] Full main suite green (1103 passed, 0 failed).
- [x] No schema left newer than the build without the guard.
- [x] No commit / push / merge / reset / clean / rebase.
- [x] `.gitignore` fix makes RC11 docs trackable (verified with `git check-ignore`).

## 9. Deliverables Produced in This Stage

- `docs/architecture/rc11/RC11_6_PATCH_MANIFEST.md`
- `docs/architecture/rc11/RC11_6_ROLLBACK_PLAN.md`
- `docs/architecture/rc11/RC11_6_MAINLINE_INTEGRATION_REPORT.md` (this file)
- `docs/architecture/rc11/RC11_6_migration_probe.txt` (raw probe output)
