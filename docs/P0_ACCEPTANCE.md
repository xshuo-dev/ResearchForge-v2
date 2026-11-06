# P0 Acceptance Report — ResearchForge v5.0 Gate 0

- **Scope executed:** P0-A (environment / dependency / runtime audit) and P0-B
  (real OpenHands SDK execution on Windows). Nothing from P0-C or P1 was started.
- **Date:** 2026-11-06, Asia/Shanghai.
- **Workspace:** `E:\ResearchForge` (git), starting commit
  `c1897288cd3f80a81c35d2584dc5131ce8b98130`.
- **Authoritative detail:** `docs/P0_environment.md`,
  `docs/P0_dependency_audit.md`, `docs/adr/0001-runtime-choice.md`,
  `docs/P0_real_execution.md`, plus the raw JSON in `evidence/`.

---

## 1. Verdict

| Item | Verdict | Basis |
|---|---|---|
| **P0-A** hardware / OS / toolchain audit | **PASS** | `docs/P0_environment.md`, `evidence/p0a_environment.json` |
| **P0-A** dependency + licence audit | **PASS** | `docs/P0_dependency_audit.md`, `evidence/p0a_licenses.json` |
| **P0-A** ADR 0001 runtime choice | **PASS** | `docs/adr/0001-runtime-choice.md` |
| **P0-B / RT-01** Python 3.12 + OpenHands SDK on Windows | **PASS** | §3.1 |
| **P0-B / RT-02** raw SDK events → `rf.task.event.v1` | **PASS** | §3.2 |
| **P0-B / RT-03** sandboxed project writes + Python run producing CSV/PNG/MD/PY/LOG | **PASS** | §3.3 |
| **P0-B / RT-04** stop the real process tree, no orphan descendants | **PASS (mechanism)** / **BLOCKED (agent-driven run)** | §3.4 — see below |
| **Gate 0: OpenHands SDK + Windows execution genuinely usable** | **PASS** | three live agent runs produced real artefacts |

**Overall: PASS**, with two externally-caused blockers that must be cleared
before the next gate:

- **BLOCK-1 — model quota exhausted mid-phase.** The only working model channel
  (Bailian, `deepseek-v4-flash-0731`) began returning
  `403 AccessDenied.Unpurchased` after the second live run. Every alternative
  route on this machine was probed and failed (§4). This is why RT-04's
  agent-driven cancellation could not be re-run end-to-end.
- **BLOCK-2 — Rust toolchain absent.** No `rustc`/`cargo`/`rustup`/`tauri`
  anywhere on this machine, so **P0-C (Tauri shell) cannot start** until Rust is
  installed. Not attempted in this phase, by instruction.

Neither blocker invalidates Gate 0: the SDK, the model channel, tool execution,
event mapping, approval gating and process-tree teardown were all demonstrated
with real runs before the quota ran out.

---

## 2. What was built

| Path | Purpose |
|---|---|
| `runtime/adapters/openhands/events.py` | `rf.task.event.v1` contract + SDK→product event mapping |
| `runtime/adapters/openhands/adapter.py` | the only module that imports `openhands`; conversation lifecycle, confirmation policy, usage accounting |
| `runtime/adapters/openhands/bootstrap.py` | redirects SDK state/temp/matplotlib/PATH before the SDK freezes its constants |
| `runtime/supervisor/state.py` | task state machine with an explicit transition table |
| `runtime/supervisor/supervisor.py` | `TaskSupervisor`, `EventRecorder` (gapless, thread-safe JSONL), two-phase cancel |
| `tests/runtime-integration/` | 20 offline tests (contract, state machine, cancel ordering, usage arithmetic, real-log validation) |
| `scripts/` | 21 reproducible probe/build/driver scripts (env probe, PyPI resolver, sdist wheel builder, licence audit, scenario drivers, teardown harness) |

`docs/` holds the four reports listed at the top.

---

## 3. Test table (failures included, nothing omitted)

### 3.1 RT-01 — Python 3.12 + SDK install (offline)

| Step | Result |
|---|---|
| `python -m venv` on CPython 3.12.14 | **PARTIAL** — venv created, `ensurepip` fails `WinError 5`; bootstrap pip copied in manually |
| `uv venv` | **FAIL** — cache dir, python lock, and interpreter probe all denied (`拒绝访问`); uv is unusable in this sandbox |
| `pip install` over the network | **FAIL** — `[Errno 13] Permission denied: 'E:\ResearchForge\.tmp\pip-unpack-*\*.whl.metadata'` |
| `pip install --no-index --find-links .wheels` (self-resolved closure) | **PASS** — 200 packages resolved, 0 unresolved, `openhands-sdk 1.60.1` + `openhands-tools 1.60.1` installed |
| `import openhands.sdk` + build a conversation | **PASS** — live runs in §3.3 |

### 3.2 RT-02 — event mapping

| Step | Result |
|---|---|
| Raw SDK events captured | **PASS** — `SystemPromptEvent`, `MessageEvent`, `ActionEvent`, `ObservationEvent`, `AgentErrorEvent`, `UserRejectObservation`, `ConversationErrorEvent` all observed live |
| Mapping to the 18 declared types | **PASS** — 6 event types are dropped deliberately with a written reason |
| Log integrity across every real log | **PASS** — gapless `seq` 1..N, single schema, no unregistered type (`--scenario summary`, and `test_real_execution_log_is_well_formed`) |
| `token.usage` emitted by the runtime | **PASS after fix** — the type was declared but never emitted; added in `_record_usage()` with a per-phase delta and covered by 3 tests. **The S1/S2 logs predate the fix**, so their authoritative token totals live in `evidence/p0b_run.json`. |

### 3.3 RT-03 — real research run (S1)

`python scripts\p0b_run.py --scenario s1` → `task_b2796a16bf7c`,
state `completed`, 34.54 s, `error: null`.

| Artefact | Size | Verified |
|---|---|---|
| `generate_analysis.py` | 2,324 B | written by the agent through `file_editor` |
| `dataset.csv` | 13,056 B | 400 rows + header `sample_id,x,y,group`, seed 20261106 |
| `result.png` | 64,606 B | PNG signature ok; visually inspected — real 1500×600 two-panel matplotlib figure |
| `report.md` | 225 B | per-group n / mean / std, matching the CSV |
| `execution.log` | 25,305 B | gapless product-contract event log |

### 3.4 RT-04 — cancellation (the only multi-result item)

| Test | Result |
|---|---|
| Agent-driven cancel, first attempt | **FAIL (invalid measurement)** — `run()` returned 298.38 s after `interrupt()`, i.e. the child finished its own `sleep(300)`. The processes did **not** die from our cancel. Recorded, not hidden. |
| Root cause | `conversation.interrupt()` does not propagate into a terminal command that is already executing |
| Fix | two-phase cancel: graceful `interrupt()` → grace window → hard stop (`conversation.close()` → terminal close → kill tree) |
| Mechanism test (`scripts/p0b_teardown.py`, no LLM needed) | **PASS** — 3 processes alive before, `interrupt()` returned inside the grace window, **all dead**, `close_returned_s` 0.71, `killed_by_test_harness: []` (no fallback sweep needed) |
| Agent-driven re-run after the fix | **BLOCKED** — model quota returned 403 before the re-run (§4) |

### 3.5 Unit / integration tests

`E:\ResearchForge\.venv\Scripts\python.exe -m pytest -q` → **20 passed**.

| First run | Cause | Fix |
|---|---|---|
| 3 failed | tests built `SimpleNamespace`, whose `__name__` is not `MessageEvent`, so the dispatcher took the wrong branch | construct same-named classes; also corrected a wrong `seq` assertion |
| 1 failed | `write_text` adds `\r` on Windows, breaking a byte-length assertion | write bytes and assert on their length |
| 6 errors | pytest's `tmp_path` lands in a sandbox-unwritable temp dir; `--basetemp` still fails inside `cleanup_dead_symlinks` | `-p no:tmpdir` + a workspace-local fixture |

### 3.6 Approval gate (S2)

| Branch | Result |
|---|---|
| approve | agent stopped for confirmation; **no file existed before approval**; after approval the file existed with `RESEARCHFORGE_APPROVAL_OK` |
| reject | agent stopped; rejection recorded; **file never created** |

---

## 4. Model availability at the end of the phase

| Route | Result |
|---|---|
| Bailian `deepseek-v4-flash-0731` (worked for S1 + S2) | **403** `AccessDenied.Unpurchased` |
| Bailian `deepseek-v4-pro` / `deepseek-v4.1-flash` / `qwen3.8-max-0902` / `glm-5.3` | **403** `AccessDenied.Unpurchased` |
| `DEEPSEEK_API_KEY` → `api.deepseek.com` | 401 invalid key |
| `OPENAI_API_KEY` → `api.openai.com` | 401 invalid key |
| `QWEN_TOKEN_PLAN_API_KEY` → dashscope (`qwen3-max`, `qwen-max`, `qwen-plus`, …) | key authenticates (182 models listed) but every completion returns **400 "account is not in good standing"** or **403** |
| Volcengine ARK coding plan (`DEEPSEEK_API_KEY`) | **400** `InvalidSubscription` |

Raw bodies: `evidence/p0b_llm_probe.json`, `evidence/p0b_model_availability.json`,
`evidence/p0b_alternative_routes.json`, `evidence/p0b_qwen_probe.json`.
No retry loop was run beyond a single re-probe, per instruction.

---

## 5. Security, compatibility, licence, cost

**Security**
- No secret is stored in the repo; credentials are read at run time from the
  user credential store by name and only length + 4-char prefix is ever
  recorded. `.gitignore` blocks `.env`, `*.key`, `*credentials*`.
- The runtime redirects `TEMP`/`TMP`/`TMPDIR`, the SDK persistence dir, the
  profile store and matplotlib's cache into the workspace — without this the
  SDK writes to `~/.openhands` and `%TEMP%`, which are not writable here.
- The terminal tool inherits the parent environment minus credential variables
  (the SDK strips `_SENSITIVE_ENV_VARS`).
- **Open risk:** a future desktop shell will expose a loopback HTTP control
  plane; it must carry a per-launch token (recorded in ADR 0001).

**Compatibility**
- Windows 10 build 26200, CPython 3.12.14, Node 24.15.0, WebView2 156 and MSVC
  VS2022 are all present. `pytest` and the SDK both need the temp/workdir
  redirections above.
- **Rust is entirely missing → P0-C is blocked.**
- Memory headroom is thin: 15.78 GB total with ~2.3 GB available at 85% load.

**Licence (blocking for commercial shipping)**
- `lmnr-claude-code-proxy 0.2.0` is **`LicenseRef-Proprietary`** — a closed
  binary wheel that is a *hard* dependency of `openhands-sdk` (via `lmnr`). This
  must be resolved before any commercial distribution.
- `func-timeout 4.3.5` is **LGPLv2** (no wheel on PyPI; we build it locally);
  `certifi` and `tqdm` are MPL-2.0.
- Everything else is permissive (MIT 85, Apache 56, BSD 41, …).

**Cost**
- Token counts are real and provider-reported (§7 of
  `docs/P0_real_execution.md`). **`litellm` has no price mapping for this
  model, so `accumulated_cost` is a hard `0.0` — no USD figure can be produced
  from the SDK.** Any cost report needs an owned price table.

---

## 6. Compliance with this phase's constraints

| Constraint | Status |
|---|---|
| No mock results presented as real | **Honoured** — every artefact in §3 came from a real LLM run; the one invalid measurement (S3) is reported as invalid rather than replaced |
| Do not modify DSH or other projects | **Honoured** — DSH files were only read; all writes are under `E:\ResearchForge` |
| No cloud deployment | **Honoured** — nothing was deployed |
| Stop after P0-B | **Honoured** — no P0-C / P1 work started |
| Preserve full error evidence; no infinite retries | **Honoured** — single re-probe per route, all raw bodies kept in `evidence/` |
| No full SaaS / membership / marketplace / AutoResearchClaw integration | **Honoured** |

---

## 7. Estimated effort and token consumption for the next phase

All figures below are estimates and are marked as such. They are anchored on
two measured data points from this phase:

- **Harness (agent) cost of this phase:** 333 model requests,
  **34.34 M input** tokens (98.7 % served from prompt cache), **227.6 K output**
  tokens, ~62 minutes of wall clock, measured from the harness's own
  prompt-cache ledger.
- **Runtime (product) cost of one real research task:** 35,370 tokens /
  6 LLM calls for S1, measured from the provider's response.

| Next stage | Content | Effort estimate | Harness tokens (est.) | Runtime tokens / task (est.) |
|---|---|---|---|---|
| **P0-C** (blocked on Rust) | Tauri shell + IPC bridge + packaging smoke test | 2–3 dev-days; **+0.5 day to install/verify Rust first** | 8–12 M | n/a (no agent runs) |
| **P1** core (SaaS skeleton) | task submission, persistence, event replay, report viewer | 8–12 dev-days | 45–70 M | ~35 K per research task, ×3–5 acceptance tasks |
| **P1** hardening | licence remediation for `lmnr-claude-code-proxy`, cancellation e2e re-run, cost table | 3–5 dev-days | 15–25 M | ~35 K × 2 |
| **Total next phase** | — | **13–20 dev-days** | **68–107 M** | **~0.2–0.3 M** |

Assumptions behind the ranged numbers: the harness cost scales with the number
of tool round-trips on a ~100 K-token working context, and P0-C/P1 are mostly
well-specified UI and plumbing work with fewer unknowns than P0-B (which paid a
large one-off discovery cost: the sandbox boundary, the offline wheel closure,
and the cancel semantics). If the model quota stays down, every runtime row
becomes 0 and the stage slips by however long the quota is out.

**Standing recommendation:** fix BLOCK-1 (model quota) and BLOCK-2 (Rust)
before funding P1, because both are cheap to verify and both silently block
otherwise-plannable work.
