#!/usr/bin/env python3
"""Generate original geometric assets for the RiceBowl Cobalt (Win10-style) Plymouth theme.

Draws:
- logo.png: 4-tile RiceBowl geometric emblem (rounded blue-white tiles, original artwork)
- dot.png: soft glowing orbiting spinner dot (12x12 RGBA)
- PROVENANCE.md: origin note
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "assets" / "plymouth" / "ricebowl-win10"


def make_logo() -> Image.Image:
    size = 160
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    gap = 12
    tile = 62
    left = (size - (2 * tile + gap)) // 2
    top = (size - (2 * tile + gap)) // 2
    colors = [
        (0, 120, 215, 255),
        (24, 144, 240, 255),
        (0, 108, 200, 255),
        (36, 156, 250, 255),
    ]
    positions = [
        (left, top),
        (left + tile + gap, top),
        (left, top + tile + gap),
        (left + tile + gap, top + tile + gap),
    ]
    for (x, y), color in zip(positions, colors):
        draw.rounded_rectangle((x, y, x + tile, y + tile), radius=8, fill=color)
    # Subtle soft highlight on top-left corner of each tile
    return img


def make_dot() -> Image.Image:
    canvas = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((6, 6, 18, 18), fill=(240, 246, 255, 255))
    glow = canvas.filter(ImageFilter.GaussianBlur(radius=1.5))
    glow.alpha_composite(canvas)
    return glow.resize((12, 12), Image.Resampling.LANCZOS)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    make_logo().save(OUT / "logo.png")
    make_dot().save(OUT / "dot.png")
    (OUT / "PROVENANCE.md").write_text(
        "# Provenance\n\n"
        "Original geometric artwork generated in-repo by `scripts/gen_win10_plymouth.py` "
        "(plain 4-tile RiceBowl mark and orbiting dot sprite). No copied Microsoft assets.\n",
        encoding="utf-8",
    )
    print(f"Generated Win10 Plymouth assets in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
