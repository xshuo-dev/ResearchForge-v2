# Project status — ResearchForge v6

Updated: 2026-11-07 (after P4)

## Where we are

| Stage | State | Evidence |
|---|---|---|
| P0-A environment + dependency audit | PASS (v5, `d989977`) | `docs/P0_environment.md`, `docs/P0_dependency_audit.md` |
| P0-B real OpenHands execution | PASS with 1 blocked case (v5) | `docs/P0_real_execution.md`, `docs/P0_ACCEPTANCE.md` |
| P0-C workbench foundation (v6) | **PASS** (re-verified after P0-D changes: gate 10/10) | `docs/execution/STAGE_REPORT_P0C.md`, `evidence/p0c_v6_gate.json` |
| P0-D model diag / cancel truth / licence / pricing | **BLOCKED (external)** — 7 PASS, P0D-02 blocked | `docs/execution/STAGE_REPORT_P0D.md`, `docs/execution/GATE0.md`, [ADR 0003](docs/adr/0003-proprietary-transitive-dependency.md) |
| P1 local harness core | **BLOCKED (external)** — 8 of 19 tasks PASS, 3 blocked on model access | `docs/execution/STAGE_REPORT_P1.md`, `evidence/p1_live_gate.json` |

## Repository shape (v6)

```
apps/desktop            Tauri 2 shell (Rust) + workbench entry
apps/web                same workbench, static replay build
packages/workbench-ui   React components, design tokens
packages/contracts      rf.task.event.v1 in TypeScript and Python
runtime/adapters/openhands   P0-B adapter (unchanged, still the bridge to the SDK)
runtime/supervisor      task state machine + event recorder (unchanged)
runtime/sidecar         local Python IPC service (SQLite history + run reads)
tests/{runtime-integration,security,contracts}
docs/{execution,adr,security}
scripts                 P0 harness scripts (p0b_run.py stays runnable)
workspaces              recorded P0-B runs used as real replay evidence
```

`scripts/p0b_run.py` still runs unchanged — the v6 restructure moved UI code only.

## Blockers

| ID | Blocker | Owner | Effect |
|---|---|---|---|
| BLOCK-1 | Model provider returns `403 AccessDenied.Unpurchased` — **diagnosed in P0D-01**: the key authenticates (`GET /models` 200) but the account has not purchased the model | you | P0D-02 (agent-driven S3 rerun), P1 live execution |
| BLOCK-2 | `lmnr-claude-code-proxy` is `LicenseRef-Proprietary` — **resolved by decision** ([ADR 0003](docs/adr/0003-proprietary-transitive-dependency.md)): excluded from the shipped runtime, proven removable | us (installer step) | none for development; installer must prune it |
| BLOCK-3 | Rust toolchain is installed inside the repo (`.tools/`), not system-wide | us | reproducible, but not the default developer experience |

## Test commands

```powershell
.venv\Scripts\python.exe -m pytest -q          # 34 passed
node_modules\.bin\tsc.cmd --noEmit -p apps\desktop\tsconfig.json   # 0 errors
cargo test --release                           # 9 passed (in apps/desktop/src-tauri)
.venv\Scripts\python.exe apps\desktop\scripts\p0c_gate.py          # 10/10 verdicts
```

## Next stage

P0-D (`P0D-01..08`): diagnose the 403 once, keep the S3 real-cancel test blocked until the
provider works, add `FAILED_CANCELLATION`, verify hard process-tree stop without a model,
resolve the proprietary dependency question, document the price/version facts, and produce
the Gate 0 conclusion. No UI work is planned in P0-D.
| P1 local harness core | **PASS** (2026-11-06, real DeepSeek channel) | all 19 tasks done; agent turns run against https://api.deepseek.com, stop path verified with a live turn (survivors []); see docs/execution/P1_STATUS_MATRIX.md and docs/execution/STAGE_REPORT_P1.md |

## Model channel (2026-11-06, phase 2)

Provider: DeepSeek official API, base URL https://api.deepseek.com, model
deepseek-flash (present in the live /models listing, no fallback needed).
The key is read from DEEPSEEK_API_KEY only: it is never written to a file,
never committed, and never printed in a report. 
untime/llm_provider.py masks
it as keyPresent/keyLength/keyPrefix for diagnostics.

The earlier Bailian 403 AccessDenied.Unpurchased remains recorded as an
entitlement block (docs/execution/P0D-01-model-access.md); nothing about that
diagnosis was rewritten.

### P1-13 closure (2026-11-07)

The deadline requirement is now proven against a real model turn, not an injected idle
adapter: `task.failed {classification: timeout}`, `tasks.state = failed`, no surviving
process, no file written after the terminal event. Two product defects surfaced during
that run and were fixed (stderr backpressure, parent-first orphan). Evidence:
`evidence/p1_deadline_probe.json`, `docs/execution/P1-13-real-model-deadline.md`.
P1 board: **19 / 19 PASS**.
| P3 thesis studio | PASS (2026-11-07) — 21/21, gate `e6221854c5c2b664`, docx 37 300 B |
| P2 extensions / skills / MCP / market | **PASS** 21/21 | `docs/execution/P2_REPORT.md`, `evidence/p2_gate.json` |
| P4 deep research / LangGraph / verification | **PASS** 15/15 (ARC integration BLOCKED: no installable upstream) | `docs/execution/P4_REPORT.md`, `evidence/p4_gate.json`, `evidence/p4_arc_audit.json` |

## P4 gate (2026-11-07)

- 15/15 P4 tasks PASS; ARC integration BLOCKED by a real audit (PyPI 404 / unpublished dependency).
- `evidence/p4_gate.json`: 11/11 checks true, real run `rr_1c7cfbce73dd4dc1`, verified 6 / mismatch 0.
- `pytest -q`: 298 passed / 5 skipped; `tsc --noEmit` clean; `cargo build --release` finished.
- Next: P5 (web + cloud boundary design; no production deploy, no cloud purchase).
