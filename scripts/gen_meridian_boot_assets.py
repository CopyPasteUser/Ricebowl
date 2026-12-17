#!/usr/bin/env python3
"""Generate the Meridian boot splash images (S9.10): the RiceBowl mark and a progress bar.

The mark is scaled from the owner-supplied source in assets/plymouth/source; the bars are
plain geometry drawn with Pillow and supersampled. Deterministic: ``--check`` fails if the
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


SOURCE = Path(__file__).resolve().parents[1] / "assets" / "plymouth" / "source" / "ricebowl-logo.png"


def _logo() -> Image.Image:
    """The owner's RiceBowl mark (assets/plymouth/source), white on transparent, 192 px."""
    with Image.open(SOURCE) as source:
        return source.convert("RGBA").resize((192, 192), Image.LANCZOS)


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
