# RC11.3 — DSH ACP Adapter

**Status:** PARTIAL (adapter implemented + real ACP protocol verified; real DSH ACP session **NOT VERIFIED**)
**Module:** `runtime/adapters/dsh/acp_adapter.py`
**Tests:** `tests/unit/test_rc11_dsh_acp_adapter.py` (15 passed)
**Date:** 2026-11-29

## 1. Objective

Provide a genuine ACP (Agent Client Protocol) runtime adapter so that DSH can
be driven as a pluggable execution backend through the unified `AgentRuntime`
contract created in RC11.2. The adapter must be a **real ACP client**, not a
wrapper that relabels the headless JSONL subprocess path as "ACP".

## 2. What the adapter is

`DshAcpAgentRuntime` (`runtime_type = "dsh-acp"`) implements the RC11.2
`AgentRuntime` Protocol:

- `start`, `resume`, `cancel`, `status`, `events`, `checkpoint`, `health`,
  `approve`, `deny`, `shutdown`.

It opens a real ACP connection over **stdio** using the installed
`agent-client-protocol` SDK (`acp`, version `0.12.1`) via
`acp.spawn_agent_process`. The real handshake is performed with the SDK's own
methods:

- `conn.initialize(acp.PROTOCOL_VERSION, ClientCapabilities(), Implementation(...))`
- `conn.new_session(cwd=...)`
- `conn.prompt(session_id, [text_block(...)])`
- `conn.cancel(session_id)`
- `conn.resume_session(session_id, cwd=...)`
- `conn.close()`

No protocol field is invented; every field comes from the installed SDK.

## 3. Ownership boundaries

- **ResearchForge owns** task/run/event state and approval decisions.
- **The adapter maps** an ACP `session_id` onto a ResearchForge `run_id` via
  the `_sessions` table, and exposes it in `TaskHandle.runtime_session_id`.
- **A DSH session id never becomes a ResearchForge task id.**
- **Permissions:** `_RfClient.request_permission` always returns
  `DeniedOutcome(outcome="cancelled")`. The adapter records the request as an
  event but never lets the agent act on its own authority; `approve()` raises
  `RuntimeError_` because approval belongs to ResearchForge.

## 4. Lifecycle

The ACP connection is **long-lived**: `_aconnect()` keeps the transport open so
`prompt`, `cancel` and `resumeSession` reuse the same connection.

- A dedicated daemon thread runs an asyncio event loop (`_run_loop`).
- `start()` schedules `_aconnect_supervised()` on that loop without blocking.
- `_wait_connected()` blocks the caller until the real `new_session` returns a
  session id, fails with a recorded startup error, or times out.
- `shutdown()` signals the close event, waits for the connection coroutine so
  `spawn_agent_process` cleanup and the ACP `close()` complete, then stops the
  loop and clears the connection reference.

## 5. Real findings recorded during development

The SDK surface was verified against the installed package, not assumed. Three
genuine defects were found and fixed in the adapter:

1. **`RequestPermissionOutcome` does not exist.** The correct type is
   `acp.schema.DeniedOutcome`, and it requires the literal field
   `outcome="cancelled"`.
2. **`_RfClient` callback signatures did not match the `acp.Client` Protocol.**
   `session_update` and `request_permission` are `async` and take
   `(session_id, update)` / `(session_id, tool_call, options)`. The protocol is
   structural, so a mismatch is a silent protocol-level failure, not a loud
   import error.
3. **Self-deadlock.** `status()`/`cancel()`/`events()` acquired a non-reentrant
   lock and then re-entered it in `_run_to_session`. The lock is now an
   `RLock`. This was a real hang, reproduced under pytest and diagnosed with a
   faulthandler traceback.

Additionally, `resumeSession` is part of the **unstable** protocol: the
connection is opened with `use_unstable_protocol=True` and without it the SDK
raises `Method not found`. This is documented rather than hidden.

## 6. Real DSH binary: NOT VERIFIED

The installed `dsh` CLI (`0.1.5-rc.1`) is a **profile launcher only**:

```
dsh [options] [command] [args...]
Commands:
  web      boot the web profile
  plugin   manage a profile's plugins
```

It accepts `--profile web/tui/headless` and `--patch`, and forwards trailing
arguments to the booted profile's app. **There is no standalone ACP command.**

Therefore a **real DSH ACP session could not be opened** and is reported as
**NOT VERIFIED**. The adapter is verified against a real ACP agent subprocess
(a genuine ACP server speaking the real protocol), not against DSH itself.
This gap is not papered over: it is tracked below and in the test results doc.

## 7. Modified / added files

| File | Change |
| --- | --- |
| `runtime/adapters/dsh/acp_adapter.py` | **New.** Real ACP adapter. |
| `tests/unit/test_rc11_dsh_acp_adapter.py` | **New.** 15 protocol + contract tests. |
| `docs/architecture/rc11/RC11_3_DSH_ACP_ADAPTER.md` | **New.** This doc. |
| `docs/architecture/rc11/RC11_3_ACP_TEST_RESULTS.md` | **New.** Test evidence. |

## 8. Dependencies

| Dependency | Version | Role |
| --- | --- | --- |
| `agent-client-protocol` (`acp`) | 0.12.1 | Real ACP SDK, already in `.venv`. |

No new dependency was installed.

## 9. Risks / open items

- **DSH ACP binary unavailable:** real DSH ACP execution is NOT VERIFIED. A real
  ACP server must be provided before claiming end-to-end DSH ACP execution.
- **OCR / handoff note:** the adapter does not spawn DSH's own agent loop; it
  speaks ACP to whatever agent binary is configured via `_DshConfig.command`.
- **`resumeSession` is unstable-protocol** in the installed SDK.
