# ResearchForge Asset Integration Report

**Scheme D — Academic Publishing** · Full-project integration & build verification
Version: 1.0 · 2026-11-23

---

## 1. Summary

Brand assets for Scheme D (Academic Publishing) were generated, integrated into the
React front-end and the Tauri 2 desktop shell, and verified end-to-end. All brand files
were committed to the `codex/brand-icon-redesign` branch.

- Brand commit: **`86c2600`** — `feat(brand): Scheme D academic-publishing icon + full-project integration`
- Branch: `codex/brand-icon-redesign` (base: `fix/thesis-workspace-delivery-rc1` @ `b0d8566`)

## 2. Brand Asset Directory

All assets live in a single, unified brand directory:

```
packages/workbench-ui/src/assets/brand/
```

Full inventory (31 files) is enumerated in `RESEARCHFORGE_ICON_DESIGN_REPORT.md` §5.
SVG sources are the editable masters; PNGs and ICOs are genuine renders (no renamed
SVGs).

## 3. React Integration

### 3.1 Reusable brand components — `packages/workbench-ui/src/components/Brand.tsx`

Exports `BrandMark`, `BrandWordmark`, `BrandLogo`, and the `BrandVariant` type.

| Prop | Type | Default | Description |
| --- | --- | --- | --- |
| `size` | `number` | `32` (mark/logo), `16` (wordmark) | pixel size |
| `variant` | `"light" \| "dark" \| "auto"` | `"dark"` | Palette variant; `auto` follows `prefers-color-scheme` |
| `showWordmark` | `boolean` | `true` | `BrandLogo` only — include the wordmark |
| `className` | `string` | — | Optional class |

The mark is authored as **inline SVG** so it stays crisp at any size and needs no
external asset at runtime. No new dependencies were introduced. The components are
exported from the package barrel in `packages/workbench-ui/src/index.ts`.

### 3.2 Design tokens — `packages/workbench-ui/src/tokens.css`

Added CSS custom properties under the brand comment:

```css
--rf-navy:  #172b4d;
--rf-blue:  #315c91;
--rf-ivory: #f7f5ef;
--rf-gold:  #c5a46d;
--rf-gray:  #293447;
```

### 3.3 Brand styles — `packages/workbench-ui/src/styles.css`

- `.brand-mark` repurposed from the old gradient "RF" tile to `display:block; flex:0 0 auto`
  so it hosts the inline SVG mark.
- Added `.rf-brand`, `.rf-brand-wordmark` helpers; restructured `.brand-text` to a column
  flex; `.topbar-brand` made `inline-flex` so the mark + wordmark align.

### 3.4 Sidebar — `packages/workbench-ui/src/components/Sidebar.tsx`

Replaced the old text "RF" tile and plain `<strong>ResearchForge</strong>` with
`<BrandMark variant="dark" size={32} />` and `<BrandWordmark variant="dark" size={13.5} />`.

### 3.5 Dashboard topbar — `packages/workbench-ui/src/Workbench.tsx`

Replaced the text-only `<span className="topbar-brand">ResearchForge Desktop</span>`
with `<BrandLogo variant="dark" showWordmark className="topbar-brand" />`.

### 3.6 Cloud console / login — `packages/workbench-ui/src/cloud/CloudConsole.tsx`

- Top bar mark replaced with `<BrandMark variant="dark" size={22} />`.
- Login panel gained `<BrandLogo variant="dark" showWordmark size={40} />` above the
  "登录控制台" heading, so the **login page carries the full brand lockup**.

### 3.7 Visual verification (rendered)

The built web app was served and screenshotted with headless Edge:

- **Dashboard** (`/`): sidebar mark and topbar mark+wordmark both render correctly.
- **Login** (`/cloud/`): the `BrandLogo` lockup renders above the login form.

## 4. Favicon Integration (Web + Desktop)

`apps/web/scripts/build.mjs` and `apps/desktop/scripts/build.mjs` were both patched:

1. The generated `index.html` now includes four favicon `<link>` tags:

```html
<link rel="icon" href="./favicon.ico" />
<link rel="icon" type="image/svg+xml" href="./favicon.svg" />
<link rel="icon" type="image/png" sizes="32x32" href="./favicon-32.png" />
<link rel="icon" type="image/png" sizes="16x16" href="./favicon-16.png" />
```

2. After the bundle, the four favicon assets are copied from the brand directory into
   `dist/` next to `index.html`, so the links resolve.

Verified in both builds: `apps/web/dist/` and `apps/desktop/dist/` each contain
`favicon.ico`, `favicon.svg`, `favicon-32.png`, `favicon-16.png`, and `index.html`
contains the four `<link>` tags.

## 5. Tauri 2 / Windows Integration

### 5.1 Icon configuration — `apps/desktop/src-tauri/tauri.conf.json`

```json
"bundle": {
  "active": false,
  "targets": "all",
  "icon": ["icons/icon.ico", "icons/icon.png"]
}
```

The configured icons are `apps/desktop/src-tauri/icons/icon.ico` and
`apps/desktop/src-tauri/icons/icon.png`, both replaced with the new Scheme D assets
(the `.ico` grew from 6660 B to 370070 B; the `.png` from 3024 B to 13872 B).

### 5.2 EXE resource embedding

Because `bundle.active` is `false`, the desktop EXE is produced directly by
`cargo build --release` (Tauri embeds the ICO into the PE `RT_ICON` resources at
compile time). The release EXE was rebuilt and its embedded icon blobs verified
byte-for-byte against `icon.ico` — **all six sizes MATCH (see Icon Design Report §4.5)**.
This confirms the **EXE and shortcut icon** carry the unified brand icon.

### 5.3 Installer / bundle

`bundle.active` is `false` in this project's Tauri config, so the NSIS installer is not
produced by the standard build. The EXE icon is the authoritative Windows icon; the
configured `bundle.icon` list is in place and correct, so enabling bundling would use
the same icon. **The full installer build was NOT executed** (not part of this project's
build) — reported honestly, not marked PASS.

## 6. Build & Type-Check Results

All executed in `E:\ResearchForge`:

| Check | Command | Result |
| --- | --- | --- |
| TypeScript type check | `npm run typecheck` | **PASS** (desktop + web tsconfig, no errors) |
| Web build | `npm run build:web` | **PASS** (`dist/app.js` 7648280 B, `dist/app.css` 103522 B) |
| Desktop build | `npm run build:desktop` | **PASS** (`dist/app.js` 7447075 B, `dist/app.css` 103522 B) |
| Cargo release build | `cargo build --release --offline` (in `apps/desktop/src-tauri`) | **PASS** (`Finished release profile`, EXE 4992512 B) |
| EXE icon embedding | `.work/verify_exe_icon.py` (pefile) | **PASS** (6/6 RT_ICON blobs byte-match `icon.ico`) |
| Asset checks | `.work/verify_assets.py` | **PASS** (PNG RGBA/size/corners + ICO format) |
| SVG validity | `scripts/brand/render_brand.py --check` | **PASS** (`CHECK PASS`) |

No build or business-logic regressions: the Agent Runtime, model calls, thesis
generation, database and API logic were not modified.

## 7. Unfinished / Blocked Items

1. **Native splash screen — not wired.** `splash-logo.png` (1280 px wide) was generated,
   but Tauri 2 has no native splash-screen configuration in this project and the app
   opens directly into the Workbench. The asset is delivered and documented, but it is
   **not shown as a launch splash**. Wiring it would require a custom splash window or a
   pre-load HTML overlay, which is outside the current build.
2. **Full NSIS installer build — not executed.** `bundle.active` is `false`; the
   installer is not part of this project's build. The EXE icon (the Windows-visible
   icon) is verified; the installer package itself was not built.
3. **Installer / shortcut icon** — the shortcut icon is sourced from the EXE's embedded
   resources (verified). No separate `.desktop`/shortcut `.ico` file is produced by this
   build.

## 8. Modified & Added Files

Brand commit `86c2600` (43 files, +552 / −15):

**Added**
- `packages/workbench-ui/src/assets/brand/` (31 brand assets: 6 SVG, 22 PNG, 2 ICO)
- `packages/workbench-ui/src/components/Brand.tsx`
- `scripts/brand/render_brand.py`

**Modified**
- `packages/workbench-ui/src/tokens.css` — brand CSS tokens
- `packages/workbench-ui/src/styles.css` — brand component classes
- `packages/workbench-ui/src/index.ts` — export brand components
- `packages/workbench-ui/src/components/Sidebar.tsx` — sidebar brand
- `packages/workbench-ui/src/Workbench.tsx` — dashboard topbar brand
- `packages/workbench-ui/src/cloud/CloudConsole.tsx` — cloud topbar + login brand
- `apps/desktop/scripts/build.mjs` — favicon links + copy
- `apps/web/scripts/build.mjs` — favicon links + copy
- `apps/desktop/src-tauri/icons/icon.ico`, `apps/desktop/src-tauri/icons/icon.png` — Windows icon

**Not part of the brand commit (left unstaged)**
- `apps/desktop/src-tauri/Cargo.toml`, `Cargo.lock`, `tauri.conf.json` — an unrelated
  `0.1.1-rc1 → 0.1.2-rc1` version bump.
- `evidence/*` — unrelated evidence regeneration.

## 9. Deliverables Checklist

| Deliverable | Status | Location |
| --- | --- | --- |
| Main logo (mark + wordmark) | Done | `brand-logo.svg` / `brand-logo-*.png` + `BrandLogo` |
| Standalone graphic logo | Done | `brand-mark.svg` / `brand-mark-*.png` + `BrandMark` |
| Windows `.ico` | Done | `icon.ico` (embedded in EXE, verified) |
| PNG 1024/512/256/128/64/32/16 | Done | `icon-*.png` |
| SVG vector sources | Done | `icon.svg`, `brand-mark.svg`, `brand-logo.svg`, `favicon.svg`, + light variants |
| Favicon | Done | `favicon.svg`, `favicon.ico`, `favicon-32/16.png` |
| Login-page brand | Done | `CloudConsole.tsx` login panel `BrandLogo` |
| Splash brand | Asset done, not wired | `splash-logo.png` (see §7) |
| Dark background version | Done | `brand-mark-light`/`brand-logo-light` + `variant="dark"` |
| Light background version | Done | `brand-mark.svg`/`brand-logo.svg` + `variant="light"` |
| Reusable brand components | Done | `Brand.tsx` (`BrandMark`/`BrandWordmark`/`BrandLogo`) |
| Web + desktop favicon | Done | both `build.mjs` patched & verified |
| EXE / shortcut icon | Done | `icon.ico` embedded, verified |
| Build verification | Done | typecheck, web, desktop, cargo all PASS |
