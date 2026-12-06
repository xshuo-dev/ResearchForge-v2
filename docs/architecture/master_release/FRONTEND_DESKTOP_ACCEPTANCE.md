# Frontend & Desktop Acceptance

Date: 2026-12-01

## 1. Type checking

```
$ cd apps/web && npm run typecheck
> tsc --noEmit -p tsconfig.json          # exit 0, no output

$ cd apps/desktop && npm run typecheck
> tsc --noEmit -p tsconfig.json          # exit 0, no output
```

The previously reported `Models.tsx` errors (TS2349 at lines 61/120, TS6133 at line 134) are
gone. Fix was typed, not `any`-based:

```ts
type ProviderApi = {
  getProviderStatus: () => Promise<ProviderStatus>;
  setProviderConfig: (r: {...}) => Promise<ProviderStatus>;
  testProviderConnection: () => Promise<ProviderTestResult>;
};
const providerFn = <K extends keyof ProviderApi>(name: K): ProviderApi[K] | undefined => { ... };
```

## 2. Web build

```
$ node scripts/build.mjs
build ok: dist/app.js 7929111 bytes, dist/app.css 150852 bytes
```

Build pipeline defect fixed: the Rollup TypeScript plugin only transformed files under
`apps/web`, so `packages/workbench-ui/src/index.ts` (`export type { … }`) was parsed as plain
JavaScript and failed. Added explicit `include` paths for workspace sources.

## 3. Workbench surfaces

23 → **27** page components. New: `EvidenceGraph`, `QualityGate`, `Collaboration`,
`ResearchLoop`. Each:

- calls the host `LiveClient` (no fixtures),
- renders loading / error / empty states,
- is guarded by `LiveGuard` when no runtime is attached,
- is reachable from the sidebar (`nav.ts`) and router (`Workbench.tsx`).

## 4. Desktop

| Check | Result |
|---|---|
| Desktop TypeScript | PASS |
| Tauri `sidecar_request` allow-list covers `/v1/` GET/POST/PUT/DELETE | present in `apps/desktop/src-tauri/src/lib.rs` |
| Rust/Tauri build | **NOT VERIFIED** — `cargo`/`rustc` are not installed on this machine |
| Installer generation | NOT VERIFIED (depends on the Rust build) |

The desktop client gained typed evidence-graph methods with the same normalization as the web
client, so both hosts return identical camelCase shapes.

## 5. UI/UX state (RC21.8)

| Item | Status |
|---|---|
| New pages follow existing `DataCard`/`Table`/`StatCard` patterns | PASS |
| Status colours and badges consistent with existing pages | PASS |
| Project selection reused across the four pages | PASS |
| Visual regression / screenshot diff suite | NOT VERIFIED (none exists) |
| Accessibility audit | NOT VERIFIED |

## 6. Verdict

Web: **PASS**. Desktop code: **PASS** at type level, **NOT VERIFIED** at build/package level.
