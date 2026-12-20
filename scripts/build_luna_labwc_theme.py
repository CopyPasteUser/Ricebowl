#!/usr/bin/env python3
"""Regenerate RiceBowl's original XP-era Luna labwc theme (LX1).

Writes ``assets/themes/RiceBowl-Luna/openbox-3/themerc`` (from
``macrice.de.window_chrome.luna_themerc()``) and the labwc 0.7.x title button
PNGs. Everything is drawn here from fixed geometry and colours with Pillow:
no input images, no network, no AI inference, no Microsoft artwork. The look
is "XP era" (a white-rimmed rounded blue button with white glyphs, a red close
button with a white X) but the drawings are original RiceBowl work under the
repository's MIT licence.

labwc centres an image in its fixed 26 px x ``titlebar.height`` button slot,
so each face is 21 x 21 px with transparent corners.

    python3 scripts/build_luna_labwc_theme.py           # rewrite tracked files
    python3 scripts/build_luna_labwc_theme.py --check   # exit 1 if pixels/text differ

PNG bytes can differ between Pillow/zlib builds; ``--check`` and the tests
compare decoded RGBA pixels, not file hashes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageChops, ImageDraw  # noqa: E402

from ricebowl.de.window_chrome import (  # noqa: E402
    LUNA_BUTTON_IMAGES, LUNA_THEME_NAME, luna_themerc)

OUT = ROOT / "assets/themes" / LUNA_THEME_NAME / "openbox-3"
SIZE = 21          # final face size in px
SS = 4             # supersampling factor
RADIUS = 3

# (top, bottom) face gradients per kind and state.
FACES = {
    ("blue", "active"): ((0x6a, 0x9c, 0xf8), (0x2a, 0x5f, 0xe0)),
    ("blue", "active_hover"): ((0x92, 0xbb, 0xff), (0x3d, 0x77, 0xf2)),
    ("blue", "inactive"): ((0xaf, 0xc3, 0xf2), (0x8d, 0xa7, 0xe8)),
    ("blue", "inactive_hover"): ((0xc6, 0xd6, 0xf8), (0x9d, 0xb5, 0xee)),
    ("red", "active"): ((0xef, 0x86, 0x66), (0xc4, 0x37, 0x17)),
    ("red", "active_hover"): ((0xfb, 0xa4, 0x86), (0xd9, 0x4f, 0x2b)),
    ("red", "inactive"): ((0xe6, 0xb2, 0xa6), (0xcf, 0x8c, 0x7b)),
    ("red", "inactive_hover"): ((0xf0, 0xc4, 0xb8), (0xdb, 0x9c, 0x8b)),
}
RIM_ALPHA = {"active": 240, "inactive": 170}
GLYPH_ALPHA = {"active": 255, "inactive": 225}


def _s(value: float) -> int:
    return int(round(value * SS))


def _gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    size = SIZE * SS
    face = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(face)
    for y in range(size):
        t = y / (size - 1)
        # A soft upper "lit" band: the top 40 % stays close to the light tone.
        t = t * t if t < 0.4 else 0.16 + (t - 0.4) * 1.4
        t = min(1.0, t)
        color = tuple(int(round(a + (b - a) * t)) for a, b in zip(top, bottom))
        draw.line([(0, y), (size, y)], fill=(*color, 255))
    return face


def _rounded_mask(inset: float, radius: float) -> Image.Image:
    size = SIZE * SS
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [_s(inset), _s(inset), size - 1 - _s(inset), size - 1 - _s(inset)],
        radius=_s(radius), fill=255)
    return mask


def _glyph_mask(kind: str) -> Image.Image:
    size = SIZE * SS
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)

    def box(x0: float, y0: float, x1: float, y1: float, top: float, side: float) -> None:
        draw.rectangle([_s(x0), _s(y0), _s(x1) - 1, _s(y1) - 1], fill=255)
        draw.rectangle([_s(x0 + side), _s(y0 + top), _s(x1 - side) - 1, _s(y1 - side) - 1],
                       fill=0)

    if kind == "iconify":
        draw.rectangle([_s(5), _s(13), _s(14) - 1, _s(16.5) - 1], fill=255)
    elif kind == "max":
        box(5, 5, 16, 16, 3, 1.5)
    elif kind == "max_toggled":
        box(8, 4, 17, 13, 2.5, 1.5)
        # Clear the back window where the front one overlaps, then draw it.
        draw.rectangle([_s(4), _s(8), _s(13) - 1, _s(17) - 1], fill=0)
        box(4, 8, 13, 17, 2.5, 1.5)
    elif kind == "close":
        width = _s(2.6)
        draw.line([(_s(6), _s(6)), (_s(15), _s(15))], fill=255, width=width)
        draw.line([(_s(15), _s(6)), (_s(6), _s(15))], fill=255, width=width)
    else:
        raise ValueError(kind)
    return mask


def _button(kind: str, state: str, hover: bool) -> Image.Image:
    size = SIZE * SS
    tone = "red" if kind == "close" else "blue"
    top, bottom = FACES[(tone, f"{state}_hover" if hover else state)]
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rim = Image.new("RGBA", (size, size), (255, 255, 255, RIM_ALPHA[state]))
    image.paste(rim, (0, 0), _rounded_mask(0, RADIUS))
    image.paste(_gradient(top, bottom), (0, 0), _rounded_mask(1, RADIUS - 1))
    glyph = Image.new("RGBA", (size, size), (255, 255, 255, GLYPH_ALPHA[state]))
    image.alpha_composite(Image.composite(glyph, Image.new("RGBA", (size, size)),
                                          _glyph_mask(kind)))
    return image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def _menu(state: str, hover: bool) -> Image.Image:
    """An original generic 'window' glyph for labwc's window-menu button."""
    size = SIZE * SS
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if hover:
        draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=_s(RADIUS),
                               fill=(255, 255, 255, 80))
    alpha = GLYPH_ALPHA[state]
    frame = (0x0c, 0x2f, 0x8a, alpha)
    draw.rounded_rectangle([_s(3), _s(4), _s(18) - 1, _s(17) - 1], radius=_s(1.5), fill=frame)
    draw.rectangle([_s(4), _s(5), _s(17) - 1, _s(8) - 1], fill=(0x9c, 0xc0, 0xff, alpha))
    draw.rectangle([_s(4), _s(8), _s(17) - 1, _s(16) - 1], fill=(0xff, 0xff, 0xff, alpha))
    draw.rectangle([_s(6), _s(10), _s(12) - 1, _s(11) - 1], fill=(0x6f, 0x8b, 0xd8, alpha))
    draw.rectangle([_s(6), _s(12.5), _s(14) - 1, _s(13.5) - 1], fill=(0x6f, 0x8b, 0xd8, alpha))
    return image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def _clean(image: Image.Image) -> Image.Image:
    """Drop near-invisible resampling ringing so slot corners stay transparent."""
    alpha = image.getchannel("A").point(lambda value: 0 if value < 12 else value)
    image.putalpha(alpha)
    return image


def render() -> dict[str, Image.Image]:
    images = {}
    for name in LUNA_BUTTON_IMAGES:
        stem, state = name[:-len(".png")].rsplit("-", 1)
        hover = stem.endswith("_hover")
        kind = stem[:-len("_hover")] if hover else stem
        images[name] = _clean(_menu(state, hover) if kind == "menu"
                              else _button(kind, state, hover))
    return images


def _same(a: Image.Image, b: Image.Image) -> bool:
    return a.size == b.size and ImageChops.difference(
        a.convert("RGBA"), b.convert("RGBA")).getbbox() is None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args(argv)
    images = render()
    if args.check:
        stale = []
        if (args.output / "themerc").read_text(encoding="utf-8") != luna_themerc():
            stale.append("themerc")
        for name, image in images.items():
            try:
                with Image.open(args.output / name) as tracked:
                    if not _same(tracked, image):
                        stale.append(name)
            except OSError:
                stale.append(name)
        if stale:
            print("Luna labwc theme is stale: " + ", ".join(stale), file=sys.stderr)
            return 1
        return 0
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "themerc").write_text(luna_themerc(), encoding="utf-8")
    for name, image in images.items():
        image.save(args.output / name, format="PNG", optimize=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
