#!/usr/bin/env python3
"""Generate the original RiceBowl-Meridian-Cursors XCursor theme.

Every shape is drawn here from plain geometry (polygons, rounded rectangles,
ellipses) with white fill, black outline and a soft drop shadow. Nothing is
traced from, or copied out of, any existing cursor set. The output is the
committed ``assets/cursors/RiceBowl-Meridian-Cursors`` directory; rerun this
script to regenerate it (needs Pillow only, no xcursorgen).

    python3 scripts/gen_meridian_cursors.py
"""
from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "assets/cursors/RiceBowl-Meridian-Cursors"
SIZES = (24, 32, 48, 64)
GRID = 32          # shapes are designed on a 32 x 32 grid
SS = 8             # supersampling factor
OUTLINE = 1.15     # outline width in grid units


def _canvas(size: int) -> tuple[Image.Image, ImageDraw.ImageDraw, float]:
    scale = size / GRID * SS
    mask = Image.new("L", (size * SS, size * SS), 0)
    return mask, ImageDraw.Draw(mask), scale


class Shape:
    """A union of primitives in grid units, drawn at any size."""

    def __init__(self, hotspot: tuple[float, float]):
        self.parts: list[tuple] = []
        self.hotspot = hotspot

    def poly(self, points):
        self.parts.append(("poly", points))
        return self

    def rrect(self, x0, y0, x1, y1, radius):
        self.parts.append(("rrect", (x0, y0, x1, y1), radius))
        return self

    def ellipse(self, x0, y0, x1, y1):
        self.parts.append(("ellipse", (x0, y0, x1, y1)))
        return self

    def mask(self, size: int, rotate: float = 0.0) -> Image.Image:
        image, draw, k = _canvas(size)
        for part in self.parts:
            if part[0] == "poly":
                draw.polygon([(x * k, y * k) for x, y in part[1]], fill=255)
            elif part[0] == "rrect":
                x0, y0, x1, y1 = part[1]
                box = [round(v * k) for v in (x0, y0, x1, y1)]
                draw.rounded_rectangle(box, radius=min(round(part[2] * k), (box[2] - box[0]) // 2, (box[3] - box[1]) // 2), fill=255)
            else:
                x0, y0, x1, y1 = part[1]
                draw.ellipse((x0 * k, y0 * k, x1 * k, y1 * k), fill=255)
        if rotate:
            image = image.rotate(rotate, resample=Image.BICUBIC,
                                 center=(size * SS / 2, size * SS / 2))
        return image


def render(shape: Shape, size: int, *, rotate: float = 0.0,
           cut: Shape | None = None, union: Shape | None = None,
           extra_black: Shape | None = None) -> tuple[Image.Image, tuple[int, int]]:
    """RGBA cursor image (white body, black outline, soft shadow) and its hotspot."""
    body = shape.mask(size, rotate)
    if cut is not None:
        body = ImageChops.subtract(body, cut.mask(size, rotate))
    if union is not None:
        body = ImageChops.lighter(body, union.mask(size, rotate))
    k = size / GRID * SS
    grow = max(3, int(OUTLINE * k)) | 1
    outline = body.filter(ImageFilter.MaxFilter(grow))
    shadow = outline.filter(ImageFilter.GaussianBlur(1.1 * k)).point(lambda v: int(v * 0.42))
    shadow = ImageChops.offset(shadow, int(0.6 * k), int(1.1 * k))
    layer = Image.new("RGBA", body.size, (0, 0, 0, 0))
    layer.paste((0, 0, 0, 255), mask=shadow)
    layer.alpha_composite(Image.composite(
        Image.new("RGBA", body.size, (8, 8, 10, 255)),
        Image.new("RGBA", body.size, (0, 0, 0, 0)), outline))
    layer.alpha_composite(Image.composite(
        Image.new("RGBA", body.size, (255, 255, 255, 255)),
        Image.new("RGBA", body.size, (0, 0, 0, 0)), body))
    if extra_black is not None:
        dark = extra_black.mask(size, rotate)
        layer.alpha_composite(Image.composite(
            Image.new("RGBA", body.size, (8, 8, 10, 255)),
            Image.new("RGBA", body.size, (0, 0, 0, 0)), ImageChops.multiply(dark, body)))
    image = layer.resize((size, size), Image.LANCZOS)
    hx, hy = shape.hotspot
    if rotate:
        a = math.radians(-rotate)
        cx = cy = GRID / 2
        dx, dy = hx - cx, hy - cy
        hx = cx + dx * math.cos(a) - dy * math.sin(a)
        hy = cy + dx * math.sin(a) + dy * math.cos(a)
    return image, (round(hx * size / GRID), round(hy * size / GRID))


# ---- shapes (32 x 32 grid) ---------------------------------------------------

def arrow() -> Shape:
    return Shape((4.0, 3.0)).poly([
        (4.0, 3.0), (4.0, 22.6), (8.7, 18.3), (11.8, 25.4),
        (15.0, 24.0), (11.9, 17.2), (18.3, 17.2)])


def ibeam() -> Shape:
    s = Shape((16.0, 16.0))
    s.rrect(14.6, 6.0, 17.4, 26.0, 0.8)
    s.rrect(11.0, 5.0, 21.0, 7.6, 1.2)
    s.rrect(11.0, 24.4, 21.0, 27.0, 1.2)
    return s


def pointing_hand() -> Shape:
    s = Shape((13.5, 4.5))
    s.rrect(11.2, 4.0, 15.8, 18.0, 2.3)      # index finger
    s.rrect(7.0, 14.0, 23.6, 27.0, 4.2)      # palm
    s.rrect(15.0, 12.2, 18.6, 18.0, 1.8)     # middle knuckle
    s.rrect(18.2, 13.0, 21.8, 18.5, 1.8)     # ring knuckle
    s.rrect(20.6, 14.2, 24.2, 19.5, 1.8)     # little knuckle
    s.poly([(7.4, 19.0), (4.4, 15.8), (6.4, 14.4), (10.0, 17.4)])  # thumb
    return s


def open_hand() -> Shape:
    s = Shape((16.0, 16.0))
    s.rrect(7.5, 14.0, 24.5, 27.5, 4.5)
    for i, x in enumerate((8.0, 12.0, 16.0, 20.0)):
        s.rrect(x, 5.5 + (1.5 if i in (0, 3) else 0.0), x + 3.6, 18.0, 1.8)
    s.poly([(8.2, 21.0), (4.2, 16.5), (6.4, 14.4), (10.6, 18.5)])
    return s


def closed_hand() -> Shape:
    s = Shape((16.0, 16.0))
    s.rrect(7.0, 13.0, 25.0, 26.5, 5.0)
    for x in (8.0, 12.0, 16.0, 20.0):
        s.rrect(x, 10.6, x + 3.6, 17.0, 1.8)
    s.poly([(8.0, 20.5), (4.6, 17.0), (6.8, 15.0), (10.4, 18.6)])
    return s


def _double_arrow() -> Shape:
    s = Shape((16.0, 16.0))
    s.poly([(3.5, 16.0), (10.5, 9.5), (10.5, 13.8), (21.5, 13.8), (21.5, 9.5),
            (28.5, 16.0), (21.5, 22.5), (21.5, 18.2), (10.5, 18.2), (10.5, 22.5)])
    return s


def move_cross() -> Shape:
    s = Shape((16.0, 16.0))
    s.rrect(9.0, 14.6, 23.0, 17.4, 0.6).rrect(14.6, 9.0, 17.4, 23.0, 0.6)
    s.poly([(3.0, 16.0), (9.2, 11.6), (9.2, 20.4)])
    s.poly([(29.0, 16.0), (22.8, 11.6), (22.8, 20.4)])
    s.poly([(16.0, 3.0), (11.6, 9.2), (20.4, 9.2)])
    s.poly([(16.0, 29.0), (11.6, 22.8), (20.4, 22.8)])
    return s


def pointer_lines() -> Shape:
    """Thin dark creases between the folded fingers of the pointing hand."""
    s = Shape((13.5, 4.5))
    for x in (15.0, 18.4, 21.5):
        s.rrect(x - 0.35, 15.0, x + 0.35, 20.0, 0.3)
    return s


def crosshair() -> Shape:
    s = Shape((16.0, 16.0))
    s.rrect(14.9, 4.0, 17.1, 28.0, 0.6)
    s.rrect(4.0, 14.9, 28.0, 17.1, 0.6)
    return s


# ---- XCursor encoding --------------------------------------------------------

def _chunk(image: Image.Image, hot: tuple[int, int], nominal: int, delay: int) -> bytes:
    width, height = image.size
    pixels = bytearray()
    for r, g, b, a in image.getdata():
        pixels += struct.pack("<I", (a << 24) | (r * a // 255 << 16) | (g * a // 255 << 8) | (b * a // 255))
    header = struct.pack("<IIIIIIIII", 36, 0xFFFD0002, nominal, 1, width, height, hot[0], hot[1], delay)
    return header + bytes(pixels)


def write_cursor(path: Path, frames: list[list[tuple[Image.Image, tuple[int, int]]]],
                 delay: int = 0) -> None:
    """frames[frame][size_index] -> an XCursor file with all sizes and frames."""
    chunks: list[tuple[int, bytes]] = []
    for per_size in frames:
        for (image, hot), nominal in zip(per_size, SIZES):
            chunks.append((nominal, _chunk(image, hot, nominal, delay)))
    toc_size = 12 * len(chunks)
    offset = 16 + toc_size
    toc = b""
    body = b""
    for nominal, data in chunks:
        toc += struct.pack("<III", 0xFFFD0002, nominal, offset + len(body))
        body += data
    path.write_bytes(b"Xcur" + struct.pack("<III", 16, 0x10000, len(chunks)) + toc + body)


def still(shape: Shape, rotate: float = 0.0):
    return [[render(shape, size, rotate=rotate) for size in SIZES]]


def main() -> int:
    cursors = OUT / "cursors"
    cursors.mkdir(parents=True, exist_ok=True)
    files: dict[str, list] = {
        "left_ptr": still(arrow()),
        "text": still(ibeam()),
        "pointer": [[render(pointing_hand(), size, extra_black=pointer_lines()) for size in SIZES]],
        "grab": still(open_hand()),
        "grabbing": still(closed_hand()),
        "sb_h_double_arrow": still(_double_arrow()),
        "sb_v_double_arrow": still(_double_arrow(), rotate=90),
        "size_fdiag": still(_double_arrow(), rotate=-45),
        "size_bdiag": still(_double_arrow(), rotate=45),
        "move": still(move_cross()),
        "crosshair": still(crosshair()),
    }
    ring = Shape((16.0, 16.0)).ellipse(4.5, 4.5, 27.5, 27.5)
    inner = Shape((16.0, 16.0)).ellipse(8.2, 8.2, 23.8, 23.8)
    slash = Shape((16.0, 16.0)).poly([(9.4, 22.6), (22.6, 9.4), (24.2, 11.0), (11.0, 24.2)])
    files["not-allowed"] = [[render(ring, size, cut=inner, union=slash) for size in SIZES]]
    spinner = []
    for step in range(12):
        outer = Shape((16.0, 16.0)).ellipse(5.0, 5.0, 27.0, 27.0)
        hole = Shape((16.0, 16.0)).ellipse(9.6, 9.6, 22.4, 22.4)
        angle = 2 * math.pi * step / 12
        arc = Shape((16.0, 16.0))
        pts = [(16.0, 16.0)]
        for t in range(0, 9):
            a = angle + t * math.pi / 12
            pts.append((16 + 12.5 * math.cos(a), 16 + 12.5 * math.sin(a)))
        arc.poly(pts)
        spinner.append([render(outer, size, cut=hole, extra_black=arc) for size in SIZES])
    for name, frames in files.items():
        write_cursor(cursors / name, frames)
    write_cursor(cursors / "wait", spinner, delay=80)
    aliases = {
        "default": "left_ptr", "arrow": "left_ptr", "top_left_arrow": "left_ptr",
        "xterm": "text", "ibeam": "text",
        "hand1": "pointer", "hand2": "pointer", "pointing_hand": "pointer",
        "openhand": "grab", "fleur": "move", "all-scroll": "move",
        "closedhand": "grabbing", "dnd-none": "grabbing",
        "ew-resize": "sb_h_double_arrow", "col-resize": "sb_h_double_arrow",
        "h_double_arrow": "sb_h_double_arrow", "left_side": "sb_h_double_arrow",
        "right_side": "sb_h_double_arrow",
        "ns-resize": "sb_v_double_arrow", "row-resize": "sb_v_double_arrow",
        "v_double_arrow": "sb_v_double_arrow", "top_side": "sb_v_double_arrow",
        "bottom_side": "sb_v_double_arrow",
        "nwse-resize": "size_fdiag", "top_left_corner": "size_fdiag",
        "bottom_right_corner": "size_fdiag",
        "nesw-resize": "size_bdiag", "top_right_corner": "size_bdiag",
        "bottom_left_corner": "size_bdiag",
        "cross": "crosshair", "tcross": "crosshair",
        "no-drop": "not-allowed", "crossed_circle": "not-allowed",
        "watch": "wait", "progress": "wait", "left_ptr_watch": "wait",
        "context-menu": "left_ptr", "help": "left_ptr", "copy": "left_ptr",
    }
    for alias, target in aliases.items():
        link = cursors / alias
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(target)
    (OUT / "index.theme").write_text(
        "[Icon Theme]\nName=RiceBowl Meridian Cursors\n"
        "Comment=Original white cursor set for the RiceBowl Meridian session\n"
        "Inherits=Adwaita\n", encoding="utf-8")
    (OUT / "PROVENANCE.md").write_text(
        "# RiceBowl-Meridian-Cursors provenance\n\n"
        "Original artwork generated by `scripts/gen_meridian_cursors.py` from plain\n"
        "geometry (polygons, rounded rectangles, ellipses): white fill, black outline,\n"
        "soft drop shadow, sizes 24/32/48/64, animated `wait`. Nothing is traced from or\n"
        "copied out of any third-party or proprietary cursor set. License: MIT, same as\n"
        "the RiceBowl repository.\n", encoding="utf-8")
    print(f"wrote {len(files) + 1} cursors and {len(aliases)} aliases to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
