# ADR 0001 — Runtime and shell composition for ResearchForge

- **Status:** Accepted (provisional — the shell decision is revisited at P0-C)
- **Date:** 2026-11-06
- **Deciders:** P0-A/P0-B technical validation
- **Inputs:** [`docs/P0_environment.md`](../P0_environment.md), [`docs/P0_dependency_audit.md`](../P0_dependency_audit.md), [`docs/P0_real_execution.md`](../P0_real_execution.md)

---

## Context

ResearchForge is an enterprise research harness: a desktop application that runs
an autonomous research agent which writes real files (datasets, charts, reports)
on the user's machine, with approvals, cancellation and a full audit log.

P0 had to establish two things before any product code is written:

1. **Can the agent runtime actually execute on Windows?** — i.e. can the
   OpenHands Agent SDK drive a real model against real local tools, write real
   artifacts, be approved, and be stopped without orphan processes?
2. **What can host the UI on this machine today?**

Measured facts (all evidenced in the two P0-A documents):

| Fact | Value | Consequence |
|---|---|---|
| Rust toolchain | **absent** (`rustc`/`cargo`/`rustup` not on PATH, no `~/.cargo`) | Tauri cannot be built today |
| WebView2 runtime | **156.0.4314.58 installed** | the WebView2 half of Tauri is already satisfied |
| MSVC | **VS 2022 Community installed** | the linker Tauri needs is already satisfied |
| Node.js / pnpm | **24.15.0 / 12.4.1** | a Node-based UI is buildable today |
| Python | 3.13.0 default, **3.12.14 available** | SDK needs `>=3.12`; the venv is real and works |
| OpenHands SDK | **1.60.1, installed offline, executed for real** | runtime choice is validated, not hypothesised |
| Model channel | worked for two live tasks, then quota-denied | runtime is proven; *service* availability is not |
| Machine memory | 15.78 GB total / **2.3 GB free at 85 % load** | do not run two agent sessions concurrently |

## Decision

**Adopt a two-process architecture with a stable boundary, and keep the desktop
shell swappable.**

1. **Agent runtime = Python 3.12 process** (`runtime/`), owning the OpenHands SDK,
   the task supervisor, the event log and the artifact scanner. This is decided
   and validated by P0-B; it does not depend on the shell.
2. **The boundary between UI and runtime is a process boundary with an
   event-stream contract** (`rf.task.event.v1`), not an in-process import.
   The UI never imports `openhands`.
3. **The UI is a web front-end (Node 24 + pnpm),** rendered either by a desktop
   shell or by the local browser during development.
4. **Tauri remains the intended production shell** — WebView2 and MSVC are
   already present — **but it is gated on installing the Rust toolchain**, which
   P0 did not authorise. Until then, the development shell is the local browser
   against the loopback runtime. No Electron dependency is added.

## Why this shape

- **It removes the shell from the critical path.** P0-B delivered a working,
  auditable agent runtime while the Rust toolchain was missing. Had the plan
  required a Tauri build to demonstrate a run, P0-B would have been blocked by a
  missing compiler that has nothing to do with agent feasibility.
- **The event contract is the real interface.** The SDK's raw event vocabulary
  is large and unstable across versions (`SystemPromptEvent`, `ActionEvent`,
  `ObservationEvent`, `AgentErrorEvent`, `StreamingDeltaEvent`, …). Everything
  outside the runtime must consume `rf.task.event.v1` only. That decision is
  what makes the shell replaceable at all.
- **Two processes, because cancellation must be real.** A stopped task has to
  leave no orphan processes (§4 of `P0_real_execution.md`). Owning the child
  process tree from a dedicated supervisor process is what makes that
  enforceable and observable.

## Alternatives considered and rejected

| Alternative | Why rejected |
|---|---|
| **Electron** | Adds a second Chromium (~150 MB) to a machine that already has WebView2, and does not remove any risk the current shape has. Reconsider only if WebView2 proves insufficient for a required OS integration. |
| **In-process UI (single Python process with an embedded webview)** | Puts the agent loop and the UI in one crash domain; a runaway tool or an OOM (only 2.3 GB free) takes the whole app down, and a cancelled task cannot be isolated from the UI. |
| **Block P0-B until Rust is installed** | Inverts the priority: P0-B answers "is this feasible at all?", which does not depend on the shell. It also would have burned the machine's remaining time on a multi-GB toolchain download. |
| **Blazor / WinUI / Avalonia** | Ties the product to a .NET stack with no presence in the current toolchain audit, and discards the Node UI skills the design documents assume. |
| **Cloud-hosted runtime** | Explicitly out of scope for this round, and it would invalidate the local-file/cancellation guarantees that P0-B was designed to test. |

## Consequences

**Positive**

- The validated runtime can ship behind any shell; the shell migration cost is
  bounded to the IPC layer.
- Event-schema tests (`tests/runtime-integration/test_event_contract.py`) pin the
  contract, so a shell rewrite cannot silently break the runtime.
- No new runtime dependencies beyond the audited closure.

**Negative / accepted risks**

- **Two languages in the product** (Python runtime + Node UI) means two build
  pipelines and two sets of dependency audits.
- **Tauri is still unproven on this machine.** Until P0-C installs Rust
  (`rustup` + MSVC target) and produces a build, "Tauri" is a plan, not a fact.
  The P0-C gate must therefore be: *Rust installed → `cargo tauri --version`
  works → a minimal window builds and loads the loopback UI*.
- **A loopback HTTP boundary is a security surface.** It must bind to
  `127.0.0.1`, authenticate every call with a per-launch token, and never be
  reachable from the network. This is a P1 requirement, recorded here so it is
  not forgotten.
- **`lmnr-claude-code-proxy` (proprietary) is inside the runtime's dependency
  closure** (D1 in the dependency audit). This decision does not fix it; it
  inherits it. It must be resolved before a commercial release regardless of
  shell.

## Follow-up actions

1. **P0-C prerequisite:** install Rust (`rustup default stable` + MSVC target)
   and prove `cargo tauri --version`; do not start UI work before that gate.
2. Define the IPC transport (loopback HTTP + SSE, or a named pipe) as ADR 0002
   before P1 starts, including the authentication requirement above.
3. Resolve D1 (proprietary dependency) with the vendor or by exclusion, before
   any distribution build.
