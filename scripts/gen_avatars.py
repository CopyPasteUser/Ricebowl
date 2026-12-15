#!/usr/bin/env python3
"""Generate 8 polished 256x256 PNG user avatar presets under assets/avatars/."""
from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

OUT_DIR = Path(__file__).resolve().parents[1] / "assets" / "avatars"
SIZE = 512
FINAL = 256


def _vertical_gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE))
    draw = ImageDraw.Draw(img)
    for y in range(SIZE):
        t = y / (SIZE - 1)
        r = round(top[0] * (1 - t) + bottom[0] * t)
        g = round(top[1] * (1 - t) + bottom[1] * t)
        b = round(top[2] * (1 - t) + bottom[2] * t)
        draw.line([(0, y), (SIZE, y)], fill=(r, g, b, 255))
    return img


def _glow(base: Image.Image, bbox: tuple[int, int, int, int], color: tuple[int, int, int, int], blur: int) -> Image.Image:
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse(bbox, fill=color)
    return Image.alpha_composite(base, layer.filter(ImageFilter.GaussianBlur(blur)))


def _save(img: Image.Image, name: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    img.resize((FINAL, FINAL), Image.LANCZOS).save(OUT_DIR / f"{name}.png", "PNG", optimize=True)


def gen_alpine_peak() -> None:
    img = _vertical_gradient((34, 48, 92), (226, 134, 118))
    img = _glow(img, (260, 80, 460, 280), (255, 224, 168, 190), 38)
    d = ImageDraw.Draw(img)
    d.ellipse((326, 136, 394, 204), fill=(255, 244, 214, 240))
    d.polygon([(-20, 440), (140, 230), (310, 440)], fill=(68, 72, 114, 255))
    d.polygon([(140, 230), (186, 290), (148, 280), (118, 300)], fill=(252, 232, 222, 230))
    d.polygon([(170, 470), (356, 188), (540, 470)], fill=(44, 52, 88, 255))
    d.polygon([(356, 188), (404, 260), (362, 246), (326, 268)], fill=(244, 246, 255, 245))
    mist = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(mist).rectangle((0, 380, SIZE, SIZE), fill=(210, 205, 225, 135))
    img = Image.alpha_composite(img, mist.filter(ImageFilter.GaussianBlur(28)))
    d2 = ImageDraw.Draw(img)
    d2.polygon([(-20, 512), (240, 350), (532, 512)], fill=(26, 34, 62, 255))
    _save(img, "alpine-peak")


def gen_blue_horizon() -> None:
    img = _vertical_gradient((10, 18, 42), (24, 52, 92))
    img = _glow(img, (40, 100, 420, 280), (54, 236, 196, 145), 42)
    img = _glow(img, (120, 60, 480, 240), (88, 168, 255, 135), 46)
    d = ImageDraw.Draw(img)
    for x, y, r in ((90, 74, 3), (180, 52, 2), (290, 92, 3), (410, 64, 2), (452, 130, 3), (120, 140, 2)):
        d.ellipse((x - r, y - r, x + r, y + r), fill=(238, 248, 255, 210))
    d.rectangle((0, 336, SIZE, SIZE), fill=(12, 24, 52, 235))
    img = _glow(img, (90, 326, 420, 430), (62, 212, 196, 75), 26)
    _save(img, "blue-horizon")


def gen_warm_sunset() -> None:
    img = _vertical_gradient((82, 34, 92), (248, 132, 76))
    img = _glow(img, (136, 136, 376, 376), (255, 212, 118, 215), 32)
    d = ImageDraw.Draw(img)
    d.ellipse((176, 176, 336, 336), fill=(255, 228, 146, 250))
    d.polygon([(0, 360), (170, 300), (360, 355), (512, 315), (512, 512), (0, 512)], fill=(96, 38, 76, 255))
    d.polygon([(0, 420), (220, 368), (512, 412), (512, 512), (0, 512)], fill=(54, 22, 54, 255))
    _save(img, "warm-sunset")


def gen_forest_pine() -> None:
    img = _vertical_gradient((28, 66, 60), (146, 198, 168))
    img = _glow(img, (190, 40, 470, 300), (252, 236, 176, 135), 42)
    d = ImageDraw.Draw(img)
    for cx, base_y, w, h, col in (
        (110, 420, 150, 220, (44, 92, 76, 220)),
        (390, 430, 170, 240, (44, 92, 76, 220)),
        (256, 460, 220, 300, (24, 62, 50, 255)),
    ):
        d.polygon([(cx, base_y - h), (cx - w // 2, base_y), (cx + w // 2, base_y)], fill=col)
    d.rectangle((0, 428, SIZE, SIZE), fill=(18, 46, 38, 255))
    _save(img, "forest-pine")


def gen_night_owl() -> None:
    img = _vertical_gradient((18, 22, 46), (48, 56, 102))
    img = _glow(img, (116, 76, 396, 356), (255, 244, 214, 150), 34)
    d = ImageDraw.Draw(img)
    d.ellipse((136, 96, 376, 336), fill=(252, 244, 220, 245))
    d.ellipse((150, 188, 362, 420), fill=(72, 84, 128, 255))
    d.ellipse((174, 212, 250, 288), fill=(248, 250, 255, 255))
    d.ellipse((262, 212, 338, 288), fill=(248, 250, 255, 255))
    d.ellipse((196, 234, 228, 266), fill=(24, 28, 48, 255))
    d.ellipse((284, 234, 316, 266), fill=(24, 28, 48, 255))
    d.ellipse((202, 240, 212, 250), fill=(255, 255, 255, 255))
    d.ellipse((290, 240, 300, 250), fill=(255, 255, 255, 255))
    d.polygon([(256, 276), (240, 304), (272, 304)], fill=(244, 178, 62, 255))
    _save(img, "night-owl")


def gen_minimal_cat() -> None:
    img = _vertical_gradient((104, 92, 148), (226, 164, 178))
    img = _glow(img, (96, 96, 416, 416), (255, 228, 236, 110), 36)
    d = ImageDraw.Draw(img)
    d.polygon([(142, 230), (166, 114), (236, 186)], fill=(246, 244, 248, 255))
    d.polygon([(370, 230), (346, 114), (276, 186)], fill=(246, 244, 248, 255))
    d.polygon([(156, 214), (172, 138), (220, 186)], fill=(244, 176, 190, 255))
    d.polygon([(356, 214), (340, 138), (292, 186)], fill=(244, 176, 190, 255))
    d.ellipse((136, 168, 376, 400), fill=(246, 244, 248, 255))
    d.ellipse((190, 248, 224, 282), fill=(42, 46, 66, 255))
    d.ellipse((288, 248, 322, 282), fill=(42, 46, 66, 255))
    d.ellipse((196, 254, 206, 264), fill=(255, 255, 255, 255))
    d.ellipse((294, 254, 304, 264), fill=(255, 255, 255, 255))
    d.polygon([(256, 304), (242, 288), (270, 288)], fill=(238, 138, 154, 255))
    _save(img, "minimal-cat")


def gen_ocean_wave() -> None:
    img = _vertical_gradient((16, 68, 128), (58, 196, 214))
    img = _glow(img, (140, 60, 380, 300), (168, 244, 255, 130), 36)
    d = ImageDraw.Draw(img)
    pts = [(0, 512), (0, 300)]
    for x in range(0, SIZE + 1, 16):
        pts.append((x, 290 + round(32 * math.sin(x / 64.0))))
    pts.append((SIZE, 512))
    d.polygon(pts, fill=(22, 118, 172, 245))
    pts2 = [(0, 512), (0, 365)]
    for x in range(0, SIZE + 1, 16):
        pts2.append((x, 355 + round(24 * math.cos(x / 56.0))))
    pts2.append((SIZE, 512))
    d.polygon(pts2, fill=(232, 248, 255, 215))
    _save(img, "ocean-wave")


def gen_cobalt_prism() -> None:
    img = _vertical_gradient((20, 26, 56), (36, 58, 122))
    img = _glow(img, (60, 80, 340, 360), (64, 156, 255, 195), 48)
    img = _glow(img, (180, 120, 450, 390), (168, 85, 247, 175), 48)
    img = _glow(img, (120, 200, 380, 440), (34, 211, 238, 155), 44)
    ring = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((118, 118, 394, 394), outline=(255, 255, 255, 170), width=12)
    img = Image.alpha_composite(img, ring)
    _save(img, "cobalt-prism")


def main() -> None:
    gen_alpine_peak()
    gen_blue_horizon()
    gen_warm_sunset()
    gen_forest_pine()
    gen_night_owl()
    gen_minimal_cat()
    gen_ocean_wave()
    gen_cobalt_prism()


if __name__ == "__main__":
    main()
