# P1-13 — real-model deadline evidence

Task: *OpenHands 工具执行在独立受控工作区并限时* (P1-13). The remaining gap before this
run was that the deadline had only been proven against an injected idle adapter, never
against a real model turn. This document closes that gap with a real DeepSeek run, and
records the two product defects the real run exposed.

## Setup

| Item | Value |
| --- | --- |
| Provider | DeepSeek official API, `https://api.deepseek.com` |
| Model | `deepseek-flash` (no fallback needed) |
| Credential | `DEEPSEEK_API_KEY` injected into the test process only; never written to a file, a commit, the evidence JSON or this document |
| Deadline under test | `timeoutSeconds = 30` for a command that sleeps 900 s |
| Command | `python -c "import time; print('started'); time.sleep(900)"` |
| Evidence | `evidence/p1_deadline_probe.json` |

## Permission probe (one minimal call)

`POST /chat/completions`, `max_tokens = 48`, single message:

```
{"status": 200, "elapsed": 0.73, "reply": "PING", "finish": "stop",
 "usage": {"prompt_tokens": 37, "completion_tokens": 14, "total_tokens": 51,
           "reasoning_tokens": 11}}
```

The account is entitled for `deepseek-flash`; no fallback model was used.

## Result

| Check | Measured | Verdict |
| --- | --- | --- |
| Terminal event | `task.failed` with `classification = "timeout"` | PASS |
| Seconds to terminal | 41.97 s for a 30 s deadline (12 s of grace for the hard stop) | PASS |
| Task row agrees with the stream | `tasks.state = failed` | PASS |
| Processes from this run still alive | `[]` | PASS |
| Files changed after the terminal event | `{}` (project snapshot taken at the terminal event, re-read 5 s later) | PASS |
| Slowest HTTP request during the run | 7.5 s (was 60 s+ before the fix below) | PASS |
| Model usage of that run | prompt 6988, completion 731 (reasoning 578), total 7719, `cost_is_known = false` | recorded |

The project snapshot at the terminal event held only `.rf/conversation/**` bookkeeping;
no research artifact was written, and nothing changed afterwards — a cancelled or timed
out turn cannot keep writing files.

## Two real defects the real model exposed

### 1. A full stderr pipe froze request handling (fixed)

`BaseHTTPRequestHandler.log_message` writes to stderr *before* the response body is
flushed. The host reads only the ready ticket from the sidecar's pipes, so once stderr
filled (64 KiB of SDK/rich logging during a real turn) the next log write blocked the
handler thread. Clients then saw `TimeoutError: timed out` after 20–60 s while the
sidecar log claimed the request had been answered. Observed twice before the fix.

Fix: `runtime/sidecar/server.py` now calls `_detach_console(state_dir)` after printing
the ready ticket. It points stdout at the null device (the host stopped draining it) and
redirects stderr to `<state_dir>/sidecar.log`, so diagnostics can never block serving.

### 2. Killing a parent first orphaned the child that actually mattered (fixed)

The terminal runs commands through a PowerShell host, so the command's `python.exe` is a
grandchild of the sidecar. The stop path killed the descendants it saw in ascending pid
order; the host died first, the python process was re-parented out of the tree, and the
next scan could no longer see it. A run could therefore be reported as cleanly stopped
while a process kept sleeping (observed: `python.exe ... time.sleep(900)` surviving).

Fix: `runtime/harness/agent_runner.py` keeps an *owned* ledger (`_LiveAgent.owned`) that
records every descendant created during the turn, updated on each watchdog tick, and
`kill_owned()` kills youngest-first so a parent can never be dropped before its child.
`cancel` and the watchdog both verify survivors against that ledger instead of re-walking
a tree that may already be broken.

## Test that now runs for real

`tests/integration/test_agent_profile.py::test_real_agent_turn_is_cut_off_by_the_deadline`
(skipped only when `DEEPSEEK_API_KEY` is absent). Its survivor check is scoped to
processes created during this run — a machine-wide scan also caught a sleeper orphaned by
an earlier failed attempt, which turns a clean run into a flake without proving anything
about this run. The assertions were not relaxed: the terminal event, its classification,
the task row and the absence of this run's processes are all still required.

## Commands

| Command | Exit | Result |
| --- | --- | --- |
| minimal chat call (see above) | 0 | `200`, `PING`, 51 tokens |
| `pytest tests/integration/test_agent_profile.py -q` | 0 | `3 passed in 62.80s` |
| `pytest -q` (full suite, key present) | 0 | **105 passed, 1 skipped in 132.21s** |
| leftover sleeper scan after the suite | 0 | `candidates: 0`, `remaining: []` |

The single skip is the junction-escape case, which needs a privilege this account does
not have; it is reported as skipped, never as a pass.

## What is still *not* proven

* Deadline enforcement is proven for a blocked *command*, not for an arbitrarily hung
  model call inside the HTTP client (litellm has its own 180 s timeout).
* The owned-process ledger is per sidecar process. A crash of the sidecar itself is
  covered by the parent-pid watchdog, not by this ledger.
* Directory confinement is still not an OS sandbox: a malicious Python program runs with
  the user's own rights. See `docs/security/P0C_SECURITY.md`.
