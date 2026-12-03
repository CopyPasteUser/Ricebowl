#!/usr/bin/env python3
"""Render fixed-size 16/24/32/48 PNG renditions of RiceHub-Luna-Icons SVGs (P2-7).

Uses ``rsvg-convert`` so task buttons, Start menu items, Thunar and Control
Panel HiDPI fallbacks all get sharp, deterministic PNGs from RiceBowl's own
original SVG sources.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THEME_DIR = ROOT / "assets" / "icons" / "RiceHub-Luna-Icons"
SIZES = (16, 24, 32, 48)
CATEGORIES = ("apps", "places")


def generate() -> int:
    tool = shutil.which("rsvg-convert")
    if not tool:
        raise RuntimeError("rsvg-convert (librsvg2-bin) is required to render Luna PNG icons")
    written = 0
    for category in CATEGORIES:
        src_dir = THEME_DIR / "scalable" / category
        if not src_dir.is_dir():
            continue
        svgs = sorted(p for p in src_dir.iterdir() if p.suffix == ".svg" and p.is_file())
        for size in SIZES:
            out_dir = THEME_DIR / f"{size}x{size}" / category
            out_dir.mkdir(parents=True, exist_ok=True)
            for svg in svgs:
                dest = out_dir / f"{svg.stem}.png"
                subprocess.run(
                    [tool, "-w", str(size), "-h", str(size), "-f", "png", "-o", str(dest), str(svg)],
                    check=True,
                )
                written += 1
    return written


if __name__ == "__main__":
    count = generate()
    print(f"Rendered {count} PNG icons under {THEME_DIR}")
    sys.exit(0)
