# ADR 0006 — Streamable HTTP MCP transport with OAuth client credentials

- Status: accepted (P2-12), supersedes the "stdio only" half of ADR 0005
- Date: 2026-11-07
- Task: P2-12 (`MCP adapter`: 选型并锁定协议与版本, HTTP/OAuth), unlocks P2-13 and P2-20

## Context

ADR 0005 shipped the MCP hub with a single transport (`stdio`) because the HTTP transport needs
three things that did not exist yet: an SSRF gate (`runtime/mcp/outbound.py`, P2-13), a place to
keep client secrets off disk in clear (`runtime/security/secrets.py`, P2-14), and a way to prove
the OAuth handshake without pointing the product at a third-party account we are not authorised
to use. All three now exist, and P2-13/P2-20 are gated on P2-12 on the task board.

## Decision

1. **Two transports, one protocol version.** `stdio` and `http`, both pinned to MCP
   `2025-06-18`. `ALLOWED_TRANSPORTS = {"stdio", "http"}`; anything else is refused with
   `transport '<x>' is not enabled in this build`.
2. **JSON-RPC over POST with `Mcp-Session-Id`.** `runtime/mcp/http_transport.py::HttpSession`
   performs `initialize` → `notifications/initialized` → `tools/list`, echoes the session id the
   server returns, and parses a `data:` line when the server answers as an event stream.
3. **OAuth 2.0 client credentials, scope-minimal.** The spec declares the scopes it needs;
   `OAuthClient.token()` asks for exactly those, verifies the granted `scope` contains each one,
   caches the token in memory only, subtracts 30 s from `expires_in`, and forgets the token on a
   401 so the next attempt re-authorises. No refresh-token dance: servers use client credentials.
4. **Secrets are names, not values.** `ServerSpec.to_config()` serialises `oauth.secretName`
   only. The value lives in the DPAPI store (`SecretStore.put(server_id, name, value)`), reached
   through `POST /v1/mcp/<id>/secret`, whose response returns the *names* on record.
5. **Loopback needs an explicit opt-in.** `validate_http_url(url, allow_loopback=...)` allows
   plain `http` only for loopback, and only when the spec says `allowLoopback: true`. Public URLs
   go through `check_outbound_url` (https only, no userinfo, no private/metadata addresses). The
   check runs when the spec is saved **and** again in `McpManager.http_post`, so a spec edited on
   disk cannot skip it. Redirects are not followed by the transport at all.
6. **The grant ledger stays the authority.** `McpManager.call()` re-reads the saved spec on every
   call and compares the approved schema hash, exactly as it does for `stdio`; the transport does
   not get a second, weaker path.

## Verification (no third party contacted)

`tests/integration/test_mcp_http_oauth.py` starts a real loopback authorization server + MCP
endpoint (`runtime/mcp/servers/loopback_http.py`, a test fixture process, not a product feature)
and asserts: handshake returns `serverInfo.name == "loopback-http"` and protocol `2025-06-18`;
`tools/list` yields `echo`; an unapproved call is refused; after approval the call returns
`echo: hi` with `trusted: False`; the client secret never appears in `to_config()` or `status()`;
a missing secret refuses to start; a wrong secret and an over-broad scope are refused by the
authorization server; loopback without `allowLoopback` is refused; plain `http` to a public host
is refused; `https://169.254.169.254/...` is refused. 8 passed.

## Rejected alternatives

- **Enable HTTP without the SSRF gate first.** ADR 0005's note said the gate existed "so that
  enabling HTTP later cannot forget it"; enabling it while the gate is unproven would have made
  that sentence false.
- **Store the client secret in the spec / settings table.** The settings table is plaintext
  SQLite; DPAPI blobs are per-user and unreadable by another account on the same machine.
- **Follow redirects in the transport.** A redirect is exactly how an approved endpoint becomes
  an unapproved one; the caller gets the 3xx instead.
- **Verify OAuth against a public provider (e.g. GitHub).** Requires an account, a network
  dependency and credentials we do not have authorisation to create; a loopback AS exercises the
  same client code path deterministically.
- **Skip scope verification.** A server that silently downgrades a scope would let a call fail
  later with a confusing error; failing at token time names the problem.

## Consequences

- `http` remains off unless an operator writes a spec with `url` (and `allowLoopback` for local
  development). Nothing in the shipped catalogue does that today.
- The loopback fixture is a test-only process; it is not registered in the market catalogue and
  cannot be installed through the UI.
- Still not proven: interoperability with a third-party OAuth provider, token refresh, and
  server-initiated SSE notifications (`tools/list_changed`). These stay listed as已知缺口 in
  `docs/execution/P2_MCP.md` rather than being implied by "HTTP works".
