#!/usr/bin/env python3
"""Contact sheets for scripts/capture_luna_states.sh output (review aid only).

Usage: luna_states_sheet.py CAPTURE_DIR OUT_DIR TAG

Stacks the taskbar strips (every PNG whose name does not start with
``dialog-`` / ``desktop-`` / ``tray-volume-card``) into one labelled sheet and
lays the dialog crops out in a grid. Pure Pillow, no fonts beyond Pillow's
built-in one; the labels are the capture file names.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw


def label(draw, xy, text):
    draw.text(xy, text, fill=(255, 255, 0))


def strips(files, out, left=520, right=480):
    """Left and right halves of each strip, so a 1366 px bar reads at 1:1."""
    rows = []
    for path in files:
        image = Image.open(path).convert("RGB")
        width = image.width
        half = min(left, width // 2)
        rows.append((path.stem, image.crop((0, 0, half, image.height)),
                     image.crop((width - min(right, width // 2), 0, width, image.height))))
    height = max(r[1].height for r in rows) + 14
    sheet = Image.new("RGB", (rows[0][1].width + rows[0][2].width + 16, height * len(rows)), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for index, (name, a, b) in enumerate(rows):
        y = index * height
        label(draw, (2, y), name)
        sheet.paste(a, (0, y + 12))
        sheet.paste(b, (a.width + 16, y + 12))
    sheet.save(out)


def grid(files, out, columns=3):
    images = [(p.stem, Image.open(p).convert("RGB")) for p in files]
    cell_w = max(i.width for _, i in images)
    cell_h = max(i.height for _, i in images) + 14
    rows = (len(images) + columns - 1) // columns
    sheet = Image.new("RGB", (cell_w * columns, cell_h * rows), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for index, (name, image) in enumerate(images):
        x, y = (index % columns) * cell_w, (index // columns) * cell_h
        label(draw, (x + 2, y), name)
        sheet.paste(image, (x, y + 12))
    sheet.save(out)


def main(argv):
    source, target, tag = Path(argv[1]), Path(argv[2]), argv[3]
    target.mkdir(parents=True, exist_ok=True)
    pngs = sorted(source.glob(f"*-{tag}.png"))
    dialogs = [p for p in pngs if p.name.startswith("dialog-") and "fullscreen" not in p.name]
    bars = [p for p in pngs if not p.name.startswith(("dialog-", "desktop-", "tray-volume-card", "start-open"))]
    order = lambda p: p.stat().st_mtime
    bars.sort(key=order)
    dialogs.sort(key=order)
    for chunk in range(0, len(bars), 12):
        strips(bars[chunk:chunk + 12], target / f"sheet-taskbar-{tag}-{chunk // 12 + 1}.png")
    for chunk in range(0, len(dialogs), 9):
        grid(dialogs[chunk:chunk + 9], target / f"sheet-dialogs-{tag}-{chunk // 9 + 1}.png")


if __name__ == "__main__":
    main(sys.argv)
