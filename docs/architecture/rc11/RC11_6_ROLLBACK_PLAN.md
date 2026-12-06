# RC11.6 Rollback Plan

**Status:** IMPLEMENTATION COMPLETE
**Executed:** 2026-11-29 (Asia/Shanghai)
**Approach:** Reversible by patch, not by tree. Each RC11.1–RC11.6 patch can be
removed independently without touching RC1–RC10 work or user data.

## 1. Rollback Principles

1. **Never `git reset --hard`, `git clean`, or checkout-over existing files.**
   Rollback removes or reverts only the exact RC11 patches listed below.
2. **Production data is never touched.** Migrations operate on isolated scratch
   databases only; no live user database is migrated or rolled back during RC11.
3. **Additive-first.** Schema v23 is additive; rolling back drops only the
   v23 durable tables it created and restores `SCHEMA_VERSION = 22`.

## 2. Rollback by Patch (new files)

Deleting a new production file is its own rollback. No dependent edits to
survive independently:

| Patch | File | Rollback action |
|---|---|---|
| N1 | `runtime/harness/runtime_adapter.py` | Delete file. Revert M2/M3/M4/M5 wiring that imports it. |
| N2 | `runtime/adapters/openhands/agent_runtime.py` | Delete file. Revert M2 runtime construction. |
| N3 | `runtime/adapters/dsh/acp_adapter.py` | Delete file (self-contained adapter). |
| N4 | `runtime/harness/durable.py` | Delete file. Revert M1 durable-aware event/lease methods. |
| T1–T15 | `tests/**/test_rc11_*`, `tests/unit/test_durable_*`, `tests/unit/conftest.py` | Delete test files; restore prior `conftest.py` if it pre-existed. |

## 3. Rollback by Patch (modified files)

| Patch | File | Rollback action |
|---|---|---|
| M1 | `runtime/sidecar/store.py` | Restore `SCHEMA_VERSION = 22`, remove `MIGRATIONS[23]` and the v23 helpers, restore pre-RC11 event/lease methods. Re-verify v11–v22 tables intact. |
| M2 | `runtime/sidecar/server.py` | Revert the `RuntimeRegistry`/`AgentRuntime` construction and `start_agent_run`/`runtime_action` wiring; Release routes were never changed and need no rollback. |
| M3 | `runtime/harness/agent_runner.py` | Revert `start()` signature extension and runtime-routed dispatch. |
| M4 | `runtime/adapters/openhands/adapter.py` | Revert `task_id` pass-through. |
| M5 | `runtime/adapters/openhands/events.py` | Revert event-helper additions. |
| TM1–TM3 | `tests/unit/test_release_ops.py`, `tests/integration/test_release_ops_routes.py`, `tests/unit/test_rc11_runtime_adapter.py` | Restore `== 22` assertions / prior checkpoint assertion. |
| C1 | `.gitignore` | Revert line 92 `/rc[0-9]*/` back to `rc[0-9]*/` (re-ignores RC11 docs; cosmetic, no code impact). |

## 4. Database Rollback (isolated, proven)

For any database that was migrated to v23 during verification:

1. `store.migrate(to=22)` — removes the 6 durable tables and restores version 22.
2. Confirm `DB_SCHEMA_VERSION=22`, `DURABLE_TABLES=NONE`, `PRAGMA integrity_check = ok`.
3. Confirm core rows (projects/tasks/events/runs/backup_runs) unchanged.

**Proven on an isolated v23 DB** (see `RC11_6_MAINLINE_INTEGRATION_REPORT.md`,
Step 4 of the migration probe): rollback restored v22, removed all durable tables,
and preserved every core row with `integrity_check = ok`.

## 5. Order of Operations (full RC11 rollback)

1. Roll back schema (`store.migrate(to=22)`) on any DB that reached v23.
2. Revert modified production files (M1–M5) to their HEAD or pre-RC11 state.
3. Delete new production files (N1–N4).
4. Delete / restore test files (T1–T15, TM1–TM3).
5. Revert `.gitignore` (C1).
6. Run the RC11 regression set — expect it to be absent, and the RC1–RC10 suite
   to be unchanged.

## 6. Safety Notes

- Rollback is **not** required for normal operation; v23 is additive and backward
  compatible. It exists so a single patch can be removed safely if a defect is
  found in isolation.
- No rollback touches RC1–RC10 implementations, existing user files, or the
  side line.
- No rollback step creates a commit; all changes remain in the working tree.
