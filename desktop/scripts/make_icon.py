"""Generate the ResearchForge window/app icon set.

The mark is a hexagonal research graph: a teal hexagon outline with a centre
node and three connected satellite nodes on the dark #0A0C0F canvas that the
desktop shell uses. Run from the repository root:

    .venv/Scripts/python.exe desktop/scripts/make_icon.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "src-tauri" / "icons"
SIZE = 256
BG = (10, 12, 15, 255)
LINE = (27, 34, 43, 255)
ACCENT = (45, 212, 191, 255)
ACCENT_DIM = (20, 90, 82, 255)


def hexagon(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    return [
        (cx + r * math.cos(math.radians(90 + 60 * i)), cy - r * math.sin(math.radians(90 + 60 * i)))
        for i in range(6)
    ]


def draw_mark(size: int) -> Image.Image:
    scale = size / SIZE
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    radius = int(52 * scale)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=BG)
    draw.rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=radius, outline=LINE, width=max(1, int(3 * scale))
    )

    cx = cy = size / 2
    ring = hexagon(cx, cy, 74 * scale)
    draw.polygon(ring, outline=ACCENT)

    for point in ring:
        px, py = point
        draw.line([(cx, cy), (px, py)], fill=ACCENT_DIM, width=max(1, int(5 * scale)))

    node = 15 * scale
    for point in ring:
        px, py = point
        draw.ellipse([px - node, py - node, px + node, py + node], fill=ACCENT)
    core = 22 * scale
    draw.ellipse([cx - core, cy - core, cx + core, cy + core], fill=ACCENT)
    return image


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    master = draw_mark(SIZE)
    master.save(OUT / "icon.png")

    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    frames = [draw_mark(s[0]) for s in sizes]
    frames[-1].save(OUT / "icon.ico", format="ICO", sizes=sizes, append_images=frames[:-1])
    print(f"wrote {OUT / 'icon.ico'} ({len(sizes)} sizes) and {OUT / 'icon.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
