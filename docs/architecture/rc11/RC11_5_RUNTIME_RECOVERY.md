# RC11.5 — Runtime Recovery

**Status:** PARTIAL (real durable-checkpoint recovery verified; **real model execution NOT VERIFIED**)
**Module:** `runtime/adapters/openhands/agent_runtime.py`
**Tests:** `tests/integration/test_rc11_5_runtime_recovery.py` (8 passed)
**Date:** 2026-11-29

## 1. Objective

Wire the durable engine's checkpoints (RC11.4) into the real OpenHands
`AgentRuntime` so a task can be recovered from a **verified** durable
checkpoint. Recovery must never continue from an unverified, tampered, empty or
phantom checkpoint, and must never invent a checkpoint id or session.

## 2. What was implemented

### 2.1 `checkpoint(task_id)` — real, honest reporting

Replaces the old "schema v22 has no checkpoints" stub. It reads the durable
engine's latest checkpoint **with verification** and reports:

- `available`: whether a verified checkpoint exists
- `checkpoint_id`, `event_seq`, `durable_state`, `attempt`: real values
- `verified`: whether the digest actually verifies
- `reason`: an explicit message when unavailable (never a fabricated id)

### 2.2 `resume(task_id, resume_context)` — verified recovery

1. Reads the task's durable state and latest checkpoint.
2. **Refuses** when:
   - the task does not exist (`StoreError` surfaced as `RuntimeError_`);
   - no checkpoint exists;
   - the checkpoint digest does not verify (tampered);
   - the checkpoint is empty (`event_seq <= 0` and empty payload);
   - the durable state is not recoverable (`INTERRUPTED`, `CHECKPOINTED`,
     `RETRY_WAIT` only — terminal states and `PENDING`/`QUEUED` are refused);
   - no prompt is supplied for the resumed attempt.
3. On success, starts a new attempt via the real `AgentRunner` carrying the
   verified checkpoint id in the handle, then advances the durable state machine
   through the legal path (`engine.resume()` → QUEUED → RUNNING).

### 2.3 What is and is not resumed

- **Resumed:** the verified checkpoint id, the durable state, and a new real run
  attempt. The checkpoint payload is the durable source of truth.
- **Not resumed:** there is **no live OpenHands session to continue**. The
  `AgentRunner` starts a fresh run per attempt. Recovery therefore continues
  from the durable checkpoint rather than a live process, which is reported
  honestly rather than papered over.

> **Note on the brief:** the task description mentioned `base_state.json`.
> No such file exists in this codebase or the side-line. Recovery is based on
> the durable checkpoint table, which is the real source of truth.

## 3. Failure-injection coverage

Every refusal path is exercised against real database rows:

| Case | Behaviour | Test |
| --- | --- | --- |
| Verified checkpoint | resume succeeds, handle carries the real checkpoint id | `test_resume_continues_from_verified_checkpoint` |
| No checkpoint | refuses | `test_resume_refuses_without_checkpoint` |
| Unknown task | refuses | `test_resume_refuses_for_unknown_task` |
| Terminal task | refuses (`not recoverable`) | `test_resume_refuses_for_terminal_task` |
| Tampered digest | refuses (`verified`) | `test_resume_refuses_when_checkpoint_tampered` |
| Missing prompt | refuses (`prompt`) | `test_resume_requires_a_prompt` |
| `checkpoint()` on a real checkpoint | reports verified id | `test_checkpoint_reports_real_verified_checkpoint` |
| `checkpoint()` with none | reports unavailable + reason | `test_checkpoint_reports_unavailable_when_none` |

Tamper detection is real: after overwriting a checkpoint's `sha256`,
`verify_checkpoint()` returns `False` and `latest_checkpoint(verify=True)`
returns `None`, so the resume refuses.

## 4. Modified / added files

| File | Change |
| --- | --- |
| `runtime/adapters/openhands/agent_runtime.py` | **Modified**: real `checkpoint()` + verified `resume()`; added `_durable_engine()` / `_real_checkpoint()` helpers. |
| `tests/integration/test_rc11_5_runtime_recovery.py` | **New**: 8 recovery + failure-injection tests. |
| `tests/unit/test_rc11_runtime_adapter.py` | **Modified**: updated the `checkpoint` unavailable-reason assertion for the v23 behaviour. |
| `docs/architecture/rc11/RC11_5_RUNTIME_RECOVERY.md` | **New**: this doc. |
| `docs/architecture/rc11/RC11_5_FAILURE_INJECTION_RESULTS.md` | **New**: test evidence. |

## 5. Regression

```
> .venv\Scripts\python.exe -m pytest tests\unit\test_rc11_runtime_adapter.py \
    tests\unit\test_rc11_dsh_acp_adapter.py \
    tests\integration\test_rc11_4_durable_integration.py \
    tests\integration\test_rc11_5_runtime_recovery.py -p no:cacheprovider -q
.....................................................                    [100%]
53 passed in 52.75s
```

## 6. Acceptance matrix

| Item | Status | Evidence |
| --- | --- | --- |
| Real durable-checkpoint recovery | PASS | `test_resume_continues_from_verified_checkpoint` |
| Unverified/tampered checkpoint refused | PASS | `test_resume_refuses_when_checkpoint_tampered` |
| No-checkpoint / unknown-task refused | PASS | 2 tests |
| Terminal state refused | PASS | `test_resume_refuses_for_terminal_task` |
| `checkpoint()` honest reporting | PASS | 2 tests |
| Durable state advanced on resume | PASS | asserted in resume test |
| **Real model execution** | **NOT VERIFIED** | fake adapter; no provider called |

## 7. Open items / risks

- **Real model execution NOT VERIFIED.** Recovery is verified against real SQLite
  rows and a fake adapter; a real OpenHands agent turn through recovery is not
  exercised here and is not claimed.
- **No live session resume.** Recovery continues from the durable checkpoint via
  a new attempt. Resuming a live OpenHands process is not implemented and would
  require runtime-specific support.
- **DSH ACP resume** (RC11.3 adapter) is implemented at the ACP level but a real
  DSH ACP session is NOT VERIFIED (see `RC11_3_ACP_TEST_RESULTS.md`).
