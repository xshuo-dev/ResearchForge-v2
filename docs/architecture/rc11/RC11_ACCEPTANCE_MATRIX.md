# RC11 Acceptance Matrix

**Status:** READ-ONLY audit complete. **Planning complete. Implementation NOT started.**
**Executed:** 2026-11-28 (Asia/Shanghai)
**Verdict scheme:** PASS / PARTIAL / BLOCKED / NOT VERIFIED

## 1. Task Deliverables

| Deliverable | Status | Evidence |
|---|---|---|
| `docs/architecture/rc11/RC11_BASELINE.md` | **PASS** | Git/schema/runtime/release/test baseline with fresh measurements |
| `docs/architecture/rc11/RC11_TEST_FAILURE_ANALYSIS.md` | **PASS** | 51 side + 9 main failures classified with real tracebacks |
| `docs/architecture/rc11/RC11_EXECUTION_PLAN.md` | **PASS** | RC11.0–RC11.6 with files, deps, DB/API impact, risk, rollback, PASS criteria |
| `docs/architecture/rc11/RC11_MIGRATION_STRATEGY.md` | **PASS** | 5-step fresh migration probe with real SQLite output |
| `docs/architecture/rc11/RC11_ACCEPTANCE_MATRIX.md` | **PASS** | This document |

## 2. Protection Requirements

| Requirement | Verdict | Evidence |
|---|---|---|
| No product code modified | **PASS** | `git status` compared before and after; no `runtime/` production file changed |
| No test modified | **PASS** | No file under `tests/` changed |
| No database or schema modified | **PASS** | All probes used isolated temp DBs |
| No runtime config changed | **PASS** | Nothing under config paths touched |
| No commit created | **PASS** | HEAD unchanged at `ca595a5e34167f423c8aa1b764c03aa54b8dae1a` |
| No merge / push | **PASS** | No remote operations performed |
| No reset / clean / rebase | **PASS** | None executed |
| No existing file deleted | **PASS** | Main line deletion count = 0 |
| Sideline not merged | **PASS** | Sideline read only |
| RC11.1 not started | **PASS** | No implementation code written |

## 3. Required Answers

### 3.1 Is the workspace ready for RC11.1 development?

**Verdict: PARTIAL**

- **Ready:** the workspace is frozen, both trees are identified, schema versions are confirmed, file hashes are recorded, and the migration path is proven safe.
- **Not ready:** the main line test suite cannot reach a trustworthy green state because **`matplotlib`, `langgraph.checkpoint.sqlite`, `platformdirs`, and `reportlab` are not installed**. Installing dependencies is a change outside the read-only scope of this task and requires authorization.

**Condition:** RC11.1 can start immediately **after** dependency installation is authorized and applied to an isolated environment.

### 3.2 Is the current test baseline trustworthy?

**Verdict: PARTIAL**

**Trustworthy:**

- RC5.1: **18 passed** on both trees — reproducible and consistent.
- Side P2: **64 passed** — internally consistent.
- Side P3 durable: **80 + 21 passed** — durable engine logic is sound.
- Migration probe: all 5 steps produced clean, deterministic results.

**Not trustworthy as currently reported:**

- Main full suite shows **9 failed / 146 errors**, all traceable to missing dependencies, mirror incompleteness, or order-dependent contention — **not** code defects.
- The historical side numbers (57/7 passed P2, 5/13 RC5.1, 392 passed full) are **STALE** and contradict this session's measurements.
- **No test number should be reused from historical reports.** Every number must be re-measured on a complete mirror with dependencies installed.

**Condition:** Baseline becomes trustworthy after `RC11.1 Regression Recovery` completes.

### 3.3 Which sideline results can be migrated?

**Verdict: PARTIAL — a small, well-bounded set is safe to migrate.**

**Safe to migrate (ADAPT, not copy):**

| Sideline asset | SHA256 | Migration verdict |
|---|---|---|
| `runtime/harness/durable.py` | `6BF627BBB3AD425B717718820F40583878FE1B52075FF11283C840DCBA9B592C` | **ADAPT** — port the engine, keep ResearchForge ownership of task state |
| `runtime/adapters/openhands/runtime_adapter.py` resume logic | `62EE11389EDA4436FE66B762D54A2382F4DB8A3A4275AA65B3310F92FD9AA76A` | **ADAPT** — main's adapter has a different structure; resume must be re-implemented against main's `adapter.py` |
| `AgentRunner.start` extended signature | `1584316319116E9DE4E20C51AF3E2B825A8774935661162EB8469DDDC43ABC62` | **ADAPT** — add `task_id`, `model`, `resume_context`, `resume_existing` without breaking callers |
| `runtime/harness/runtime_adapter.py` `AgentRuntime` Protocol | `5769998912EB4A6EC8015A3C9AC0938E24ACBB5B18988302DFCB1EAA2A9603F2` | **ADAPT** — the Protocol and `RuntimeRegistry` are directly useful |
| Durable schema (6 tables) + v23 migration | side `store.py:1328-1440` | **ADAPT** — add one `MIGRATIONS[23]` entry; never overwrite `store.py` |
| `test_rc5_harness_reliability.py` fixture additions | `61485EE171ECCF82A9A7442A38941FB87574D8CBA93A942925780FCA92ECFDDC` | **ADAPT** — side's fixture is ahead of main's |
| `test_runtime_adapter.py` contract tests | `31249093C917F44D9AE1E6FD58F27B19D5CE0728FC6F9B0773ADB065089AA898` | **ADAPT** — useful once the adapter is ported |

**Must NOT be migrated:**

- **Side `store.py` as a file** — it lacks main's release methods (`restore_from`, `table_names`, `row_count`, `record_backup_run`, `list_backup_runs`, `llm_call_stats`). Overwriting would break `ReleaseService`.
- **Side `server.py` as a file** — side has **no** Release routes. Overwriting would delete the Release API.
- **Side's DSH subprocess/JSONL adapter** — it is not ACP. Migrating it would entrench a non-compliant integration.
- **Side's licence/deploy/compliance failures** — these are partial-checkout artifacts, not results.

### 3.4 Which code must be rebuilt or re-adapted rather than migrated?

**Verdict: MAJORITY REBUILD**

| Item | Verdict | Reason |
|---|---|---|
| **`AgentRuntime` wired into Sidecar + DAG** | **BUILD** | No `AgentRuntime` module exists on main. `server.py` constructs `AgentRunner` directly at `:134` and `DagScheduler(store, self.agent)` at `:167`. This is a new core wiring task. |
| **DSH real ACP adapter** | **BUILD** | Side's adapter is `subprocess.Popen` + JSONL with `profile="headless"`. No `session/new`, `session/resume`, `prompt`, or `cancel` calls exist anywhere. |
| **OpenHands resume in main** | **RE-ADAPT** | Main's `adapter.py` has no checkpoint or `base_state.json` support; only comments mention session. Side's logic reads `task_checkpoints` (`:473`) and must be rebuilt against main's structure. |
| **Durable engine on main** | **RE-ADAPT** | 93KB of unported code; must be adapted to main's store surface and security model. |
| **`ReleaseService`** | **KEEP MAIN AS-IS** | Main is the only line with it. Side has no `runtime/ops/` at all. |

### 3.5 What is the real gap for DSH ACP integration?

**Verdict: BLOCKED — the gap is total, not incremental.**

**Evidence from side `runtime/adapters/dsh/runtime_adapter.py`:**

| Check | Finding |
|---|---|
| ACP transport | **None** |
| `session/new` invoked | **Never** |
| `session/resume` invoked | **Never** |
| `prompt` invoked | **Never** |
| `cancel` invoked | **Never** |
| Launch method | `subprocess.Popen` at `:123` |
| Profile | `"headless"` at `:67`, passed as `--profile` at `:86-87` |
| Event transport | JSONL: `session`, `status`, `text`, `final` |

**What the 64 passing P2 tests actually prove:** they validate the side's **subprocess JSONL contract**. They prove internal consistency of a non-ACP adapter. **They do not prove ACP capability and must not be counted as ACP evidence.**

**The real gap:**
1. No ACP protocol implementation exists on either tree.
2. No ACP transport layer (stdio or otherwise) exists.
3. No ACP session lifecycle (new/resume/cancel) is implemented.
4. No ACP test suite exists to validate it.
5. The existing DSH adapter must be replaced, not extended.

**Conclusion:** RC11.3 is a **build-from-scratch** task. It cannot be satisfied by migrating any existing sideline code.

### 3.6 What is the risk of the main line v22 → v23 migration?

**Verdict: PARTIAL — mechanism is proven, execution risk is HIGH.**

**Proven safe (fresh probe evidence):**

| Check | Result |
|---|---|
| v22 → v23 applies cleanly | **PASS** — 50 → 57 tables, `integrity_check=ok` |
| Data preserved | **PASS** — `projects=1, tasks=1, events=1` intact |
| `backup_runs` preserved | **PASS** |
| Idempotent | **PASS** — second open identical |
| Rollback to v22 | **PASS** — durable tables removed, data intact, `integrity_check=ok` |
| Newer-schema guard | **PASS** — `StoreError: schema 23 is newer than this build (22)` |
| Migration mechanism transactional | **PASS** — one transaction per version at `store.py:1095` |

**Remaining risks:**

| Risk | Severity |
|---|---|
| **Whole-file overwrite** of `store.py` would silently drop main's 6 release methods | **CRITICAL** |
| Side `store.py` is a **moving target** (hash changed mid-session: `2D046445…` → `A4C8DE98…`) | **HIGH** |
| Durable engine could let DSH own ResearchForge task state | **HIGH** |
| 93KB of unported durable code adapted without full security review | **HIGH** |
| Live-database migration without a verified backup | **MEDIUM** |

**Mitigation:** add a single `MIGRATIONS[23]` entry to main's existing mechanism. Never overwrite `store.py`. Re-hash side files immediately before porting. Take and verify a backup before any live migration.

**Overall verdict:** **PARTIAL.** The migration *mechanism and direction* are proven safe. The *implementation* carries critical risk if done by wholesale file replacement, which is explicitly prohibited.

### 3.7 What is the complete RC11 implementation order?

**Verdict: ORDER CONFIRMED**

| Order | Sub-stage | Prerequisite | Status |
|---|---|---|---|
| 1 | **RC11.0** Workspace Freeze | None | **COMPLETE** |
| 2 | **RC11.1** Regression Recovery | RC11.0 + dependency install | **PARTIAL** — blocked on deps |
| 3 | **RC11.2** Production Runtime Integration (`AgentRuntime` in Sidecar + DAG) | RC11.1 | **BLOCKED** — no `AgentRuntime` on main |
| 4 | **RC11.3** DSH ACP Integration | RC11.2 | **BLOCKED** — no ACP implementation exists |
| 5 | **RC11.4** Durable Task Security | RC11.2 | **BLOCKED** — no `durable.py` on main; may parallel RC11.3 |
| 6 | **RC11.5** Runtime Recovery | RC11.2 + RC11.4 | **BLOCKED** — needs `task_checkpoints` |
| 7 | **RC11.6** Mainline Integration | All above | **BLOCKED** |

**Critical ordering constraint:** RC11.2 must complete before RC11.3, because a real ACP adapter must be consumed by the wired `AgentRuntime`. **Do not build ACP against an unwired runtime.**

## 4. Final Verdict

| Area | Verdict |
|---|---|
| Workspace freeze and protection | **PASS** |
| Deliverable completeness | **PASS** |
| RC11.1 readiness | **PARTIAL** — blocked only on dependency installation |
| Test baseline trustworthiness | **PARTIAL** — reliable for RC5.1/P2/P3/migration; not for full suite until deps installed |
| Sideline migration feasibility | **PARTIAL** — durable engine, resume logic, and adapter Protocol adapt well |
| Code requiring rebuild | **BLOCKED-class work** — `AgentRuntime` wiring and DSH ACP must be built from scratch |
| DSH ACP real gap | **BLOCKED** — total; no ACP exists on either tree |
| Main v22 → v23 migration risk | **PARTIAL** — mechanism proven; wholesale-overwrite risk is critical and prohibited |
| RC11 implementation order | **PASS** — confirmed, RC11.0 complete |

## 5. Overall RC11 Startup Verdict

### **PARTIAL**

The read-only audit and freeze are complete and the evidence is solid. **RC11.1 is not yet ready to start** because required optional dependencies are not installed, and that installation requires authorization outside the read-only scope granted for this task. Once dependencies are in place, RC11.1 can proceed. **RC11.2 through RC11.5 are BLOCKED on substantial new build work on the main line** — the sideline cannot satisfy them by migration, and DSH ACP in particular must be implemented from scratch.

**Stopping here.** No RC11.1 or later implementation will begin until this matrix is approved.
