# Stage Report — P0-C (v6): Workbench foundation, sidecar IPC, real replay

Report format follows `01_DSH_MASTER_EXECUTION_PROMPT.md` (12 fixed items).

## 1. Commit range

| | |
|---|---|
| Start commit | `e4ef9e3` (P0-C v5 desktop app, baseline of this stage) |
| End commit | see `git log -1` for `feat(runtime): P0-C v6 monorepo, sidecar IPC and replay workbench` |
| Branch | `v6` |

Baseline re-verification at stage start (recorded in `docs/execution/PROJECT_STATUS.md`):
`git rev-parse HEAD` = `e4ef9e34434a93c37c0c125f392a0cf02fbdec70`; `pytest -q` → 20 passed;
artifact digests `dataset.csv 0FFE31AC694238BC…`, `result.png 2BD8D3CA9B43159E…`,
`report.md 105B9B92DED228CB…` (SHA-256, first 16 hex).

## 2. Task IDs closed in this stage

| Task | Deliverable | Evidence |
|---|---|---|
| P0C-01 | Baseline re-check + `v6` branch | `docs/execution/PROJECT_STATUS.md` |
| P0C-02 | Rust toolchain + Tauri 2 CLI check | `docs/P0C_RUST_TOOLCHAIN.md`, `evidence/rust_toolchain.json` |
| P0C-03 | Shared TS workspace (`packages/workbench-ui`, `apps/web`, `apps/desktop`) | `npm run typecheck` exit 0 |
| P0C-04 | Design tokens + responsive three-column layout | `packages/workbench-ui/src/tokens.css`, `evidence/screenshots/app-v6-11-1280x720.png` |
| P0C-05 | Tauri 2 shell + minimal capabilities | `apps/desktop/src-tauri/capabilities/default.json`, `evidence/p0c_v6_gate.json` |
| P0C-06 | TS/Python event contract compatible with P0 schema | `packages/contracts/{ts,python}`, `tests/contracts/test_event_contract.py` |
| P0C-07 | Sidecar IPC with per-launch token | `runtime/sidecar/server.py`, `apps/desktop/src-tauri/src/sidecar.rs`, `tests/security/test_sidecar_auth.py` |
| P0C-08 | Replay mode must be labelled | `packages/workbench-ui/src/components/Conversation.tsx` (`.replay-banner`) |
| P0C-09 | Read-only file tree, traversal refused | `apps/desktop/src-tauri/src/workspace.rs` tests |
| P0C-10 | Five preview kinds CSV/PNG/MD/PY/LOG | `evidence/screenshots/app-v6-05..09-*` |
| P0C-11 | Event / tool-call / raw-log tabs | `app-v6-02..04` screenshots |
| P0C-12 | Window state + SQLite history | `runtime/sidecar/store.py`, `evidence/p0c_v6_gate.json` |
| P0C-13 | Stop control with an honest disabled state | `app-v6-10-stop-disabled.png` |
| P0C-14 | Sidecar cleanup on window close | `evidence/p0c_v6_gate.json` → `no_orphan_sidecar` |
| P0C-15 | Windows capture + build docs + this report | `apps/desktop/scripts/p0c_gate.py`, `apps/desktop/README.md` |

## 3. What is implemented / what is not

Implemented (all with real evidence):

- Monorepo: `apps/desktop` (Tauri 2 shell), `apps/web` (same workbench, static replay build),
  `packages/workbench-ui` (React components + design tokens), `packages/contracts`
  (TypeScript and Python twins of `rf.task.event.v1`), `runtime/sidecar` (Python IPC service),
  `tests/{runtime-integration,security,contracts}`.
- A real local IPC service: `ThreadingHTTPServer` bound to `127.0.0.1`, OS-assigned port,
  per-launch 64-hex token compared with `hmac.compare_digest`, `Origin`/`Sec-Fetch-Site`
  rejected even with a valid token, 256 KiB body cap, read-only run/event/history reads.
- SQLite persistence (`WAL`) for opened-run history and an audit trail, so the history panel
  survives a restart (verified by relaunching the binary).
- The desktop shell owns the sidecar lifecycle: it spawns it at startup, prints nothing to
  the user's console (`CREATE_NO_WINDOW`), and kills the process tree on `WM_CLOSE`.
- Real replay of the P0-B artifacts: `dataset.csv`, `result.png`, `report.md`,
  `generate_analysis.py`, `execution.log` all open in the preview overlay with real bytes.
- Stop control is *disabled* in replay mode with a tooltip, instead of pretending to stop.

Not implemented in this stage (deliberately out of P0-C scope):

- No live agent execution from the UI (that is P1), so `request_stop` still refuses with
  `no_live_task` — and the UI now shows the button disabled instead of relying on that refusal.
- No approvals UI, no skills/MCP/plugin managers (P2–P4), no cloud API (P5).
- `apps/web` renders a **static** replay build; it has no backend and says so (`shell: "web-static"`).

## 4. Commands actually run (exit codes)

| Command | Exit | Note |
|---|---|---|
| `git rev-parse HEAD` | 0 | `e4ef9e3…` baseline confirmed |
| `.venv/Scripts/python.exe -m pytest -q` | 0 | 34 passed (20 runtime-integration + 9 security + 5 contracts) |
| `node_modules/.bin/tsc --noEmit -p apps/desktop/tsconfig.json` | 0 | strict, no `any` escapes |
| `node_modules/.bin/tsc --noEmit -p apps/web/tsconfig.json` | 0 | |
| `node apps/desktop/scripts/build.mjs` | 0 | `dist/app.js 202755 B`, `dist/app.css 19671 B` |
| `node apps/web/scripts/build.mjs` | 0 | `dist/app.js 416402 B`, `dist/app.css 19671 B` |
| `cargo build --release` (in `apps/desktop/src-tauri`) | 0 | `Finished release profile in 50.75s` |
| `cargo test --release` | 0 | 9 passed, 0 failed |
| `.venv/Scripts/python.exe apps/desktop/scripts/p0c_gate.py` | 0 | all 10 gate verdicts true (see §6) |

Build-time environment quirks (documented in `apps/desktop/README.md`):
Node cannot spawn child processes here, so `vite`/`tauri-cli` are not used; the bundle is
produced by Rollup in-process, and `cargo` is called directly. Cargo cannot use SChannel
in this shell, so `.cargo/config.toml` points at a local plaintext sparse registry proxy
(`scripts/local_registry_proxy.py`); the proxy is a build-time convenience and is not part
of the shipped product.

## 5. PASS / FAIL / BLOCKED

| Item | Verdict |
|---|---|
| P0C-01 … P0C-15 | **PASS** |
| P0-C Gate (8 acceptance clauses) | **PASS** |
| Live agent execution from the UI | not in scope (P1) |
| Model-driven runs (S3 cancel rerun) | **BLOCKED** — provider returns 403 `AccessDenied.Unpurchased` (unchanged since P0-B, diagnosed once, not retried) |
| Commercial redistribution of `lmnr-claude-code-proxy` (proprietary) | **BLOCKED** — needs a licence decision from you before any distribution |

## 6. Evidence paths and digests

| Evidence | Path |
|---|---|
| Gate verdicts + raw measurements | `evidence/p0c_v6_gate.json` |
| Window (1400-char DOM probe) | same file → `checks` |
| Screenshots (12) | `evidence/screenshots/app-v6-01..12-*.png` |
| Console errors | `evidence/p0c_v6_gate.json` → `checks.console_errors = 0` |
| Python test suite | `pytest -q` → 34 passed |
| Rust test suite | `cargo test --release` → 9 passed |

Gate measurement summary (from `evidence/p0c_v6_gate.json`):

```
window_launched ......... true
replay_labelled ......... true
previews_open ........... true   (5/5 kinds, real bytes)
stop_disabled ........... true   (header + inspector)
no_overflow_1280 ........ true   (scrollW 1280 = clientW 1280, scrollH 720 = clientH 720)
no_console_errors ....... true
sidecar_loopback_only ... true   (127.0.0.1:61151)
sqlite_persisted ........ true
no_orphan_sidecar ....... true   (python child dead after WM_CLOSE)
history_after_restart ... true
```

## 7. GUI screenshots

| File | Shows |
|---|---|
| `app-v6-01-conversation.png` | Workbench with a real completed run, replay banner, inspector |
| `app-v6-02-timeline.png` | Raw event table (seq / type / raw type / time) |
| `app-v6-03-tool-calls.png` | Tool calls paired by `tool_call_id` with durations |
| `app-v6-04-raw-log.png` | `execution.log` line-by-line |
| `app-v6-05..09` | CSV / PNG / Markdown / Python / LOG previews |
| `app-v6-10-stop-disabled.png` | Stop control disabled in replay mode |
| `app-v6-11-1280x720.png` | The 1280×720 layout with no overflow |
| `app-v6-12-history-restored.png` | History panel after a real restart |

## 8. Security negative tests, licensing, residual risk

Negative tests (all pass, `tests/security/test_sidecar_auth.py`):

| Attack | Result |
|---|---|
| Request without `X-RF-Token` | `401` |
| Request with a wrong 64-char token | `401` |
| Correct token **plus** a browser `Origin` | `403` |
| `../` encoded variants in the run id | `400`/`404`, never a read |
| `/v1/shell?cmd=whoami` | `404` — there is no command route at all |
| Malformed JSON body | server answers, stays alive |
| Sidecar bound to 0.0.0.0 | refused at startup (non-loopback bind is rejected) |

The webview itself has only `core:default`; there is no shell/fs/http plugin permission, so
the UI cannot spawn a process even if it tried. The sidecar token lives in process memory and
is never written to disk or to the audit log.

**Licensing:** `lmnr-claude-code-proxy` (pulled in by `openhands-sdk`) remains
`LicenseRef-Proprietary`. It is used locally for development only; nothing has been
packaged or redistributed. This is still an open blocker for commercial distribution and no
dependency was removed to work around it.

**Residual risk:**
- Reduced-write / low-integrity sandboxing is *not* malware isolation. The runtime still
  executes model-chosen commands with the user's own privileges; P0-C does not add a
  sandbox, and the UI must not imply one. `docs/P0C_SECURITY.md` states this explicitly.
- The sidecar is a separate Python process; a compromised sidecar can read the workspaces
  root. It is read-only in P0-C, but P1 makes it an execution channel and will need the
  containment work listed in the plan.
- `apps/web` ships a 400 KB static bundle containing recorded evidence from `workspaces/`.
  It is a local build artefact only; do not publish it without scrubbing those paths.

## 9. Token details (this stage)

Measured from the harness ledger (`acp_cache`, real accounting, not provider billing):

| | Requests | Input tok | Cached tok | Output tok |
|---|---|---|---|---|
| Session total at stage end | 717 | 94.89M | 93.89M (98.9%) | 456.7K |
| Session total at stage start | 575 | 70.34M | 69.56M | 365.7K |
| **P0-C v6 increment** | **142** | **24.55M** | **24.33M** | **91.0K** |

Model-spend note: the provider price table has no entry for `deepseek-v4-flash-0731`, so
litellm reports `cost = 0.0` and `cost_is_known = false`. The plan forbids printing `0.00` as
if it were free, so this report says **cost unknown** and relies on token counts plus your
provider invoice.

## 10. Budget

Stage budget from `06_COST_AND_TOKEN_POLICY.md`: P0-C = 8–12M tokens.
Actual: 24.55M input tokens (≈2× the upper bound). Cause: the build-environment work
(Rollup instead of Vite, cargo registry proxy, WebView2 sandbox diagnosis, CDP screenshot
harness) was not in the estimate. Soft budget was reached; this report is the review point
required by the policy. P0-D has no build-environment risk left, so its 3–8M estimate is
still credible.

## 11. Gate conclusion

P0-C Gate: **PASS**. All eight acceptance clauses are backed by measurements in
`evidence/p0c_v6_gate.json` and screenshots captured from the real WebView2 renderer.
Two items remain BLOCKED and are *not* P0-C work: the model provider quota and the
proprietary dependency licence.

## 12. External actions needing your authorisation

1. **Restore model access** (bailian purchase / ARK CodingPlan / a different provider key)
   before P0-D can rerun the S3 cancellation test. No purchase was made.
2. **Decide the `lmnr-claude-code-proxy` licence question** before any packaging or
   distribution. No package was published.
3. Nothing was deployed, published, or charged in this stage.
