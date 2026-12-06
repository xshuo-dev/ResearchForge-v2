# RC11.4 — Durable Task Engine & Schema v23 Migration

**Status:** PASS (offline; all real-database tests green)
**Modules:** `runtime/harness/durable.py`, `runtime/sidecar/store.py`
**Tests:** `tests/unit/test_durable_*.py` (82), `tests/integration/test_rc11_4_durable_integration.py` (10)
**Schema:** v22 → **v23**
**Date:** 2026-11-29

## 1. Objective

Port the side-line's durable task engine (V2 P3) onto the main line as an
**incremental, additive** migration. The engine is the L3 authority for a task's
durable lifecycle: it registers tasks, owns the durable state machine, persists
checkpoints, enforces idempotency, holds worker leases (with fencing tokens),
recovers after a crash, and replays events. It is a layer *on top of* the
existing `tasks`/`runs`/`events` tables — not a second task system.

## 2. What was delivered

### 2.1 New durable engine (verbatim port)

`runtime/harness/durable.py` was ported from the side-line and is **hash-identical**
to the source:

| | SHA256 |
| --- | --- |
| Side source | `9AF67BCF1087F477AABBDCBFFC6ABE2EC76C9AD314DF9E47A4FC5DAB6A6066FB` |
| Main copy | `9AF67BCF1087F477AABBDCBFFC6ABE2EC76C9AD314DF9E47A4FC5DAB6A6066FB` |

It is stdlib-only and self-contained. Key public surface: `DurableTaskEngine`
(`register`, `transition`, `write_checkpoint`, `get_checkpoint`, `verify_checkpoint`,
`latest_checkpoint`, `resume_plan`, `resume`, `acquire`, `heartbeat`, `release`,
`schedule_retry`, `due_retries`, `stale_tasks`, `recover`, `begin_tool`,
`finish_tool`, `reconcile_tool`, `record_effect`, `reconcile_effect`, `replay`,
`verify_event_integrity`, `lease_owner`, `lease_token`, `lease_isolation_scope`).

### 2.2 Schema migration v23 (single additive entry)

`runtime/sidecar/store.py`:

- `SCHEMA_VERSION` 22 → **23**.
- One `MIGRATIONS[23]` entry creating: `task_checkpoints`, `task_idempotency`,
  `tool_invocations`, `external_effects`, `event_heads`, `schema_migration_meta`.
- Guarded Python helper `_apply_v23_durable_schema()` (runs inside the same
  transaction) adds: task columns (`durable_state`, `checkpoint_id`,
  `attempt_count`, `lease_owner`, `lease_expires_at`, `next_retry_at`,
  `idempotency_key`, `fencing_token`), event hash columns (`event_id`,
  `prev_hash`, `content_hash`), checkpoint/tool hash columns, and the
  `_backfill_event_chain()` for existing rows.
- Immutability triggers (`events_no_update`, `events_no_delete`,
  `tool_invocations_no_delete`, `tool_invocations_no_reclassify`,
  `external_effects_no_delete`, `external_effects_no_reclassify`).
- `_drop_v23_schema()` for a clean rollback.

The store was **not** overwritten; all main-line methods (ReleaseService,
backup/restore, event API) are preserved.

### 2.3 Store methods the engine requires

Added to `runtime/sidecar/store.py` (all additive, backward compatible):

- `append_event_tx` — transactional, hash-chained, immutability-enforcing insert.
- `event_content_hash`, `_canonical_payload_json` — hash primitives.
- `remember_lease` / `forget_lease` / `lease_credentials` — in-process lease store.
- `_check_store_lease_tx` — lease/fencing validation for direct writers.
- `append_events` extended with `worker_id`/`fencing_token` (lease-checked),
  with a **v22 legacy fallback** so a pre-v23 event table keeps working.
- `set_task_state` extended with lease/fencing validation.
- `add_task` extended with an optional `task_id` (engine-registered ids).

## 3. Real findings and fixes during the port

1. **Trigger-vs-backfill ordering.** The event immutability triggers were created
   *before* the hash-chain backfill, so backfilling legacy rows was rejected by
   the very trigger it armed. Fixed: triggers are created **after** the backfill.
2. **`schema_migration_meta` dropped too early.** The v23 down-SQL dropped the
   marker table before `_drop_v23_schema` could read `v23.p3_preexisting`.
   Fixed: the marker is dropped by the helper, not the SQL list.
3. **v22 baseline compatibility.** `append_events` was switched to the durable
   path, which assumes hash columns. A pre-v23 database lacks them, so a legacy
   fallback path was added.
4. **Store signature gaps.** The engine needed `add_task(task_id=...)` and a
   lease check in `set_task_state`; both were added additively.

## 4. Migration guarantees

- **Additive only**: no existing table, column or row is dropped or rewritten.
- **Transactional**: each version applies in one transaction; a failure rolls back
  the whole version.
- **Idempotent**: reopening/migrating again is a no-op.
- **Reversible**: `migrate(to=22)` restores the prior baseline and drops the v23
  structure.
- **No data loss**: pre-existing v22 tasks/runs/events survive the upgrade and
  rollback.

## 5. Acceptance matrix

| Item | Status | Evidence |
| --- | --- | --- |
| v23 migration succeeds | PASS | `test_schema_is_v23_with_p3_tables` |
| v22→v23 preserves existing rows | PASS | `test_v22_to_v23_migration_preserves_existing_rows` |
| Repeat migration idempotent | PASS | `test_repeat_migration_is_idempotent` |
| v23 rollback to v22 | PASS | `test_v23_rollback_returns_to_v22_and_drops_p3` |
| Rollback+reapply preserves data | PASS | `test_v23_rollback_and_reapply_preserves_data` |
| Event-log immutability (DB-level) | PASS | `test_event_log_is_immutable_by_database_trigger` |
| Checkpoint persisted + verified | PASS | `test_durable_checkpoint_persisted_and_verified` |
| Event hash chain integrity | PASS | `test_durable_event_chain_integrity_is_real` |
| Recovery from verified checkpoint | PASS | `test_durable_recovery_replays_from_verified_checkpoint` |
| Idempotent registration | PASS | `test_durable_idempotent_registration_creates_one_task` |
| Durable engine unit suite | PASS | 82/82 |
| ReleaseService / Release API regression | PASS | release unit+integration suites |
| Full unit suite | PASS | 432 passed, 1 skipped |

## 6. Modified / added files

| File | Change |
| --- | --- |
| `runtime/harness/durable.py` | **New** (hash-identical port from side). |
| `runtime/sidecar/store.py` | **Modified**: SCHEMA_VERSION 23, v23 migration + helpers, durable-aware event/lease methods, `add_task`/`set_task_state` extensions. |
| `tests/unit/conftest.py` | **New**: durable fixtures (`durable_store`, `durable_project`, `engine`). |
| `tests/unit/test_durable_*.py` (10) | **New**: durable engine unit suite (ported, adapted to main store). |
| `tests/integration/test_rc11_4_durable_integration.py` | **New**: migration + real-DB integration. |
| `tests/unit/test_release_ops.py` | **Modified**: 3 hardcoded `== 22` → `== 23` (correct assertion update for the intentional version bump). |
| `tests/integration/test_release_ops_routes.py` | **Modified**: 2 hardcoded `== 22` → `== 23`. |
| `docs/architecture/rc11/RC11_4_DURABLE_ENGINE_MIGRATION.md` | **New**: this doc. |
| `docs/architecture/rc11/RC11_4_SCHEMA_V23_VALIDATION.md` | **New**: validation evidence. |

## 7. Open items / risks

- **Offline only.** The durable engine is verified against real SQLite databases
  with no model provider or external service. Real end-to-end run integration is
  RC11.5.
- **Single-writer lease scope.** Leases are enforced per database file
  (`lease_isolation_scope = single-process-or-single-writer-per-database-file`),
  not across hosts. This is declared, not hidden.
- **No RC11.5 resume wiring yet.** The engine and recovery primitives are in
  place; the Runtime resume path is RC11.5.
