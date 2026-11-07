# ADR 0004 — Skills, MCP servers and plugins are three separate extension kinds

* Status: accepted
* Date: 2026-11-07
* Task: P2-01 ("设计 Skill/MCP/Plugin 三类独立扩展模型")
* Evidence: `runtime/extensions/model.py`, `tests/unit/test_extension_model.py` (10 tests)

## Context

The v6 plan puts Agent Studio, an MCP hub, a skills engine, a plugin system and a
marketplace in the same phase. The tempting shortcut is one "extension" record that
carries a manifest, a set of permissions and an enabled flag. That shortcut is how
extension systems turn into remote code execution: a marketplace entry for a *document*
ends up with the same authority as an entry for *executable code*, because the model has
no place to record which one it is.

Three things in this product are genuinely different:

| Kind | What it contributes | Worst case if over-permissioned |
| --- | --- | --- |
| `skill` | Instructions plus reference files. It changes what the model *reads*, never what it may *do*. | Prompt injection (bad output, not code execution) |
| `mcp` | A server that exposes named tools over a protocol. | Data exfiltration through a tool the operator never saw |
| `plugin` | Third-party executable code. | Arbitrary code as the logged-in user |

## Decision

`runtime/extensions/model.py` models the three kinds explicitly and keeps **four
independent facts** apart:

1. **installed** — bytes are on disk, hash verified (`State.INSTALLED`).
2. **enabled** — the operator opted the extension in for an agent profile
   (`State.ENABLED`).
3. **authorized** — a specific capability is approved: an MCP tool pinned to a schema
   digest, or a plugin binary digest on an allow-list (`GrantState`, `ToolGrant`,
   `Extension.permissions`).
4. **executed** — one invocation is approved at run time. Nothing in this module can
   stand in for that: `may_call()` re-checks the live schema, and the ordinary command
   policy plus the approval queue still gate every actual run.

Rules that follow from the decision:

* **Install ≠ enable.** `INSTALLED` cannot run; `can_run()` is false until `enable()`.
* **Enable ≠ authorize.** An enabled MCP server with a `request`ed tool cannot call it;
  an enabled plugin still cannot run unless its digest is allow-listed.
* **Authorization is pinned.** A tool grant stores the schema digest it was approved
  for. If the server changes the schema (P2-11 drift), `may_call()` returns false and a
  new approval is required.
* **Skills carry no tool grants**; `request_tool` raises.
* **Quarantine is not a pause.** A quarantined extension must be re-installed
  (hash re-verified) before it can run again; `REMOVED` is terminal.
* **A profile cannot lower the floor.** There is no field by which a profile may
  auto-approve plugins or widen a grant; the profile layer only chooses among extensions
  that are already authorized (see P1-16's clamping rules for the same principle).

## Alternatives rejected

1. **One generic extension record with a `permissions` array.** Cannot express
   "instructions vs. tools vs. code"; every later check degrades to string matching.
2. **Reuse agent-profile approval mode for extensions.** Mixing "confirm tool calls"
   with "may this binary exist" makes one setting silently grant the other.
3. **Trust the marketplace's declared permissions.** A package declares its own
   permissions; the digest and the operator's approval must be authoritative instead.
4. **Enable-on-install for ergonomics.** Rejected: it converts an install click (or an
   update) into execution authority.

## Consequences

* The store needs separate tables/columns for install state, grants and per-run
  approvals; the install path (P2-04) writes only the first.
* The UI must show the four states distinctly, not one "installed" badge.
* Marketplace entries (P2-16/17) can be audited per kind: a skill package that tries to
  ship an executable is visible as a kind mismatch rather than as a permission string.
* Cost: more tables and more screens. Accepted, because the alternative is an extension
  system whose permissions cannot be reasoned about.
