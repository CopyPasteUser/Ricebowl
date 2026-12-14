#!/usr/bin/env python3
"""Render the Meridian icon contact sheet: an earlier icon set (left) next to the shipped icon (right).

History: this script drafted the second generation of Meridian app icons for
owner review. The owner approved the drafts on 14 Dec 2026; their geometry now
lives in ``APP_ICON_SPEC`` of ``scripts/build_meridian_assets.py``, which writes
the shipped theme ``assets/icons/RiceBowl-Meridian-Icons``. This script only
reads that spec, so the "draft" column is by construction the shipped icon.

The "before" column is rendered from the icon theme as it was in git revision
``--before`` (default: 97773818, the commit that first recorded the drafts),
so regenerating the sheet keeps the comparison the owner approved. It never
writes into the live ``assets`` tree. All shapes are original; no glyph
imitates a proprietary icon.

Usage: gen_meridian_icon_drafts.py OUT_DIR [--before REV]   (needs git, rsvg-convert and Pillow)
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from build_meridian_assets import APP_ICON_SPEC, app_icon_svg  # noqa: E402

LIVE_REL = "assets/icons/RiceBowl-Meridian-Icons/scalable/apps"
DEFAULT_BEFORE = "97773818"

# Kept for callers that predate the move of the spec into the asset pipeline.
SPEC = APP_ICON_SPEC
draft_svg = app_icon_svg


def render(svg: Path, png: Path, size: int) -> None:
    subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), "-o", str(png), str(svg)], check=True)


def _before_svg(rev: str, name: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), "show", f"{rev}:{LIVE_REL}/{name}.svg"],
                          check=True, capture_output=True).stdout


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--before", default=DEFAULT_BEFORE,
                        help="git revision whose icon theme fills the left column")
    args = parser.parse_args(argv[1:])
    if not shutil.which("rsvg-convert"):
        print(__doc__, file=sys.stderr)
        return 2
    out = args.out_dir.resolve()
    if ROOT in out.parents and "assets" in out.relative_to(ROOT).parts[:1]:
        print("Refusing to write drafts into the live assets tree", file=sys.stderr)
        return 2
    (out / "svg").mkdir(parents=True, exist_ok=True)
    (out / "png").mkdir(exist_ok=True)
    size, pad, label_h = 128, 18, 26
    cols = 4
    rows = (len(APP_ICON_SPEC) + cols - 1) // cols
    cell_w, cell_h = size * 2 + 14 + pad, size + label_h + pad
    sheet = Image.new("RGB", (cell_w * cols + pad, cell_h * rows + pad), "#eef0f4")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for index, (name, label, top, bottom, glyph) in enumerate(APP_ICON_SPEC):
        draft = out / "svg" / f"{name}.svg"
        draft.write_text(app_icon_svg(top, bottom, glyph), encoding="utf-8")
        render(draft, out / "png" / f"{name}-draft.png", size)
        before = out / "png" / f"{name}-current.svg"
        before.write_bytes(_before_svg(args.before, name))
        render(before, out / "png" / f"{name}-current.png", size)
        before.unlink()
        x = pad + (index % cols) * cell_w
        y = pad + (index // cols) * cell_h
        for offset, kind in ((0, "current"), (size + 14, "draft")):
            tile = Image.open(out / "png" / f"{name}-{kind}.png").convert("RGBA")
            sheet.paste(tile, (x + offset, y), tile)
        draw.text((x, y + size + 6), f"{label}: before | shipped", fill="#2b3040", font=font)
    sheet.save(out / "contact-sheet.png")
    print(out / "contact-sheet.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
