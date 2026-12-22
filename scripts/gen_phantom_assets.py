#!/usr/bin/env python3
"""Generate original geometric Noir-Comic wallpaper for the RiceBowl Phantom rice.

100% original procedural artwork (diagonal crimson/obsidian split, halftone dots,
stark geometric angular skyline silhouette, crisp diagonal slash stripes, and
5-point stars). No third-party characters, trademarks or logos.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

W, H = 1920, 1080  # design coordinates
OUT_SIZE = (2560, 1440)
SUPERSAMPLE = 4  # drawn this much larger, then averaged down: smooth edges
OUT = Path(__file__).resolve().parents[1] / "assets" / "wallpapers" / "phantom-crimson.png"


class _Scaled:
    """ImageDraw in design coordinates on the supersampled image."""

    def __init__(self, img: Image.Image) -> None:
        self._draw = ImageDraw.Draw(img)

    def polygon(self, pts, fill, outline=None) -> None:
        self._draw.polygon([(x * SUPERSAMPLE, y * SUPERSAMPLE) for x, y in pts], fill=fill, outline=outline)

    def ellipse(self, box, fill) -> None:
        self._draw.ellipse([v * SUPERSAMPLE for v in box], fill=fill)

    def rectangle(self, box, fill) -> None:
        self._draw.rectangle([v * SUPERSAMPLE for v in box], fill=fill)


def _star(draw: _Scaled, cx: float, cy: float, r_outer: float, r_inner: float,
          angle_deg: float, fill: tuple[int, int, int, int], outline=None) -> None:
    pts = []
    for i in range(10):
        a = math.radians(angle_deg + i * 36.0)
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    draw.polygon(pts, fill=fill, outline=outline)


def build() -> Image.Image:
    # Base obsidian ink
    img = Image.new("RGBA", (W * SUPERSAMPLE, H * SUPERSAMPLE), (10, 10, 12, 255))
    draw = _Scaled(img)

    # Halftone dot band on left edge, below the crimson field so it ends at its diagonal
    for gx in range(32, 620, 32):
        for gy in range(28, H, 32):
            ratio = max(0.0, 1.0 - gx / 620.0)
            r = 2 + ratio * 7
            draw.ellipse((gx - r, gy - r, gx + r, gy + r), fill=(217, 4, 22, 255))

    # Dramatic diagonal crimson field across center-right
    draw.polygon([(W * 0.24, 0), (W, 0), (W, H * 0.82), (W * 0.10, H)], fill=(205, 10, 26, 255))
    # Darker crimson secondary diagonal band
    draw.polygon([(W * 0.56, 0), (W * 0.92, 0), (W * 0.60, H), (W * 0.28, H)], fill=(155, 6, 18, 255))

    # Crisp diagonal comic slash stripes (white & obsidian)
    for x0, width, color in (
        (W * 0.24, 18, (255, 255, 255, 255)),
        (W * 0.258, 10, (10, 10, 12, 255)),
        (W * 0.87, 14, (255, 255, 255, 220)),
        (W * 0.885, 28, (10, 10, 12, 255)),
    ):
        draw.polygon([(x0, 0), (x0 + width, 0), (x0 - H * 0.14 + width, H), (x0 - H * 0.14, H)], fill=color)

    # Halftone dot band on bottom-right corner
    for gx in range(W - 560, W, 30):
        for gy in range(H - 420, H, 30):
            ratio = max(0.0, (gx - (W - 560)) / 560.0) * max(0.0, (gy - (H - 420)) / 420.0)
            r = ratio * 10
            if r >= 2:
                draw.ellipse((gx - r, gy - r, gx + r, gy + r), fill=(10, 10, 12, 200))

    # Stark angular noir city skyline silhouette along bottom
    skyline = [
        (0, 1080), (0, 860), (90, 860), (110, 790), (190, 790), (190, 880),
        (260, 880), (260, 720), (350, 700), (370, 840), (450, 840),
        (465, 760), (540, 760), (540, 900), (630, 900), (650, 810), (740, 810),
        (760, 920), (880, 920), (900, 820), (980, 790), (1030, 880),
        (1140, 880), (1160, 750), (1250, 730), (1270, 850), (1380, 850),
        (1400, 770), (1490, 770), (1510, 890), (1620, 890), (1650, 760),
        (1750, 740), (1790, 860), (1920, 860), (1920, 1080),
    ]
    draw.polygon(skyline, fill=(10, 10, 12, 255))

    # Subtle tilted geometric window slits in skyline
    for wx, wy, ww, wh in (
        (285, 750, 18, 8), (315, 750, 18, 8), (285, 780, 18, 8),
        (1185, 775, 22, 8), (1185, 800, 22, 8), (1675, 790, 24, 9),
        (1425, 805, 18, 8), (485, 795, 16, 7),
    ):
        draw.rectangle((wx, wy, wx + ww, wy + wh), fill=(217, 4, 22, 180))

    # Original geometric comic star accents (double-outlined)
    _star(draw, 1460, 280, 118, 44, -18, (255, 255, 255, 255))
    _star(draw, 1460, 280, 104, 38, -18, (10, 10, 12, 255))
    _star(draw, 1460, 280, 74, 27, -18, (217, 4, 22, 255))

    _star(draw, 1680, 460, 46, 17, 14, (255, 255, 255, 230))
    _star(draw, 1680, 460, 36, 13, 14, (10, 10, 12, 255))

    _star(draw, 1190, 190, 34, 13, 22, (255, 255, 255, 210))
    _star(draw, 620, 420, 28, 11, -12, (255, 255, 255, 160))

    # Bold angled red comic framing slash near bottom-right
    draw.polygon([(W * 0.72, H), (W, H * 0.72), (W, H)], fill=(217, 4, 22, 140))
    return img.convert("RGB").resize(OUT_SIZE, Image.Resampling.LANCZOS)


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    build().save(OUT, format="PNG", optimize=True)
    print(f"Generated {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
