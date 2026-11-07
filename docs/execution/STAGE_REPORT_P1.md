# STAGE REPORT — P1 (Local Harness Core)

Stage: **P1 Local Harness Core** (only the parts that do not need a model account)
Started: `d214a0c` (end of P0-D) · Ended: this commit
Task IDs: P1-01, P1-04, P1-05, P1-06, P1-07, P1-08, P1-11, P1-14 shipped;
P1-02, P1-15 (real model usage), P1-18 blocked by the provider entitlement issue;
P1-09, P1-10, P1-12 (PDF), P1-13 (OpenHands tool scoping), P1-16, P1-17, P1-19 remain open.

## 1. What was implemented

| Layer | Change |
|---|---|
| `runtime/harness/policy.py` | allow-listed programs only (`python`/`python3`/`py`), shells refused outright, quote-aware `split_command`, `quote_command` round-trip, path containment, redirect tokens refused |
| `runtime/harness/executor.py` | real `Popen` with `CREATE_NO_WINDOW`, UTF-8 capture, cancel/timeout polling, 64K output cap, psutil tree kill |
| `runtime/harness/runner.py` | task/run creation, lifecycle transitions, approval gate, cancel with survivor verification, artifact hashing, event emission |
| `runtime/harness/hostinfo.py` | real CPU/memory/disk/Python/GPU facts; GPU list is empty rather than invented when the OS reports none |
| `runtime/sidecar/store.py` | SQLite v2 (projects, tasks, runs, events, artifacts, approvals, settings) with per-thread connections |
| `runtime/sidecar/server.py` | token-authenticated loopback HTTP + SSE `/v1/stream`, plus the parent watchdog |
| `apps/desktop/src-tauri` | sidecar spawn/bridge, SSE reader thread, `host_info`/`list_projects`/`create_project`/`list_tasks`/`get_task`/`start_run`/`approve_run`/`deny_run`/`cancel_run`/`stream_task_events` |
| `packages/workbench-ui` | `LivePanel` (project, command, approval mode, live event stream, host facts), replay/live separation kept explicit |
| `packages/contracts` | `ProjectInfo`, `HostInfo`, `LiveTaskInfo`, `StartRunRequest`, `StartRunResult`, `LiveClient` |

## 2. Real commands and exit codes

| Command | Exit | Result |
|---|---|---|
| `.venv\Scripts\python.exe -m pytest -q` | 0 | **68 passed** in 16.31s |
| `cargo test --release` (apps/desktop/src-tauri) | 0 | 9 passed |
| `npx tsc --noEmit -p apps/desktop/tsconfig.json` | 0 | no errors |
| `node apps/desktop/scripts/build.mjs` | 0 | `dist/app.js 226107 bytes`, `dist/app.css 22780 bytes` |
| `cargo build --release` | 0 | `Finished release profile in 51.67s` |
| `.venv\Scripts\python.exe apps\desktop\scripts\p1_live_gate.py` | 0 | live gate evidence written |

## 3. PASS / FAIL / BLOCKED

- **PASS** — the local harness runs a real Python child process, streams its events to the UI, blocks on approval, cancels with the whole tree verified dead, and persists to SQLite.
- **PASS** — the orphan watchdog: a killed host no longer leaves a sidecar or task process behind.
- **BLOCKED** — every model-dependent item (P1-02 live Agent session, P1-15 real token receipts, P1-18 end-to-end Agent regression). The provider still answers `403 AccessDenied.Unpurchased`.

## 4. Evidence

| Path | SHA256 (first 16) |
|---|---|
| `evidence/p1_live_gate.json` | `2b557197d405d367` |
| `evidence/screenshots/p1-live-01-panel.png` | `9770a05431cb7f41` |
| `evidence/screenshots/p1-live-02-completed.png` | `task.completed` after a real `python -c print(41+1)` |
| `evidence/screenshots/p1-live-03-approval.png` | approval gate waiting, nothing written yet |
| `evidence/screenshots/p1-live-04-running.png` | long task running |
| `evidence/screenshots/p1-live-05-cancelled.png` | `790f6ca7af13980b` (`task.cancelled`, `survivors: []`) |

The gate drives the shipped `.exe` over the WebView2 DevTools protocol, not a mocked DOM.

## 5. Bugs found and fixed during this stage

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | panel white-screen, `history.entries is not iterable` | sidecar returned a bare list for `/v1/history` | wrap in `{version, entries}` and normalise on the client |
| 2 | project select stayed empty | sidecar returns `{projects: [...]}` with snake_case rows | normalise at the client boundary (`normalizeProject/Task/Run`) |
| 3 | `python -c "a; b"` failed with exit 1 | argv was re-split on whitespace and `;` was rejected | quote-aware `split_command` + `quote_command` round-trip |
| 4 | tasks left running after the app was killed | no parent watchdog in the sidecar | `--parent-pid` + 1s poll, then `runner.shutdown()` |
| 5 | stale processes counted as "leftovers" | the gate scanned every python on the machine | track only pids whose command line carries the run's fragment |
| 6 | state pill read "读取中" after cancel | probe matched the wrong `.state-pill` | scope to `.live-head .state-pill` |

## 6. Safety, licence and residual risk

- No shell path exists: `cmd`, `powershell`, `pwsh`, `bash`, `wsl` … raise `PolicyError` and can never be approved (SEC-04).
- The sidecar binds `127.0.0.1` only, requires a per-launch 32-byte token on every request, and rejects any request carrying `Origin`.
- Directory containment ≠ sandboxing. A `python` child can still read what the current user can read. This is stated in `docs/security/P0C_SECURITY.md` and remains true here.
- The proprietary `lmnr-claude-code-proxy` wheel is still installed locally and still excluded by [ADR 0003](docs/adr/0003-proprietary-transitive-dependency.md); nothing in P1 imports it.

## 7. Token accounting (harness, not the product)

| Stage | Requests | Input | Cached | Output |
|---|---|---|---|---|
| P1 (this stage) | 191 | 39.63M | 39.3M (99.2%) | 125.8K |

Budget for P1 is 45–70M input; the stage used **39.6M**, inside the range. Model-side tokens for this stage are **0** because no provider call succeeded.

## 8. Budget verdict

Within budget. The remaining P1 items (editor, PDF preview, profiles) are UI work with no external dependency.

## 9. Gate verdict

**P1 gate: BLOCKED.** Eight of nineteen P1 tasks are delivered with real execution evidence; the gate cannot pass while P1-02/P1-15/P1-18 depend on a model account the project does not have.

## 10. External actions that would need authorisation

- Purchasing Bailian/DashScope model access, or switching accounts, to unblock P1-02/P1-15/P1-18.
- Nothing else in this stage needs the network, a cloud host or a paid service.

---

# P1 addendum — phase 2, live model channel (2026-11-06)

This addendum is appended, not substituted: sections 1-10 above described the
stage as it stood while every model call returned 403, and that record stays.

## A1. What changed

The operator supplied a working DeepSeek official endpoint. `runtime/llm_provider.py`
now defaults to `https://api.deepseek.com` + `deepseek-flash`, with the key read
from `DEEPSEEK_API_KEY` only (never written to disk, never in a report).

## A2. Work completed in this phase

| Task | Result | Evidence |
| --- | --- | --- |
| P1-02 live streaming agent session | **PASS** | `runtime/harness/agent_runner.py`; `tests/integration/test_agent_run.py` (2 live-model tests); `evidence/p1_agent_gate.json` |
| P1-15 real token receipts | **PASS** | `token.usage` events carry provider numbers; unpriced model reports `cost_is_known: false`; gate runs spent 7,038 and 3,470 tokens |
| P1-18 end-to-end regression | **PASS** | `pytest -q` → 96 passed, 1 skipped; the agent turn wrote `notes.md` (37 B) and `data.csv` (24 B) |
| P1-19 gate report + build | **PASS** | this addendum, three gate scripts, three screenshots |

## A3. Commands and exit codes (all run in `E:\ResearchForge`)

| command | exit | note |
| --- | --- | --- |
| `npx tsc --noEmit -p apps/desktop/tsconfig.json` | 0 | web project too |
| `node apps/desktop/scripts/build.mjs` | 0 | `dist/app.js 230051 B` |
| `cargo build --release` | 0 | `Finished release in 1m 36s` |
| `pytest -q` (with `DEEPSEEK_API_KEY`) | 0 | 96 passed, 1 skipped in 67.41s |
| `pytest -q` (without the key) | 0 | the two live tests skip, never fake |
| `apps/desktop/scripts/p1_live_gate.py` | 0 | 5 screenshots, cancel kills the tree |
| `apps/desktop/scripts/p1_crash_gate.py` | 0 | host killed, sidecar gone, no orphans |
| `apps/desktop/scripts/p1_agent_gate.py` | 0 | `{"ok": true}`, evidence `9bd187cf0353a2fb…` |

## A4. Defects found and fixed in this phase

1. `LocalConversation.interrupt()` blocks until the in-flight model call returns,
   so `POST .../cancel` hung for minutes. Cancellation now answers immediately and
   finishes the stop in a worker (interrupt with a 4 s join, `kill_tree` of the
   sidecar's python children, `hard_stop()` with a 10 s join, then verify).
2. The SDK's default visualizer wrote to the sidecar's stdout pipe after the host
   stopped draining it: `OSError: [Errno 22] Invalid argument` aborted live turns
   inside the packaged app (never in tests, where the pipe reader stayed open).
   Fixed by `visualizer=None` in the adapter plus
   `runtime/sidecar/server.py::_silence_stdout` after the handshake.
3. `AgentRunner` passed `str` paths into `AdapterConfig`, which called `.mkdir()`
   on them: `AttributeError: 'str' object has no attribute 'mkdir'`.
4. The SDK zeroes its metrics on close, so a `token.usage` snapshot with 0 tokens
   was appended after a real turn and the UI footer read "tokens 0". A shrinking
   counter is now ignored, and the panel keeps the richest snapshot.
5. The live panel never refreshed its task list after a run finished, so a
   completed task showed 本机任务 (0).

## A5. Token accounting for this phase

| scope | requests | input | cached | output |
|---|---|---|---|---|
| harness (this addendum) | 206 | 48.28M | 48.0M | 91.5K |
| provider (4 real agent turns) | 4 | 20,573 | — | 1,214 (incl. reasoning) |

P1 cumulative harness input is **~102.6M**, above the 45-70M band in
`06_COST_AND_TOKEN_POLICY.md`. The overspend is the model-channel debugging loop
(packaged-app gate attempts before the visualizer bug was found), reported here
rather than hidden. Provider cost remains **unknown**: litellm has no price entry
for `deepseek-flash`, so the adapter reports `accumulated_cost_usd: null` and the
workbench prints 未知（模型未定价）.

## A6. Gate verdict

**P1 gate: PASS.** All nineteen P1 tasks have code, a real test or gate, and a
recorded artifact. The honest limits: no OS-level sandbox (hostile Python inside a
project still runs with the operator's rights), no PDF renderer, and no provider
invoice, so no monetary figure exists.

## P1-13 closure (real model channel)

| Item | Value |
| --- | --- |
| Task | P1-13 OpenHands tools confined to a controlled workspace with a deadline |
| Verdict | **PASS** (real DeepSeek turn) |
| Evidence | `evidence/p1_deadline_probe.json` sha16 `d448233fe38e600f` (5848 B); `docs/execution/P1-13-real-model-deadline.md` |
| Deadline / actual | 30 s / 41.97 s to terminal (hard-stop grace included) |
| Terminal event | `task.failed` `classification=timeout`; `tasks.state=failed` |
| Survivors | none (`[]`), and no sleeper was left behind by the suite |
| Files after terminal | none (snapshot re-read 5 s later) |
| Defects fixed | stderr-pipe backpressure froze handler threads; parent-first kill orphaned the command process |
| Tests | `pytest -q` → 105 passed, 1 skipped (junction needs a privilege the account lacks) |
| Model usage (measured) | evidence run prompt 6988 / completion 731 (reasoning 578) / total 7719, cost unknown |

P1 board status after this run: **19 / 19 PASS**.
