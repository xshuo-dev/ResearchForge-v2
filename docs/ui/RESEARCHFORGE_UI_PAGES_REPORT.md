# ResearchForge Enterprise UI 2.0 — Pages Report

**Status:** Implemented (Phase A)
**Entry points:** `apps/desktop/src/main.tsx`, `apps/web/src/main.tsx`
**Shell:** `packages/workbench-ui/src/Workbench.tsx`

This report covers the workbench shell, the navigation model, all 19 pages,
their data wiring, and the MCP integration added for the new MCP page.

---

## 1. Shell architecture

`Workbench` is the single mounted component for both the desktop and web hosts
(`<Workbench client={...} live={...} />`). It owns:

- **Bootstrap / state:** calls `client.bootstrap()` on mount to load `boot`,
  `runs` and `history`; a fatal error renders a dedicated failure screen.
- **Theme:** persisted `light`/`dark` (see the Design System report).
- **Routing:** a hash-based router (`lib/router.ts`); unknown or root routes
  resolve to `/dashboard`.
- **Selection:** opening a run records it via `client.recordOpen`.
- **Context:** a `WorkbenchContext` providing `client`, `live`, `boot`, `runs`,
  `history`, `theme`, `navigate`, `notify` and `refresh` to every page — so no
  page prop-drills data or navigation.

Layout: `Sidebar` + a `Topbar` + a scrollable `<main>` that mounts the active
page. A `Toast` surfaces `notify()` messages.

### 1.1 Sidebar
Grouped navigation (see §3), the brand mark + wordmark, a live status pill
derived from the bootstrap `app.mode`, a run-selection list, and a collapse
toggle (252px → 68px).

### 1.2 Topbar
Page title/subtitle from the active nav item, a theme toggle, and a status pill.

## 2. Data contract

Pages read through the `WorkbenchClient` interface (`@rf/contracts`), which is
host-agnostic. The desktop host implements `tauriClient` (Tauri commands via the
local sidecar); the web host implements `webClient` (replay / static evidence)
and `cloudClient` for the separate `/cloud` console. Pages never import host
APIs directly.

## 3. Navigation model

19 surfaces, grouped in the sidebar. Each item maps to a real page and may carry
a `badge`:

- `live` — page reads data through the host `LiveClient` / `WorkbenchClient`.
- `dev` — page is implemented against a backend that is **not yet wired** through
  the client contract; it is labelled honestly in the UI via `DevStatus` and
  shows an explicit "not wired" state rather than fake data.

| Group | Items |
| --- | --- |
| 工作台 (Workspace) | Dashboard, Projects |
| 科研与写作 (Research & Writing) | Thesis, Writing, Literature, PdfReader, Evidence, Research |
| 协作与流程 (Collab & Flow) | Workflows, Review, Knowledge |
| 扩展与集成 (Extend & Integrate) | Skills, Mcp, Market |
| 系统 (System) | Models, AgentSettings, Runtime, Usage, Settings |

## 4. Page inventory

| Route | Page | Badge | Data source (via context) |
| --- | --- | --- | --- |
| `/dashboard` | Dashboard | — | `live.listProjects`, `runs`, `boot` |
| `/projects` | Projects | live | `live.listProjects`, `live.createProject` |
| `/thesis` | Thesis | live | thesis workspace (chapters, templates, export) |
| `/writing` | Writing | live | thesis chapter AI writing actions |
| `/literature` | Literature | live | library search / verify |
| `/pdf` | PdfReader | live | project PDF parsing / anchor extraction |
| `/evidence` | Evidence | live | claims / citations / annotations |
| `/research` | Research | live | staged research runs |
| `/workflows` | Workflows | live | local runs & agent execution |
| `/review` | Review | live | pending approvals / review queue |
| `/knowledge` | Knowledge | live | project files & literature knowledge |
| `/skills` | Skills | live | installed skills & enable state |
| `/mcp` | Mcp | **dev** | `client.mcpStatus?()` (read-only, see §5) |
| `/market` | Market | live | signed extension catalogue & install |
| `/models` | Models | **dev** | model/provider configuration |
| `/agent` | AgentSettings | live | agent profile & approval policy |
| `/runtime` | Runtime | live | sidecar, interpreter & diagnostics |
| `/usage` | Usage | **dev** | runtime usage & local diagnostics |
| `/settings` | Settings | — | appearance, workspace, app info |

## 5. MCP integration (new)

The MCP page required a read-only status source that did not previously exist on
the client contract. Added end-to-end:

1. **Contract types** (`packages/contracts/ts/types.ts`): `McpStatus`,
   `McpServerStatus`, `McpToolSpec`.
2. **Client interface** (`packages/contracts/ts/client.ts`):
   `WorkbenchClient.mcpStatus?(): Promise<McpStatus>` (optional — only a host
   with a local sidecar implements it).
3. **Tauri command** (`apps/desktop/src-tauri/src/lib.rs`): `mcp_status` proxies
   `GET /v1/mcp` through the local sidecar.
4. **Desktop client** (`apps/desktop/src/client.ts`): `mcpStatus()` invoke +
   `normalizeMcpStatus()` mapping (servers, tools, schema, approved map,
   handshake, live sessions).
5. **Page** (`components/pages/Mcp.tsx`): renders servers, their tools and
   running/approved state; degrades to an empty state when the host does not
   implement `mcpStatus`.

The web host does not implement `mcpStatus`, so the page shows its explicit
"not wired" state there — no fake data.

## 6. Contract alignment fixes

While wiring the pages, several contract/page mismatches were corrected in the
UI layer (contract semantics were treated as the source of truth):

- `PythonRuntimeInfo` uses `pythonPath` / `pythonVersion` (Models/Usage updated).
- `HostInfo.memory` has no `usedBytes`; computed as
  `totalBytes - availableBytes`.
- `thesisAddClaim` does not accept a `kind` field — the kind selector was
  removed from Evidence.
- `BadgeTone` has no `neutral` value — `StatCard` defaults to `"mute"`.
- `Dialog` is imported from `../ui/Overlay` (Projects).
- `ThesisPanel` is a named export (Thesis).

## 7. Honest development status

- **Implemented and type-checked:** shell, navigation, all 19 pages, shared
  design system, and the MCP read-only wiring.
- **Live data:** pages marked `live` call the real client/live APIs and render
  their results; failure paths use `ErrorState` / `LiveGuard`.
- **Not yet wired to a backend:** the `dev` surfaces (MCP on web, Models,
  Usage) are built out and honestly labelled, but their backing data flows are
  not implemented through the client contract. They are intentionally shown as
  not-wired rather than populated with placeholder content.
- **No pages were removed or replaced**; the existing legacy panels remain
  exported alongside the new pages for backward compatibility.
