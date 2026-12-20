#!/usr/bin/env python3
"""Generate original geometric assets for the RiceBowl Cobalt (Win10-style) Plymouth theme.

Draws:
- logo.png: the original RiceBowl bowl-of-light mark (same design as assets/ten-start.svg)
- dot.png: soft glowing orbiting spinner dot (12x12 RGBA)
- PROVENANCE.md: origin note
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "assets" / "plymouth" / "ricebowl-win10"


def make_logo() -> Image.Image:
    """The original RiceBowl Cobalt mark: a shallow bowl with three rising light rays.

    Same geometry and palette as ``assets/ten-start.svg`` (scripts/build_original_artwork.py,
    64-unit grid), drawn 4x supersampled and reduced for smooth edges. Deliberately no
    window/pane or four-tile motif (SG4 RF01).
    """
    size, factor = 160, 4
    unit = size * factor / 64  # SVG units -> supersampled pixels
    big = Image.new("RGBA", (size * factor, size * factor), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)

    def pt(x: float, y: float) -> tuple[float, float]:
        return x * unit, y * unit

    def stroke(a: tuple[float, float], b: tuple[float, float], width: float, color) -> None:
        radius = width * unit / 2
        draw.line((pt(*a), pt(*b)), fill=color, width=round(width * unit))
        for x, y in (pt(*a), pt(*b)):
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    light, rim, foot = (166, 224, 255, 255), (234, 250, 255, 255), (20, 108, 184, 255)
    for a, b in (((32, 27), (32, 8)), ((23, 29), (12, 13)), ((41, 29), (52, 13))):
        stroke(a, b, 5, light)
    draw.chord((*pt(6, 8), *pt(58, 56)), 0, 180, fill=light)          # bowl body
    draw.rounded_rectangle((*pt(4, 29), *pt(60, 35)), radius=3 * unit, fill=rim)
    stroke((23, 57), (41, 57), 4, foot)
    return big.resize((size, size), Image.Resampling.LANCZOS)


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
        "(the original RiceBowl bowl-of-light mark, as in `assets/ten-start.svg`, and an orbiting "
        "dot sprite). No window/pane motif and no copied Microsoft assets.\n",
        encoding="utf-8",
    )
    print(f"Generated Win10 Plymouth assets in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
