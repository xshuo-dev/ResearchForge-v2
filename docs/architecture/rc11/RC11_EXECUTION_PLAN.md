# RC11 Execution Plan

**Status:** PLANNING — not started
**Authorized scope:** Read-only audit + this plan. **RC11.1 and later must not start until this plan is approved.**
**Executed:** 2026-11-28 (Asia/Shanghai)

## 0. Guiding Constraints (non-negotiable)

1. ResearchForge is an **independent research business core**.
2. The **main line (`E:\ResearchForge`) is the only product line**.
3. The **side line (`E:\ResearchForge-V2-SideLine`) is an experimental source only**.
4. **OpenHands remains the default runtime.** Switching defaults requires explicit approval.
5. **DSH must be integrated through a real ACP adapter.** Subprocess/JSONL is not ACP.
6. **`AgentRuntime` must be genuinely wired into the production Sidecar and DAG** — not just defined.
7. **Main line's `ReleaseService` and Release API must be preserved.**
8. **Schema migration must be incremental** — never a whole-file overwrite of `store.py`.
9. **No whole-tree merge.**
10. **DSH must not own ResearchForge task state or the research business database.**

## 1. Dependency Graph

```
RC11.0 Workspace Freeze
   └─> RC11.1 Regression Recovery
          └─> RC11.2 Production Runtime Integration   (AgentRuntime in sidecar + DAG)
                 ├─> RC11.3 DSH ACP Integration
                 ├─> RC11.4 Durable Task Security
                 └─> RC11.5 Runtime Recovery
                        └─> RC11.6 Mainline Integration
```

**Sequencing rule:** RC11.2 must complete before RC11.3, because a real ACP adapter must be consumed by the wired `AgentRuntime`. RC11.4 and RC11.5 may proceed in parallel once RC11.2 lands. RC11.6 is last and must not precede the others.

## 2. RC11.0 — Workspace Freeze

**Target:** Freeze both trees so RC11 work has a stable, reproducible baseline.

**Modified files:** None. **New files:** this plan and the baseline/analysis docs only.

**Dependencies:** None.

**Database impact:** None.

**API impact:** None.

**Test criteria:**
- Both trees record branch, HEAD, and `git status --short` counts.
- RC1 `02cb69c...` confirmed as ancestor of HEAD on both trees.
- SHA256 recorded for every file that RC11 will later touch.

**Risk:** Side tree is a moving target (file hashes changed mid-session). Freezing requires the side tree to stop changing or to be re-hashed immediately before use.

**Rollback:** Not applicable — no code changes.

**PASS condition:** Baseline doc records verified branch/HEAD/RC1/status and file hashes, with no workspace modifications.

**Current status:** **COMPLETE** — see `RC11_BASELINE.md`.

## 3. RC11.1 — Regression Recovery

**Target:** Make the main line's test suite genuinely green so RC11 acceptance is trustworthy. No production logic changes.

**Modified files:** Test files only for environment-assertion fixes; **no production code** unless a real defect is found.

**Dependencies:** RC11.0.

**Database impact:** None.

**API impact:** None.

**Work items:**

1. Install missing optional dependencies: `matplotlib`, `langgraph` (with `checkpoint.sqlite`), `platformdirs`, `reportlab`.
2. Re-run `tests/unit/test_research_stage.py` — expect 21 passed (5 env failures disappear).
3. Re-run `tests/cloud/*` — expect the 140 `platformdirs` errors to clear.
4. Re-run `tests/integration/test_recovery_and_stream.py` on a **complete** mirror.
5. Re-run `tests/security/*` in isolation to confirm the 16 errors are contention-only.
6. Fix `test_host_diagnostics_are_real`'s hardcoded `startswith("3.12")` assertion to accept the running interpreter, or pin the interpreter.
7. Investigate `test_kill_descendants_stops_the_whole_tree` (Windows process-tree behaviour).
8. Exclude real-network tests from the offline pass-rate denominator.

**Test criteria:**
- Main line full suite: **0 failures** with all dependencies installed, excluding separately-reported real-network tests.
- Every remaining failure has a documented root cause.
- No test is deleted or skipped to force a pass.

**Risk:** Installing dependencies could shift other test behaviour. Mitigate by installing into the isolated mirror environment first and re-running.

**Rollback:** Uninstall or isolate the added dependencies; revert any test-only edits.

**PASS condition:** Main line suite green on a complete mirror with all deps present; residual failures zero or individually justified.

**Current status:** **NOT STARTED** — blocked on dependency installation, which is outside the read-only scope of this task.

## 4. RC11.2 — Production Runtime Integration

**Target:** Make `AgentRuntime` a real, wired production component consumed by both the Sidecar and the DAG Scheduler, instead of `AgentRunner` being constructed directly.

**Modified files (expected):**
- `runtime/sidecar/server.py` — construct `AgentRuntime` via a registry, pass it to `DagScheduler`.
- `runtime/harness/runtime_adapter.py` — **new on main** (adapt from side, SHA256 `5769998912EB4A6EC8015A3C9AC0938E24ACBB5B18988302DFCB1EAA2A9603F2`).
- `runtime/harness/agent_runner.py` — extend `start()` with `task_id`, `model`, `resume_context`, `resume_existing` (adapted from side, SHA256 `1584316319116E9DE4E20C51AF3E2B825A8774935661162EB8469DDDC43ABC62`).
- New unit tests for the wiring.

**Dependencies:** RC11.1 (a green suite is needed to prove the wiring does not regress anything).

**Database impact:** None required by this stage.

**API impact:** Internal. Sidecar route behaviour must be byte-identical; `ReleaseService` routes must be untouched.

**Test criteria:**
- A production-path test asserts that `DagScheduler` receives an `AgentRuntime`, not a raw `AgentRunner`.
- `AgentRunner.start()` accepts the extended signature without breaking existing callers.
- All RC5.1 tests still pass (18/18).
- `ReleaseService` routes still respond.

**Risk:** **HIGH.** Both `server.py` and `dag_scheduler.py` are core execution paths. A wrong wiring breaks every agent run.

**Rollback:** Keep the current direct `AgentRunner(...)`/`DagScheduler(store, self.agent)` construction behind a flag or a separate code path so the previous behaviour can be restored without rewriting files.

**PASS condition:** `AgentRuntime` is constructed and used by both Sidecar and DAG in the real execution path, with tests proving it and no regression in RC5.1 or ReleaseService.

**Current status:** **NOT STARTED** — and currently **BLOCKED by design**: no `AgentRuntime` module exists on main at all.

## 5. RC11.3 — DSH ACP Integration

**Target:** Build a **real ACP adapter** for DSH. The existing side adapter is a subprocess/JSONL launcher and does **not** implement ACP.

**Modified files (expected):**
- New `runtime/adapters/dsh/acp_adapter.py` (or equivalent) implementing ACP transport.
- Extend `runtime/harness/runtime_adapter.py` with the ACP-backed `AgentRuntime` implementation.
- Remove or bypass the side's `subprocess.Popen` + JSONL path for DSH (`runtime/adapters/dsh/runtime_adapter.py:67,123`).
- New ACP contract tests.

**Dependencies:** RC11.2 — the adapter must be consumed by the wired `AgentRuntime`.

**Database impact:** None. DSH must never write ResearchForge task state directly.

**API impact:** New adapter surface. No change to existing Sidecar/Release routes.

**Test criteria:**
- A test asserts ACP methods `session/new`, `session/resume`, `prompt`, `cancel` are actually invoked.
- A test asserts the subprocess/JSONL path is no longer used for DSH.
- Adapter failures surface as structured errors and never corrupt ResearchForge state.

**Risk:** **HIGH.** The ACP protocol must be implemented correctly. The side adapter's 64 passing tests validate a *different* contract and cannot be reused to prove ACP correctness.

**Rollback:** Disable DSH in the runtime registry; OpenHands remains the default and is unaffected.

**PASS condition:** Real ACP calls are exercised and recorded; no JSONL substitute remains on the DSH path.

**Current status:** **NOT STARTED** — **BLOCKED**: no DSH adapter and no ACP implementation exists on main. This is a build-from-scratch task, not an integration task.

## 6. RC11.4 — Durable Task Security

**Target:** Port the side's durable task engine into main with strict security boundaries: DSH and the durable engine must not own ResearchForge's research business state.

**Modified files (expected):**
- `runtime/harness/durable.py` — **new on main** (adapt from side, SHA256 `6BF627BBB3AD425B717718820F40583878FE1B52075FF11283C840DCBA9B592C`, 93399 bytes).
- `runtime/sidecar/store.py` — add the 6 durable tables **incrementally** via a new migration; **never** overwrite the file.
- New security tests for the durable engine.

**Dependencies:** RC11.2 (durable engine must be driven through `AgentRuntime`).

**Database impact:** **MAJOR.** Additive migration only. See `RC11_MIGRATION_STRATEGY.md`.

**API impact:** None external.

**Test criteria:**
- All 10 side `test_durable_*.py` suites pass on main (80 tests) — adapted, not copied blindly.
- Durable tables are write-protected against direct DSH access.
- Event hashes and checkpoint digests are actually computed and verified.

**Risk:** **HIGH.** The durable engine is 93KB of unported code and touches the most safety-critical path (task state integrity).

**Rollback:** Migration is reversible via `migrate(to=22)`, verified in this session (see `RC11_MIGRATION_STRATEGY.md`).

**PASS condition:** Durable engine runs on main, all durable tests pass, and no path lets an external runtime bypass ResearchForge ownership of task state.

**Current status:** **NOT STARTED** — **BLOCKED**: `runtime/harness/durable.py` does not exist on main.

## 7. RC11.5 — Runtime Recovery

**Target:** Give main the side's real checkpoint-based resume capability.

**Modified files (expected):**
- `runtime/adapters/openhands/adapter.py` — add resume support (main currently has none; the only `resume|session|checkpoint` matches are comments at `:308` and `:320`).
- Adapt from side `runtime/adapters/openhands/runtime_adapter.py` (SHA256 `62EE11389EDA4436FE66B762D54A2382F4DB8A3A4275AA65B3310F92FD9AA76A`).

**Dependencies:** RC11.2 and RC11.4 (resume requires durable checkpoints).

**Database impact:** Reads `task_checkpoints` (added by RC11.4). No new schema.

**API impact:** None external.

**Test criteria:**
- Resume from a verified durable checkpoint works end to end.
- Checkpoint digest and event hash are verified before resume.
- `base_state.json` existence is checked.
- Resume of a corrupted checkpoint is refused, not silently started.

**Risk:** **MEDIUM-HIGH.** Resume logic that skips verification can replay stale or tampered state.

**Rollback:** Disable resume; fall back to fresh task start.

**PASS condition:** Main can resume from a verified checkpoint, refuses unverified ones, and all recovery integration tests pass.

**Current status:** **NOT STARTED** — **BLOCKED** by RC11.4's `task_checkpoints` table.

## 8. RC11.6 — Mainline Integration

**Target:** Confirm the main line is the single coherent product, with sideline results folded in incrementally and the sideline never merged wholesale.

**Modified files (expected):**
- Final integration-test additions.
- Documentation updates.
- **No** changes to `runtime/ops/release.py` or the Release routes.

**Dependencies:** RC11.2, RC11.3, RC11.4, RC11.5 all complete.

**Database impact:** Final migration verification only.

**API impact:** Release API must be unchanged and still functional.

**Test criteria:**
- Full main suite green (post RC11.1 dependency fixes), real-network tests reported separately.
- ReleaseService routes verified end to end.
- `git status` shows only intended files changed.
- RC1 ancestor and HEAD preserved.

**Risk:** **MEDIUM.** Integration drift; side code must be re-hashed immediately before porting because the side tree changes during work.

**Rollback:** Integration is additive; unintegrated modules can be removed without affecting existing behaviour.

**PASS condition:** Main line is the sole product line, all integration tests pass, ReleaseService intact, no unauthorized commits.

**Current status:** **NOT STARTED**.

## 9. Summary of Current Readiness

| Sub-stage | Status | Readiness |
|---|---|---|
| RC11.0 Workspace Freeze | **COMPLETE** | Ready |
| RC11.1 Regression Recovery | Not started | Blocked on dependency install (out of read-only scope) |
| RC11.2 Production Runtime Integration | Not started | **BLOCKED** — no `AgentRuntime` module on main |
| RC11.3 DSH ACP Integration | Not started | **BLOCKED** — no DSH adapter, no ACP on main |
| RC11.4 Durable Task Security | Not started | **BLOCKED** — no `durable.py` on main |
| RC11.5 Runtime Recovery | Not started | **BLOCKED** — depends on RC11.4 |
| RC11.6 Mainline Integration | Not started | **BLOCKED** — depends on all above |

**Bottom line:** Only RC11.0 is complete. RC11.1 can begin as soon as dependency installation is authorized. RC11.2 through RC11.5 require substantial new build work on main, not simple sideline copying.
