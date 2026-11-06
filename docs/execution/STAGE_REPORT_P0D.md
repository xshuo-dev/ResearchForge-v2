# Stage report — P0-D (Gate 0 closure)

Fixed 12-item format required by `09_STAGE_RUNBOOK.md`.

## 1. Start / end commit

| | |
| --- | --- |
| start | `f20bcb0` (P0-C accepted) |
| end | `0305194` (this report's parent commit) |
| branch | `v6` |
| working tree | clean at report time (this report is committed on top) |

## 2. Task IDs covered

P0D-01 … P0D-08 (see §6 for per-task verdicts).

## 3. Implemented in this stage

- **Cancellation truth** (`runtime/supervisor/`):
  - `TaskState.FAILED_CANCELLATION = "failed_cancellation"`, a **terminal** state.
  - `Task.tracked_pids` — the processes a stop must actually end.
  - `pid_alive()` (excludes zombies), `_surviving_pids()` (pid + descendants),
    `_wait_for_exit()` — a 1.5 s settle window so `taskkill` returning early is not
    mistaken for a live process.
  - `cancel()` now records `task.cancelled` **only** when every tracked process is gone;
    otherwise it emits `task.cancellation_failed {reason, survivors, terminated_pids}`
    and the task ends as `failed_cancellation`. A stop that did not stop can never look
    like a clean cancel.
- **Contract vocabulary** synced in four places so no layer can disagree:
  `runtime/adapters/openhands/events.py`, `packages/contracts/python/rf_contracts/__init__.py`,
  `packages/contracts/ts/index.ts` (+ `deriveRunState`), `apps/desktop/src-tauri/src/workspace.rs`
  (log → state), plus UI labels/tones in `packages/workbench-ui/src/lib/format.ts`
  (`取消失败`, tone `bad`).
- **Pricing honesty** (`adapter.usage()`): an unpriced model now reports
  `accumulated_cost_usd: null`, `cost_is_known: false`, `pricing_status: "unknown"`,
  `pricing_note` — never a fake `0.00`.
- **Licence decision** ([ADR 0003](../adr/0003-proprietary-transitive-dependency.md)):
  exclude `lmnr-claude-code-proxy` from the shipped runtime; never enable
  claude-agent/Laminar instrumentation.
- **Diagnostics**: `scripts/p0d_model_access.py` (one call per route, sanitized evidence).

## 4. Not implemented (deliberately out of scope)

- No purchase, no account change, no retry loop against the model provider.
- No installer/prune step (release phase), no Laminar replacement vendor,
  no cloud deployment, no telemetry.

## 5. Commands and exit codes

| command | exit | note |
| --- | --- | --- |
| `.\.venv\Scripts\python.exe -m pytest -q` | 0 | **39 passed** (34 → 39: +3 cancellation, +2 pricing) |
| `cargo test --release` (apps/desktop/src-tauri) | 0 | **9 passed** |
| `npx tsc --noEmit -p apps/desktop/tsconfig.json` | 0 | 0 errors |
| `npx tsc --noEmit -p apps/web/tsconfig.json` | 0 | 0 errors |
| `node apps/desktop/scripts/build.mjs` | 0 | `app.js 202832 B / app.css 19671 B` |
| `node apps/web/scripts/build.mjs` | 0 | `app.js 416479 B / app.css 19671 B` |
| `cargo build --release` | 0 | `Finished release in 53.51s` |
| `python apps\desktop\scripts\p0c_gate.py` | 0 | regression: **10/10 checks true** |
| `python scripts\p0d_model_access.py` | 0 | 403 `AccessDenied.Unpurchased` (one call) |
| `.tmp\p0d_proxy_removal.py` | 0 | 34 passed with the proprietary package removed |
| `.tmp\p0d_lmnr_removal.py` | 0 | 34 passed with `lmnr` removed too |

## 6. Per-task verdicts

Two verdicts are recorded for the dependent tasks, because they differ and hiding either
one would be dishonest:

- **technical verdict** — is the work done and proven?
- **board verdict** — the plan's dependency graph only lets a task pass when every
  prerequisite passed; P0D-03 / P0D-04 / P0D-08 all depend on P0D-02, which is blocked by
  the model provider, so the board records them as `BLOCKED` even though their code and
  tests are complete. `TASK_STATUS.csv` carries the board verdict.


| ID | verdict | evidence |
| --- | --- | --- |
| P0D-01 | **PASS** | `docs/execution/P0D-01-model-access.md`, `evidence/p0d_model_access.json` (sha256 `92eafabe0dc2f1e8…`) |
| P0D-02 | **BLOCKED** (tech and board) | no purchased model channel (see P0D-01); S3 was attempted in P0-B, failed at the first LLM call with 403, and its invalid reading (298 s) is preserved in `docs/P0_real_execution.md` §6.1 |
| P0D-03 | **PASS** (tech) / board `BLOCKED` via P0D-02 | `test_cancel_with_a_surviving_process_is_not_reported_as_cancelled` (FAILED_CANCELLATION + `task.cancellation_failed`, survivors listed), `test_cancel_after_the_tree_is_gone_records_a_clean_cancelled` |
| P0D-04 | **PASS** (tech) / board `BLOCKED` via P0D-02 | `test_kill_descendants_stops_the_whole_tree` — parent + 2 children spawned, `kill_descendants`, then `pid_alive` false for all three; live probe `evidence/p0b_teardown.json` (`all_dead: true`, sha256 `59f8511539a0364f…`) |
| P0D-05 | **PASS** | [ADR 0003](../adr/0003-proprietary-transitive-dependency.md) — verbatim licence grant, single import site, distribution path |
| P0D-06 | **PASS** | `evidence/p0d_proxy_removal.json` (`6558a1a0724035d9…`), `evidence/p0d_lmnr_removal.json` (`e45d819f36d4c97d…`) |
| P0D-07 | **PASS** | `docs/execution/P0D-07-pricing-and-token-facts.md` + 2 tests fixing `null`/`unknown` semantics |
| P0D-08 | **PASS** (tech) / board `BLOCKED` via P0D-02 | `docs/execution/GATE0.md` |

## 7. Evidence paths and hashes (sha256, first 16 hex)

```
evidence/p0d_model_access.json     92eafabe0dc2f1e8   2679 B
evidence/p0d_proxy_removal.json    6558a1a0724035d9    765 B
evidence/p0d_lmnr_removal.json     e45d819f36d4c97d    534 B
evidence/p0c_v6_gate.json          3e21085a11baafb6   3986 B  (re-run, still 10/10)
evidence/p0b_teardown.json         59f8511539a0364f   1440 B
evidence/p0b_run.json              22bec4bc9e3cba2f  15095 B  (token source)
evidence/screenshots/app-v6-01-conversation.png  ea3d5773bccc215f  281788 B
```

## 8. GUI screenshots

P0-D adds no new UI surface; it adds one state label. The re-run gate regenerated the
12 P0-C screenshots from the rebuilt binary (`evidence/screenshots/app-v6-01…12`), and the
gate re-verified replay labelling, five preview kinds, disabled stop control, 1280×720
layout, zero console errors, loopback-only sidecar, SQLite persistence, no orphan sidecar
and history-after-restart.

## 9. Security / licence / residual risk

- **Negative tests still green**: no token → 401, wrong token → 401, browser `Origin`
  even with a valid token → 403, run-id traversal → 400/404, unknown route
  `/v1/shell?cmd=whoami` → 404, malformed body → no crash, non-loopback bind refused.
- **Licence**: `lmnr-claude-code-proxy` is `LicenseRef-Proprietary` with no redistribution
  grant; it is now excluded by decision, and its removal is proven safe by experiment.
  It is **not** removed from the developer venv (that would break `pip` metadata); the
  prune belongs to the installer.
- **Residual risks**: R1/R2/R3 recorded in ADR 0003 (a future eager import, a user
  enabling Laminar, an unauditable binary). Directory-scoped writes still are **not**
  malware isolation — unchanged from P0-C.

## 10. Token facts (measured)

Host harness ledger at report time: **785 requests**, `108.25M` input tokens,
`107.17M` cached (99.0 %), `504.8K` output.

| stage window | requests | input | output |
| --- | --- | --- | --- |
| P0-C end (reported) | 717 | 94.89M | 456.7K |
| **P0-D increment** | **68** | **13.36M** | **48.1K** |

Model-side tokens for this stage: **0** — no model inference was possible (P0D-02
blocked); the only outbound model calls were the single diagnostic pair in P0D-01
(`/models` 200, `/chat/completions` 403, both free of charge because no completion
was produced).

## 11. Budget

P0-D plan: 3–8M input tokens. Actual: **13.36M** — over budget again, driven by the
licence investigation (reading dependency metadata, two full-suite removal experiments)
and one rebuild cycle (frontend ×2, cargo release, gate re-run). No further re-reads of
large files were performed; the P0-C documents were reused rather than regenerated.

Cost in money: **unknown** (P0D-07). Not reported as zero.

## 12. Gate conclusion and external actions needing approval

**Gate 0: BLOCKED** — one external block (P0D-02 needs a purchased model), all local
items PASS. Details and the full open-items table: `docs/execution/GATE0.md`.

Awaiting operator approval for: purchasing/activating model access (to close P0D-02),
any cloud deployment, any distribution of a build, and any paid service activation.
None of these were performed.
