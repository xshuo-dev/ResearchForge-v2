# P1 phase 3 — editor, file approvals, PDF preview, agent profile

Date: 2026-11-07
Baseline commit: `7564a37` (branch `v6`)
Tasks closed here: **P1-09, P1-10, P1-12, P1-16** (P1-13 stays IN_PROGRESS, see below).

## 1. What was built

| Area | Change | File |
| --- | --- | --- |
| Editor | Monaco (readonly / edit / diff) with a blob stub worker, no 4 MB TS workers shipped | `packages/workbench-ui/src/components/CodeEditor.tsx` |
| Preview overlay | readonly·edit·diff switch, save/delete buttons, PDF text layer view | `packages/workbench-ui/src/components/PreviewOverlay.tsx` |
| Live panel | pending file approvals (approve/deny), project file list with open-in-workbench, Agent Profile form (model, approval mode, write approval, max iterations) | `packages/workbench-ui/src/components/LivePanel.tsx` |
| Workbench | opens project files, saves/deletes through the sidecar, shows the real refusal message | `packages/workbench-ui/src/Workbench.tsx` |
| Host bridge | 9 new Tauri commands (`list_project_files`, `read_project_file`, `write_project_file`, `rename_project_file`, `delete_project_file`, `list_approvals`, `decide_approval`, `load_agent_profile`, `save_agent_profile`) | `apps/desktop/src-tauri/src/lib.rs`, `apps/desktop/src/client.ts` |
| Sidecar | PDF text extraction, write/delete/rename approval queue (HTTP 202, zero side effects), `GET/POST /v1/approvals`, `GET|PUT /v1/agent/profile`, `PUT /v1/settings` | `runtime/sidecar/server.py` |
| Agent runtime | profile defaults + clamping, hard wall-clock watchdog, idempotent finish | `runtime/harness/agent_runner.py`, `runtime/harness/policy.py` |
| Build | rollup now collects Monaco's imported `.css` into the app stylesheet | `apps/desktop/scripts/build.mjs`, `apps/web/scripts/build.mjs` |

## 2. Real defects found and fixed

| # | Symptom | Root cause | Fix |
| --- | --- | --- | --- |
| 1 | White window, `TypeError: Failed to resolve module specifier "monaco-editor/esm/vs/basic-languages/json/json.contribution"` | Monaco 0.52 ships one `basic-languages/monaco.contribution`, not per-language folders; rollup left the path external | single bundle import |
| 2 | `Expression expected` during build | Monaco's ES modules import `.css` | `collectCss` rollup plugin merges them into `app.css` |
| 3 | Project file list never appeared after a run | the panel only refreshed files on project change | refresh files + approvals on terminal events, and poll every 2.5 s |
| 4 | `psutil.NoSuchProcess` killed a supervisor test | `proc.children(recursive=True)` races with process exit | guard with `except psutil.Error` |
| 5 | Editor save silently did nothing in the approval test | overlay resets to readonly; the gate never entered edit mode | gate clicks 编辑 first (product behaviour unchanged) |

## 3. Commands and exit codes

| Command | Exit | Result |
| --- | --- | --- |
| `npx tsc --noEmit -p apps/desktop/tsconfig.json` | 0 | no type errors |
| `npx tsc --noEmit -p apps/web/tsconfig.json` | 0 | no type errors |
| `node apps/desktop/scripts/build.mjs` | 0 | `dist/app.js 6569150 bytes, dist/app.css 92279 bytes` |
| `node apps/web/scripts/build.mjs` | 0 | `dist/app.js 6767407 bytes, dist/app.css 92279 bytes` |
| `cargo build --release` | 0 | `Finished release ... in 1m 01s` |
| `.venv\Scripts\python.exe -m pytest -q` | 0 | **102 passed, 4 skipped in 44.94s** |
| `.venv\Scripts\python.exe apps\desktop\scripts\p1_files_gate.py` | 0 | `{"ok": true, ...}` |
| `cargo build --release` | 0 | `Finished release ... in 1m 01s` |

The 4 skips are honest: two real-model agent tests and the real-model deadline test need `DEEPSEEK_API_KEY`,
and the junction escape test needs privilege. None of them is reported as a pass.

## 4. Gate evidence (real app, real sidecar, no model call)

`evidence/p1_files_gate.json` — sha256 `b0d0adf14b94803f…`, 2388 bytes.

| Check | Observed | Verdict |
| --- | --- | --- |
| run writes real files | `analysis.py 29 B 8a6116de…`, `data.csv 15 B 17d5e7f5…`, `notes.md 46 B 50c6db53…`, `report.pdf 600 B c4bd6289…` | PASS |
| editor opens a code file | `.monaco-editor` mounted, controls `只读 / 编辑 / 差异 / 删除` | PASS (P1-09) |
| edit + save touches disk | sha16 `8a6116de…` → `06301e42…` | PASS (P1-09) |
| diff view | `p1-files-02-diff.png` 109440 B | PASS (P1-09) |
| PDF preview | sub-title `pdf · 600 B · 1 页`, text `ResearchForge PDF preview` | PASS (P1-12) |
| profile persists | `files.approvalMode = always`, `agent.profile.maxIterations = 12` | PASS (P1-16) |
| write approval queues | notice `已提交审批（apr_e84a7fd3695a）；批准后才会写入磁盘。`, disk sha16 unchanged `06301e42…` | PASS (P1-10) |
| approve applies | sha16 `06301e42…` → `48a06684…`, pending rows back to 0 | PASS (P1-10) |

Screenshots (`evidence/screenshots/`): `p1-files-01-editor.png` 107609 B,
`p1-files-02-diff.png` 109440 B, `p1-files-03-pdf.png` 125362 B,
`p1-files-04-approval-pending.png` 107250 B, `p1-files-05-approved.png` 111542 B.

## 5. Task status

| Task | Status | Note |
| --- | --- | --- |
| P1-09 Monaco readonly/edit/diff | **PASS** | real file rewritten on disk |
| P1-10 write/rename/delete approval | **PASS** | pending = zero side effects, approve applies, deny leaves nothing |
| P1-12 chart/table/markdown/PDF preview + render safety | **PASS** | PDF text layer only, no script execution, no bitmap render |
| P1-13 OpenHands tools in a controlled workspace with a deadline | **IN_PROGRESS** | workspace isolation + policy proven; the wall-clock watchdog is proven with an injected adapter; **the real-model cut-off test still needs a model key** |
| P1-16 agent prompt/model/approval profile | **PASS** | persists across restarts, illegal values clamped to the safe range |

## 6. Security notes

- The write-approval queue is enforced in the sidecar, not the UI: a queued mutation writes nothing until an
  approval row is decided, and a denied approval leaves zero files behind (`tests/security/test_file_approval.py`).
- The profile cannot lower the security floor: `approvalMode`/`writeApproval` values outside `auto|always`
  fall back to `auto`, and `maxIterations` is clamped to 1..40.
- The PDF viewer runs no scripts and renders no bitmaps; it only extracts the text layer with `pypdf`.
- Monaco is bundled with a stub web worker, so no external asset is fetched at runtime (CSP keeps `default-src 'self'`).
- Directory confinement is **not** an OS sandbox: a malicious Python script still runs with the user's rights.
