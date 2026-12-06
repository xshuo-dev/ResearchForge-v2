# RC11.4 — Schema v23 Validation

**Status:** PASS
**Validator:** `.venv\Scripts\python.exe -m pytest` (Python 3.12.14)
**Date:** 2026-11-29

## 1. Real database structure after migration

Verified by opening a fresh store at v23 and reading the live schema:

```
SCHEMA_VERSION 23
store schema_version 23
tables: ['backup_runs', 'event_heads', 'events', 'external_effects',
         'schema_migration_meta', 'task_checkpoints', 'task_idempotency',
         'tasks', 'tool_invocations']
tasks durable cols: ['durable_state', 'checkpoint_id', 'attempt_count',
                     'lease_owner', 'lease_expires_at', 'next_retry_at',
                     'idempotency_key', 'fencing_token']
events hash cols: ['event_id', 'prev_hash', 'content_hash']
```

All six P3 tables are present, all eight durable task columns are present, and the
event hash-chain columns are present. `backup_runs` (RC10) and the original
`tasks`/`events` tables are untouched.

## 2. Before / after comparison

| Object | v22 (before) | v23 (after) |
| --- | --- | --- |
| `SCHEMA_VERSION` | 22 | **23** |
| `task_checkpoints` | absent | **present** |
| `task_idempotency` | absent | **present** |
| `tool_invocations` | absent | **present** |
| `external_effects` | absent | **present** |
| `event_heads` | absent | **present** |
| `schema_migration_meta` | absent | **present** |
| `tasks.durable_state` etc. | absent | **present** (8 columns) |
| `events.event_id/prev_hash/content_hash` | absent | **present** |
| immutability triggers | absent | **present** (6) |
| `backup_runs` / `tasks` / `runs` / `events` | present | **unchanged** |

## 3. Test command and raw results

### Durable engine unit suite (10 files)

```
> .venv\Scripts\python.exe -m pytest tests\unit -k durable -p no:cacheprovider -q
..........                                                               [100%]
82 passed, 351 deselected in 12.29s
```

### RC11.4 integration suite

```
> .venv\Scripts\python.exe -m pytest tests\integration\test_rc11_4_durable_integration.py -p no:cacheprovider -q
..........                                                               [100%]
10 passed in 1.20s
```

### ReleaseService regression (unit + integration routes)

```
> .venv\Scripts\python.exe -m pytest tests\unit\test_release_ops.py -p no:cacheprovider -q
..............                                                           [100%]
14 passed in 1.59s

> .venv\Scripts\python.exe -m pytest tests\integration\test_release_ops_routes.py -p no:cacheprovider -q
........                                                                 [100%]
8 passed in 1.30s
```

### Full unit suite

```
> .venv\Scripts\python.exe -m pytest tests\unit -p no:cacheprovider -q
432 passed, 1 skipped, 3 warnings in 123.42s (0:02:03)
```

## 4. What the integration tests prove (real rows, no static JSON)

- `test_v22_to_v23_migration_preserves_existing_rows` — seeds a v22 database with
  a real project/task/run/event, applies v23, then re-reads the rows from SQLite
  and asserts they are byte-for-byte intact.
- `test_repeat_migration_is_idempotent` — migrates twice and asserts the table
  set is unchanged.
- `test_v23_rollback_returns_to_v22_and_drops_p3` — rolls back and asserts the
  P3 tables and durable columns are gone and the store is still at v22.
- `test_v23_rollback_and_reapply_preserves_data` — rollback then reapply keeps
  the seeded task.
- `test_event_log_is_immutable_by_database_trigger` — an out-of-band
  `UPDATE`/`DELETE` on a real event row raises `sqlite3.IntegrityError`
  `EVENT_IMMUTABLE`, proving immutability is enforced by the database.
- `test_durable_checkpoint_persisted_and_verified` — a written checkpoint exists
  as a real `task_checkpoints` row and its digest verifies.
- `test_durable_event_chain_integrity_is_real` — `event_heads` content_hash equals
  the last event's content_hash in a real table.
- `test_durable_recovery_replays_from_verified_checkpoint` — after an
  `INTERRUPTED` crash, a fresh engine resumes from the verified checkpoint.
- `test_durable_idempotent_registration_creates_one_task` — a retried
  registration produces exactly one task row.

## 5. Durable engine source integrity

The ported engine is byte-identical to the side-line source (verified by SHA256):

| | SHA256 |
| --- | --- |
| Side `runtime/harness/durable.py` | `9AF67BCF1087F477AABBDCBFFC6ABE2EC76C9AD314DF9E47A4FC5DAB6A6066FB` |
| Main `runtime/harness/durable.py` | `9AF67BCF1087F477AABBDCBFFC6ABE2EC76C9AD314DF9E47A4FC5DAB6A6066FB` |

## 6. Conclusion

Schema v23 migrates cleanly, is idempotent, is reversible, preserves all
pre-existing v22 data, and the durable engine runs correctly against real
SQLite databases. **RC11.4 is PASS.**
