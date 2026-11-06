# ADR 0002 — Monorepo layout and the local sidecar

Status: accepted (P0-C, v6)
Context: `docs/execution/STAGE_REPORT_P0C.md`, `04_ARCHITECTURE_AND_CONTRACTS.md`

## Decision

1. The repository becomes an npm-workspaces monorepo:
   `apps/desktop` (Tauri 2 shell), `apps/web` (same workbench, static replay build),
   `packages/workbench-ui` (React + design tokens), `packages/contracts`
   (`rf.task.event.v1` in TypeScript *and* Python), `runtime/*` (Python runtime, unchanged),
   `tests/{runtime-integration,security,contracts}`.
2. The shell talks to a **local Python sidecar** over loopback HTTP with a per-launch token,
   rather than embedding Python in the Rust process.
3. `rf.task.event.v1` keeps its existing field names (`type`, `ts`, `source.runtime`, …).
   The richer `{event_id, run_id, kind, …}` shape from the plan is treated as a *future*
   version with an explicit migration, never a silent rewrite.

## Rationale

- `runtime/` already owns the event contract and the execution path proven in P0-B. Moving
  it into `apps/` would have meant a rewrite with no user-visible benefit and would have
  broken `scripts/p0b_run.py`, which the plan explicitly forbids.
- A sidecar keeps Python (SDK, SQLite, matplotlib) out of the Rust process, so the UI can be
  tested without a Python build and the runtime can be tested without a window (that split
  is what let P0-B and P0-C be verified independently).
- Loopback + token + no `Origin` was chosen over a stdin/stdout JSON-RPC channel because the
  shell must read many small requests concurrently while streaming events later; HTTP keeps
  the frame boundary obvious and made the security tests straightforward. The token and the
  loopback bind are the price of that convenience and both are enforced in code.

## Rejected alternatives

| Option | Why not |
|---|---|
| Embed CPython in Rust (pyo3) | Duplicates the interpreter anyway for the SDK's subprocess tools; a crash takes the UI with it |
| Sidecar over stdin/stdout JSON-RPC | No multiplexing without writing a framing layer; harder to test from outside |
| Electron | Why the plan chose Tauri: much smaller runtime and no second browser engine |
| Rewrite the runtime in TypeScript | The OpenHands SDK is Python-only |

## Consequences

- Two build systems (npm + cargo) and two languages; documented in `apps/desktop/README.md`.
- The sidecar is a new process to supervise: P0-C proves it dies with the window, and P1
  must additionally bound its memory and restart it after a crash.
- The token and port are printed into the shell's own audit trail (not to stdout) so a
  support bundle can explain a failed connection without exposing the token.
- `packages/contracts` now has two implementations. `tests/contracts` compares them against
  the adapter on every run, so drift fails the build instead of shipping.
