#!/usr/bin/env python3
"""Generate the Meridian boot splash images (S9.10): a white RiceBowl mark and a progress bar.

Plain geometry drawn with Pillow and supersampled; nothing is traced from or copied out
of any third-party or proprietary artwork. Deterministic: ``--check`` fails if the
committed PNGs differ from a fresh render.

    python3 scripts/gen_meridian_boot_assets.py [--check]
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "assets" / "plymouth" / "ricebowl-meridian"
SCALE = 4


def _logo() -> Image.Image:
    size = 192
    big = size * SCALE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    unit = big / 128.0
    white = (255, 255, 255, 255)
    soft = (255, 255, 255, 150)

    def p(x, y):
        return (x * unit, y * unit)

    # steam
    for x0 in (49, 70):
        points = [p(x0, 14), p(x0 - 7, 22), p(x0 + 5, 30), p(x0, 40)]
        draw.line(points, fill=soft, width=int(5 * unit), joint="curve")
        for point in (points[0], points[-1]):
            draw.ellipse((point[0] - 2.5 * unit, point[1] - 2.5 * unit,
                          point[0] + 2.5 * unit, point[1] + 2.5 * unit), fill=soft)
    # rice mound
    draw.pieslice((24 * unit, 30 * unit, 104 * unit, 94 * unit), 180, 360, fill=white)
    # bowl
    draw.pieslice((20 * unit, 22 * unit, 108 * unit, 116 * unit), 0, 180, fill=white)
    draw.rectangle((20 * unit, 61 * unit, 108 * unit, 63 * unit), fill=(0, 0, 0, 0))
    # foot
    draw.rounded_rectangle((46 * unit, 112 * unit, 82 * unit, 118 * unit), radius=3 * unit, fill=white)
    return image.resize((size, size), Image.LANCZOS)


def _bar(alpha: int) -> Image.Image:
    width, height = 240, 6
    big = Image.new("RGBA", (width * SCALE, height * SCALE), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, width * SCALE - 1, height * SCALE - 1),
                                          radius=height * SCALE // 2, fill=(255, 255, 255, alpha))
    return big.resize((width, height), Image.LANCZOS)


def render() -> dict[str, bytes]:
    files = {}
    for name, image in (("logo.png", _logo()), ("track.png", _bar(60)), ("fill.png", _bar(235))):
        buffer = io.BytesIO()
        image.save(buffer, "PNG", optimize=True)
        files[name] = buffer.getvalue()
    return files


if __name__ == "__main__":
    rendered = render()
    if "--check" in sys.argv[1:]:
        raise SystemExit(0 if all((OUT / n).is_file() and (OUT / n).read_bytes() == b
                                  for n, b in rendered.items()) else 1)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in rendered.items():
        (OUT / name).write_bytes(data)
        print(f"wrote {OUT / name} ({len(data)} bytes)")
