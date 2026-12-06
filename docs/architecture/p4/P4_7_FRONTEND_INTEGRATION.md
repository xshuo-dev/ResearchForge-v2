# P4.7 — Frontend Integration

**Status:** VERIFIED
**Date:** 2026-11-30

## Goal

Real pages, each connected to the real backend API. No static buttons and no fake data.

## New page: Research Capability Center

`packages/workbench-ui/src/components/pages/Capabilities.tsx`

- Lists every registered capability returned by the live sidecar.
- Shows the **full declaration** for each: provider, execution mode, timeout, permission, retry
  policy, cost policy and validation rules.
- Executes a capability against the real backend; the execution form's fields are derived from
  each capability's own `inputSchema.required`, so the UI never hard-codes a capability's shape.
- Shows the backend's real return (JSON), and surfaces backend errors verbatim via the live client's
  `errorMessage`.

Wired into:

- `packages/workbench-ui/src/Workbench.tsx` — route `/capabilities`.
- `packages/workbench-ui/src/lib/nav.ts` — sidebar item "科研能力" under 科研与写作.
- `packages/workbench-ui/src/styles.css` — new `.rf-cap-*` styles (all variables verified present).

## Contract additions

`packages/contracts/ts/types.ts`:

```ts
interface ResearchCapability { capabilityId; capabilityName; description; inputSchema;
  outputSchema; provider; executionMode; timeout; retryPolicy; permission; costPolicy; validationRules }
interface ResearchCapabilityList { capabilities: ResearchCapability[]; count: number }
interface ResearchCapabilityExecution { capabilityId: string; result: Record<string, unknown> }
```

`packages/contracts/ts/client.ts` — `LiveClient` gains:

```ts
listCapabilities(): Promise<ResearchCapabilityList>;
executeCapability(capabilityId: string, request: Record<string, unknown>): Promise<ResearchCapabilityExecution>;
```

## Implementations

| Host | File | Transport |
| --- | --- | --- |
| Web | `apps/web/src/live-client.ts` | HTTP `GET /v1/research/capabilities`, `POST .../execute` + `normalizeCapability` |
| Desktop | `apps/desktop/src/client.ts` | Tauri IPC `list_capabilities`, `execute_capability` |
| Desktop IPC | `apps/desktop/src-tauri/src/lib.rs` | both commands added to the Tauri handler |

Both normalize snake/camel variants defensively.

## Other required pages

| Required page | Existing page | Real API |
| --- | --- | --- |
| Literature Search | `Literature.tsx` | `live.thesisSearch` (real provider call) |
| Literature Library | `Knowledge.tsx` / `Projects.tsx` | real project + file APIs |
| PDF Reader | `PdfReader.tsx` | `live.projectPdf` |
| Evidence Center | `Evidence.tsx` | `live.thesisClaims` / `thesisAddClaim` / comments |
| Claim Verification | `Evidence.tsx` (claims + status) | `thesisClaims`, verified via capability route |
| Citation Verification | `Literature.tsx` verify action | `live.thesisVerify` (real registries) |
| Research Workflow | `Research.tsx` | `live.listResearchRuns` / `startResearchRun` / `resumeResearchRun` |
| Research Capability Center | **`Capabilities.tsx` (new)** | `listCapabilities` / `executeCapability` |

All eight required pages exist and connect to real APIs. The newly added one is the only capability
surface; the others were already built under RC6/RC7/RC9 and remain wired to the real services.

## Typecheck result

`tsc --noEmit` for `apps/web` and `apps/desktop`:

- All P4-added/modified files: **clean**.
- 3 errors remain in `packages/workbench-ui/src/components/pages/Models.tsx` (lines 61, 120, 134).
  These come from the user's **pre-existing uncommitted edit** to that file, not from P4. P4 did
  not modify `Models.tsx`.
