# ADR 0005 — MCP: stdio first, grants bound to a schema hash

Status: accepted (P2-08, P2-09, P2-10, P2-11, P2-13, P2-14)

## Context

The harness has to host third-party MCP servers without turning them into a way to run
arbitrary code on the operator's machine. Three questions had to be answered before code:

1. Which transport, and which protocol version, do we commit to?
2. What exactly does "the operator approved this tool" mean, given that a server can change
   its tool schemas on any restart?
3. Where do credentials live, and what stops them leaking into logs, events and audits?

## Decision

**Transport.** This build speaks MCP over **stdio only**, pinned to protocol version
`2025-06-18` (the value is a single constant, `runtime/mcp/protocol.py:PROTOCOL_VERSION`, and
the server's returned version is recorded in `handshake.protocolVersion`). The Streamable
HTTP transport is *not* enabled: `ServerSpec.from_config` refuses any `transport` other than
`stdio` with `transport 'http' is not enabled in this build`. That refusal is a product
decision, not a missing feature — an HTTP transport widens the attack surface (SSRF, token
leakage, session fixation) and needs an OAuth provider we cannot verify offline.

**Grants.** An approval is stored as `{tool: schemaHash}` on the server spec
(`settings` row `mcp.server.<id>`), where `schemaHash` is the SHA-256 of the canonicalised
tool schema. `McpManager.call` **re-reads the spec from the store on every call** (not from
memory) and refuses when the current schema hash differs from the approved one. A server
that quietly adds a parameter therefore loses its approval instead of silently inheriting
it. `McpManager.drift` reports the same comparison as `changed` / `newTools` /
`removedTools`.

**Tool errors are results, not exceptions.** A tool that refuses its input (for example a
path outside its root) answers with `isError: true`; only timeouts and malformed frames
raise `McpError`. Callers can tell "the server broke" from "the tool said no", and the UI
can show the tool's own message.

**Credentials.** Secrets live in a DPAPI blob (`CryptProtectData`, current-user scope) under
`secret.<server>.<name>` and are never returned in clear text by any listing API:
`describe_blob` returns only `valid`/`bytes`/`sha256_prefix`, and every log, event and audit
payload that could contain a value goes through `SecretStore.redact` /
`redact_environment` / `dumps_redacted`. Values shorter than `MIN_SECRET_LENGTH` are not
redacted, because redacting a two-character string would mangle ordinary text.

**Outbound URLs.** `check_outbound_url` refuses non-HTTPS schemes, URLs carrying userinfo,
loopback/private/link-local ranges, `169.254.169.254` and cloud metadata hostnames, and
resolves hostnames before checking the resulting addresses. It is unused while the HTTP
transport is off; it exists and is tested so that enabling HTTP later cannot forget it.

## Consequences

- A server can be started, listed, approved, called and stopped entirely through the
  sidecar HTTP API (`/v1/mcp/...`), which is what the desktop UI drives.
- Approvals are per tool *and* per schema. Operators will be asked to re-approve whenever a
  server changes a schema; that is deliberate friction.
- No OAuth, no remote MCP servers, no `mcp.remote` specs in this build. The
  `transport != stdio` refusal is covered by a test, so enabling HTTP is a visible diff.
- The stdio child receives `PYTHONPATH=<repo root>` plus the spec's own env, and its stderr
  is drained into `<state>/logs/<server>.log` with secret redaction applied.
- A crashed server is not restarted automatically: the manager reports `running: false` and
  the operator restarts it. Silent restarts would hide a loop of failing servers.

## Rejected alternatives

1. **Enable HTTP immediately, verify later.** Rejected: an unverifiable transport is exactly
   the kind of "looks done" claim the v6 plan forbids.
2. **Approve servers, not tools.** Rejected: a server with ten tools would grant all ten on
   the strength of one click, and schema drift would be invisible.
3. **Store the approval hash in memory only.** Rejected: approvals must survive restarts, and
   the store is the only place that survives a restart.
4. **Redact by regex on known key names only.** Rejected: values also appear inside tool
   output and file contents, where no key name is present.
5. **Restart a crashed server silently.** Rejected: it turns a broken server into an
   invisible retry loop and hides crashes from the operator.
