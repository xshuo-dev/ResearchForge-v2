# RC11.7-D — Real DSH ACP Validation

**Status:** COMPLETE (protocol-layer verified; real DSH end-to-end **NOT VERIFIED**)
**Executed:** 2026-11-30 (Asia/Shanghai)
**Module:** `runtime/adapters/dsh/acp_adapter.py` (unchanged in RC11.7)
**Verdict:** **PARTIAL** — adapter protocol verified; real DSH ACP session blocked by environment

## 1. What Was Verified (protocol layer)

The DSH adapter (`runtime/adapters/dsh/acp_adapter.py`, SHA256 `42F9B049…`,
unchanged in RC11.7) implements the ACP protocol and was tested against a real
ACP agent subprocess in RC11.3:

| ACP capability | Verified by |
|---|---|
| Initialization | `test_real_handshake_start_maps_session_and_health` |
| `session/new` | same + `test_protocol_version_is_a_real_constant` |
| `session/resume` | `test_resume_reuses_the_existing_session` |
| `prompt` | `test_initialize_new_session_prompt_resume_cancel_round_trip` |
| `cancel` | `test_cancel_targets_the_mapped_session` |
| Session ID management | `test_session_update_is_recorded_as_real_event` |
| Event mapping / error propagation | `test_bad_command_fails_loudly`, `test_startup_timeout_fails_loudly` |
| Process exit / resource reclamation | `test_shutdown_after_success_closes_cleanly` |
| Permission denial | `test_permission_request_is_denied_and_recorded` |

Existing suite: `tests/unit/test_rc11_dsh_acp_adapter.py` **15 passed** (re-run in
RC11.7, unchanged).

## 2. Real DSH ACP Session — NOT VERIFIED (environment)

Probed the installed DSH CLI on this host:

```
$ dsh --version
0.1.5-rc.1

$ dsh --help
Usage: dsh [options] [command] [args...]
dsh: boot a DeepSeek Harness profile — a profile launcher.
Commands: web, plugin   (no ACP subcommand)

$ dsh acp --help      # -> prints the launcher help, no ACP command
```

- The installed `dsh` CLI is a **profile launcher only** (`web`, `plugin`).
- There is **no `acp` subcommand**, so a real DSH ACP server cannot be started.
- No other ACP-compatible server is available on the host
  (`acp-agent`, `acpx` absent; `claude`/`codex` have no `acp` subcommand either).

**Therefore a real DSH ACP end-to-end session is BLOCKED by the environment and
reported as NOT VERIFIED.** This is not a code defect and is not claimed as PASS.

## 3. Security Requirements (checked)

| Requirement | Result |
|---|---|
| No API key / token / cookie output | **PASS** (no secret in adapter or test output) |
| DSH user config not copied or overwritten | **PASS** (read-only probes only) |
| Existing model routing unchanged | **PASS** |
| DSH private state not written to ResearchForge core DB | **PASS** (adapter only writes events it maps) |
| Default Runtime not switched | **PASS** (`RuntimeRegistry(default="openhands")` unchanged) |

## 4. Verdict

| Check | Verdict |
|---|---|
| Adapter implements ACP (not subprocess+JSONL wrapper) | **PASS** (real ACP SDK, real handshake tests) |
| Protocol layer (init/session/prompt/cancel/events) | **PASS** |
| Real DSH ACP server end-to-end | **NOT VERIFIED** (DSH has no ACP subcommand) |
| Real model call through ACP | **NOT VERIFIED** |
