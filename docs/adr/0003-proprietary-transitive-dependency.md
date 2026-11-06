# ADR 0003 — Proprietary transitive dependency (`lmnr-claude-code-proxy`)

- Status: **Accepted** (P0D-05 / P0D-06)
- Date: 2026-11-06
- Supersedes nothing; extends [ADR 0002](0002-monorepo-and-sidecar.md)

## Context

`openhands-sdk==1.60.1` declares a hard dependency on `lmnr>=0.7.60,<0.8.0`
(Apache-2.0, observability client). `lmnr==0.7.67` in turn declares
`lmnr-claude-code-proxy>=0.1.22`, which resolves to **`lmnr-claude-code-proxy 0.2.0`**.

That package is:

| property | value |
| --- | --- |
| metadata licence | `License-Expression: LicenseRef-Proprietary` |
| licence file | `dist-info/licenses/LICENSE.md` |
| licence text (verbatim) | `# Laminar Proxy SDK License` / `© LMNR AI, Inc. All rights reserved. Use is subject to Laminar's [Terms of Service](https://laminar.sh/policies/terms).` |
| distribution form | compiled Rust binary wheel (`cp312-cp312-win_amd64`, 2.4 MB `.pyd`, no sources) |
| declared purpose | *"Thin proxy server for Claude Code and Laminar tracing"* |

Evidence: `evidence/wheels_manifest.json` (resolved closure),
`evidence/p0a_licenses.json` (licence audit, 200 packages, 0 missing metadata).

## Decision

**The runtime we ship does not include `lmnr-claude-code-proxy`, and we never enable the
`claude-agent` instrumentation path that imports it.**

Consequences for the packaging pipeline:

1. The distribution installer must **exclude** `lmnr-claude-code-proxy` from the runtime
   environment (pip: `--no-deps` install with an explicit allow-list, or a post-install
   prune step; document both in the release checklist).
2. `openhands.tools` / `openhands.sdk` remain unmodified — we do **not** patch the SDK,
   and we do not vendor a fake replacement module.
3. Laminar observability stays disabled (`LMNR_PROJECT_API_KEY` unset). Our own
   observability is the `rf.task.event.v1` JSONL stream, which is unaffected.

## Evidence that removal is safe

Both experiments moved the installed package directories aside (no deletion), ran the
real suite, then restored them:

| experiment | result |
| --- | --- |
| remove `lmnr_claude_code_proxy` + its dist-info | import smoke `{"ok": true, "lmnr": false, "proxy": false}` exit 0; `pytest -q` → **34 passed**; restored |
| remove `lmnr` (Apache-2.0) as well | import smoke `{"ok": true, "lmnr": false}` exit 0; `pytest -q` → **34 passed**; restored |
| plain `import openhands.sdk` + `runtime.*` | `lmnr` and `lmnr_claude_code_proxy` are **not** in `sys.modules` |

Files: `evidence/p0d_proxy_removal.json` (sha256 `6558a1a0724035d9…`),
`evidence/p0d_lmnr_removal.json` (sha256 `e45d819f36d4c97d…`).

### Why it is genuinely optional

- The **only** import of the proprietary module in the whole environment is
  `lmnr/opentelemetry_lib/opentelemetry/instrumentation/claude_agent/proxy.py:8`
  (`from lmnr_claude_code_proxy import ProxyServer`), i.e. the Claude-Agent instrumentor.
- `openhands.sdk` imports `lmnr` **lazily, inside functions**
  (`openhands/sdk/observability/laminar.py:190,259,352,405,501,532,578,624,689`,
  `openhands/sdk/agent/acp_tracing.py:23,91,120`), gated on `LMNR_PROJECT_API_KEY`.

So the proprietary component is reachable only when a user deliberately turns on
Laminar tracing **and** uses Claude-Agent instrumentation — neither of which our
product does.

## Alternatives considered

| option | verdict |
| --- | --- |
| Ship as-is and hope ToS covers redistribution | **rejected** — "All rights reserved" grants no redistribution right |
| Patch `openhands-sdk` / stub the module | **rejected** — forks a dependency, breaks upgrade path, and a stub would be a licence workaround |
| Drop OpenHands SDK entirely | **rejected** — the licence is a packaging problem, not an architectural one; measured impact is zero |
| Request written permission from LMNR AI | **open, not required for local dev** — only needed if we later want Laminar tracing in a shipped build |
| Exclude the package from the runtime image | **chosen** — proven safe by the two experiments above |

## Residual risk

- **R1**: A future `lmnr`/`openhands-sdk` upgrade could import the proxy eagerly at
  module import time, breaking a runtime that lacks it. Mitigation: the release
  pipeline runs `pytest -q` plus an import smoke test **inside the pruned environment**;
  a regression there fails the build instead of shipping broken software.
- **R2**: If a customer or an internal power user enables `LMNR_PROJECT_API_KEY`, the
  import will fail with `ModuleNotFoundError`. Mitigation: we document that Laminar
  tracing is unsupported in this distribution, and the proxy can be reinstalled from
  PyPI by anyone who accepts LMNR's terms themselves.
- **R3**: `lmnr-claude-code-proxy` has no source and no SBOM in-repo beyond
  `dist-info/sboms/cc-proxy.cyclonedx.json`. We cannot audit its behaviour — that is
  another reason not to distribute it.

## How to reproduce

```powershell
# 1. licence evidence
Get-Content .venv\Lib\site-packages\lmnr_claude_code_proxy-0.2.0.dist-info\licenses\LICENSE.md
# 2. removal experiments (restore themselves afterwards)
.\.venv\Scripts\python.exe .tmp\p0d_proxy_removal.py
.\.venv\Scripts\python.exe .tmp\p0d_lmnr_removal.py
```

## Follow-up (owned by the release phase, not P0-D)

- Add the prune step to the installer build and to the release checklist.
- Add a CI job that runs the test suite in the pruned environment.
