#!/usr/bin/env python3
"""Draft a richer second generation of the Meridian app icons for owner review.

Writes SVG drafts and one contact sheet (current icon left, draft right) into
the output directory. It never touches the live icon theme in
``assets/icons/RiceBowl-Meridian-Icons``: the drafts only replace icons after
the owner approves a direction. All shapes are original; no glyph imitates a
proprietary icon.

Usage: gen_meridian_icon_drafts.py OUT_DIR   (needs rsvg-convert and Pillow)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / "assets/icons/RiceBowl-Meridian-Icons/scalable/apps"

# (icon name, label, gradient top, gradient bottom, glyph svg drawn on 64x64)
SPEC = [
    ("web-browser", "Browser", "#5ab0ff", "#1f5fe0", """
      <circle cx="32" cy="32" r="18" fill="none" stroke="#fff" stroke-width="2.6"/>
      <ellipse cx="32" cy="32" rx="8" ry="18" fill="none" stroke="#fff" stroke-width="2.2" stroke-opacity=".9"/>
      <path d="M14 32h36M17.5 22h29M17.5 42h29" stroke="#fff" stroke-width="2" stroke-opacity=".85" fill="none"/>"""),
    ("system-file-manager", "Files", "#62b6ff", "#2468e8", """
      <path d="M11 21c0-3 2-5 5-5h9l4 4h19c3 0 5 2 5 5v3H11z" fill="#fff" fill-opacity=".55"/>
      <rect x="11" y="25" width="42" height="24" rx="5" fill="#fff"/>
      <rect x="17" y="31" width="14" height="2.6" rx="1.3" fill="#2468e8" fill-opacity=".35"/>"""),
    ("utilities-terminal", "Terminal", "#4a4f5e", "#1b1e27", """
      <path d="M17 22l11 10-11 10" fill="none" stroke="#7dffb2" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      <rect x="31" y="40" width="16" height="4" rx="2" fill="#fff" fill-opacity=".85"/>"""),
    ("preferences-system", "Settings", "#9aa3b5", "#4d5668", """
      <circle cx="32" cy="32" r="8" fill="none" stroke="#fff" stroke-width="3.4"/>
      <g stroke="#fff" stroke-width="5" stroke-linecap="round">
        <path d="M32 13v6M32 45v6M13 32h6M45 32h6M18.6 18.6l4.2 4.2M41.2 41.2l4.2 4.2M45.4 18.6l-4.2 4.2M22.8 41.2l-4.2 4.2"/>
      </g>"""),
    ("mail-client", "Mail", "#58c8ff", "#1c7fe0", """
      <rect x="12" y="19" width="40" height="27" rx="5" fill="#fff"/>
      <path d="M14 23l18 13 18-13" fill="none" stroke="#1c7fe0" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>"""),
    ("office-calendar", "Calendar", "#ffffff", "#e9edf4", """
      <rect x="12" y="14" width="40" height="38" rx="6" fill="#fff"/>
      <path d="M12 20c0-3.3 2.7-6 6-6h28c3.3 0 6 2.7 6 6v7H12z" fill="#ff5a4f"/>
      <g fill="#3a4152"><circle cx="22" cy="36" r="2.4"/><circle cx="32" cy="36" r="2.4"/><circle cx="42" cy="36" r="2.4"/>
      <circle cx="22" cy="44" r="2.4"/><circle cx="32" cy="44" r="2.4"/></g>"""),
    ("multimedia-audio-player", "Music", "#ff6f8e", "#d6246a", """
      <path d="M26 41V19l20-5v22" fill="none" stroke="#fff" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
      <ellipse cx="22" cy="42" rx="6.5" ry="5" fill="#fff"/><ellipse cx="42" cy="37" rx="6.5" ry="5" fill="#fff"/>"""),
    ("image-viewer", "Photos", "#ffd36a", "#ff8a3d", """
      <rect x="12" y="15" width="40" height="34" rx="6" fill="#fff" fill-opacity=".95"/>
      <circle cx="42" cy="25" r="4" fill="#ffb02e"/>
      <path d="M12 43l11-12 9 9 6-6 14 14v1c0 3.3-2.7 6-6 6H18c-3.3 0-6-2.7-6-6z" fill="#2fbf8a"/>"""),
    ("accessories-text-editor", "Notes", "#53d6c2", "#0f9a8c", """
      <rect x="15" y="13" width="34" height="38" rx="5" fill="#fff"/>
      <g stroke="#0f9a8c" stroke-width="2.6" stroke-linecap="round" stroke-opacity=".7">
        <path d="M21 23h22M21 30h22M21 37h13"/></g>
      <path d="M38 46l11-11 4 4-11 11-5 1z" fill="#ffb02e"/>"""),
    ("accessories-calculator", "Calculator", "#5b6275", "#262a36", """
      <rect x="14" y="13" width="36" height="38" rx="6" fill="#fff" fill-opacity=".12"/>
      <rect x="18" y="17" width="28" height="9" rx="3" fill="#fff" fill-opacity=".9"/>
      <g fill="#fff"><rect x="18" y="30" width="7" height="6" rx="2"/><rect x="28.5" y="30" width="7" height="6" rx="2"/>
      <rect x="39" y="30" width="7" height="6" rx="2" fill="#ffb02e"/>
      <rect x="18" y="39" width="7" height="6" rx="2"/><rect x="28.5" y="39" width="7" height="6" rx="2"/>
      <rect x="39" y="39" width="7" height="6" rx="2" fill="#ffb02e"/></g>"""),
    ("view-app-grid", "Launcher", "#8a7bff", "#4a3fd6", """
      <g fill="#fff"><rect x="16" y="16" width="13" height="13" rx="4"/><rect x="35" y="16" width="13" height="13" rx="4" fill-opacity=".85"/>
      <rect x="16" y="35" width="13" height="13" rx="4" fill-opacity=".85"/><rect x="35" y="35" width="13" height="13" rx="4"/></g>"""),
]


def draft_svg(top: str, bottom: str, glyph: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>
    <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".42"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
    <filter id="soft" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity=".28"/></filter>
    <clipPath id="plate"><rect x="4" y="4" width="56" height="56" rx="14"/></clipPath>
  </defs>
  <rect x="4" y="5.5" width="56" height="56" rx="14" fill="#000" fill-opacity=".20"/>
  <rect x="4" y="4" width="56" height="56" rx="14" fill="url(#bg)"/>
  <g clip-path="url(#plate)"><rect x="4" y="4" width="56" height="26" fill="url(#gloss)"/></g>
  <rect x="4.6" y="4.6" width="54.8" height="54.8" rx="13.4" fill="none" stroke="#fff" stroke-opacity=".30" stroke-width="1.2"/>
  <rect x="4" y="4" width="56" height="56" rx="14" fill="none" stroke="#000" stroke-opacity=".12" stroke-width=".8"/>
  <g filter="url(#soft)">{glyph}</g>
</svg>
"""


def render(svg: Path, png: Path, size: int) -> None:
    subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), "-o", str(png), str(svg)], check=True)


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not shutil.which("rsvg-convert"):
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(argv[1]).resolve()
    if ROOT in out.parents and "assets" in out.relative_to(ROOT).parts[:1]:
        print("Refusing to write drafts into the live assets tree", file=sys.stderr)
        return 2
    (out / "svg").mkdir(parents=True, exist_ok=True)
    (out / "png").mkdir(exist_ok=True)
    size, pad, label_h = 128, 18, 26
    cols = 4
    rows = (len(SPEC) + cols - 1) // cols
    cell_w, cell_h = size * 2 + 14 + pad, size + label_h + pad
    sheet = Image.new("RGB", (cell_w * cols + pad, cell_h * rows + pad), "#eef0f4")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for index, (name, label, top, bottom, glyph) in enumerate(SPEC):
        draft = out / "svg" / f"{name}.svg"
        draft.write_text(draft_svg(top, bottom, glyph), encoding="utf-8")
        render(draft, out / "png" / f"{name}-draft.png", size)
        current = LIVE / f"{name}.svg"
        render(current, out / "png" / f"{name}-current.png", size)
        x = pad + (index % cols) * cell_w
        y = pad + (index // cols) * cell_h
        for offset, kind in ((0, "current"), (size + 14, "draft")):
            tile = Image.open(out / "png" / f"{name}-{kind}.png").convert("RGBA")
            sheet.paste(tile, (x + offset, y), tile)
        draw.text((x, y + size + 6), f"{label}: now | draft", fill="#2b3040", font=font)
    sheet.save(out / "contact-sheet.png")
    print(out / "contact-sheet.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
