# RC11.7 Test Results

**Status:** COMPLETE
**Executed:** 2026-11-30 (Asia/Shanghai)
**Runner:** `.venv\Scripts\python.exe -m pytest -q -p no:randomly`
**Verdict:** **PASS** (1 pre-existing environment-flaky failure, unrelated to RC11.7)

## 1. Layer 1 — Specialized Tests

| Suite | Tests | Result |
|---|---|---|
| SQLite thread safety (`test_rc11_7_sqlite_thread_safety.py`) | 3 | **PASS** (5/5 repeat runs) |
| Durable stability (`test_rc11_7_durable_stability.py`) | 7 | **PASS** |
| OpenHands cross-process recovery (`test_rc11_7_openhands_cross_process_recovery.py`) | 1 | **PASS** |
| Durable existing regression (10 files + integration) | 91 | **PASS** |
| DSH ACP adapter (`test_rc11_dsh_acp_adapter.py`) | 15 | **PASS** |
| ReleaseService (`test_release_ops.py` + routes) | 22 | **PASS** |
| Harness reliability (`test_rc5_harness_reliability.py`) | 18 | **PASS** |
| Agent profile (`test_agent_profile.py`) | 2 (+1 skip) | **PASS** |

All specialized suites use **real SQLite databases**; no mock-only validation.

## 2. Layer 2 — Integration Tests

Integration tests exercise real module-to-module connections (real stores, real
durable engines, real subprocess boundaries for cross-process recovery). They are
included in the full run below and in the specialized tables above
(`test_rc11_4_durable_integration.py`, `test_rc11_5_runtime_recovery.py`,
`test_rc11_7_openhands_cross_process_recovery.py`, `test_release_ops_routes.py`).

## 3. Layer 3 — Full RC1–RC11 Regression

Command: `.venv\Scripts\python.exe -m pytest -v -p no:randomly`

```
====== 1 failed, 1131 passed, 7 skipped, 5 warnings in 517.90s (0:08:37) ======
```

| Metric | Count |
|---|---|
| Total | 1139 |
| Passed | **1131** |
| Failed | 1 |
| Skipped | 7 |

### 3.1 The single failure — pre-existing, environment-flaky, unrelated

```
FAILED tests/security/test_installer.py::test_uninstall_removes_the_tree
    - ValueError: I/O operation on closed pipe
    (asyncio BaseSubprocessTransport, during installer uninstall)
```

**Attribution:** this is a **pre-existing environment-flaky test** unrelated to
RC11.7. RC11.7 did not touch any installer code. Reproduction on the isolated file:

```
run 1 (full file): 1 failed, 14 passed
run 2 (full file): 15 passed
run 3 (full file): 15 passed
single test      : 1 passed
```

The failure is an asyncio subprocess-pipe teardown warning (`I/O operation on
closed pipe`) that only triggers under full-suite load. It passes in isolation
and on repeat. **Not caused by, and not in scope of, RC11.7.**

### 3.2 Skipped tests

7 skips are pre-existing environment/network-gated tests (real-network
`realnetwork` marker, missing optional binaries), not skipped to force a pass.

### 3.3 Non-determinism

- The RC11.6 SQLite background-thread crash is **fixed and stable** — the
  thread-safety suite passes 5/5 repeated runs and the full run completed without
  the access violation.
- The only non-deterministic failure is the unrelated installer flake above.

## 4. Environment / External Dependencies

| Item | Status |
|---|---|
| Real DSH ACP server | **Not available** (DSH is a profile launcher; no ACP subcommand) |
| Real model API call | **Not performed** (no live credentials used) |
| Host SQLite growth limit | **Present** (see migration drill; does not affect tests) |

## 5. Verdict

| Check | Verdict |
|---|---|
| All specialized tests pass | **PASS** |
| Full suite green except 1 pre-existing unrelated flake | **PASS** |
| No test deleted / weakened / skipped to force pass | **PASS** |
| Real database operations, not static JSON | **PASS** |
