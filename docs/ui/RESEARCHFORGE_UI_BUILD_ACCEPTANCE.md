# ResearchForge Enterprise UI 2.0 — Build & Acceptance Report

**Status:** Phase A implemented; type-check, web/desktop builds and Rust check **PASS**;
full Windows NSIS installer build **NOT EXECUTED** (blocked, see §6).
**Branch:** `fix/thesis-workspace-delivery-rc1`
**Date:** 2026-11-23

## 1. Environment

| Tool | Version / path |
| --- | --- |
| Node | `C:\Program Files\nodejs\node.exe` |
| TypeScript | `.\node_modules\.bin\tsc.cmd` (5.6.x) |
| Rust / Cargo | `C:\Users\<user>\.cargo\bin\cargo.exe` (offline) |
| Tauri CLI | **not installed** on PATH |

## 2. Type check

Command: `tsc --noEmit -p <app>/tsconfig.json` (both configs include
`../../packages/**/*.ts(x)`, so the whole `@rf/workbench-ui` package is covered).

| Target | Result |
| --- | --- |
| `apps/desktop/tsconfig.json` | **PASS** — exit 0, no errors |
| `apps/web/tsconfig.json` | **PASS** — exit 0, no errors |

## 3. Front-end builds

Command: `node <app>/scripts/build.mjs`

| Target | Result |
| --- | --- |
| `apps/web` | **PASS** — `build ok: dist/app.js 7747920 bytes, dist/app.css 137166 bytes` |
| `apps/desktop` | **PASS** — `build ok: dist/app.js 7547301 bytes, dist/app.css 137166 bytes` |

Favicons are copied into both `dist/` directories and referenced from each
`dist/index.html`:

```html
<link rel="icon" href="./favicon.ico" />
<link rel="icon" type="image/svg+xml" href="./favicon.svg" />
<link rel="icon" type="image/png" sizes="32x32" href="./favicon-32.png" />
<link rel="icon" type="image/png" sizes="16x16" href="./favicon-16.png" />
```

## 4. Rust / Tauri check

`cargo check --offline` in `apps/desktop/src-tauri`:

```
Checking researchforge-desktop v0.1.2-rc1
Finished `dev` profile [unoptimized + debuginfo] target(s) in 3.35s
```

**Result: PASS** — exit 0 (the new `mcp_status` command compiles and registers).

## 5. Tauri icon configuration

`apps/desktop/src-tauri/tauri.conf.json`:

```json
"bundle": {
  "active": false,
  "targets": "all",
  "icon": ["icons/icon.ico", "icons/icon.png"]
}
```

`apps/desktop/src-tauri/icons/` contains the unified application icon:

| File | Size (bytes) | SHA-256 (first 16) | Matches brand |
| --- | --- | --- | --- |
| `icon.ico` | 370070 | `ce578022030391f5` | **byte-identical** to `assets/brand/icon.ico` |
| `icon.png` | 13872 | `7fc3f83f9707349e` | **byte-identical** to `assets/brand/icon-512.png` |

The EXE/installer icon path is configured; the icon files are the real,
verified brand assets.

## 6. Windows installer build — NOT EXECUTED (blocked)

The full Windows NSIS installer build was **not run** and is reported as
**NOT PASS / NOT DONE**, not as a pass:

- `tauri.conf.json` has `"bundle": { "active": false }`.
- The Tauri CLI (`tauri`) is not installed on this host, so
  `tauri build --bundle` cannot be invoked.
- The bundle step was therefore never exercised; EXE / installer / shortcut
  icon behaviour is **configured but not verified at build time**.

**Blocker:** bundling requires the Tauri CLI and `bundle.active: true`. Until
that is available, only the icon configuration and asset integrity are
verified — the produced installer itself is not.

## 7. Asset verification (brand Scheme D)

Re-verified this session (binary parsing, no renaming tricks).

### 7.1 PNG — format, size, transparency

| File | Dimensions | Colour type | Alpha |
| --- | --- | --- | --- |
| `icon-1024.png` | 1024×1024 | 6 (RGBA) | yes |
| `icon-512.png` | 512×512 | 6 (RGBA) | yes |
| `icon-256.png` | 256×256 | 6 (RGBA) | yes |
| `icon-128.png` | 128×128 | 6 (RGBA) | yes |
| `icon-64.png` | 64×64 | 6 (RGBA) | yes |
| `icon-32.png` | 32×32 | 6 (RGBA) | yes |
| `icon-16.png` | 16×16 | 6 (RGBA) | yes |
| `favicon-16.png` | 16×16 | 6 (RGBA) | yes |
| `favicon-32.png` | 32×32 | 6 (RGBA) | yes |
| `brand-logo-*.png` | 1024/512/256 wide | 6 (RGBA) | yes |
| `brand-mark-512.png` | 512×512 | 6 (RGBA) | yes |
| `splash-logo.png` | 1280×386 | 6 (RGBA) | yes |

### 7.2 ICO — structure

| File | Entries | Sizes |
| --- | --- | --- |
| `icon.ico` | 6 | 256, 128, 64, 48, 32, 16 |
| `favicon.ico` | 2 | 32, 16 |

### 7.3 SVG — XML validity

`icon.svg`, `brand-mark.svg`, `brand-mark-light.svg`, `brand-logo.svg`,
`brand-logo-light.svg`, `favicon.svg` all parse as **valid XML**. Vector sources
are retained for future editing.

### 7.4 Transparency & 16/32/256 scaling

All icon PNGs are RGBA with an alpha channel (transparent background); the
mark is drawn on transparency at every size, so 16×16, 32×32 and 256×256
retain the open-book / hexagon geometry without a baked background.

## 8. Brand component contract

`packages/workbench-ui/src/components/Brand.tsx` exports `BrandMark`,
`BrandWordmark`, `BrandLogo` with props `size`, `variant`
(`light` / `dark` / `auto`), `showWordmark`, `className`. Used by the Sidebar
and CloudConsole. No extra dependencies.

## 9. Commits (Phase A)

| Hash | Message |
| --- | --- |
| `5df94ad` | feat(ui): add read-only MCP status contract and Tauri command |
| `5c13df3` | feat(ui): add shared UI design-system primitives and icon set |
| `c1b277b` | feat(ui): add enterprise workbench shell with sidebar, topbar and theme context |
| `b5b686e` | feat(ui): add the 19 enterprise workbench pages |
| `273f499` | feat(ui): add design tokens and full stylesheet for the enterprise UI |

Brand commits (earlier, unchanged): `86c2600` (icon + integration),
`97ba835` (brand reports).

## 10. Modified / added files

See `docs/ui/RESEARCHFORGE_UI_PAGES_REPORT.md` §4–5 for the page inventory; the
full file list is:

**Added (UI):** `components/ui/{Button,Form,Overlay,Nav,Data,Flow}.tsx`,
`components/ui/index.ts`, `components/pages/Page.tsx`,
`components/pages/{Dashboard,Projects,Thesis,Writing,Literature,PdfReader,
Evidence,Research,Workflows,Review,Knowledge,Skills,Mcp,Market,Models,
AgentSettings,Runtime,Usage,Settings}.tsx`, `components/{Topbar,
WorkbenchContext}.tsx`, `lib/{icons,nav,router,useAsync}.tsx/.ts`.

**Modified:** `packages/workbench-ui/src/{Workbench.tsx,components/Sidebar.tsx,
index.ts,styles.css,tokens.css}`, `packages/contracts/ts/{client.ts,types.ts}`,
`apps/desktop/src/client.ts`, `apps/desktop/src-tauri/src/lib.rs`.

**Out of scope for the Phase A commits:** `apps/desktop/src-tauri/Cargo.{toml,lock}`,
`tauri.conf.json`, `evidence/*`, and the unrelated `rc2_*` scripts / `docs/audit`
files are owned by the separate 0.1.2-rc1 acceptance work (commit `60d7b0c`)
and were **not** included in the Phase A commits.

## 11. Acceptance summary

| Criterion | Result |
| --- | --- |
| TypeScript type check (desktop + web) | **PASS** |
| Front-end build (web + desktop) | **PASS** |
| Rust / Tauri `cargo check` | **PASS** |
| Tauri icon configuration | **PASS** (config + files verified) |
| SVG validity | **PASS** |
| PNG format / size / transparency | **PASS** |
| ICO format | **PASS** |
| 16/32/256 scaling | **PASS** |
| Windows installer build | **NOT EXECUTED — blocked** (no Tauri CLI, `bundle.active:false`) |
