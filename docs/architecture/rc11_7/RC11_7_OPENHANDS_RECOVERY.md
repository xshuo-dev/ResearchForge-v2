# RC11.7-C — OpenHands Cross-Process Recovery Validation

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Module:** `runtime/adapters/openhands/agent_runtime.py`, `runtime/harness/durable.py` (unchanged)
**Verdict:** **PASS** (offline real-database cross-process; real model **NOT VERIFIED**)

## 1. What Was Tested

A genuine **cross-process** recovery: the store is written by one OS process, that
process is killed hard, and a **brand-new OS process** reopens the same database and
resumes the task. This is strictly stronger than the same-process resume already
covered by RC11.5.

## 2. Test — `tests/integration/test_rc11_7_openhands_cross_process_recovery.py`

(SHA256 `4071D408B77F692B65E94C7D99810F0F89B6D226FE087FED6D19DFC67A4E46C6`)

The test writes a child script and runs it twice with `subprocess`:

1. **Process A (`mode=crash`):** opens the store, registers a task, acquires a
   lease, transitions to RUNNING, records a tool invocation and a **committed**
   external effect, writes a real durable checkpoint, then **dies with
   `os._exit(3)`** — no cleanup, exactly like a killed process.
2. Assert the database is still `integrity_check = ok` after the hard crash.
3. **Process B (`mode=resume`):** a **new process** reopens the database:
   - `runtime.checkpoint(task_id)` reports the real verified checkpoint.
   - `recover(force=True)` releases process A's stale lease and marks INTERRUPTED.
   - `runtime.resume(...)` resumes from the verified checkpoint.
   - Asserts: checkpoint id carried on the handle, `accepted`, durable state back
     to RUNNING, the committed effect's `tool_invocations` row is unchanged (still
     exactly **one** row → the completed side effect was **not re-executed**).

**Result: 1 passed.**

## 3. Recovery Semantics Verified

| Requirement | Result |
|---|---|
| New process resumes the original task | **PASS** |
| Resumes from the real verified checkpoint | **PASS** |
| Carries checkpoint id (not fabricated) | **PASS** |
| Does not re-execute a completed external effect | **PASS** (tool row unchanged, single row) |
| Stale lease from a dead worker is released via recovery | **PASS** |
| Refuses to resume without / with a tampered checkpoint | **PASS** (RC11.5 tests, unchanged) |

## 4. Honest Boundary

- The `AgentRunner` uses a **deterministic fake adapter**, so **no real model is
  called**. Every checkpoint, event, lease, and task row is a **real database row**,
  and the cross-process boundary is a **real OS process boundary** (`os._exit`).
- **Real model execution through the runtime remains NOT VERIFIED** in RC11.7 (no
  live provider credentials were used). This is not claimed as PASS.

## 5. Verdict

| Check | Verdict |
|---|---|
| Real cross-process resume from a verified checkpoint | **PASS** |
| No side-effect replay after crash | **PASS** |
| Real database + real process boundary | **PASS** |
| Real model execution | **NOT VERIFIED** |
