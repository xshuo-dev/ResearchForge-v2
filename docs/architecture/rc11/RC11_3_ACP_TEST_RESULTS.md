# RC11.3 — ACP Test Results

**Status:** PARTIAL
**Test file:** `tests/unit/test_rc11_dsh_acp_adapter.py`
**Runner:** `.venv\Scripts\python.exe -m pytest` (Python 3.12.14)
**Date:** 2026-11-29

## 1. Summary

| Scope | Result |
| --- | --- |
| A — Real ACP protocol unit (SDK over in-memory transport) | **PASS** (2/2) |
| B — Adapter contract over a real ACP subprocess | **PASS** (13/13) |
| C — Real DSH ACP session | **NOT VERIFIED** (no ACP command in `dsh`) |

**Total: 15 passed, 0 failed.**

## 2. Test command and raw result

```
> .venv\Scripts\python.exe -m pytest tests\unit\test_rc11_dsh_acp_adapter.py -p no:cacheprovider -v
...
tests/unit/test_rc11_dsh_acp_adapter.py::TestRealAcpProtocol::test_initialize_new_session_prompt_resume_cancel_round_trip PASSED [  6%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestRealAcpProtocol::test_protocol_version_is_a_real_constant PASSED [ 13%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_runtime_type_is_dsh_acp PASSED [ 20%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_implements_agent_runtime_contract PASSED [ 26%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_real_handshake_start_maps_session_and_health PASSED [ 33%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_cancel_targets_the_mapped_session PASSED [ 40%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_resume_reuses_the_existing_session PASSED [ 46%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_resume_without_session_is_refused PASSED [ 53%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_checkpoint_without_session_is_unavailable PASSED [ 60%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_session_update_is_recorded_as_real_event PASSED [ 66%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_permission_request_is_denied_and_recorded PASSED [ 73%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_approve_is_not_available_to_the_adapter PASSED [ 80%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_bad_command_fails_loudly PASSED [ 86%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_startup_timeout_fails_loudly PASSED [ 93%]
tests/unit/test_rc11_dsh_acp_adapter.py::TestDshAcpAdapterContract::test_shutdown_after_success_closes_cleanly PASSED [100%]
======================= 15 passed, 3 warnings in 52.26s =======================
```

The 3 warnings are `ResourceWarning`/`PytestUnraisableExceptionWarning` noise
emitted by the asyncio proactor pipe transport during interpreter teardown after
the ACP subprocess is closed. They are not test failures and are not hidden.

## 3. What each test proves

### A — Real ACP protocol (SDK, no ResearchForge code)

- `test_initialize_new_session_prompt_resume_cancel_round_trip` — builds a real
  `ClientSideConnection` + `AgentSideConnection` over
  `acp._transport.memory_transport_pair()`, performs the real `initialize`,
  `new_session`, `prompt`, `resume_session` and `cancel`, and asserts the agent
  actually received the protocol fields and streamed a real `session_update`
  back. This proves the **wire protocol itself** works with the installed SDK.
- `test_protocol_version_is_a_real_constant` — `acp.PROTOCOL_VERSION` is a real
  positive int, not a placeholder.

### B — Adapter contract (real ACP agent subprocess)

These tests spawn a **real ACP agent subprocess** via
`acp.spawn_agent_process(sys.executable, <fake_agent.py>)`. The fake agent is a
genuine ACP server (`acp.run_agent(...)`) that answers the real protocol. No
mock/static JSON is used and no model provider is called.

- `test_runtime_type_is_dsh_acp` / `test_implements_agent_runtime_contract` —
  adapter identity and Protocol conformance.
- `test_real_handshake_start_maps_session_and_health` — real handshake; the ACP
  session id is mapped to the run, `status`/`health`/`checkpoint` report the
  live session.
- `test_cancel_targets_the_mapped_session` — `cancel` resolves the run to its
  ACP session and returns `cancelling`.
- `test_resume_reuses_the_existing_session` — `resume` reuses the same ACP
  session id.
- `test_resume_without_session_is_refused` — `RuntimeError_` when no session
  exists; no fabricated session id.
- `test_checkpoint_without_session_is_unavailable` — checkpoint reports
  `available: False` with an explicit reason.
- `test_session_update_is_recorded_as_real_event` — a real `AgentMessageChunk`
  update is captured as a `RuntimeEvent`.
- `test_permission_request_is_denied_and_recorded` — the request is recorded and
  `request_permission` returns a real `DeniedOutcome(outcome="cancelled")`.
- `test_approve_is_not_available_to_the_adapter` — `approve()` raises; ResearchForge
  owns approvals.
- `test_bad_command_fails_loudly` — a non-existent command raises
  `RuntimeError_`, not a silent success.
- `test_startup_timeout_fails_loudly` — a command that never speaks ACP causes a
  startup timeout and a loud `RuntimeError_`.
- `test_shutdown_after_success_closes_cleanly` — after shutdown the connection is
  cleared and `health().available` is `False`.

## 4. Real ACP subprocess evidence

A direct probe of the real ACP subprocess path (before packaging into tests)
produced:

```
session: sess-123
prompt stop: end_turn
updates: 1
update text: content=TextContentBlock(annotations=None, text='real text from agent', ...)
```

This confirms `initialize` → `new_session` → `prompt` with a real
`session_update` streaming back over the wire.

## 5. C — Real DSH binary: NOT VERIFIED

Command evidence:

```
> dsh --version
0.1.5-rc.1

> dsh --help
Usage: dsh [options] [command] [args...]

dsh: boot a DeepSeek Harness profile — an ordered stack of plugin-bundle patch
    layers under your own overrides.

Commands:
  web [options] [args...]        boot the web profile (alias of --profile web)
  plugin [options] [args...]     manage a profile's plugins by forwarding the
                                 remaining arguments to pnpm
```

`dsh` is a **profile launcher** (`web` / `plugin`, plus `--profile web/tui/headless`).
There is **no standalone ACP command**. Therefore a real DSH ACP session could not
be opened and is marked **NOT VERIFIED**. This is not claimed as a pass.

## 6. Regression

```
> .venv\Scripts\python.exe -m pytest tests\unit\test_rc11_runtime_adapter.py -p no:cacheprovider -q
....................                                                     [100%]
20 passed in 3.02s
```

RC11.2 runtime-adapter tests still pass; the new adapter does not disturb the
production runtime integration.

## 7. Acceptance matrix

| Item | Status | Evidence |
| --- | --- | --- |
| Adapter is a real ACP client over stdio | PASS | SDK methods + subprocess probe |
| Real ACP protocol round-trip | PASS | Group A, 2/2 |
| Adapter contract over real ACP subprocess | PASS | Group B, 13/13 |
| Permission denial / approval ownership | PASS | `test_permission_request_is_denied_and_recorded`, `test_approve_is_not_available_to_the_adapter` |
| Failure paths (bad command, timeout) | PASS | `test_bad_command_fails_loudly`, `test_startup_timeout_fails_loudly` |
| Clean shutdown clears state | PASS | `test_shutdown_after_success_closes_cleanly` |
| Real DSH ACP session | **NOT VERIFIED** | `dsh` has no ACP command |
| RC11.2 regression | PASS | 20/20 |

## 8. Blocking item for full RC11.3 PASS

A real ACP-speaking DSH binary (or an explicit DSH ACP entry point) must be
available before the "real DSH ACP session" acceptance item can move from
NOT VERIFIED to PASS. Until then, RC11.3 is **PARTIAL**.
