# RC11.6 Patch Manifest

**Status:** IMPLEMENTATION COMPLETE — incremental mainline integration
**Executed:** 2026-11-29 (Asia/Shanghai)
**Main line:** `E:\ResearchForge` · branch `fix/thesis-workspace-delivery-rc1` · HEAD `ca595a5e34167f423c8aa1b764c03aa54b8dae1a`
**Rule:** Every patch is additive and independently verifiable. No whole-tree merge from the side line. No overwrite of `runtime/ops/release.py` or the Release routes.

## 1. How This Manifest Was Built

RC11.1–RC11.5 landed production code on the main line. RC11.6 enumerates exactly
which files each sub-stage touched, records their SHA256 at the time of this report,
and confirms each patch is independent (a single failing patch must not force a
full-tree revert).

Patches are verified by running the per-stage test files against a real SQLite
store in an isolated scratch directory (`.work/`), never against a live user
database.

## 2. New Production Files (RC11)

| # | File | Stage | SHA256 | Bytes | Role |
|---|---|---|---|---|---|
| N1 | `runtime/harness/runtime_adapter.py` | RC11.2 | `7BCABDE2DEBCBC25EB82284FA0CF356948DFEC5029D219756AB7EC269B6A681E` | 6157 | Unified `AgentRuntime` Protocol, dataclasses, `RuntimeRegistry` |
| N2 | `runtime/adapters/openhands/agent_runtime.py` | RC11.2/5 | `AA8B78071DEBC674ECE309F358E017DA38F255045A7CE6812F90208126D6AF31` | 15645 | `OpenHandsAgentRuntime` over `AgentRunner`; real `checkpoint()` + verified `resume()` |
| N3 | `runtime/adapters/dsh/acp_adapter.py` | RC11.3 | `42F9B049A0CE4ABE481EE4D570E24B52104E9B2D0D95D42E04323CF0518BE694` | 14746 | Real ACP-protocol adapter implementing `AgentRuntime` |
| N4 | `runtime/harness/durable.py` | RC11.4 | `9AF67BCF1087F477AABBDCBFFC6ABE2EC76C9AD314DF9E47A4FC5DAB6A6066FB` | 97695 | Durable task engine (hash-identical port from side line) |

> **Note on N4:** `runtime/harness/durable.py` is byte-identical (SHA256 match) to
> the side-line module. This is the single deliberate port; every other side-derived
> code was re-implemented against main's structure, not copied.

## 3. Modified Production Files (RC11)

| # | File | Stage | Change | SHA256 |
|---|---|---|---|---|
| M1 | `runtime/sidecar/store.py` | RC11.4 | `SCHEMA_VERSION` 22→23; additive `MIGRATIONS[23]`; `_apply_v23_durable_schema` / `_backfill_event_chain` / `_drop_v23_schema`; durable-aware `append_events` / `append_event_tx` / lease methods; `add_task(task_id=)`; lease check in `set_task_state` | `BEA0014FE364E3AA31AA87993AFF1099F9B2CB0AF444D3423D3C5275F3AC8FEA` |
| M2 | `runtime/sidecar/server.py` | RC11.2 | Constructs `RuntimeRegistry` + `AgentRuntime`, binds into DAG, `start_agent_run()` + `runtime_action()`; Release routes untouched | `639FD2565AC602E1A80CB3F5F8648C2F51875AC08AF14E08F07CFC594246D1DB` |
| M3 | `runtime/harness/agent_runner.py` | RC11.2 | `start()` extended (task_id/model/resume context); runtime-routed dispatch | `7C3B3A3D128148AF747846C3C34A603751CE11C29291123EBF7A71EA4DE01695` |
| M4 | `runtime/adapters/openhands/adapter.py` | RC11.2 | passes `task_id` through to the runner | (modified, tracked) |
| M5 | `runtime/adapters/openhands/events.py` | RC11.2 | event-helper additions (`_first_line`) | (modified, tracked) |

## 4. New Test Files (RC11)

| # | File | Stage | Tests | Result |
|---|---|---|---|---|
| T1 | `tests/unit/test_rc11_runtime_adapter.py` | RC11.2 | 20 contract/wiring | PASS (20) |
| T2 | `tests/unit/test_rc11_dsh_acp_adapter.py` | RC11.3 | 15 ACP protocol/contract | PASS (15) |
| T3 | `tests/unit/test_durable_checkpoint.py` | RC11.4 | 10 | PASS (10) |
| T4 | `tests/unit/test_durable_recovery.py` | RC11.4 | 10 | PASS (10) |
| T5 | `tests/unit/test_durable_fencing.py` | RC11.4 | 6 | PASS (6) |
| T6 | `tests/unit/test_durable_idempotency.py` | RC11.4 | 9 | PASS (9) |
| T7 | `tests/unit/test_durable_event_integrity.py` | RC11.4 | 10 | PASS (10) |
| T8 | `tests/unit/test_durable_state_machine.py` | RC11.4 | 8 | PASS (8) |
| T9 | `tests/unit/test_durable_attempt_monotonic.py` | RC11.4 | 5 | PASS (5) |
| T10 | `tests/unit/test_durable_cross_attempt.py` | RC11.4 | 7 | PASS (7) |
| T11 | `tests/unit/test_durable_checkpoint_consistency.py` | RC11.4 | 9 | PASS (9) |
| T12 | `tests/unit/test_durable_replay.py` | RC11.4 | 7 | PASS (7) |
| T13 | `tests/integration/test_rc11_4_durable_integration.py` | RC11.4 | 10 | PASS (10) |
| T14 | `tests/integration/test_rc11_5_runtime_recovery.py` | RC11.5 | 8 | PASS (8) |
| T15 | `tests/unit/conftest.py` | RC11.4 | durable fixtures | PASS |

**Modified test files:**

| # | File | Stage | Change |
|---|---|---|---|
| TM1 | `tests/unit/test_release_ops.py` | RC11.4 | 3 hardcoded `== 22` → `== 23` (schema-version assertion updated for the intentional bump) |
| TM2 | `tests/integration/test_release_ops_routes.py` | RC11.4 | 2 hardcoded `== 22` → `== 23` |
| TM3 | `tests/unit/test_rc11_runtime_adapter.py` | RC11.5 | checkpoint unavailable-reason assertion updated for v23 behaviour |

## 5. Config / Tooling Patch

| # | File | Stage | Change |
|---|---|---|---|
| C1 | `.gitignore` | RC11.6 | Line 92 `rc[0-9]*/` → `/rc[0-9]*/` (anchor to repo root). Fixes an accidental rule that ignored `docs/architecture/rc11/`, so the RC11 acceptance docs become trackable. Root-level scratch dirs (`rc63_evidence_*`, `rc65_*`, etc.) remain ignored — verified with `git check-ignore`. |

## 6. Per-Patch Verification

Each patch is independently exercised against a real SQLite store in an isolated
scratch area. A single patch can be reverted without disturbing the others.

| Patch | Verified by | Isolated evidence | Result |
|---|---|---|---|
| N1+M1–M5 (runtime integration) | `tests/unit/test_rc11_runtime_adapter.py` | real store in `.work/` | PASS (20) |
| N3 (DSH ACP) | `tests/unit/test_rc11_dsh_acp_adapter.py` | ACP agent subprocess | PASS (15) |
| N4+M1 (durable engine + schema) | `tests/unit/test_durable_*.py` + `tests/integration/test_rc11_4_durable_integration.py` | real store, fresh v22→v23 DB | PASS (92 + 10) |
| N2 (runtime recovery) | `tests/integration/test_rc11_5_runtime_recovery.py` | real checkpoint/resume | PASS (8) |
| C1 (gitignore) | `git check-ignore -v` + `git status` | repo metadata | PASS |

## 7. Untouched (Explicitly Protected)

- `runtime/ops/release.py` — unmodified; `ReleaseService` intact.
- All Release routes in `runtime/sidecar/server.py` — functional (22 release tests pass).
- `v11`–`v14` cost-guard migrations and `v12` Evidence Graph tables — untouched.
- `v23` migration is purely additive; `backup_runs` and all core tables preserved.
- No commit, push, merge, reset, clean, or rebase performed.
