#!/usr/bin/env python3
"""Generate 8 original 256x256 PNG user avatar presets under assets/avatars/."""
from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parents[1] / "assets" / "avatars"
SIZE = 512  # render at 2x and downsample for crisp anti-aliasing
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


def _save(img: Image.Image, name: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    img.resize((FINAL, FINAL), Image.LANCZOS).save(OUT_DIR / f"{name}.png", "PNG", optimize=True)


def gen_alpine_peak() -> None:
    img = _vertical_gradient((38, 84, 156), (132, 186, 238))
    d = ImageDraw.Draw(img)
    d.ellipse((340, 72, 420, 152), fill=(255, 240, 190, 235))
    d.polygon([(0, 440), (190, 190), (360, 440)], fill=(45, 72, 112, 255))
    d.polygon([(190, 190), (242, 256), (198, 248), (170, 270), (140, 254)], fill=(242, 248, 255, 255))
    d.polygon([(180, 460), (350, 230), (512, 460)], fill=(62, 95, 140, 255))
    d.polygon([(350, 230), (392, 286), (356, 278), (324, 294)], fill=(235, 244, 255, 255))
    d.rectangle((0, 420, SIZE, SIZE), fill=(32, 54, 88, 255))
    _save(img, "alpine-peak")


def gen_blue_horizon() -> None:
    img = _vertical_gradient((18, 48, 108), (74, 152, 236))
    d = ImageDraw.Draw(img)
    d.ellipse((156, 156, 356, 356), fill=(255, 255, 255, 48))
    d.ellipse((196, 196, 316, 316), fill=(255, 255, 255, 96))
    d.rectangle((0, 310, SIZE, SIZE), fill=(16, 42, 92, 220))
    _save(img, "blue-horizon")


def gen_warm_sunset() -> None:
    img = _vertical_gradient((96, 36, 92), (244, 134, 68))
    d = ImageDraw.Draw(img)
    d.ellipse((146, 170, 366, 390), fill=(255, 212, 102, 245))
    d.rectangle((0, 330, SIZE, SIZE), fill=(58, 24, 64, 240))
    _save(img, "warm-sunset")


def gen_forest_pine() -> None:
    img = _vertical_gradient((26, 72, 58), (82, 162, 118))
    d = ImageDraw.Draw(img)
    d.polygon([(256, 96), (136, 260), (376, 260)], fill=(34, 108, 72, 255))
    d.polygon([(256, 176), (112, 356), (400, 356)], fill=(26, 88, 58, 255))
    d.rectangle((236, 356, 276, 430), fill=(92, 62, 44, 255))
    d.rectangle((0, 420, SIZE, SIZE), fill=(20, 56, 40, 255))
    _save(img, "forest-pine")


def gen_night_owl() -> None:
    img = _vertical_gradient((18, 24, 48), (44, 60, 104))
    d = ImageDraw.Draw(img)
    d.ellipse((128, 128, 384, 400), fill=(86, 104, 148, 255))
    d.ellipse((158, 190, 242, 274), fill=(245, 248, 255, 255))
    d.ellipse((270, 190, 354, 274), fill=(245, 248, 255, 255))
    d.ellipse((184, 216, 218, 250), fill=(22, 28, 48, 255))
    d.ellipse((294, 216, 328, 250), fill=(22, 28, 48, 255))
    d.polygon([(256, 266), (238, 296), (274, 296)], fill=(242, 178, 58, 255))
    _save(img, "night-owl")


def gen_minimal_cat() -> None:
    img = _vertical_gradient((52, 64, 88), (94, 112, 144))
    d = ImageDraw.Draw(img)
    d.polygon([(140, 210), (164, 110), (232, 180)], fill=(238, 242, 248, 255))
    d.polygon([(372, 210), (348, 110), (280, 180)], fill=(238, 242, 248, 255))
    d.ellipse((136, 160, 376, 392), fill=(238, 242, 248, 255))
    d.ellipse((190, 242, 224, 276), fill=(36, 44, 62, 255))
    d.ellipse((288, 242, 322, 276), fill=(36, 44, 62, 255))
    d.polygon([(256, 296), (242, 282), (270, 282)], fill=(234, 138, 146, 255))
    _save(img, "minimal-cat")


def gen_ocean_wave() -> None:
    img = _vertical_gradient((16, 86, 132), (62, 182, 212))
    d = ImageDraw.Draw(img)
    pts = [(0, 512), (0, 320)]
    for x in range(0, SIZE + 1, 16):
        y = 300 + round(34 * math.sin(x / 64.0))
        pts.append((x, y))
    pts.append((SIZE, 512))
    d.polygon(pts, fill=(24, 128, 176, 240))
    pts2 = [(0, 512), (0, 370)]
    for x in range(0, SIZE + 1, 16):
        y = 360 + round(26 * math.cos(x / 58.0))
        pts2.append((x, y))
    pts2.append((SIZE, 512))
    d.polygon(pts2, fill=(236, 248, 255, 220))
    _save(img, "ocean-wave")


def gen_cobalt_prism() -> None:
    img = _vertical_gradient((22, 36, 74), (48, 86, 168))
    d = ImageDraw.Draw(img)
    d.polygon([(256, 84), (420, 256), (256, 428), (92, 256)], fill=(82, 152, 244, 220))
    d.polygon([(256, 84), (420, 256), (256, 256)], fill=(140, 200, 255, 230))
    d.polygon([(256, 256), (420, 256), (256, 428)], fill=(48, 108, 206, 230))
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
