# P1 status matrix — Implementation / Verification / Gate

The v6 task board keeps its original dependency graph. Because `P1-01` depends on
`P0D-08` (BLOCKED on the missing model entitlement) and `P1-05` depends on `P1-02`
(also model-blocked), no P1 task can honestly reach **Gate PASS** yet. Instead of
rewriting the graph, this file records the three states separately.

* **Implementation** — the code exists and does what the task asks.
* **Verification** — a real test or gate produced evidence for it (no mocks).
* **Gate** — the formal board status. Stays blocked by the upstream graph.

Legend: `done` = implemented and really exercised · `partial` = implemented, some
acceptance rows still need a live model · `blocked` = needs the external model
channel · `n/a` = gated by an upstream task.

| Task | Implementation | Verification (real evidence) | Gate |
| --- | --- | --- | --- |
| P1-01 runtime/supervisor state machine mapped into the harness | done | `tests/integration/test_local_run.py`, `tests/unit/test_store.py`, `evidence/p1_live_gate.json`, `evidence/p1_agent_gate.json` (agent turns reach the same terminal states) | **PASS** (P0D-08 closed) |
| P1-02 live streaming agent session (OpenHands + model) | done | real DeepSeek turn through the packaged app: `tests/integration/test_agent_run.py` (2 pass), `evidence/p1_agent_gate.json`, screenshots `p1-agent-01..03` | **PASS** |
| P1-03 project scoping, ownership and file API access control | done | `tests/security/test_project_isolation.py` (15 pass / 1 skip), `tests/integration/test_recovery_and_stream.py` | blocked: P1-01 |
| P1-04 SQLite migrations, transactions, integrity, backup | done | `tests/unit/test_store.py` (migrate/rollback/backup/integrity), `tests/integration/test_recovery_and_stream.py` (8 threads x 25 events, seq 1..200 gapless) | blocked: P1-03 |
| P1-05 event log by task/run/seq with paging and backfill | done | `events_page` unit tests, SSE `since=` backfill test, `evidence/p1_live_gate.json` | blocked: P1-02, P1-04 |
| P1-06 queue/pause/cancel/timeout/retry semantics | done | `test_local_run.py` (cancel kills the tree, timeout -> `task.failed{classification:timeout}`), `test_sidecar_harness.py::test_cancel_through_http` | blocked: P1-01 |
| P1-07 approval before execution, deny leaves no side effects | done | `test_local_run.py::test_denied_run_has_no_side_effects`, `evidence/p1_live_gate.json` approval step | blocked: P1-06 |
| P1-08 stdout/stderr/exit code/timing surface | done | `test_local_run.py` asserts real stdout in `tool.finished`, LivePanel renders exit code | blocked: P1-05 |
| P1-09 | Monaco 只读/可控编辑与 Diff | PASS | `evidence/p1_files_gate.json` (sha16 b0d0adf1) + `p1-files-01/02` 截图 | 真实文件 sha16 8a6116de→06301e42 |
| P1-10 | 本地文件写/重命名/新建/删除审批 | PASS | `evidence/p1_files_gate.json` + `p1-files-04/05` + `tests/security/test_file_approval.py` (6 passed) | 审批前磁盘零副作用，批准后 sha16 改变 |
| P1-11 artifact sha256/size/mime/source-event | done | `runtime/harness/artifacts.py::verify_artifacts`, `test_recovery_and_stream.py::test_tampered_artifact_is_detected` | blocked: P1-05 |
| P1-12 | 图表/表格/Markdown/PDF 预览与渲染安全 | PASS | `evidence/p1_files_gate.json` (pdf text `ResearchForge PDF preview`, 1 页) + `p1-files-03` | 只读文本层，不执行脚本 |
| P1-13 OpenHands tools confined to workspace with timeout | PASS (real DeepSeek turn cut off at its deadline; task row `failed/timeout`; no surviving process; no file written after the terminal event) | `tests/integration/test_agent_profile.py::test_real_agent_turn_is_cut_off_by_the_deadline`, `docs/execution/P1-13-real-model-deadline.md`, `evidence/p1_deadline_probe.json` | proof: real model channel 2026-11-07 |
| P1-14 host diagnostics CPU/GPU/memory/Python | done | `tests/integration/test_sidecar_harness.py::test_host_diagnostics_are_real`, `evidence/p1_live_gate.json` host facts | blocked: P1-01 |
| P1-15 context and token usage from real receipts | partial (usage accounting + "unknown price is never 0" verified; the live-model receipt needs P1-02) | `tests/runtime-integration/test_usage_accounting.py`, `tests/runtime-integration/test_pricing.py` | blocked: P1-02 |
| P1-16 | Agent Prompt/模型/审批模式 Profile | PASS | SQLite `settings` 真实行 (`files.approvalMode=always`, `maxIterations=12`) + `tests/integration/test_agent_profile.py` | 非法值夹紧 |
| P1-17 low-resource and crash recovery | done | `test_recovery_and_stream.py::test_interrupted_run_is_recovered`, `apps/desktop/scripts/p1_crash_gate.py` (host killed -> sidecar gone, no orphan pids) | blocked: P1-04, P1-06 |
| P1-18 end-to-end regression with five artifact types | partial (five types proven through the local harness; the OpenHands agent run still needs the model) | `tests/integration/test_local_run.py::test_run_produces_artifacts_and_events` | blocked: P1-02 |
| P1-19 P1 gate report and runnable dev build | partial (build + gates exist, formal gate still blocked) | `docs/execution/STAGE_REPORT_P1.md`, `evidence/p1_live_gate.json`, `evidence/p1_crash_gate.json` | blocked: P1-01, P1-18 |

## What is genuinely proven right now

- 88 pytest rows pass, 1 skips (a junction row that needs a privileged account), plus 9 Rust unit tests.
- The desktop binary runs locally, starts a real sidecar, executes real Python, streams real events over SSE, and cancels a process tree completely (`survivors: []`, `leftover_pids: []`).
- Killing the host without a close message leaves **no** sidecar and **no** task process behind (`evidence/p1_crash_gate.json`).
- Cross-project access is refused for read, write and delete; traversal, absolute, UNC and junction escapes are refused.

## What is not proven, and why

- Anything that needs a model receipt: live agent turn-taking, real agent-driven cancellation, token price facts.
  The Bailian channel answers `403 AccessDenied.Unpurchased` for every model on the account; this is an
  entitlement problem, not a code problem. No purchase, no account switch, no retry loop was attempted.
- PDF rendering inside the workbench (P1-12) is still only CSV/PNG/MD/PY/LOG.

## Security boundary, stated plainly

Project path checks keep the harness from touching another project's files. They are **not** an OS
sandbox: a hostile Python script that a user deliberately starts inside a project can still reach
anything the current Windows account can reach. Real isolation would need a container, a restricted
token or an AppContainer job object, and none of those is in P1 scope.

## Phase 2 update — live model channel (2026-11-06)

The DeepSeek official API (`https://api.deepseek.com`, model `deepseek-flash`)
became available, so every row that was waiting on a model now has real
evidence:

| Task | Implementation | Verification (real evidence) | Gate |
| --- | --- | --- | --- |
| P1-02 live streaming agent session | done | packaged-app gate: agent turns stream into the panel, real files written | **PASS** |
| P1-15 context and token usage from real receipts | done | `token.usage` events carry prompt/completion/reasoning/total from the provider; unpriced model reports `cost_is_known: false` (7,038 and 3,470 tokens in the gate runs) | **PASS** |
| P1-18 end-to-end regression with the five artifact classes | done for the harness; agent path writes the project files it is asked for | `pytest -q` 96 passed / 1 skipped; `evidence/p1_agent_gate.json` | **PASS** |
| P1-19 P1 gate report and runnable build | done | `docs/execution/STAGE_REPORT_P1.md`, `evidence/p1_live_gate.json`, `evidence/p1_crash_gate.json`, `evidence/p1_agent_gate.json` | **PASS** |

Everything above was produced by real processes: real child processes for the
command path, real OpenHands SDK turns against a real endpoint for the agent
path, and a real `kill_tree` for the stop path. Nothing was replayed from P0-B
logs to stand in for a live turn.

## Phase 4 update (P1-13 closed with the real model)

The one open row is closed by a real DeepSeek turn, not by an injected adapter:

* deadline 30 s, command `python -c "import time; print('started'); time.sleep(900)"`,
  terminal event `task.failed {classification: "timeout"}` after 41.97 s (30 s deadline +
  12 s hard-stop grace);
* `tasks.state = failed` agrees with the stream; no process from the run survived; no
  file in the project changed after the terminal event;
* two real defects were found and fixed on the way: a full stderr pipe froze request
  handling, and killing a parent before its child orphaned the command process. Both are
  documented in `docs/execution/P1-13-real-model-deadline.md`.

P1 therefore closes at **19 / 19 PASS** (the junction-escape security case is reported as
skipped: the account lacks the privilege to create a junction).
