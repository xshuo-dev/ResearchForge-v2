# RC11.5 — Failure-Injection Results

**Status:** PASS (failure-injection) / PARTIAL (real model execution NOT VERIFIED)
**Test file:** `tests/integration/test_rc11_5_runtime_recovery.py`
**Runner:** `.venv\Scripts\python.exe -m pytest` (Python 3.12.14)
**Date:** 2026-11-29

## 1. Raw test result

```
> .venv\Scripts\python.exe -m pytest tests\integration\test_rc11_5_runtime_recovery.py -p no:cacheprovider -v
tests/integration/test_rc11_5_runtime_recovery.py::test_checkpoint_reports_real_verified_checkpoint PASSED [ 12%]
tests/integration/test_rc11_5_runtime_recovery.py::test_checkpoint_reports_unavailable_when_none PASSED [ 25%]
tests/integration/test_rc11_5_runtime_recovery.py::test_resume_continues_from_verified_checkpoint PASSED [ 37%]
tests/integration/test_rc11_5_runtime_recovery.py::test_resume_refuses_without_checkpoint PASSED [ 50%]
tests/integration/test_rc11_5_runtime_recovery.py::test_resume_refuses_for_unknown_task PASSED [ 62%]
tests/integration/test_rc11_5_runtime_recovery.py::test_resume_refuses_for_terminal_task PASSED [ 75%]
tests/integration/test_rc11_5_runtime_recovery.py::test_resume_refuses_when_checkpoint_tampered PASSED [ 87%]
tests/integration/test_rc11_5_runtime_recovery.py::test_resume_requires_a_prompt PASSED [100%]
============================== 8 passed in 0.99s ==============================
```

## 2. Failure-injection matrix

Every refusal is exercised against real SQLite rows; nothing is mocked at the
database layer.

| Injected condition | Observed behaviour | Result |
| --- | --- | --- |
| Task has a verified checkpoint, then is interrupted | resume succeeds; handle carries the real `checkpoint_id`; durable state advances to `RUNNING` | PASS |
| Task with no checkpoint row | `RuntimeError_` "no verified checkpoint exists" | PASS |
| Resume of a task id not in `tasks` | `RuntimeError_` (surfaced from `StoreError`) | PASS |
| Task already `SUCCEEDED` (terminal) | `RuntimeError_` "not recoverable" | PASS |
| Checkpoint `sha256` overwritten (`deadbeef`) | digest verify fails → `RuntimeError_` "no verified checkpoint" | PASS |
| Resume with no prompt | `RuntimeError_` "needs a prompt" | PASS |
| `checkpoint()` on a task with no checkpoint | `available: False` with an explicit reason | PASS |

## 3. Tamper detection is genuine

Verified directly against the engine before packaging into the test:

```
verify before tamper: True
verify after tamper: False
latest_checkpoint(verify=True) after tamper: None
```

After overwriting `task_checkpoints.sha256`, `verify_checkpoint()` returns
`False` and `latest_checkpoint(verify=True)` returns `None`, so the resume path
has no verified checkpoint to continue from and refuses. This proves the
protection is real, not a string check.

## 4. What is NOT verified here

- **Real model execution.** The recovery tests use a fake `AgentRunner` adapter.
  No model provider is called. A real OpenHands agent turn through recovery is
  **NOT VERIFIED** and is reported as such in `RC11_5_RUNTIME_RECOVERY.md`.
- **Live session resume.** No live OpenHands process is continued; recovery
  starts a new attempt from the durable checkpoint.

## 5. Regression

```
> .venv\Scripts\python.exe -m pytest tests\unit\test_rc11_runtime_adapter.py \
    tests\unit\test_rc11_dsh_acp_adapter.py \
    tests\integration\test_rc11_4_durable_integration.py \
    tests\integration\test_rc11_5_runtime_recovery.py -p no:cacheprovider -q
.....................................................                    [100%]
53 passed in 52.75s
```

## 6. Conclusion

All required failure-injection cases for runtime recovery are verified against
real database rows. **RC11.5 failure-injection is PASS**; real model execution
remains NOT VERIFIED.
