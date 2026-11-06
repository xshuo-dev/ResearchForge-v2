# Gate 0 — conclusion (P0-D)

Date: 2026-11-06 · branch `v6` · basis commit `f20bcb0` + P0-D changes
Author: implementation session (DeepSeek Harness), for operator sign-off.

**Gate 0 = BLOCKED (one external block), with all local items PASS.**

Nothing already passing in P0-C was redone or re-litigated; the P0-C gate
(`evidence/p0c_v6_gate.json`) was re-run after the P0-D code changes and is still 10/10.

## Item-by-item

| ID | Item | Verdict | Evidence |
| --- | --- | --- | --- |
| P0D-01 | Diagnose the reported model 403 | **PASS** | `docs/execution/P0D-01-model-access.md`, `evidence/p0d_model_access.json` — `GET /models` 200 (key valid), `POST /chat/completions` 403 `AccessDenied.Unpurchased`, request id `e3a28d3f-…` |
| P0D-02 | S3 real cancellation with a live agent | **BLOCKED** | needs a purchased model; see P0D-01. No retry loop, no purchase, no account swap |
| P0D-03 | A failed cancellation must not be recorded as success | **PASS** | `TaskState.FAILED_CANCELLATION` + `task.cancellation_failed` event; tests `test_cancel_with_a_surviving_process_is_not_reported_as_cancelled`, `test_cancel_after_the_tree_is_gone_records_a_clean_cancelled` |
| P0D-04 | Hard stop of a blocking command and its children on Windows | **PASS** | `test_kill_descendants_stops_the_whole_tree` (parent + 2 children, all dead), plus the earlier live probe `evidence/p0b_teardown.json` (`all_dead: true`) |
| P0D-05 | Licence text and distribution path of the proprietary dependency | **PASS** | [ADR 0003](../adr/0003-proprietary-transitive-dependency.md); licence text is `© LMNR AI, Inc. All rights reserved…` |
| P0D-06 | A legally usable observability path | **PASS** | two removal experiments: suite passes with `lmnr-claude-code-proxy` (and even `lmnr`) physically absent |
| P0D-07 | Pin pricing version and real token facts | **PASS** | `docs/execution/P0D-07-pricing-and-token-facts.md`; unpriced cost is now `null` + `pricing_status: "unknown"`, never `0.00` |
| P0D-08 | This document | **PASS** | — |

## Board state vs technical state

`TASK_STATUS.csv` records **P0-D: 4 PASS / 4 BLOCKED** (P0D-01, -05, -06, -07 pass).
P0D-03, P0D-04 and P0D-08 are `BLOCKED` **only because the plan's dependency graph
requires P0D-02 to pass first** — their implementation and tests are complete and green
(see §Item-by-item). This report does not upgrade them to PASS; it records both verdicts
so neither is hidden.

## What "BLOCKED" means here, precisely

- It is **not** a code defect: P0D-02's machinery (two-stage cancel, survivor
  verification, process-tree teardown) is implemented and proven *without* a model.
- It is **not** a P0-C regression: P0-C gate re-ran clean after these changes.
- It is a **commercial entitlement** on the model provider side.

## Revision 2 — 2026-11-06 (later the same day): the block is gone

The operator supplied a working model channel (DeepSeek official API, key passed
through `DEEPSEEK_API_KEY` only, never written to disk). The S3 scenario was then
executed for real against the packaged desktop app:

| ID | Item | Verdict now | Evidence |
| --- | --- | --- | --- |
| P0D-02 | S3 real cancellation with a live agent | **PASS** | `docs/execution/P0D-02-s3-real-cancellation.md`; `evidence/p1_agent_gate.json` (sha256 `9bd187cf0353a2fb…`): agent turn ran, `tool.started` observed, stop pressed, terminal event `task.cancelled`, survivors `[]`; screenshots `p1-agent-02-running.png`, `p1-agent-03-cancelled.png` |
| P0D-03 | A failed cancellation must not be recorded as success | **PASS** (unchanged implementation, now unblocked) | as above + `TaskState.FAILED_CANCELLATION` tests |
| P0D-04 | Hard stop of a blocking command kills the whole tree | **PASS** | survivors `[]` from a live model turn; `evidence/p1_agent_gate.json`; crash gate `evidence/p1_crash_gate.json` |
| P0D-08 | This document | **PASS** | this revision |

**Gate 0 = PASS** with open items below kept explicit. The revision-1 record is
retained verbatim above: the BLOCKED verdict was true when it was written, and
nothing that failed then is erased now.

Everything from the earlier revision still stands except item 1 (now closed):
`lmnr-claude-code-proxy` exclusion still awaits an installer, no provider invoice
means cost stays "unknown", the Tauri build still needs the local toolchain, and
WebView2 still needs a non-restricted integrity level.

## Everything still open, in one place (not laundered away)

| # | open item | type | impact if never closed |
| --- | --- | --- | --- |
| 1 | P0D-02 agent-driven S3 cancellation | external block | **closed 2026-11-06** — see revision 2 |
| 2 | `lmnr-claude-code-proxy` exclusion not yet in an installer | release work | shipping it would be a licence violation |
| 3 | No provider invoice → no monetary figure | unknown | any cost statement is "unknown", not zero |
| 4 | Tauri build needs `.tools/` toolchain + local cargo proxy | environment | reproducible only with `apps/desktop/README.md` steps |
| 5 | WebView2 window requires a non-restricted integrity level | environment | headless sandboxes cannot render the shell; CDP proofs are recorded |

## Permission to continue development

**Granted for local, non-paid development** (P1 can start once the operator accepts the
P0D-02 BLOCKED state). The following remain **not permitted without explicit operator
approval**: purchasing model access, deploying to any cloud host, publishing/redistributing
any build, and enabling Laminar/other third-party telemetry.

## Re-run commands

```powershell
.\.venv\Scripts\python.exe -m pytest -q                    # 39 passed
cd apps\desktop\src-tauri; cargo test --release            # 9 passed
.\.venv\Scripts\python.exe apps\desktop\scripts\p0c_gate.py # 10/10 true
.\.venv\Scripts\python.exe scripts\p0d_model_access.py      # one call per route
```
