# ResearchForge UI Design System

**Project:** ResearchForge Enterprise UI 2.0
**Scope:** Shared React/TypeScript design system in `@rf/workbench-ui`
**Status:** Implemented and shipped (Phase A)

This document is the single reference for the Enterprise 2.0 look. Every colour,
type scale, spacing value and component is defined once in the package and consumed
by the shell and all 19 pages. A future brand or theme refresh is a change to
`tokens.css` and the shared components only — no page-level hard-coding.

---

## 1. Design intent

The visual language targets **academic-publishing, enterprise-grade software**:
rigorous, trustworthy, calm and long-lived. It deliberately avoids consumer
"neon", flat single-hue dashboards and decorative effects.

- **Primary surface is light** (ivory `#F7F5EF` family) by default.
- **Dark mode is a first-class theme**, not an invert; it remaps the same
  semantic tokens onto a deep-navy shell so the enterprise identity is preserved.
- **One accent (champagne gold `#C5A46D`)** is reserved for the brand mark, key
  data points and active states — never used as a generic highlight wash.

## 2. Location

| Role | Path |
| --- | --- |
| Design tokens | `packages/workbench-ui/src/tokens.css` |
| Stylesheet | `packages/workbench-ui/src/styles.css` |
| Components | `packages/workbench-ui/src/components/ui/` |
| Pages | `packages/workbench-ui/src/components/pages/` |
| Shared lib (icons, nav, router, async) | `packages/workbench-ui/src/lib/` |
| Package entry point | `packages/workbench-ui/src/index.ts` |

## 3. Colour system

### 3.1 Brand palette (canonical)

| Token | Value | Role |
| --- | --- | --- |
| `--rf-navy` | `#172B4D` | Primary brand / deep navy |
| `--rf-blue` | `#315C91` | Academic blue (secondary / accent actions) |
| `--rf-ivory` | `#F7F5EF` | Ivory surface |
| `--rf-gold` | `#C5A46D` | Champagne-gold accent |
| `--rf-gray` | `#293447` | Grey-blue text |

### 3.2 Semantic tokens (light `:root`)

| Group | Tokens |
| --- | --- |
| Surfaces | `--bg #f5f7fa`, `--bg-elev #ffffff`, `--panel #ffffff`, `--panel-2 #f8fafc`, `--panel-3 #eef2f7`, `--panel-hover #f1f5fa`, `--inset #f4f6f9` |
| Lines | `--line #e3e8ef`, `--line-strong #cbd5e1`, `--line-faint #eef1f6` |
| Text | `--text #293447`, `--text-dim #788497`, `--text-mute #9aa5b5`, `--text-on-brand #ffffff` |
| Accent | `--accent #315c91`, `--accent-hover #274a78`, `--accent-soft`, `--accent-dim` |
| Status | `--ok #168568`, `--warn #d69a36`, `--bad #d9534f`, `--info #315c91`, `--mute #9aa5b5` (each with a `-soft`) |

### 3.3 Dark theme (`[data-theme="dark"]`)

The same semantic names are remapped to a deep-navy shell (`--bg #0f1620`,
`--panel #161f2b`, `--text #e7ecf3`). Brand becomes a lighter blue
(`--brand #6fa0dc`) for contrast on dark, and gold lightens to `#d8b577`.
Status colours shift slightly warmer for dark-surface legibility. No second
stylesheet is required — components read only semantic tokens.

## 4. Typography

| Token | Value | Use |
| --- | --- | --- |
| `--sans` | system stack incl. Segoe UI / Microsoft YaHei / PingFang SC | UI text |
| `--mono` | Cascadia Mono / JetBrains Mono / Consolas | code, logs, IDs |
| `--fs-xs` … `--fs-3xl` | 11.5 → 28 px | compact labels through page titles |
| `--lh-tight` / `--lh-body` | 1.35 / 1.6 | headings / body |

## 5. Spacing, layout, radius, shadow

- **Spacing scale:** `--sp-1` 4px → `--sp-8` 32px (4/6/8/12/16/20/24/32).
- **Layout:** `--sidebar-w 252px`, `--sidebar-w-collapsed 68px`, `--topbar-h 56px`,
  `--inspector-w 344px`, `--content-max 1440px`.
- **Radius:** `--radius-xs 4px`, `--radius-sm 6px`, `--radius 10px`,
  `--radius-lg 14px`, `--radius-pill 999px`.
- **Shadow:** `--shadow-xs` → `--shadow-lg`, all tinted with navy so surfaces
  read consistently in both themes.
- **Motion:** `--ease cubic-bezier(0.22, 0.61, 0.36, 1)`, `--dur-fast 120ms`,
  `--dur 180ms`.
- **Focus ring:** `--focus-ring 0 0 0 3px rgba(49,92,145,.35)` (bluer in dark).

## 6. Component inventory

Design-system primitives live in `components/ui/` and are re-exported from the
package entry point.

| Module | Exports |
| --- | --- |
| `Button` | `Button`, `IconButton` (+ `ButtonVariant`, `ButtonSize`) |
| `Form` | `Field`, `Input`, `Select`, `SearchBar`, `FileUpload` |
| `Overlay` | `Dialog`, `ConfirmDialog`, `Dropdown`, `Tooltip`, `Toast` |
| `Nav` | `Tabs`, `Breadcrumb` |
| `Data` | `Table`, `DataCard`, `StatusBadge`, `ProgressBar`, `EmptyState`, `LoadingState`, `ErrorState` |
| `Flow` | `TaskTimeline`, `AgentStatus` |

Page-building blocks (`components/pages/Page.tsx`):

| Export | Use |
| --- | --- |
| `PageHeader` / `PageBody` | Consistent title/subtitle/action row + content frame |
| `PageGrid` | Responsive multi-column layout |
| `StatCard` | KPI tile |
| `SectionTitle` | In-page section heading |
| `DevStatus` | Honest "backend not wired" badge for dev surfaces |
| `LiveGuard` | Renders `EmptyState`/prompt when no live client is present |

Supporting lib (`lib/`): `icons.tsx` (inline currentColor stroke icon set),
`nav.ts` (sidebar nav model), `router.ts` (hash router), `useAsync.ts`
(data-loading hook), `format.ts` (formatting helpers).

## 7. Icons

The workbench uses an **inline 24×24 stroke icon set** (`lib/icons.tsx`, ~60
glyphs) drawn with `currentColor`, so icons inherit text colour and stay crisp
at 12–20px without an icon font or extra dependency. The brand mark is
**intentionally not** part of this set — it is the SVG mark from
`components/Brand.tsx` (see `docs/brand/RESEARCHFORGE_BRAND_GUIDELINES.md`),
never a glyph.

## 8. Theme application

`Workbench.tsx` owns theme state, persists it to `localStorage` under
`rf-workbench-theme`, sets `data-theme` on `document.documentElement`, and
propagates it to the shell. `tokens.css` reacts via `[data-theme="dark"]`, so the
light/dark switch restyles the whole app with no per-component logic. The
`BrandMark`/`BrandLogo` `variant="auto"` follows `prefers-color-scheme` when
theme is not explicitly set.

## 9. Brand integration

Brand components (`BrandMark`, `BrandWordmark`, `BrandLogo`) are part of the
same package and share the token palette:

- `Sidebar.tsx` renders the mark + wordmark at the top of the navigation.
- `CloudConsole.tsx` renders the mark in the header and the full logo in the
  sign-in / branded surface.

They accept `size`, `variant` (`light` / `dark` / `auto`), `showWordmark` and
`className`, matching the shared component contract used across the app.

## 10. Versioning / extension rules

- Add a colour by defining a **semantic** token in `tokens.css`; do not hard-code
  hex values in components or pages.
- New pages must render through `PageHeader`/`PageBody` and the `ui/*`
  primitives so spacing, colour and density stay consistent.
- Dark mode must be preserved by using semantic tokens only (no fixed light
  colours baked into a component).
