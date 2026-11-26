# ResearchForge

**AI-powered Research Agent Platform** — a monorepo that builds a desktop research
agent workbench, the agent/runtime layer it drives, and a minimal cloud control
plane for accounts, devices, sync and billing.

ResearchForge turns a conversation into a structured research workflow: it runs
multi-agent tasks, keeps an evidence graph, verifies claims against literature,
and drafts and revises a thesis document — all from a single workbench.

> **Visibility:** this repository is **private**. Treat every secret, token and
> personal path as sensitive. See [Security](#-security).

---

## Product positioning

ResearchForge sits between a general agent harness and a writing tool:

- **Agent-native** — tasks run through a supervized harness with budgets,
  approvals, cancellation and replay, not ad-hoc scripts.
- **Evidence-first** — every claim is tied back to sources through an evidence
  graph, with verification and multi-agent review stages.
- **Local-first desktop** — heavy research work runs on the user's machine with
  their own model key; a small cloud plane only keeps identity, sync and usage.
- **Thesis-aware** — built-in literature review, bibliography, numbering,
  DOCX export and AI-assisted revision.

---

## Core features

- **Conversation workspace** — an Agent IDE with timeline, tool calls, live
  panel, inspector and raw event log.
- **Multi-agent research harness** — DAG scheduling, concurrency governance,
  cross-model failover and replayable runs.
- **Model provider layer** — pluggable providers (DeepSeek and others) with keys
  injected from the environment, never hard-coded.
- **Evidence graph** — claims linked to literature with verification and
  multi-agent review.
- **Thesis tooling** — literature collection, PDF extraction, bibliography,
  chapter numbering, DOCX/PDF export, and AI revision with quality evaluation.
- **Market & extensions** — a plugin/skill market with install, enable and
  licence checks.
- **MCP integration** — model-context-protocol servers and transports, including
  HTTP/OAuth.
- **Cloud control plane** — accounts, devices, sync, usage metering and a
  billing ledger, with PostgreSQL as the durable store.
- **Desktop shell** — a Tauri 2 window that hosts the workbench and a local
  sidecar process.

---

## Technical architecture

```
┌───────────────────────────────────────────────────────────────┐
│ Desktop shell (Tauri 2 + React)                                │
│   apps/desktop  ── hosts the workbench UI + local sidecar      │
└───────────────┬───────────────────────────────────────────────┘
                │  loopback, token-authenticated
┌───────────────▼───────────────────────────────────────────────┐
│ Local sidecar (runtime/sidecar)                               │
│   SQLite history · projects · approvals · research routes      │
└───────────────┬───────────────────────────────────────────────┘
                │
┌───────────────▼───────────────────────────────────────────────┐
│ Runtime layer                                                  │
│   harness (agent runner, DAG scheduler, orchestrator)          │
│   thesis (literature, evidence graph, verifier, reviser)       │
│   mcp · market · billing · cloud · extensions · research       │
└───────────────────────────────────────────────────────────────┘
                │
┌───────────────▼───────────────────────────────────────────────┐
│ Cloud control plane (apps/api, FastAPI) · PostgreSQL 16        │
└───────────────────────────────────────────────────────────────┘
```

- **UI packages** (`apps/web`, `packages/workbench-ui`) are shared by the
  desktop shell and the web app through a single Rollup build.
- **Contracts** (`packages/contracts`) define the event schema shared between the
  Python runtime and the TypeScript front end.
- **The sidecar** is the only thing the desktop talks to on loopback; it refuses
  non-loopback binds and requires a ≥32-character token.
- **The cloud plane never runs user code** — it keeps connections and rows, while
  research and inference happen on the desktop.

---

## Tech stack

| Layer | Technology |
| --- | --- |
| Desktop shell | Tauri 2, Rust, React, TypeScript |
| Front end | React 18, Monaco editor, TipTap, pdf.js, Rollup |
| Runtime | Python 3.12+, asyncio, FastAPI/Starlette, Uvicorn |
| Agents / LLM | OpenHands SDK, LangGraph, litellm, provider SDKs |
| Data | SQLite (desktop/sidecar), PostgreSQL 16 (cloud) |
| Protocols | MCP, Agent Client Protocol, HTTP/SSE |
| Tests | pytest (unit / integration / cloud / security / runtime-integration) |
| Tooling | Cargo, npm workspaces, pytest, tsc |

---

## Project structure

```
ResearchForge/
├── apps/
│   ├── desktop/          # Tauri 2 shell + React workbench + build/gate scripts
│   ├── web/              # Web app entry sharing the workbench UI
│   └── api/              # ASGI entrypoint for the cloud control plane
├── packages/
│   ├── contracts/        # Shared event contracts (Python + TypeScript)
│   └── workbench-ui/     # Workbench components, pages and brand assets
├── runtime/
│   ├── adapters/         # Agent adapters (OpenHands)
│   ├── harness/          # Agent runner, DAG scheduler, orchestrator
│   ├── thesis/           # Literature, evidence graph, verifier, reviser, export
│   ├── sidecar/          # Local sidecar server + SQLite store
│   ├── supervisor/       # Supervisor state
│   ├── mcp/              # MCP transports and servers
│   ├── market/           # Extension market
│   ├── billing/          # Ledger, orders, payments, usage
│   ├── cloud/            # Cloud control plane (apps, auth, sync, migrations)
│   ├── extensions/       # Plugin/skill registry and installer
│   ├── research/         # Research workflow, budget, skills
│   └── security/         # Secrets redaction, sandbox and signing policy
├── scripts/              # Build, probe, gate and acceptance scripts
├── tests/               # unit / integration / cloud / security / runtime-integration
├── third_party/licences/ # Third-party licences and provenance
├── deploy/              # PostgreSQL, systemd and deployment scripts
├── docs/                # acceptance, ADRs, audit, execution, legal, UI docs
├── evidence/            # Acceptance evidence (screenshots, logs, gates)
├── workspaces/          # Sample agent workspaces
├── pytest.ini
├── requirements.lock.txt
├── runtime/requirements-desktop.txt
├── package.json / tsconfig.base.json
├── .env.example
└── .gitignore
```

---

## Local installation

### Prerequisites

- **Python** 3.12+ (with `pip`)
- **Node.js** 18+ and **npm**
- **Rust** toolchain + **cargo** (only for the desktop shell)
- **PostgreSQL 16** (only for the cloud control plane)

### 1. Clone and install dependencies

```bash
git clone <your-private-repo-url> researchforge
cd researchforge

# Python environment
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

pip install -r requirements.lock.txt
# Desktop-only closure (generated, pinned set):
pip install -r runtime/requirements-desktop.txt

# Node workspaces
npm install --no-audit --no-fund --ignore-scripts
```

### 2. Configure environment

```bash
cp .env.example .env
# then edit .env and fill in the values you need
```

`.env` is git-ignored. See [Environment variables](#-environment-variables).

### 3. Build the front end

```bash
npm run build:desktop
npm run build:web
```

### 4. Build the desktop shell (optional, requires Rust)

```powershell
node apps/desktop/scripts/build.mjs
node apps/web/scripts/build.mjs
cd apps/desktop/src-tauri
cargo build --release
```

---

## Environment variables

Configuration is **environment-variable only** — there is no config file to
ship. Copy `.env.example` to `.env` and fill in what you need. The variables the
project actually reads:

| Variable | Purpose |
| --- | --- |
| `RF_LLM_PROVIDER` | Provider profile name (default `deepseek`) |
| `RF_LLM_MODEL` | Model name to use |
| `RF_LLM_BASE_URL` | Provider base URL |
| `RF_LLM_KEY_ENV` | Name of the env var holding the API key |
| `DEEPSEEK_API_KEY` / `ARK_API_KEY` / … | Actual provider API keys (set locally, never committed) |
| `RF_MASTER_KEY` | Base64 of ≥32 random bytes; required by the cloud plane |
| `RF_DATABASE_URL` | PostgreSQL connection string; required by the cloud plane |
| `RF_SIDECAR_TOKEN` | Sidecar token, ≥32 chars |
| `RF_WORKSPACES_ROOT` | Agent workspaces root |
| `RF_PROJECTS_ROOT` | Directory for locally created projects |
| `RF_STATE_DIR` | Sidecar/desktop SQLite history directory |
| `RF_WEBVIEW_DATA_DIR` | WebView2 user-data directory |
| `RF_REGISTRY_UPSTREAM` | Package registry mirror (default `https://rsproxy.cn`) |
| `RF_REGISTRY_CACHE` | Registry cache directory |
| `RF_RESEARCH_LITERATURE` | `off`/`0`/`none` disables external literature retrieval |
| `RF_ENV` / `RF_ENVIRONMENT` | Deployment environment label |
| `RF_MAX_BODY_BYTES` / `RF_MAX_UPLOAD` | Request size limits |
| `RF_RATE_LIMIT` / `RF_LOGIN_ATTEMPTS` | Rate limiting / login throttling |
| `RF_COOKIE_SECURE` / `RF_ALLOWED_ORIGINS` / `RF_CSRF_MINUTES` | Web security tuning |
| `RF_SESSION_MINUTES` | Session lifetime |
| `RF_OPERATOR_EMAILS` | Operator/admin email allow-list |
| `RF_BASE_URL` | Public base URL for the app |

Tuning defaults for the API process live in `deploy/scripts/limits.env` (that file
is intentionally committed and contains **no secrets**).

---

## Running

### Local sidecar

```bash
export RF_SIDECAR_TOKEN="$(python -c "import secrets;print(secrets.token_urlsafe(32))")"
python -m runtime.sidecar \
  --workspaces ./workspaces \
  --state-dir ./.tools/sidecar-state \
  --host 127.0.0.1 \
  --port 0
```

The sidecar binds **loopback only** and exits if the parent process disappears.

### Cloud control plane

```bash
uvicorn apps.api.main:app --host 127.0.0.1 --port 8787
```

With `RF_ENVIRONMENT=production`, `Settings.validate()` refuses insecure defaults.

### Desktop shell

```powershell
$env:RF_WORKSPACES_ROOT="E:\ResearchForge\workspaces"
$env:RF_STATE_DIR="E:\ResearchForge\.tools\desktop-state"
.\apps\desktop\src-tauri\target\release\researchforge-desktop.exe
```

### Type checking

```bash
npm run typecheck
```

---

## Testing

```bash
# full suite (pytest.ini points at tests/)
python -m pytest

# a single area
python -m pytest tests/unit
python -m pytest tests/security
python -m pytest tests/cloud
python -m pytest tests/runtime-integration
```

Notes:

- `pytest.ini` disables cache/tmp providers and marks `realnetwork` tests, which
  are **skipped (BLOCKED)** when the external registry (Crossref/OpenAlex) is
  unreachable.
- Desktop Rust tests: `cargo test --release` inside `apps/desktop/src-tauri`.
- Run the relevant tests before opening a pull request — see
  [CONTRIBUTING.md](docs/github/CONTRIBUTING.md).

---

## Development & collaboration

This repository uses a `main` / `develop` branching model with feature branches
and pull requests.

- **`main`** — stable, release-ready branch. Never commit directly.
- **`develop`** — integration branch where merged PRs land.
- **Feature branches** — `feature/…`, `fix/…`, `refactor/…`, `docs/…`.

Full workflow, commit format, PR rules and branch protection are documented in:

- [docs/github/CONTRIBUTING.md](docs/github/CONTRIBUTING.md)
- [docs/github/GIT_WORKFLOW.md](docs/github/GIT_WORKFLOW.md)
- [docs/github/BRANCH_PROTECTION.md](docs/github/BRANCH_PROTECTION.md)

---

## Security

- **Never commit secrets.** `.env`, `.env.*`, API keys, tokens, private keys and
  connection strings must stay local. `.gitignore` covers the common cases, but
  it is **not** a substitute for care — once a secret is in Git history it stays
  there, and the credential must be **rotated**.
- **Keep the repo private.** Historical evidence and logs may contain machine
  paths and user content; visibility must stay private.
- **Use `.env.example` as the documentation source** — add new variables there
  without exposing real values.
- **Local evidence is reviewed before commit.** Files under `evidence/` that may
  embed host paths or secrets are reviewed before being tracked.
- **The sidecar is loopback-only** and requires a ≥32-character token.
- **Run secret scanning** before pushing (e.g. `gitleaks` / `detect-secrets`) —
  see CONTRIBUTING.md.

---

## License & notices

Third-party licences and provenance are tracked under
[`third_party/licences/`](third_party/licences/). See
[`docs/legal/`](docs/legal/) for the privacy policy, terms and AI-usage policy.
