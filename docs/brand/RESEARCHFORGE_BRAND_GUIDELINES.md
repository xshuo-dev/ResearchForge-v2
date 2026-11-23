# ResearchForge Brand Guidelines

**Scheme D — Academic Publishing**
Brand positioning: AI Academic Research & Writing Agent
Version: 1.0 · 2026-11-22

---

## 1. Brand Positioning

ResearchForge is an enterprise-grade AI agent for academic research and writing. The
visual identity must read as **academically rigorous, professionally trustworthy,
enterprise-grade, and quietly elegant**, with long-term recognisability.

The design direction (Scheme D, Academic Publishing) deliberately avoids the two
cliché visual languages common to AI tools — robot avatars and cheap neon glow — and
instead anchors the brand in the world of scholarly publishing.

## 2. Design Direction

| Dimension | Choice |
| --- | --- |
| Direction | Academic Publishing |
| Core motifs | Abstract book / paper page, geometric knowledge structure, research-result core |
| Letter integration | No literal "R" glyph — identity is built from the book + hexagon composition (a plain letter R would be generic and would not scale or read as a brand) |
| Silhouette | Geometry-first, flat, no gradients-as-decoration, no glow |
| Scalability target | Recognisable down to 16×16 px |

## 3. Logo System

### 3.1 Brand Mark (standalone graphic)

The mark is a two-part geometric composition on a 1024×1024 canvas:

1. **Open book / paper spread** — two symmetric trapezoidal page leaves meeting at a
   central spine, drawn in the page colour with a spine stroke. This reads as an open
   paper, a thesis, or a book viewed from above — the substrate of academic work.
2. **Research core** — a vertically-oriented hexagon (champagne gold) sitting above the
   book, containing a smaller inner hexagon (academic blue). The hexagon is the
   "knowledge structure / research result" symbol; the nested core suggests a
   distilled, validated finding.

The composition stacks the hexagon (result) above the book (work): the outcome of
research, rising from the page. It is flat, geometric, and symmetric, so it holds up at
very small sizes.

### 3.2 Wordmark

`ResearchForge` set in a system sans stack (Segoe UI / Microsoft YaHei), weight 700,
tracking +0.5px. `Research` is set in the text colour; `Forge` is set in champagne
gold. The gold terminal gives the wordmark a single point of brand colour without
needing a graphic.

### 3.3 Brand Logo (mark + wordmark)

The full logo places the mark at the left and the wordmark to its right on a common
baseline, in a single horizontal lockup. The mark is sized relative to the wordmark
(wordmark cap-height ≈ 0.42× mark size) so the pair stays balanced at every size.

### 3.4 Design Rationale

- **Distinctive, not derivative** — the open-book-plus-hexagon form is original and
  does not mimic any existing software logo.
- **Brand-colour, not decoration** — the palette is applied as flat fills; the only
  "effect" is a subtle vertical gold gradient on the outer hexagon in the inline React
  component (kept subtle, never a neon glow).
- **Scalable** — all geometry is built from straight polygons and trapezoids, so the
  mark remains legible at 16×16 (verified, see the Icon Design Report).
- **No text in the app icon** — the application icon is the mark on a deep-navy rounded
  square; no wordmark is baked into the square icon.

## 4. Color System

| Token | Name | Hex | Role |
| --- | --- | --- | --- |
| `--rf-navy` | Deep Navy | `#172B4D` | Primary — icon field, dark-surface branding |
| `--rf-blue` | Academic Blue | `#315C91` | Secondary — inner hexagon, links/accents |
| `--rf-ivory` | Ivory | `#F7F5EF` | Background — page leaves, light surfaces |
| `--rf-gold` | Champagne Gold | `#C5A46D` | Accent — research core, wordmark terminal |
| `--rf-gray` | Dark Gray-Blue | `#293447` | Text |

**Usage rules**

- Deep Navy is the anchor. The application icon uses a Deep-Navy field with Ivory
  pages so the mark is always legible against the OS chrome.
- Champagne Gold is used sparingly — the hexagon and the `Forge` terminal — to carry
  brand recognition. Do not use gold as a general UI accent.
- Academic Blue is the functional secondary for interactive/accent elements.
- Ivory is the light background token; it pairs with Deep Navy text.

**Contrast notes**

- Ivory (`#F7F5EF`) on Deep Navy (`#172B4D`): luminance ratio ≈ 11.6:1 (AAA).
- Deep Navy on Ivory: ≈ 11.6:1 (AAA).
- Champagne Gold (`#C5A46D`) on Deep Navy: ≈ 4.6:1 (AA for large text/graphics).
- Dark Gray-Blue (`#293447`) on Ivory: ≈ 12.5:1 (AAA).

## 5. Typography

- **Wordmark / display**: `-apple-system, "Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif`, weight **700**, tracking **+0.5px**.
- Body text in the product continues to use the existing UI stack; the brand does not
  introduce a new body typeface.

## 6. Usage Rules

### 6.1 Clear space & minimum size

- Keep clear space equal to the height of the inner hexagon on all sides of the mark.
- **Minimum mark size**: 16×16 px (below this, use the favicon set only).
- **Minimum wordmark**: 12 px cap-height for `ResearchForge`.
- **Minimum full logo**: 24 px mark height.

### 6.2 Do / Don't

**Do**

- Use the mark on Deep-Navy or Ivory fields.
- Use the `dark` variant on dark surfaces and the `light` variant on light surfaces
  (or `auto` to follow `prefers-color-scheme`).
- Keep the mark's geometry unmodified; scale uniformly.

**Don't**

- Don't recolour the mark arbitrarily or drop the inner hexagon.
- Don't add glow, shadows, gradients-as-decoration, or outlines.
- Don't put the full wordmark inside the square application icon.
- Don't stretch, rotate, or crop the mark.
- Don't substitute emoji or placeholder graphics for the brand mark.

## 7. Variants

| Variant | Field / page colour | Use |
| --- | --- | --- |
| **dark** | Ivory pages, navy stroke — for near-black shells | Sidebar, topbar, app icon context |
| **light** | Navy pages, ivory stroke — for light surfaces | Light-mode branding |
| **auto** | Follows `prefers-color-scheme` | Reusable components |

Both SVG sources and PNG renders exist for each variant (see the Asset Integration
Report for the full inventory).

## 8. Asset Inventory

All brand assets live in `packages/workbench-ui/src/assets/brand/`. See
`RESEARCHFORGE_ASSET_INTEGRATION_REPORT.md` for the complete, path-by-path inventory
and the verification results.
