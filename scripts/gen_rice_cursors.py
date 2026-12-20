#!/usr/bin/env python3
"""Generate the original RiceBowl XCursor themes, one per rice.

* ``RiceBowl-Meridian-Cursors``: black body, white outline, soft shadow,
  spinning ring while busy.
* ``RiceBowl-Win10-Cursors``: white body, thin black outline, no shadow,
  blue ring while busy.
* ``RiceBowl-Luna-Cursors``: white body, black outline, soft shadow, sand
  hourglass while busy.

Every shape is drawn here from plain geometry (polygons, rounded rectangles,
ellipses). Nothing is traced from, or copied out of, any existing cursor set.
The output is the committed ``assets/cursors/RiceBowl-*-Cursors``
directories; rerun this script to regenerate them (needs Pillow only, no
xcursorgen). ``--preview PATH`` also writes a contact sheet PNG.

    python3 scripts/gen_rice_cursors.py
"""
from __future__ import annotations

import math
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1] / "assets/cursors"
SIZES = (24, 32, 48, 64)
GRID = 32          # shapes are designed on a 32 x 32 grid
SS = 8             # supersampling factor


@dataclass(frozen=True)
class Style:
    directory: str
    title: str
    look: str
    body: tuple[int, int, int]
    ink: tuple[int, int, int]
    outline: float               # outline width in grid units
    shadow: bool
    wait: str                    # "spinner", "ring" or "hourglass"
    accent: tuple[int, int, int] = (0, 0, 0)


STYLES = (
    Style("RiceBowl-Meridian-Cursors", "RiceBowl Meridian Cursors",
          "black body, white outline, soft drop shadow, spinning ring while busy",
          body=(14, 14, 16), ink=(255, 255, 255), outline=1.15, shadow=True, wait="spinner"),
    Style("RiceBowl-Win10-Cursors", "RiceBowl Windows 10 Cursors",
          "white body, thin black outline, no shadow, blue ring while busy",
          body=(255, 255, 255), ink=(0, 0, 0), outline=0.8, shadow=False, wait="ring",
          accent=(0, 120, 215)),
    Style("RiceBowl-Luna-Cursors", "RiceBowl XP Luna Cursors",
          "white body, black outline, soft drop shadow, sand hourglass while busy",
          body=(255, 255, 255), ink=(0, 0, 0), outline=1.0, shadow=True, wait="hourglass",
          accent=(222, 168, 52)),
    Style("RiceBowl-Phantom-Cursors", "RiceBowl Phantom Cursors",
          "obsidian body, crisp white outline, hard comic shadow, crimson ring while busy",
          body=(10, 10, 12), ink=(255, 255, 255), outline=1.25, shadow=True, wait="ring",
          accent=(217, 4, 22)),
)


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
        self.parts.append(("poly", list(points)))
        return self

    def rrect(self, x0, y0, x1, y1, radius):
        self.parts.append(("rrect", (x0, y0, x1, y1), radius))
        return self

    def ellipse(self, x0, y0, x1, y1):
        self.parts.append(("ellipse", (x0, y0, x1, y1)))
        return self

    def moved(self, factor: float, dx: float, dy: float) -> "Shape":
        """The same shape scaled by ``factor`` and shifted by (dx, dy)."""
        out = Shape((self.hotspot[0] * factor + dx, self.hotspot[1] * factor + dy))
        for part in self.parts:
            if part[0] == "poly":
                out.poly([(x * factor + dx, y * factor + dy) for x, y in part[1]])
            else:
                x0, y0, x1, y1 = part[1]
                box = (x0 * factor + dx, y0 * factor + dy, x1 * factor + dx, y1 * factor + dy)
                if part[0] == "rrect":
                    out.rrect(*box, part[2] * factor)
                else:
                    out.ellipse(*box)
        return out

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


def _paint(layer: Image.Image, color: tuple[int, int, int], mask: Image.Image) -> None:
    layer.alpha_composite(Image.composite(
        Image.new("RGBA", layer.size, (*color, 255)),
        Image.new("RGBA", layer.size, (0, 0, 0, 0)), mask))


def render(style: Style, shape: Shape, size: int, *, rotate: float = 0.0,
           cut: Shape | None = None, union: Shape | None = None,
           extra_ink: Shape | None = None, accent: Shape | None = None,
           ) -> tuple[Image.Image, tuple[int, int]]:
    """RGBA cursor image in ``style`` and its hotspot.

    ``extra_ink`` adds details in the outline colour and ``accent`` adds
    details in the accent colour, both only inside the body.
    """
    body = shape.mask(size, rotate)
    if cut is not None:
        body = ImageChops.subtract(body, cut.mask(size, rotate))
    if union is not None:
        body = ImageChops.lighter(body, union.mask(size, rotate))
    k = size / GRID * SS
    grow = max(3, int(style.outline * k)) | 1
    outline = body.filter(ImageFilter.MaxFilter(grow))
    layer = Image.new("RGBA", body.size, (0, 0, 0, 0))
    if style.shadow:
        shadow = outline.filter(ImageFilter.GaussianBlur(1.1 * k)).point(lambda v: int(v * 0.42))
        shadow = ImageChops.offset(shadow, int(0.6 * k), int(1.1 * k))
        layer.paste((0, 0, 0, 255), mask=shadow)
    _paint(layer, style.ink, outline)
    _paint(layer, style.body, body)
    if extra_ink is not None:
        _paint(layer, style.ink, ImageChops.multiply(extra_ink.mask(size, rotate), body))
    if accent is not None:
        _paint(layer, style.accent, ImageChops.multiply(accent.mask(size, rotate), body))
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


# ---- busy shapes -------------------------------------------------------------

def _wedge(angle: float, span: float, radius: float = 13.0) -> Shape:
    """A pie slice from the centre, ``span`` radians wide, starting at ``angle``."""
    points = [(16.0, 16.0)]
    for t in range(9):
        a = angle + span * t / 8
        points.append((16 + radius * math.cos(a), 16 + radius * math.sin(a)))
    return Shape((16.0, 16.0)).poly(points)


def ring() -> tuple[Shape, Shape]:
    return (Shape((16.0, 16.0)).ellipse(5.0, 5.0, 27.0, 27.0),
            Shape((16.0, 16.0)).ellipse(9.6, 9.6, 22.4, 22.4))


def hourglass() -> Shape:
    s = Shape((16.0, 16.0))
    s.rrect(8.5, 3.5, 23.5, 6.8, 1.2)
    s.rrect(8.5, 25.2, 23.5, 28.5, 1.2)
    s.poly([(10.2, 6.0), (21.8, 6.0), (21.8, 9.0), (17.0, 16.0), (21.8, 23.0),
            (21.8, 26.0), (10.2, 26.0), (10.2, 23.0), (15.0, 16.0), (10.2, 9.0)])
    return s


def sand(level: float) -> Shape:
    """Sand for ``level`` 0 (all on top) .. 1 (all at the bottom)."""
    s = Shape((16.0, 16.0))
    top = 9.4 + 6.0 * level
    if level < 1:
        half = 5.4 * (15.6 - top) / 6.2
        s.poly([(16 - half, top), (16 + half, top), (16.5, 15.6), (15.5, 15.6)])
        s.rrect(15.6, 15.4, 16.4, 25.0, 0.3)
    if level > 0:
        height = 6.4 * level
        s.poly([(10.8, 25.2), (21.2, 25.2), (16 + 2.2 * level, 25.2 - height),
                (16 - 2.2 * level, 25.2 - height)])
    return s


def busy_frames(style: Style, *, small: bool = False) -> tuple[list[list], int]:
    """Frames of the busy indicator; ``small`` ones sit beside an arrow."""
    def place(shape: Shape) -> Shape:
        return shape.moved(0.5, 15.0, 15.5) if small else shape

    def draw(size, shape, **kw):
        if not small:
            return render(style, shape, size, **kw)
        arrow_image, hot = render(style, arrow(), size)
        mark, _ = render(style, shape, size, **kw)
        arrow_image.alpha_composite(mark)
        return arrow_image, hot

    frames = []
    if style.wait == "hourglass":
        levels = [i / 7 for i in range(8)] + [1.0, 1.0]
        for level in levels:
            frames.append([draw(size, place(hourglass()), accent=place(sand(level)))
                           for size in SIZES])
        return frames, 140
    outer, hole = ring()
    steps = 18 if style.wait == "ring" else 12
    for step in range(steps):
        angle = 2 * math.pi * step / steps
        arc = _wedge(angle, math.pi * (0.75 if style.wait == "ring" else 0.67))
        detail = {"accent": place(arc)} if style.wait == "ring" else {"extra_ink": place(arc)}
        frames.append([draw(size, place(outer), cut=place(hole), **detail) for size in SIZES])
    return frames, 50 if style.wait == "ring" else 80


def still(style: Style, shape: Shape, rotate: float = 0.0, **kw):
    return [[render(style, shape, size, rotate=rotate, **kw) for size in SIZES]]


ALIASES = {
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
    "watch": "wait", "left_ptr_watch": "progress", "half-busy": "progress",
    "context-menu": "left_ptr", "help": "left_ptr", "copy": "left_ptr",
}


def build(style: Style) -> dict[str, list]:
    """Every cursor of ``style`` as ``{name: (frames, delay)}``."""
    files: dict[str, tuple[list, int]] = {
        "left_ptr": (still(style, arrow()), 0),
        "text": (still(style, ibeam()), 0),
        "pointer": (still(style, pointing_hand(), extra_ink=pointer_lines()), 0),
        "grab": (still(style, open_hand()), 0),
        "grabbing": (still(style, closed_hand()), 0),
        "sb_h_double_arrow": (still(style, _double_arrow()), 0),
        "sb_v_double_arrow": (still(style, _double_arrow(), rotate=90), 0),
        "size_fdiag": (still(style, _double_arrow(), rotate=-45), 0),
        "size_bdiag": (still(style, _double_arrow(), rotate=45), 0),
        "move": (still(style, move_cross()), 0),
        "crosshair": (still(style, crosshair()), 0),
    }
    outer, hole = ring()
    slash = Shape((16.0, 16.0)).poly([(9.4, 22.6), (22.6, 9.4), (24.2, 11.0), (11.0, 24.2)])
    inner = Shape((16.0, 16.0)).ellipse(8.2, 8.2, 23.8, 23.8)
    files["not-allowed"] = (still(style, Shape((16.0, 16.0)).ellipse(4.5, 4.5, 27.5, 27.5),
                                  cut=inner, union=slash), 0)
    files["wait"] = busy_frames(style)
    files["progress"] = busy_frames(style, small=True)
    return files


def write_theme(style: Style) -> int:
    out = ROOT / style.directory
    cursors = out / "cursors"
    cursors.mkdir(parents=True, exist_ok=True)
    files = build(style)
    for name, (frames, delay) in files.items():
        write_cursor(cursors / name, frames, delay=delay)
    for alias, target in ALIASES.items():
        link = cursors / alias
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(target)
    (out / "index.theme").write_text(
        f"[Icon Theme]\nName={style.title}\n"
        f"Comment=Original cursor set for RiceBowl: {style.look}\n"
        "Inherits=Adwaita\n", encoding="utf-8")
    (out / "PROVENANCE.md").write_text(
        f"# {style.directory} provenance\n\n"
        "Original artwork generated by `scripts/gen_rice_cursors.py` from plain\n"
        f"geometry (polygons, rounded rectangles, ellipses): {style.look};\n"
        "sizes 24/32/48/64, animated `wait` and `progress`. Nothing is traced from or\n"
        "copied out of any third-party or proprietary cursor set. License: MIT, same as\n"
        "the RiceBowl repository.\n", encoding="utf-8")
    return len(files)


def preview(path: Path) -> None:
    """A contact sheet: one row per theme on a mid-grey and a white strip."""
    names = ["left_ptr", "text", "pointer", "grab", "sb_h_double_arrow", "size_fdiag",
             "move", "not-allowed", "wait", "progress"]
    cell = 72
    sheet = Image.new("RGBA", (cell * len(names), cell * len(STYLES) * 2), (255, 255, 255, 255))
    for row, style in enumerate(STYLES):
        files = build(style)
        for col, name in enumerate(names):
            frames, _ = files[name]
            image, _ = frames[min(3, len(frames) - 1)][3]
            for band, colour in enumerate(((120, 128, 140, 255), (250, 250, 250, 255))):
                y = (row * 2 + band) * cell
                sheet.paste(Image.new("RGBA", (cell, cell), colour), (col * cell, y))
                sheet.alpha_composite(image, (col * cell + 4, y + 4))
    sheet.save(path)


def main(argv: list[str]) -> int:
    for style in STYLES:
        count = write_theme(style)
        print(f"wrote {count} cursors and {len(ALIASES)} aliases to {ROOT / style.directory}")
    if len(argv) == 2 and argv[0] == "--preview":
        preview(Path(argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
