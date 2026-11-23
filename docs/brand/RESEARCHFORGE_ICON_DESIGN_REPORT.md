# ResearchForge Icon Design Report

**Scheme D — Academic Publishing** · Application icon, favicon & mark
Version: 1.0 · 2026-11-23

---

## 1. Design Concept

The ResearchForge application icon is an original, geometry-first mark built from two
stacked elements on a Deep-Navy rounded-square field:

1. **An open book / paper spread** — two symmetric trapezoidal page leaves meeting at
   a central spine, drawn in Ivory with a Deep-Navy stroke and a rounded spine cap.
   This is the substrate of academic work: a thesis, a paper, an open book viewed from
   above.
2. **A research core** — a vertically-oriented hexagon in Champagne Gold sitting above
   the book, containing a smaller inner hexagon in Academic Blue. The nested hexagon is
   the "knowledge structure / validated research result" symbol.

The composition places the hexagon (the result) above the book (the work): research
outcome rising from the page.

### Why this satisfies the brief

| Requirement | How it is met |
| --- | --- |
| Abstract book / paper page | The two trapezoidal leaves + spine form an open book/paper spread. |
| Geometric knowledge structure | The nested hexagon is a pure geometric knowledge symbol. |
| Central research-result symbol | The gold outer hexagon + blue inner hexagon is the research core. |
| "R" integration (optional, not a plain letter) | Identity is carried by the book+hexagon form, not a literal "R" glyph. A plain letter R would be generic, hard to read at 16×16, and would read as a wordmark rather than a brand. |
| No robot avatar | No humanoid/robot imagery anywhere. |
| No cheap neon glow | Flat fills only; the only gradient is a subtle vertical gold fade on the outer hexagon in the inline React component (not a glow). |
| No copied logo | Original geometry; no resemblance to existing software marks. |
| No full text in the app icon | The square icon is the mark only; the wordmark is a separate lockup. |
| Independent brand recognition | The mark is recognisable on its own (as the favicon and sidebar mark prove). |
| Legible at 16×16 | Verified — see §4. |

## 2. Geometry Specification

Canvas: `viewBox="0 0 1024 1024"` for the square assets (icon, favicon, brand-mark).

```
Field:     rounded rect 0,0 → 1024,1024, rx=232, fill #172B4D   (icon / favicon only)

Left page leaf:  M512 812 L288 640 L288 472 L512 640 Z   fill #F7F5EF stroke #172B4D
Right page leaf: M512 812 L736 640 L736 472 L512 640 Z   fill #F7F5EF stroke #172B4D
Spine:           M512 640 L512 812                        stroke #172B4D, width 14, round cap

Outer hexagon:   points 512,196 642,266 642,438 512,510 382,438 382,266   fill #C5A46D
Inner hexagon:   points 512,270 579,304 579,376 512,410 445,376 445,304   fill #315C91
```

The wordmark lockup (`brand-logo.svg`) uses a 1700×512 canvas: the mark at `scale(0.5)`
on the left, and `ResearchForge` as text at x=592, `font-size=150`, `font-weight=700`,
`letter-spacing=1`, with `Research` in Ivory and `Forge` in Champagne Gold.

### Variants

- **Standard (dark field)** — Deep-Navy rounded-square field, Ivory pages. Used for the
  app icon, favicon, and dark-surface branding.
- **Brand-mark (no field)** — the mark alone on transparency, for the sidebar and
  light-surface use.
- **Light variant** — navy pages with an Ivory stroke, for light backgrounds where the
  standard mark would not contrast.

## 3. Rasterisation Method

There is no ImageMagick / Inkscape / cairosvg in this environment. PNGs are produced by
rendering the SVG through a headless Chromium (Microsoft Edge) screenshot, using a
**dual-background alpha solve** (`scripts/brand/render_brand.py`):

- Each SVG is rendered twice over two contrasting solid backgrounds (magenta and cyan).
- For every pixel, `O = a·C + (1-a)·B`, so with two backgrounds the coverage alpha `a`
  is solved exactly, then the colour is recovered.
- A near-transparent snap (`a < 16/255 → 0`) removes rasterisation residue so icon
  corners stay clean at 16×16.

**ICO generation** emits **uncompressed DIB/BMP entries** (BITMAPINFOHEADER + bottom-up
BGRA + 1bpp AND mask), 32 bpp with alpha. This is required because Windows `rc.exe`
rejects PNG-compressed ICO entries (RC2176), and Tauri's `winres` embeds the ICO
verbatim — a PNG-in-ICO would be a hard build failure.

No SVG was renamed to fake a PNG or ICO; every raster file is a genuine render.

## 4. Verification Results

### 4.1 SVG validity

All six SVG sources parsed as well-formed XML (`xml.etree.ElementTree`):

```
OK  brand-logo-light.svg   root=svg  nodes=10
OK  brand-logo.svg         root=svg  nodes=10
OK  brand-mark-light.svg   root=svg  nodes=6
OK  brand-mark.svg         root=svg  nodes=6
OK  favicon.svg            root=svg  nodes=7
OK  icon.svg               root=svg  nodes=7
SVG RESULT: PASS
```

`python scripts/brand/render_brand.py --check` → **CHECK PASS**

### 4.2 PNG format, size & transparency

Every PNG is **RGBA**, exact target size, with **transparent corners**:

```
icon-16.png    16x16   RGBA  corners transparent  opaque 252px   (98.4%)
icon-32.png    32x32   RGBA  corners transparent  opaque 994px   (97.1%)
icon-48.png    48x48   RGBA  corners transparent  opaque 2234px  (97.0%)
icon-64.png    64x64   RGBA  corners transparent  opaque 3954px  (96.5%)
icon-128.png   128x128 RGBA  corners transparent  opaque 15714px (95.9%)
icon-256.png   256x256 RGBA  corners transparent  opaque 62783px (95.8%)
icon-512.png   512x512 RGBA  corners transparent  opaque 250848px(95.7%)
icon-1024.png  1024x1024 RGBA corners transparent  opaque 1002902px(95.6%)
favicon-16/32 16/32    RGBA  corners transparent
brand-mark-128/256/512 + light  variants  RGBA  corners transparent
brand-logo-1024/512/256 + light variants  RGBA
ALL ASSET CHECKS PASS
```

### 4.3 ICO format

```
icon.ico:      [256, 128, 64, 48, 32, 16] entries, 32bpp DIB (alpha), uncompressed -> PASS
favicon.ico:   [32, 16] entries, 32bpp DIB (alpha), uncompressed -> PASS
```

Each entry is a `BITMAPINFOHEADER` (40-byte), uncompressed (compression = 0),
bottom-up (`bi_h == 2·entry_h`), 1 plane, 32 bpp — the form `rc.exe` and Tauri accept.

### 4.4 16×16 / 32×32 / 256×256 scaling check

A contact sheet rendered the icon at 16, 32, 64, 128, 256, 512 and 1024 on both Ivory
and Deep-Navy backgrounds (`.work/brand-scale-view.png`). At every size the gold
hexagon + blue inner hexagon + open book remain distinct; the 16×16 render keeps the
icon recognisable (hexagon core + book silhouette) with clean transparent corners.

### 4.5 EXE resource embedding (Windows)

The release EXE was rebuilt and its embedded `RT_ICON` resources were compared
byte-for-byte against the regenerated `icon.ico` (`pefile`, `.work/verify_exe_icon.py`):

```
EXE RT_ICON entries: (256,270376) (128,67624) (64,16936) (48,9640) (32,4264) (16,1128)
ICO blob sizes:      270376 67624 16936 9640 4264 1128
  icon 256x256 blob=270376B -> EXE id 1 [MATCH]
  icon 128x128 blob=67624B  -> EXE id 2 [MATCH]
  icon 64x64  blob=16936B  -> EXE id 3 [MATCH]
  icon 48x48  blob=9640B   -> EXE id 4 [MATCH]
  icon 32x32  blob=4264B   -> EXE id 5 [MATCH]
  icon 16x16  blob=1128B   -> EXE id 6 [MATCH]
RESULT: PASS
```

All six icon blobs are embedded in the EXE and byte-identical to the brand `icon.ico`.

## 5. Asset Sizes

| Asset | Size | Notes |
| --- | --- | --- |
| `icon.ico` | 370070 B | 256/128/64/48/32/16, uncompressed DIB |
| `icon-1024.png` | 30490 B | full-resolution source render |
| `icon-512.png` | 13872 B | |
| `icon-256.png` | 6352 B | |
| `icon-128.png` | 3341 B | |
| `icon-64.png` | 1693 B | |
| `icon-48.png` | 1349 B | |
| `icon-32.png` | 899 B | |
| `icon-16.png` | 443 B | |
| `favicon.ico` | 5430 B | 32/16 |
| `favicon.svg` | 688 B | |
| `favicon-32.png` | 899 B | |
| `favicon-16.png` | 443 B | |
| `brand-mark-512.png` | 10488 B | mark, no field |
| `brand-mark-256.png` | 4822 B | |
| `brand-mark-128.png` | 2413 B | |
| `brand-mark-light-512/256/128.png` | 10200/4767/2442 B | light variant |
| `brand-logo-1024.png` | 20798 B | mark + wordmark |
| `brand-logo-512.png` | 10021 B | |
| `brand-logo-256.png` | 4968 B | |
| `brand-logo-light-1024/512/256.png` | 20814/10278/5132 B | |
| `splash-logo.png` | 26592 B | 1280 px wide, see Integration Report §7 |

Full path for every asset: `packages/workbench-ui/src/assets/brand/<name>`.

## 6. Source Files (editable)

The SVG sources are the master files and are preserved for future edits:

- `icon.svg` — square app icon (navy field + mark)
- `favicon.svg` — square favicon (same as icon)
- `brand-mark.svg` — standalone mark (dark/ivory pages)
- `brand-mark-light.svg` — standalone mark (navy pages)
- `brand-logo.svg` — mark + wordmark (dark)
- `brand-logo-light.svg` — mark + wordmark (light)

Re-render after editing: `python scripts/brand/render_brand.py` (regenerates all PNGs
and ICOs, then runs the built-in checks).
