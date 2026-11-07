# P2 — MCP hub, grants and credential handling

Scope of this note: P2-08, P2-09, P2-10, P2-11, P2-13, P2-14. Decision record:
[`docs/adr/0005-mcp-transport-and-grants.md`](../adr/0005-mcp-transport-and-grants.md).

## What was built

| Module | Role |
|---|---|
| `runtime/mcp/protocol.py` | JSON-RPC over a real stdio pipe: spawn, `initialize`, `tools/list`, `tools/call`, timeouts, stderr capture with redaction, `diagnostics()` |
| `runtime/mcp/servers/files_report.py` | A real MCP server (`list_files`, `read_text`, `sha256_file`) rooted at `--root`; refuses paths outside the root |
| `runtime/mcp/manager.py` | Specs, live sessions, per-tool grants bound to a schema hash, drift, SSRF gate, call accounting |
| `runtime/security/secrets.py` | DPAPI-encrypted secret store, redaction helpers, safe descriptors |
| `runtime/sidecar/server.py` | `/v1/mcp`, `/v1/mcp/servers`, `/v1/mcp/<id>/{start,stop,status,drift,approve,call}` |

The store gained schema version 4 (`extensions` table) so MCP servers, skills and plugins
share one ledger while keeping three separate kind rows.

## Verified behaviour (real processes, real pipes)

`tests/integration/test_mcp_lifecycle.py` — 6 tests, each starting a genuine sidecar and a
genuine stdio MCP server:

1. `initialize` handshake returns `serverInfo.name = "researchforge-files-report"` and a
   non-empty `protocolVersion`; `tools/list` returns exactly `list_files`, `read_text`,
   `sha256_file`; the child pid is reported.
2. An unapproved tool call is refused with `403 tool 'read_text' has not been approved on
   mcp.files`.
3. After approval, `read_text` returns the real file contents (`"# notes\n"`) and
   `list_files` returns the real directory entries.
4. `read_text` with `../../Windows/win.ini` answers `isError: true` and
   `ValueError: refusing path '../../Windows/win.ini'` — the server root holds.
5. Drift: after the stored hash is altered, `drift.changed` reports one tool with both
   hashes, and the next call is refused with a schema message.
6. Unknown server ids and non-`stdio` transports are refused.

`tests/security/test_mcp_grants.py` — 26 cases: the SSRF list (http, loopback, RFC1918,
link-local, metadata hostnames, `[::1]`, userinfo in URL, empty host), server-id shapes,
argv/env validation, and the guarantee that `to_config()` prints env *names* but never
values.

`tests/unit/test_secrets.py` — 12 cases: DPAPI round trip, ciphertext does not contain the
plaintext, secret survives a reopen, short secrets refused, `describe_blob` never reveals a
value, redaction of text/JSON/nested payloads, audit rows record actions but not values.

## Honest limits

- **No HTTP transport, no OAuth.** `transport` must be `stdio`; the refusal is tested. The
  SSRF gate is therefore implemented and tested but not exercised against a live remote
  server. P2-12 stays **TODO/BLOCKED** until an OAuth provider can be verified for real.
- **No automatic restart.** A crashed server stays down until the operator restarts it.
- **Grant granularity is per tool and per schema**, so a schema change forces re-approval.
- **Directory-scoped server root ≠ OS sandbox.** `files_report` refuses escape by argument
  inspection; a malicious server binary is still a local process with the user's rights.
  That is why third-party binaries stay default-denied (P2-19).

## Commands

```
.venv\Scripts\python.exe -m pytest tests/integration/test_mcp_lifecycle.py -q   -> 6 passed
.venv\Scripts\python.exe -m pytest tests/security/test_mcp_grants.py -q         -> 26 passed
.venv\Scripts\python.exe -m pytest tests/unit/test_secrets.py -q                -> 12 passed
.venv\Scripts\python.exe -m pytest -q                                           -> 190 passed, 5 skipped
```
