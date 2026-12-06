# RC11.7-B — Durable Task Engine Stability Validation

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Module:** `runtime/harness/durable.py` (unchanged), `runtime/sidecar/store.py` (unchanged)
**Verdict:** **PASS**

## 1. Scope

Regress and validate the P3.1 Durable engine integrated in RC11.4. The engine
files are **byte-identical to the RC11.6 baseline** (`durable.py`
`9AF67BCF…`, `store.py` `BEA0014F…`); no production change was made in RC11.7.
Validation is via new real-SQLite tests plus the existing durable suite.

## 2. Capabilities Verified

| # | Capability | How verified |
|---|---|---|
| 1 | Event immutability | Trigger-guarded `UPDATE`/`DELETE` tests (`test_durable_event_integrity.py`) |
| 2 | Event seq monotonic | `verify_event_integrity` gap/duplicate checks |
| 3 | Cross-attempt effect replay-guard | `test_unknown_effect_is_reconciled_not_replayed` |
| 4 | Lease & fencing token | Multi-worker contention + stale-writer tests |
| 5 | Checkpoint integrity/digest | `test_corrupted_checkpoint_is_not_trusted` |
| 6 | Attempt monotonicity | `test_durable_attempt_monotonic.py` |
| 7 | Legal state transitions | `test_illegal_state_transition_is_rejected` |
| 8 | Crash recovery | `test_crash_recovery_resumes_from_checkpoint` |
| 9 | Multi-worker contention | `test_multiple_workers_contention_has_single_lease_holder` |
| 10 | Idempotency | `test_idempotent_registration_creates_one_task` |

## 3. New Tests — `tests/unit/test_rc11_7_durable_stability.py`

(SHA256 `106C234481311D33EEAF845F234F85A27B8C090B7E6B1A7E7BFEEC31B68FAC9E`)

7 tests, all against a real SQLite store:

- `test_multiple_workers_contention_has_single_lease_holder` — 6 workers race on
  one task; exactly 1 wins, 5 are fenced out.
- `test_crash_recovery_resumes_from_checkpoint` — a worker's lease expires;
  `recover()` marks INTERRUPTED; a fresh engine acquires and resumes from the
  verified checkpoint (payload `{"step": 3}`).
- `test_tampered_event_is_detected` — break the hash chain out-of-band (guards
  dropped); `verify_event_integrity` reports `ok = False`.
- `test_corrupted_checkpoint_is_not_trusted` — overwrite the checkpoint `sha256`;
  `latest_checkpoint` returns `None` (a corrupt checkpoint is never served).
- `test_idempotent_registration_creates_one_task` — same idempotency key from two
  engines → one task, one idempotency row, second call flagged `duplicate`.
- `test_unknown_effect_is_reconciled_not_replayed` — worker dies before the effect
  resolves; recovery marks it `unknown`; resume is blocked for reconciliation, not
  replayed.
- `test_illegal_state_transition_is_rejected` — `PENDING → SUCCEEDED` raises.

**Result: 7 passed.**

## 4. External-Effect Status Model (verified, not over-claimed)

Effects and tools distinguish: `pending` (not executed), `committed` (confirmed
success), `failed` (confirmed failure), `unknown` (result unknown). An `unknown`
outcome is **not** blindly replayed: recovery blocks the tool with
`RECONCILIATION_REQUIRED` until a resolution is recorded. **Exactly-once is not
claimed** — the engine guarantees at-most-once execution per recorded effect and
mandates reconciliation for unknown outcomes.

## 5. Existing Durable Regression

```
tests/unit/test_durable_checkpoint.py + test_durable_recovery.py
  + test_durable_fencing.py + test_durable_idempotency.py + test_durable_event_integrity.py
  + test_durable_state_machine.py + test_durable_attempt_monotonic.py + test_durable_cross_attempt.py
  + test_durable_checkpoint_consistency.py + test_durable_replay.py
  + tests/integration/test_rc11_4_durable_integration.py
=> 91 passed
```

## 6. Verdict

| Check | Verdict |
|---|---|
| All 10 required capabilities exercised on real DB | **PASS** |
| Multi-worker / crash / tamper / corruption injections pass | **PASS** |
| Unknown effects reconciled, not replayed | **PASS** |
| Exactly-once not claimed | **PASS** (honest boundary) |
| No production code change needed | **PASS** (validated as-is) |
