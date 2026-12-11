#!/usr/bin/env python3
"""ResearchForge brand asset renderer (Scheme D - Academic Publishing).

Rasterises the SVG brand sources to PNG and ICO using a headless Chromium (Edge)
render, then validates the outputs.

Why Edge: this sandbox has no ImageMagick / Inkscape / cairosvg, but a Chromium
binary is present. SVG -> PNG goes through `msedge --headless --screenshot`.

Transparency: a headless screenshot composites the page onto a solid background,
so a single render cannot produce alpha. We render each SVG twice over two
contrasting backgrounds (magenta and cyan) and solve the coverage alpha exactly:

    O1 = a*C + (1-a)*B1
    O2 = a*C + (1-a)*B2
    => (1-a) = (O2 - O1) / (B2 - B1)

The ICO writer emits uncompressed DIB/BMP entries (BITMAPINFOHEADER + bottom-up
BGRA + 1bpp AND mask). Windows' `rc.exe` rejects PNG-compressed ICO entries with
RC2176, and Tauri's winres embeds the ICO verbatim, so PNG-in-ICO is a hard fail.

Usage:
    python scripts/brand/render_brand.py            # render all assets
    python scripts/brand/render_brand.py --check    # validate only
"""

from __future__ import annotations

import argparse
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
BRAND = REPO / "packages" / "workbench-ui" / "src" / "assets" / "brand"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BG_KEY = (255, 0, 255)   # magenta
BG_ALT = (0, 255, 255)   # cyan

# (svg source, output prefix, width, height-or-None)
SQUARE_ASSETS = [
    ("icon.svg", "icon", None),          # app icon, full-bleed square
    ("brand-mark.svg", "brand-mark", None),
    ("brand-mark-light.svg", "brand-mark-light", None),
]
LOGO_ASSETS = [
    ("brand-logo.svg", "brand-logo", None),
    ("brand-logo-light.svg", "brand-logo-light", None),
]
FAVICON_ASSETS = [
    ("favicon.svg", "favicon", None),
]

ICO_SIZES = [256, 128, 64, 48, 32, 16]
FAVICON_ICO_SIZES = [32, 16]
ICO_PNG_SIZES = [1024, 512, 256, 128, 64, 48, 32, 16]
MARK_PNG_SIZES = [512, 256, 128]
LOGO_PNG_SIZES = [1024, 512, 256]
FAVICON_PNG_SIZES = [32, 16]
SPLASH_WIDTH = 1280


def read_svg(name: str) -> str:
    return (BRAND / name).read_text(encoding="utf-8")


def view_box(svg: str) -> tuple[float, float]:
    root = ET.fromstring(svg)
    vb = root.get("viewBox") or "0 0 1024 1024"
    parts = [float(p) for p in vb.replace(",", " ").split()]
    return parts[2], parts[3]


def _render_once(svg: str, width: int, height: int, bg: tuple[int, int, int], tmp: Path) -> Image.Image:
    html = (
        "<!doctype html><html><head><meta charset=\"utf-8\"><style>"
        "html,body{margin:0;padding:0;background:rgb(%d,%d,%d);overflow:hidden}"
        ".stage{width:%dpx;height:%dpx;line-height:0}"
        "svg{width:100%%;height:100%%;display:block}"
        "</style></head><body><div class=\"stage\">%s</div></body></html>"
    ) % (bg[0], bg[1], bg[2], width, height, svg)
    page = tmp / "page.html"
    page.write_text(html, encoding="utf-8")
    shot = tmp / "shot.png"
    cmd = [
        EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--force-device-scale-factor=1", f"--window-size={width},{height}",
        "--virtual-time-budget=2000", f"--screenshot={shot}", page.as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not shot.exists():
        raise RuntimeError(f"Edge render failed for {width}x{height}: {proc.stderr[-400:]}")
    return Image.open(shot).convert("RGB")


def rasterize(svg: str, out_png: Path, width: int, height: int | None = None) -> None:
    """Render an SVG to an RGBA PNG with correct alpha via dual-background solve."""
    if height is None:
        vw, vh = view_box(svg)
        height = max(1, round(width * vh / vw))
    im1 = np.asarray(_render_once(svg, width, height, BG_KEY, _TMP), dtype=np.float32)
    im2 = np.asarray(_render_once(svg, width, height, BG_ALT, _TMP), dtype=np.float32)
    b1 = np.array(BG_KEY, dtype=np.float32)
    b2 = np.array(BG_ALT, dtype=np.float32)
    # channels where B2-B1 != 0 (red and green here)
    d_bg = b2 - b1
    diff = im2 - im1
    denom = np.where(np.abs(d_bg) < 1e-6, np.nan, d_bg)
    one_minus_a = diff / denom
    a = 1.0 - np.nanmean(one_minus_a, axis=2)
    a = np.clip(a, 0.0, 1.0)
    # Snap near-transparent residue (rasterisation + alpha-solve artefacts, most
    # visible at 16x16) to fully transparent so icon corners stay clean.
    snap = a < (16.0 / 255.0)
    a[snap] = 0.0
    eps = 1e-6
    color = (im1 - (1.0 - a)[..., None] * b1) / np.maximum(a[..., None], eps)
    color = np.clip(color, 0, 255)
    color[snap] = 0.0
    out = np.dstack([color, a * 255.0]).astype(np.uint8)
    Image.fromarray(out, "RGBA").save(out_png)


_TMP = Path(tempfile.mkdtemp(prefix="rf-brand-"))


def png_to_dib(im: Image.Image) -> bytes:
    """Convert an RGBA PIL image to an uncompressed 32bpp DIB/BMP blob."""
    im = im.convert("RGBA")
    w, h = im.size
    arr = np.asarray(im)
    bgra = np.ascontiguousarray(arr[:, :, ::-1])            # RGBA -> BGRA
    xor = np.ascontiguousarray(bgra[::-1, :, :]).tobytes()  # bottom-up rows
    row_bytes = ((w + 31) // 32) * 4
    mask = b"\x00" * (row_bytes * h)                        # fully visible
    header = struct.pack(
        "<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(xor) + len(mask), 0, 0, 0, 0
    )
    return header + xor + mask


def build_ico(entries: list[tuple[int, Image.Image]], out_path: Path) -> None:
    """Write a multi-resolution ICO with uncompressed DIB entries."""
    blobs = [(size, png_to_dib(im)) for size, im in entries]
    count = len(blobs)
    offset = 6 + 16 * count
    header = struct.pack("<HHH", 0, 1, count)
    directory = b""
    data = b""
    for size, blob in blobs:
        wh = size if size < 256 else 0
        directory += struct.pack("<BBBBHHII", wh, wh, 0, 0, 1, 32, len(blob), offset)
        data += blob
        offset += len(blob)
    out_path.write_bytes(header + directory + data)


def render_all() -> None:
    for name, prefix, _ in SQUARE_ASSETS:
        svg = read_svg(name)
        for size in (ICO_PNG_SIZES if prefix == "icon" else MARK_PNG_SIZES):
            rasterize(svg, BRAND / f"{prefix}-{size}.png", size)

    for name, prefix, _ in LOGO_ASSETS:
        svg = read_svg(name)
        for size in LOGO_PNG_SIZES:
            rasterize(svg, BRAND / f"{prefix}-{size}.png", size)

    for name, prefix, _ in FAVICON_ASSETS:
        svg = read_svg(name)
        for size in FAVICON_PNG_SIZES:
            rasterize(svg, BRAND / f"{prefix}-{size}.png", size)

    # splash: full logo, 1280 px wide
    rasterize(read_svg("brand-logo.svg"), BRAND / "splash-logo.png", SPLASH_WIDTH)

    # ICOs
    icon_entries = [(s, Image.open(BRAND / f"icon-{s}.png").convert("RGBA")) for s in ICO_SIZES]
    build_ico(icon_entries, BRAND / "icon.ico")
    fav_entries = [(s, Image.open(BRAND / f"favicon-{s}.png").convert("RGBA")) for s in FAVICON_ICO_SIZES]
    build_ico(fav_entries, BRAND / "favicon.ico")

    print("render complete")


def _check_svg(path: Path) -> None:
    try:
        ET.parse(path)
    except ET.ParseError as exc:
        raise SystemExit(f"FAIL svg {path.name}: {exc}")


def _check_png(path: Path, expect: tuple[int, int]) -> None:
    try:
        im = Image.open(path)
    except Exception as exc:  # noqa: BLE001  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        raise SystemExit(f"FAIL png {path.name}: {exc}")
    if im.mode != "RGBA":
        raise SystemExit(f"FAIL png {path.name}: mode {im.mode} (expected RGBA)")
    if im.size != expect:
        raise SystemExit(f"FAIL png {path.name}: size {im.size} (expected {expect})")
    if path.stat().st_size == 0:
        raise SystemExit(f"FAIL png {path.name}: empty file")


def _check_ico(path: Path, expect_sizes: list[int]) -> None:
    data = path.read_bytes()
    if len(data) < 6:
        raise SystemExit(f"FAIL ico {path.name}: truncated")
    reserved, itype, count = struct.unpack("<HHH", data[:6])
    if reserved != 0 or itype != 1:
        raise SystemExit(f"FAIL ico {path.name}: not an icon (reserved={reserved}, type={itype})")
    if count != len(expect_sizes):
        raise SystemExit(f"FAIL ico {path.name}: {count} entries (expected {len(expect_sizes)})")
    sizes = []
    for i in range(count):
        entry = data[6 + i * 16 : 6 + i * 16 + 16]
        w, h, _cc, _rs, planes, bitcount, size, offset = struct.unpack("<BBBBHHII", entry)
        sw, sh = (w or 256), (h or 256)
        sizes.append(sw)
        if planes != 1 or bitcount != 32:
            raise SystemExit(f"FAIL ico {path.name}: entry {i} planes/bitcount {planes}/{bitcount}")
        dib = data[offset : offset + size]
        if len(dib) < 40:
            raise SystemExit(f"FAIL ico {path.name}: entry {i} DIB too short")
        bi_size, bi_w, bi_h, bi_planes, bi_bits, bi_compression = struct.unpack("<IiiHHI", dib[:20])
        if bi_size != 40:
            raise SystemExit(f"FAIL ico {path.name}: entry {i} not BITMAPINFOHEADER")
        if bi_compression != 0:
            raise SystemExit(f"FAIL ico {path.name}: entry {i} compressed ({bi_compression}) - rc.exe rejects")
        if bi_w != sw or bi_h != 2 * sh:
            raise SystemExit(f"FAIL ico {path.name}: entry {i} DIB dims {bi_w}x{bi_h} mismatch (entry {sw}x{sh})")
    if sizes != expect_sizes:
        raise SystemExit(f"FAIL ico {path.name}: sizes {sizes} (expected {expect_sizes})")


def check() -> None:
    for name in ("icon.svg", "favicon.svg", "brand-mark.svg", "brand-mark-light.svg",
                 "brand-logo.svg", "brand-logo-light.svg"):
        _check_svg(BRAND / name)

    for size in ICO_PNG_SIZES:
        _check_png(BRAND / f"icon-{size}.png", (size, size))
    for prefix in ("brand-mark", "brand-mark-light"):
        for size in MARK_PNG_SIZES:
            _check_png(BRAND / f"{prefix}-{size}.png", (size, size))
    vw, vh = view_box(read_svg("brand-logo.svg"))
    for prefix in ("brand-logo", "brand-logo-light"):
        for size in LOGO_PNG_SIZES:
            _check_png(BRAND / f"{prefix}-{size}.png", (size, round(size * vh / vw)))
    for size in FAVICON_PNG_SIZES:
        _check_png(BRAND / f"favicon-{size}.png", (size, size))

    splash = Image.open(BRAND / "splash-logo.png")
    if splash.mode != "RGBA":
        raise SystemExit("FAIL splash-logo.png: mode not RGBA")

    _check_ico(BRAND / "icon.ico", ICO_SIZES)
    _check_ico(BRAND / "favicon.ico", FAVICON_ICO_SIZES)
    print("CHECK PASS")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="validate existing assets only")
    args = parser.parse_args()
    if args.check:
        check()
    else:
        render_all()
        check()


if __name__ == "__main__":
    main()
