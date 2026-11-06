# P0D-02 — real agent-driven cancellation on Windows (S3 re-test)

Status: **PASS** (2026-11-06, DeepSeek official API `deepseek-flash`)
Board task: `P0D-02` (closes the `BLOCKED` recorded in `docs/execution/GATE0.md`
revision 1 and in `docs/execution/STAGE_REPORT_P0D.md`).

## Why this document exists

P0-D could not run the model-driven cancellation scenario because every model
channel returned `403 AccessDenied.Unpurchased` (see
`docs/execution/P0D-01-model-access.md`). The 403 was an entitlement problem on
the provider side, not a defect in this repository, so the task stayed `BLOCKED`
instead of being faked. A working channel is now available (DeepSeek official
API, key supplied by the operator through `DEEPSEEK_API_KEY` only), so the S3
scenario was executed for real.

## What was executed

Driver: `apps/desktop/scripts/p1_agent_gate.py` — it launches the **packaged**
`researchforge-desktop.exe`, drives the real WebView2 UI over CDP, and lets the
sidecar run a real OpenHands SDK turn against `https://api.deepseek.com`.

Stage 2 of the gate is exactly the S3 scenario:

1. operator starts an agent task whose single instruction is
   `python -c "import time; time.sleep(900)"`;
2. the gate waits until the terminal tool really spawned that child process;
3. the operator presses **停止** in the workbench;
4. the gate waits for the terminal event, then re-reads the process table.

## Evidence

| fact | value |
|---|---|
| evidence file | `evidence/p1_agent_gate.json` (2,414 B, sha256 `9bd187cf0353a2fb…`) |
| screenshot (running) | `evidence/screenshots/p1-agent-02-running.png` (71,128 B, `d16d43256c64ef57…`) |
| screenshot (cancelled) | `evidence/screenshots/p1-agent-03-cancelled.png` (90,204 B, `17896efed8a594ef…`) |
| terminal event | `task.cancelled` (never `task.completed`, never `task.failed`) |
| surviving PIDs after stop | `[]` |
| event order | `task.created → task.input → runtime.log → task.started → runtime.log → task.input → tool.started → task.interrupted → tool.finished → artifact.created ×6 → task.paused → token.usage ×2 → task.cancelled` |
| tokens for the cancelled turn | prompt 3,219 / completion 251 / reasoning 143 / total 3,470, `cost_is_known: false` |

The same gate also proves the neighbouring scenario (stage 1): a real agent turn
wrote `notes.md` (37 B, sha256 `642546bf…`) and `data.csv` (24 B, sha256
`88f016d5…`) into the project workspace, emitted `tool.started` /
`tool.finished` / `agent.message` / `task.completed`, and spent 7,038 tokens
(prompt 6,856 / completion 182 / reasoning 19).

## What this does and does not prove

Proved:

* `conversation.interrupt()` alone does **not** stop a blocking terminal command
  (measured in P0-B: 298 s of extra runtime), so the product-level cancel path
  must escalate;
* the escalation implemented in `runtime/harness/agent_runner.py` works against a
  live model: interrupt → grace window → `kill_tree` of the sidecar's python
  children → `hard_stop()` on the adapter → verify → `task.cancelled`;
* nothing survives: the child process tree is gone (empty survivor list), and the
  host-side watchdog still removes the sidecar when the window dies
  (`evidence/p1_crash_gate.json`, sha256 `8e57aa77d28dad77…`).

Not proved:

* isolation of hostile code. Everything runs in the operator's own Windows
  session; directory confinement is access control, not a sandbox. See
  `docs/security/P0C_SECURITY.md`.

## Environment note (kept for the record)

Inside the desktop, the SDK's default conversation visualizer wrote to the
sidecar's stdout pipe after the host stopped draining it, which aborts a live
turn with `OSError: [Errno 22] Invalid argument`. Fixed by disabling the
visualizer in the adapter and by pointing the sidecar's stdout at the null device
after the ready ticket (`runtime/sidecar/server.py::_silence_stdout`). The
traceback is preserved in `evidence/p1_agent_gate.json` history and in the
runtime log payloads of the failing runs.
