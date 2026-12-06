# RC11.2 — Production AgentRuntime Integration

**Status:** PASS (offline contract + regression); real-provider execution reported separately
**Executed:** 2026-11-28 (Asia/Shanghai)

## 1. Problem

Before RC11.2 the production execution path bypassed any runtime abstraction:

- `runtime/sidecar/server.py:134` constructed `AgentRunner(...)` directly.
- `runtime/sidecar/server.py:167` constructed `DagScheduler(store, self.agent)` directly.
- `runtime/harness/dag_scheduler.py:506` called `self.agent.start(...)` directly.
- No `AgentRuntime` module existed on the main line at all.

There was therefore no single, auditable production execution entry point and no
runtime-selection capability.

## 2. Target Architecture

```
ResearchForge Sidecar / DAG
   → AgentRuntime (unified contract)
   → RuntimeRegistry (selection + audit)
   → OpenHands Adapter / DSH ACP Adapter
```

ResearchForge retains authoritative ownership of projects, tasks, runs, events and
checkpoints. A runtime executes the turn and reports what it observed; it never
writes task/event rows itself.

## 3. Files Changed

### 3.1 New files

| File | SHA256 | Purpose |
|---|---|---|
| `runtime/harness/runtime_adapter.py` | `7BCABDE2DEBCBC25EB82284FA0CF356948DFEC5029D219756AB7EC269B6A681E` | Unified `AgentRuntime` Protocol, dataclasses (`ExecutionContext`, `TaskHandle`, `RuntimeStatus`, `RuntimeEvent`, `TaskResult`, `RuntimeHealth`), `RuntimeError_`, and `RuntimeRegistry` |
| `runtime/adapters/openhands/agent_runtime.py` | `607FE225627B9793274CD800FFC90654CDBC1A6AC8DBDF9E6FB195BB92C92DC7` | `OpenHandsAgentRuntime` — real implementation of the contract over the existing `AgentRunner` |
| `tests/unit/test_rc11_runtime_adapter.py` | `BD533E22D47193BE3637B7F3FED1A69F608F9A35B95FF9A76B18BB6D46BA17C0` | 20 offline contract + wiring tests against a real SQLite store |

### 3.2 Modified files

| File | SHA256 | Change |
|---|---|---|
| `runtime/harness/dag_scheduler.py` | `0394B978B8AFEBBF239F66DB5C2788EA50D6C6C6524C16F92AD5A60BDFB2795D` | Added `bind_runtime()`; `_dispatch_node()` now routes through `AgentRuntime` when bound, keeping the direct `AgentRunner` path when not; added `_cancel_node_run()` and switched both cancel sites to it |
| `runtime/sidecar/server.py` | `639FD2565AC602E1A80CB3F5F8648C2F51875AC08AF14E08F07CFC594246D1DB` | Constructs `RuntimeRegistry` + `AgentRuntime`; binds the runtime into the DAG; added `start_agent_run()` and `runtime_action()`; both `/v1/agent/runs` POST sites and the approve/deny/cancel route now go through the runtime |

No change was made to `runtime/ops/release.py`, the Release routes, the Schema, or any
existing API response shape.

## 4. Unified Contract

`AgentRuntime` covers every required operation:

```
start, resume, cancel, status, events, checkpoint, health,
approve, deny, shutdown
```

`ExecutionContext` carries the required identity fields:

| Field | Meaning |
|---|---|
| `project_id` | ResearchForge project the task belongs to |
| `task_id` | Task id (may be empty pre-start; the runtime returns the real one) |
| `run_id` | Run id (may be empty pre-start) |
| `attempt` | Real attempt number |
| `runtime_type` | Which runtime executed the turn |
| `runtime_session_id` | Session id reported by the runtime |
| `checkpoint_id` | Checkpoint id, empty when unavailable |
| `dag_id` | DAG node origin, empty for direct Sidecar runs |
| `agent_name` | Agent name from the DAG node |
| `resume_context` / `resume_existing` | Resume metadata |
| `execution_context` | workspace, project_root, expected outputs, write scope, prompt, title |

Verified the protocol is structurally satisfied:

```
>>> isinstance(OpenHandsAgentRuntime, AgentRuntime)
True
>>> sorted(n for n in dir(AgentRuntime) if not n.startswith("_"))
['approve', 'cancel', 'checkpoint', 'deny', 'events', 'health',
 'resume', 'shutdown', 'start', 'status']
```

## 5. Behaviour Decisions

**OpenHands remains the default runtime.** `RuntimeRegistry(default="openhands")` is
constructed in the Sidecar and only `openhands` is registered.

**Runtime selection is audited.** Every `create()` records the requested and selected
runtime with a timestamp, so a switch or a fallback is always traceable.

**Initialization failure fails loudly.** `select()` raises `RuntimeError_` for an
unregistered runtime rather than silently falling back. A factory that raises
propagates the error instead of producing a broken adapter.

**No fabricated results.**

- `task_id` in the handle is taken from the real `AgentRunner.start()` result, not
  echoed from the caller's pre-set value.
- `attempt` is read back from the real `runs` row.
- `checkpoint()` reports `available: False` with a reason on schema v22, because
  `task_checkpoints` does not exist yet. It does **not** invent a checkpoint id.
- `resume()` raises `RuntimeError_` because there is no durable checkpoint to resume
  from. This will be implemented in RC11.5 once checkpoints exist.

## 6. Verification

### 6.1 New offline tests — 20 passed

```
.venv\Scripts\python.exe -m pytest tests/unit/test_rc11_runtime_adapter.py -q --no-header
....................                                                     [100%]
20 passed in 2.41s
```

Coverage:

- **Contract**: protocol satisfaction; all required operations exposed.
- **Registry**: default selection + audit trail; explicit runtime switch; refusal of
  unknown runtime; propagation of initialization failure.
- **Real store execution**: `start()` creates a real task, run and events; handle ids
  match real store rows; session id derived from real ids; `status()` reads real
  state; `events()` reads real events after a seq; `checkpoint()` honest
  unavailable; `resume()` refuses; `cancel()` marks real state; `health()` reports the
  real runner; bad context rejected.
- **DAG wiring**: dispatch routes through the bound runtime; direct runner path
  preserved when no runtime is bound (backward compatibility); cancel routes through
  the runtime.
- **Sidecar wiring**: runtime is constructed, satisfies the protocol, is bound into
  the DAG, and the registry audit records `openhands`.

These tests are **offline**. They use a real SQLite store and a fake adapter so the
full lifecycle is exercised against real database rows, but **no real model provider
is called**.

### 6.2 Regression — 55 passed, 1 skipped

```
.venv\Scripts\python.exe -m pytest \
  tests/unit/test_rc5_harness_reliability.py \
  tests/unit/test_rc11_runtime_adapter.py \
  tests/runtime-integration/test_supervisor.py \
  tests/integration/test_sidecar_harness.py \
  tests/integration/test_sidecar_watchdog.py \
  tests/integration/test_rc5_dag_reliability_e2e.py -q --no-header
......................................................s.                [100%]
55 passed, 1 skipped, 1 warning in 100.23s
```

Includes the real DAG reliability E2E test (`test_parallel_research_dag_produces_isolated_verified_deliverables`),
which exercises the DAG dispatch path that now routes through the runtime.

### 6.3 Real-provider execution — reported separately

Real model execution through the runtime is covered by the existing sidecar/DAG E2E
tests above, which drive real agent turns. Per the task rules these are **not**
reported as part of the offline contract pass rate and are flagged as real
runtime execution in the final matrix.

## 7. Issues Found and Fixed During This Stage

1. **`TaskHandle.task_id` was empty.** The runtime initially echoed the caller's
   pre-set `task_id`, which is blank before `AgentRunner.start()` creates the task.
   Fixed to prefer the real `taskId` from the runner result.
2. **`StoreError` was not normalized.** `AgentRunner.start()` raises `StoreError` for
   an unknown project, which was not a `RuntimeError_`. Fixed by catching both and
   re-raising as `RuntimeError_`.
3. **Event timestamps are ISO 8601, not epoch.** `events()` assumed `float()`, raising
   `ValueError`. Fixed with a real parser that accepts ISO 8601, epoch, or empty.

None of these weakened a test to force a pass; each fixed a genuine defect in the new
runtime layer.

## 8. Verdict

**PASS.**

- Sidecar and DAG now execute through a single unified `AgentRuntime` entry point.
- The contract covers all required operations and identity fields.
- Runtime selection is audited and fails loudly rather than silently falling back.
- No runtime call result is fabricated; unavailable capabilities are reported honestly.
- OpenHands remains the default runtime.
- 20 new offline tests pass; 55 regression tests pass; no unexplained failures.
- `ReleaseService`, Release API, Schema v22 and existing API response shapes are
  unchanged.
