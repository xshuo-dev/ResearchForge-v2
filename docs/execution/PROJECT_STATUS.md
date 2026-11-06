# Project status — ResearchForge v6

Updated: 2026-11-06 (after P0-C)

## Where we are

| Stage | State | Evidence |
|---|---|---|
| P0-A environment + dependency audit | PASS (v5, `d989977`) | `docs/P0_environment.md`, `docs/P0_dependency_audit.md` |
| P0-B real OpenHands execution | PASS with 1 blocked case (v5) | `docs/P0_real_execution.md`, `docs/P0_ACCEPTANCE.md` |
| P0-C workbench foundation (v6) | **PASS** | `docs/execution/STAGE_REPORT_P0C.md`, `evidence/p0c_v6_gate.json` |
| P0-D model diag / real cancel rerun | not started | — |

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
| BLOCK-1 | Model provider returns `403 AccessDenied.Unpurchased` for every available route | you | P0-D S3 rerun, P1 live execution |
| BLOCK-2 | `lmnr-claude-code-proxy` is `LicenseRef-Proprietary` (hard dependency of `openhands-sdk`) | you | commercial distribution |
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
