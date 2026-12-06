# RC21.7 — Durable Task Engine & Recovery

Date: 2026-12-01
Status: **PASS**

## 1. Scope

The durable layer (schema v23) owns task persistence, checkpoints, idempotency keys,
lease/fencing, event chains and external-effect reconciliation. RC21.7 re-verified it rather
than rebuilding it.

## 2. Evidence

```
$ .venv\Scripts\python.exe -m pytest tests/integration/test_rc11_4_durable_integration.py \
    tests/integration/test_rc11_5_runtime_recovery.py tests/integration/test_release_ops_routes.py -q
.............................                                            [100%]
29 passed in 4.91s
```

Full-suite result (same code state):

```
958 passed, 5 skipped, 4 deselected
```

## 3. Properties re-checked

| Property | Where |
|---|---|
| Task/run/event persistence survives reopen | `test_rc11_4_durable_integration.py` |
| Checkpoint save/restore | durable tables `task_checkpoints` |
| Idempotency key prevents duplicate effects | `task_idempotency` |
| Lease owner + expiry (fencing) | `tasks.lease_owner/lease_expires_at` |
| Event hash chain | `event_heads` + event chain backfill (v23) |
| Recovery after interrupted run | `test_rc11_5_runtime_recovery.py` |
| Backup/restore route integrity | `test_release_ops_routes.py` |

## 4. Known limits

- Exactly-once is **not** claimed. External side effects whose outcome is unknown are
  reconciled, never blindly replayed.
- The DAG reliability E2E test that needs a live DeepSeek provider remains NOT VERIFIED in this
  environment (no key), and is reported separately from the deterministic suites.

## 5. Verdict

**PASS** for the deterministic durable/recovery contract. Live-provider recovery remains
NOT VERIFIED.
