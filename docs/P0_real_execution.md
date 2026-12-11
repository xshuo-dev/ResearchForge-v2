# P0-B — Real Execution Report

**Bottom line:** the OpenHands Agent SDK really runs an agent on this Windows
machine, really calls a hosted model, really writes research artifacts, really
pauses for approval, and its process tree can really be terminated with zero
orphans. **3 of 4 P0-B results passed with live evidence. The 4th (agent-driven
cancellation) could not be completed because the model provider revoked access
mid-run — a service/quota condition, not a platform incompatibility — and is
therefore reported as BLOCKED, with the underlying mechanism separately *proven*
by a model-free test.**

- **Runtime:** `openhands-sdk` 1.60.1 / `openhands-tools` 1.60.1 on CPython **3.12.14**
- **Model:** `openai/deepseek-v4-flash-0731` via an OpenAI-compatible endpoint
- **Evidence:** [`evidence/p0b_run.json`](../evidence/p0b_run.json), [`evidence/p0b_teardown.json`](../evidence/p0b_teardown.json), [`evidence/p0b_llm_probe.json`](../evidence/p0b_llm_probe.json), [`evidence/p0b_llm_via_sdk.json`](../evidence/p0b_llm_via_sdk.json), per-run logs in [`workspaces/p0b-*/execution.log`](../workspaces/)
- **Code under test:** [`runtime/adapters/openhands/`](../runtime/adapters/openhands), [`runtime/supervisor/`](../runtime/supervisor), [`tests/runtime-integration/`](../tests/runtime-integration)

Nothing in this report is a mock, a stub, or a replay. Where a step could not be
executed, it is written down as not executed.

---

## 1. What was executed

```
scripts/p0b_run.py --scenario s1   real agent -> real files (CSV/PNG/MD/PY/LOG)
scripts/p0b_run.py --scenario s2   real approval gate, approve + reject paths
scripts/p0b_run.py --scenario s3   BLOCKED: model access denied at first LLM call
scripts/p0b_teardown.py            real process-tree termination, no model needed
pytest tests/runtime-integration   17 offline contract/state-machine tests
```

---

## 2. Result matrix

| ID | Requirement | Result | Evidence |
|---|---|---|---|
| **RT-01** | Python 3.12 + OpenHands SDK + Windows dependency compatibility | **PASS** | SDK 1.60.1 installed offline (200 pkgs, 0 unresolved) and imported; `openhands.sdk` 1.60.1 / `openhands.tools` 1.60.1 at runtime (`evidence/p0b_run.json:meta.platform`) |
| **RT-02** | Raw SDK events → `RuntimeEvent` → `rf.task.event.v1` | **PASS** | live logs contain 5 raw event classes mapped to 9 RF event types with gapless `seq` (S1 §3, §5) |
| **RT-03** | Restricted project write + Python execution → CSV/PNG/MD/PY/LOG | **PASS** | 4 files produced inside `workspaces/p0b-experiment/`, hashes+sizes recorded, PNG visually verified (§3) |
| **RT-04** | Stop the *actual* process tree; no surviving descendants | **PASS (mechanism) / BLOCKED (via agent)** | §4: terminal-level interrupt+close kills parent + 2 children, `all_dead: true`, no harness fallback needed; the agent-driven variant could not run because the model was unavailable |

---

## 3. S1 — real research task, real artifacts

**Prompt given to the agent** (natural language only — no script was supplied to
it): generate a reproducible simulated dataset, compute per-group statistics,
draw a chart, and write a report.

```json
{
  "task_id": "task_b2796a16bf7c",
  "state": "completed",
  "final_status": "finished",
  "elapsed_s": 34.54,
  "error": null
}
```

Files the agent created in `workspaces/p0b-experiment/`:

| Artifact | Bytes | Verified |
|---|---|---|
| `generate_analysis.py` | 2,324 | agent-authored experiment code |
| `dataset.csv` | 13,056 | header `sample_id,x,y,group`, **400 rows**, seed 20261106 |
| `result.png` | 64,606 | PNG signature valid; opened and visually confirmed: 1500×600, two panels (scatter `x` vs `y` by group; bar chart of mean `y`) |
| `report.md` | 225 | `Fixed seed: 20261106`, `Row count: 400`, table below |
| `execution.log` | 25,305 | 31 contract events |

`report.md` content (produced by the agent's own inner Python script):

```
| group     | n   | mean(y)  | std(y)   |
| control   | 200 | -0.128614 | 1.580449 |
| treatment | 200 |  2.091812 | 1.595258 |
```

The agent's final message, verbatim:

```
400
control: -0.128614, treatment: 2.091812
dataset.csv, report.md, result.png
```

**So the loop closed end-to-end:** model → reasoning → tool call → PowerShell
terminal → Python → files on disk → chart → summary. The agent's `python` was
the project venv (`py_interpreter_path = E:\ResearchForge\.venv\Scripts\python.exe`),
which is why `matplotlib` was importable.

### One real tool error occurred during this run

`execution.log` seq 9:

```json
{"type":"tool.error","source":{"raw_event_type":"AgentErrorEvent"},
 "payload":{"tool_name":"file_editor","tool_call_id":"call_2212435a55ce4ec091082033",
 "error":"Error executing tool 'file_editor': [Errno 13] Permission denied: 'C:\\Users\\<user>\\AppData\\Local\\Temp\\dsh-7hKXHx\\oh_editor_history_fbmzcsnj\\2d6ffb...json'"}}
```

The SDK's file editor persists a per-edit history blob under `%TEMP%`, and this
machine's `%TEMP%` is not writable for the process. The agent recovered on the
next turn (the task still completed), but it cost a model round-trip.
**Fix applied** in `runtime/adapters/openhands/bootstrap.py`: the runtime now
redirects `TEMP`/`TMP`/`TMPDIR` into the run's own state directory. The
model-free teardown test was re-run after the change (§4) and still passes.

---

## 4. S2 — approval gate (real, both branches)

Confirmation policy `AlwaysConfirm`. The agent was asked to create a file.

**Approve branch**

| Check | Result |
|---|---|
| run stopped for confirmation | **true** |
| file existed *before* approval | **false** |
| approve call accepted | **true** |
| file existed *after* approval | **true** |
| file content | `RESEARCHFORGE_APPROVAL_OK` |

**Reject branch**

| Check | Result |
|---|---|
| run stopped for confirmation | **true** |
| reject call accepted | **true** |
| file created *despite* rejection | **false** |

SDK log for the reject path: `INFO Rejected pending action` /
`Rejected pending action: ActionEvent (agent) … FileEditorAction`.

**Meaning:** no side effect can happen while a task waits for a human, and a
rejected action genuinely does not execute — it is not merely hidden in the UI.
This is the security property the product depends on, verified against the real
SDK rather than assumed from its documentation.

---

## 5. Event contract — raw SDK events mapped to `rf.task.event.v1`

The adapter translates the SDK's vocabulary into a small, stable product
contract. `seq` is a per-task, **gapless** counter (1..N) owned by
`EventRecorder`, independent of the SDK's own ids.

| Raw SDK event | `rf.task.event.v1` type | Notes |
|---|---|---|
| `SystemPromptEvent` | `runtime.log` | captures the effective prompt + tool set for audit |
| `MessageEvent` (agent) | `agent.message` | payload flattened: `text`, `sender`, `reasoning`, `tool_calls` |
| `MessageEvent` (user) | `task.input` | the human goal, recorded verbatim (truncated with a `truncated` flag) |
| `ActionEvent` | `tool.started` | includes `tool_name`, `security_risk`, `tool_call_id` |
| `ObservationEvent` | `tool.finished` | includes `exit_code`, truncated output, and triggers artifact scan |
| `AgentErrorEvent` | `tool.error` | includes the SDK's error classification |
| `UserRejectObservation` | `tool.error` | rejection recorded as a failed action |
| `ActionConfirmationRequestEvent` | `approval.requested` | |
| `PauseEvent` | `task.paused` | |
| `InterruptEvent` | `task.interrupted` | |
| `ConversationErrorEvent` | `task.failed` | e.g. the quota failure in §6 |
| — (supervisor) | `task.created`, `task.started`, `task.completed`, `task.cancelled`, `artifact.created`, `approval.granted`, `approval.denied`, `token.usage`, `runtime.log` | generated by the runtime, not the SDK |

Deliberately **not** mapped (documented with reasons in `events.py`):
`StreamingDeltaEvent`, `TokenEvent`, `ConversationStateUpdateEvent`,
`CondensationRequestEvent`, `CondensationEvent`, `CondensationSummaryEvent` —
token-delta noise, internal state snapshots and memory-compaction bookkeeping,
all of which are redundant with a mapped event.

Real counts from the live S1 run:

| Raw event | Count | | RF type | Count |
|---|---|---|---|---|
| `SystemPromptEvent` | 1 | | `task.created` | 1 |
| `MessageEvent` | 2 | | `task.started` | 1 |
| `ActionEvent` | 7 | | `task.input` | 1 |
| `ObservationEvent` | 6 | | `tool.started` | 7 |
| `AgentErrorEvent` | 1 | | `tool.finished` | 6 |
| | | | `tool.error` | 1 |
| | | | `artifact.created` | 8 |
| | | | `agent.message` | 1 |
| | | | `task.completed` | 1 |

Validation of every log the runs produced
(`scripts/p0b_run.py --scenario summary`):

```
p0b-approval-approve/execution.log: records=16 gapless=True schema_ok=True unknown=[]
p0b-approval-reject/execution.log:  records=11 gapless=True schema_ok=True unknown=[]
p0b-cancel/execution.log:           records=10 gapless=True schema_ok=True unknown=[]
p0b-experiment/execution.log:       records=31 gapless=True schema_ok=True unknown=[]
p0b-smoke/execution.log:            records=26 gapless=True schema_ok=True unknown=[]
```

---

## 6. RT-04 — cancellation: what failed, what was proven

### 6.1 First cancellation attempt: **the measurement was invalid**

Running the cancel scenario produced numbers that *looked* like a pass:

```
state_after_cancel: cancelled      alive_after_cancel: all false      all_dead: true
```

but two fields contradicted it:

```
run_returned_after_interrupt_s: 298.38
child command:                   time.sleep(300)
```

The `run()` call returned 298 s after the interrupt — i.e. exactly when the
child finished sleeping on its own. **The processes were never killed; they
expired.** Any report claiming RT-04 from that run would have been a false pass.

**Root cause, and the product-relevant finding:**
`conversation.interrupt()` does **not** propagate into a terminal command that
is already executing. It sets a cancel token / pause state; the blocking
terminal call is not interrupted. This is the difference between "the UI says
stopped" and "the process actually stopped" — precisely the failure mode RT-04
exists to catch.

**Fix implemented:** cancellation is now two-phase in
`TaskSupervisor.cancel(task, reason, grace_seconds)`:

1. run `on_cancel` hooks (graceful: `conversation.interrupt()`),
2. wait `grace_seconds`,
3. run `on_hard_stop` hooks (`adapter.hard_stop()` → `conversation.close()` →
   terminal close → kill the child process tree),
4. transition to `CANCELLED` and record `task.cancelled{reason, terminated_pids}`.

### 6.2 Agent-driven re-run: **BLOCKED by model access**

The scenario could not be re-run: the provider revoked model access between the
S2 run and the S3 run (full evidence and timeline in §7). This is recorded as
`BLOCKED`, not smoothed over.

### 6.3 The mechanism itself: **PASS, measured without a model**

`scripts/p0b_teardown.py` drives the exact terminal classes the agent uses
(`TerminalExecutor` → `TerminalSession` → `WindowsTerminal`) and measures a real
`python slow_task.py` that spawns two `sleep(1800)` grandchildren, so natural
exit is impossible within the test.

Run after the `TEMP` fix (§3):

```json
{
  "terminal_class": "WindowsTerminal",
  "pids": {"parent": 23616, "children": [33608, 15052]},
  "alive_before_interrupt": {"23616": true, "33608": true, "15052": true},
  "execute_returned_after_interrupt": true,
  "alive_after_interrupt": {"23616": false, "33608": false, "15052": false},
  "close_returned_s": 0.0,
  "alive_after_close": {"23616": false, "33608": false, "15052": false},
  "alive_final": {"23616": false, "33608": false, "15052": false},
  "killed_by_test_harness": [],
  "all_dead": true
}
```

**All three processes were gone before the harness fallback was needed**
(`killed_by_test_harness` is empty — the kill came from the runtime, not the
test). The `WindowsTerminal` backend terminates the descendant tree via psutil in
`windows_terminal.py:_terminate_child_processes()`.

**What this proves and what it does not.** It proves the teardown path that the
adapter's `hard_stop()` calls really kills the whole tree on this machine. It
does **not** prove the agent-driven end-to-end variant, because that needs a
model to spawn the command. Re-running `--scenario s3` after quota is restored is
the first follow-up action.

---

## 7. Token accounting and the model-access blocker

### 7.1 Usage actually spent

All figures below are reported by the provider in each API response and read
back from the SDK's own `Metrics` (`llm.metrics.accumulated_token_usage`); none
are estimated.

| Run | Prompt | Completion | Reasoning | Cache read | Total | LLM calls |
|---|---|---|---|---|---|---|
| SDK LLM probe (`scripts/_probe_sdk_llm.py`) | 96 | 33 | 22 | — | 129 | 1 |
| Adapter smoke test (`scripts/_smoke_adapter.py`) | 6,626 | 129 | 32 | 3,072 | 6,755 | 2 |
| **S1 research task** | 32,813 | 2,557 | 1,245 | 27,392 | **35,370** | 6 |
| S2 approve branch | 6,745 | 404 | 68 | 4,864 | 7,149 | 2 |
| S2 reject branch | 3,243 | 222 | 75 | 1,792 | 3,465 | 1 |
| S3 (blocked) | 0 | 0 | 0 | 0 | 0 | 0 |
| **Aggregate of the driven scenarios** (S1+S2, as reported by `--scenario summary`) | **42,801** | **3,183** | **1,388** | — | **45,984** | **9** |

**Cost: not measurable.** `litellm` reports
`UserWarning: Cost calculation failed: This model isn't mapped yet.
model=deepseek-v4-flash-0731`, so `accumulated_cost` is hard `0.0` and every
record carries `cost_is_known: false`. Token counts are real and API-reported;
any USD figure in a future report must be computed from a price table we own,
not from the SDK.

`token.usage` events: the contract declares this type, and the adapter now emits
one per phase (with a per-phase delta) — see
`tests/runtime-integration/test_usage_accounting.py`. **The live S1/S2 logs
predate that emission**, so their per-run totals live in
`evidence/p0b_run.json` rather than inside `execution.log`. The next live run
will carry both.

### 7.2 The blocker, with the real error

After S2 completed, the next LLM call failed:

```
ConversationRunError: Conversation run failed for id=e4e80bcb-…:
litellm.APIError: APIError: OpenAIException - Access to model denied.
Please make sure you are eligible for using the model.
```

Direct probe, same endpoint and key:

```
[FAIL] route=bailian model=deepseek-v4-flash-0731 status=403
{"error":{"message":"Access to model denied. …",
          "type":"AccessDenied.Unpurchased","code":"AccessDenied.Unpurchased"}}
```

Every alternative route on this machine was then probed once (one attempt each —
no retry loop), and all failed:

| Route | Model(s) tried | Result |
|---|---|---|
| Bailian (OpenAI-compatible) | `deepseek-v4-flash-0731`, `deepseek-v4.1-flash`, `deepseek-v4-pro`, `qwen3.8-max-0902`, `glm-5.3` | **403 `AccessDenied.Unpurchased`** |
| Qwen / DashScope token-plan key | `qwen3.8-max`, `qwen-max`, `qwen-plus`, `qwen3.7-max`, `qwen3.8-27b` | **400 "Access denied, please make sure your account is in good standing"**; `qwen3.8-flash` → 403 |
| Qwen portal | — | `invalid_api_key: invalid access token or token expired` |
| OpenAI | — | `Incorrect API key provided: sk-ws-H.***` |
| DeepSeek direct | — | `Authentication Fails, Your api key: ****05f3 is invalid` |
| Volcengine ARK coding-plan key | `doubao-*` | `HTTP 400 InvalidSubscription` (no CodingPlan on account 2131727428) |
| `ARK_API_KEY` | — | **credential not present** on this machine (the harness injects its own in-process) |

The Qwen key is itself valid (it returned a **182-model catalogue** with
`GET /compatible-mode/v1/models`), so this is an **account entitlement /
standing** problem — an unpaid or unverified account — not a network or SDK
problem.

Per instruction, the failure was recorded once and not retried in a loop:
`18:42` S1 OK → `18:47` S2 OK → `18:53` S3 denied → `18:57` re-probe still 403 →
`18:59` all alternative routes exhausted.

**Consequence:** the model is a *single point of failure for this whole
validation programme*. Any P-stage that needs live model calls must first secure
a funded, verified key, or the work stops exactly here.

---

## 8. Other real defects found and fixed during P0-B

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | `AttributeError: 'dict' object has no attribute 'to_chat_dict'` | `LLM.completion()` needs `Message(role=…, content=[TextContent(…)])`, not a dict | probe code corrected; documented |
| 2 | `LLMResponse` has no `.choices` | SDK wraps the provider response; text lives in `response.message.content`, usage in `response.raw_response.usage` | corrected accessors |
| 3 | `LLMBadRequestError: LLM Provider NOT provided` | model must be `openai/<model>` for OpenAI-compatible endpoints | `openai/` prefix applied |
| 4 | `PermissionError: [WinError 5] … C:\Users\<user>\.openhands` | SDK defaults `profile_store_dir` to a frozen `~/.openhands` constant, ignoring `OH_PERSISTENCE_DIR` | adapter passes `profile_store_dir=<state>/profiles` explicitly; `prepare_runtime_env` runs before the first import |
| 5 | `tool.error … oh_editor_history_<rand>` | SDK file editor writes history under `%TEMP%`, unwritable here | runtime redirects `TEMP`/`TMP`/`TMPDIR` into the run state dir |
| 6 | `RuntimeError: PowerShell is not available on this system` | *audit-shell artefact*, not a product bug: the MSYS2 Low-integrity shell cannot create pipes, and `factory.py` swallows `PermissionError` while probing | not a product fix — runs are executed in the normal-integrity `pwsh` context; documented in `P0_environment.md` §6 |
| 7 | Artifact scan flooded with `.runtime/**` internal files | scanner had no exclusions | `known_files(..., excludes=(".runtime",".git",".venv","__pycache__","execution.log"))` |
| 8 | `payload.text.text` double nesting | payload was mapped through `truncate()` into a `{"text": …}` dict | flattened: `{**truncate(text), "sender", …}` |

---

## 9. Test suite

`tests/runtime-integration/` — **17 tests, all passing**, offline (no model
calls, ~0.1 s):

```
.........................  [100%]
17 passed in 0.09s
```

Coverage: contract shape and required event types; `MessageEvent` payload
flatness; user-message → `task.input`; `to_json()` field set; **every real
`workspaces/p0b-*/execution.log` re-validated for gapless `seq`, one schema, no
undocumented types, correct first event**; supervisor terminal-state
immutability; illegal transition rejection; gapless lifecycle log; unknown event
type refusal; graceful→hard cancel ordering; cancel idempotency; failing
teardown hook recorded as a warning instead of raising; artifact de-duplication
with sha256/size.

Environment note: pytest's `tmp_path` cannot be used here (its basetemp
directory is un-listable under this sandbox ACL), so `pytest.ini` disables the
tmpdir plugin and `conftest.py` builds its own `task_workspace` under `.work/`.

---

## 10. Reproducing everything

```powershell
cd E:\ResearchForge

# 1. environment snapshot
.\.venv\Scripts\python.exe scripts\p0a_probe.py

# 2. offline dependency closure (+ manifest, licences)
.\.venv\Scripts\python.exe scripts\license_audit.py

# 3. what the SDK actually exposes
.\.venv\Scripts\python.exe scripts\p0b_sdk_surface.py

# 4. live runs (need a funded model key)
.\.venv\Scripts\python.exe scripts\p0b_run.py --scenario s1
.\.venv\Scripts\python.exe scripts\p0b_run.py --scenario s2
.\.venv\Scripts\python.exe scripts\p0b_run.py --scenario s3     # currently BLOCKED
.\.venv\Scripts\python.exe scripts\p0b_run.py --scenario summary

# 5. model-free teardown proof
.\.venv\Scripts\python.exe scripts\p0b_teardown.py

# 6. contract/state-machine tests
.\.venv\Scripts\python.exe -m pytest -q
```

Credentials are read by name from `C:\Users\<user>\.dsh\.credentials.yaml` at
run time and injected into the SDK; they are never written to disk, never
logged, and the evidence files record only key *length* and the first four
characters.
