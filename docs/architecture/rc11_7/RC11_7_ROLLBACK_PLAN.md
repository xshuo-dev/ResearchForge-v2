# RC11.7 Rollback Plan

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Approach:** RC11.7 changes are contained to one production file plus new test
files. Rollback removes or reverts exactly those, without touching RC1–RC10 work,
user files, or the database.

## 1. Principles

- **Never** `git reset --hard`, `git clean`, checkout-over, or rebase.
- Rollback touches only the RC11.7 artifacts listed below.
- **No production database is migrated or rolled back** during RC11.7; all drills
  used isolated copies.
- No rollback step creates a commit.

## 2. Production Change — single file

| # | File | RC11.7 change | Rollback action |
|---|---|---|---|
| P1 | `runtime/harness/agent_runner.py` | Added `_closed` event, `_background` thread registry, `_register_background()`, closed-guard in `StoreRecorder._append()`, join-barrier in `shutdown()`, and registration of all background threads | Revert to the pre-RC11.7 version (SHA256 `7C3B3A3D128148AF747846C3C34A603751CE11C29291123EBF7A71EA4DE01695`, 36163 bytes). This restores the RC11.6 behavior (including the original background-write race, which is then an open issue again). |

**Nothing else in production changed** — `store.py`, `server.py`, `release.py`,
`durable.py`, `dag_scheduler.py`, and both adapters are hash-identical to the
baseline, so they need no rollback.

## 3. New Test Files — delete to roll back

| # | File | Rollback action |
|---|---|---|
| T1 | `tests/unit/test_rc11_7_sqlite_thread_safety.py` | Delete |
| T2 | `tests/unit/test_rc11_7_durable_stability.py` | Delete |
| T3 | `tests/integration/test_rc11_7_openhands_cross_process_recovery.py` | Delete |

These are additive; removing them restores the pre-RC11.7 test set. No existing
test was modified, so there is no test file to revert.

## 4. Documentation — no rollback needed

All `docs/architecture/rc11_7/*` files are new, additive documentation. They can be
left in place or removed; they do not affect runtime behavior.

## 5. Order of Operations (full RC11.7 rollback)

1. Delete the three new test files (T1–T3).
2. Revert `runtime/harness/agent_runner.py` to the baseline hash/content (P1).
3. Confirm `git status` shows only the pre-existing RC1–RC10 working-tree state,
   with no residual RC11.7 changes.
4. Re-run the harness/durable regression to confirm the pre-RC11.7 baseline holds.

## 6. What Rollback Does NOT Touch

- RC1–RC10 implementations and their acceptance results.
- `runtime/ops/release.py` and all Release routes.
- The v23 schema and durable tables (RC11.7 made no schema change).
- User files, backups, or the 44 MB drill copy.
- The side line (read-only throughout).

## 7. Risk

Rollback is low-risk and fully additive-inverse. The only behavioral change
reverted is the thread-safety fix; reverting it re-exposes the RC11.6
background-write race, which is an open issue by design of this rollback plan.
