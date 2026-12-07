#!/usr/bin/env python3
"""Pixel checks for scripts/smoke_luna_task_preview.sh (real grim captures).

  bbox IMAGE                          print the bounding box of the card background
  absent IMAGE                        fail unless no card background is on screen
  card IMAGE SCALE W H CENTER_X       fail unless the card has the logical size
                                      W x H, sits right above the 30 px panel,
                                      is centred on CENTER_X (or clamped to the
                                      screen) and really painted an icon and text

The card background is the exact XP tooltip yellow 0xffffe1, surrounded by a
one logical pixel black border; nothing else in the Luna shell uses that exact
colour above the taskbar, so its bounding box is the card.
"""
import sys

from PIL import Image, ImageChops

YELLOW = (255, 255, 225)
PANEL = 30
PAD_X = 8
LOGICAL_HEIGHT = 768


def yellow_bbox(image):
    red, green, blue = image.split()
    mask = ImageChops.multiply(
        ImageChops.multiply(
            red.point(lambda v: 255 if v == YELLOW[0] else 0),
            green.point(lambda v: 255 if v == YELLOW[1] else 0),
        ),
        blue.point(lambda v: 255 if v == YELLOW[2] else 0),
    )
    return mask.getbbox()


def load(path):
    return Image.open(path).convert("RGB")


def main():
    mode, path = sys.argv[1], sys.argv[2]
    image = load(path)
    box = yellow_bbox(image)
    if mode == "bbox":
        print("none" if box is None else " ".join(map(str, box)))
        return
    if mode == "absent":
        assert box is None, f"a card is still on screen at {box}"
        print("absent")
        return
    assert mode == "card", mode
    scale = float(sys.argv[3])
    width, height, center = int(sys.argv[4]), int(sys.argv[5]), float(sys.argv[6])
    assert box is not None, "no card on screen"
    x0, y0, x1, y1 = box
    # The yellow fill is the card minus its one-pixel border on each side.
    want_w, want_h = (width - 2) * scale, (height - 2) * scale
    slack = max(2.0, scale)
    assert abs((x1 - x0) - want_w) <= slack, f"card width {x1 - x0}, expected {want_w}"
    assert abs((y1 - y0) - want_h) <= slack, f"card height {y1 - y0}, expected {want_h}"
    # Directly above the panel: 2 logical px gap (the tooltip margin).
    want_bottom = (LOGICAL_HEIGHT - PANEL - 2 - 1) * scale
    assert abs(y1 - want_bottom) <= 2 * scale, f"card bottom {y1}, expected {want_bottom}"
    middle = (x0 + x1) / 2 / scale
    clamped = center - width / 2 < 0 or center + width / 2 > image.width / scale
    assert clamped or abs(middle - center) <= 4, f"card centre {middle}, button centre {center}"
    # A black border surrounds the fill.
    border = image.getpixel((max(x0 - 1, 0), (y0 + y1) // 2))
    assert border == (0, 0, 0), f"no black border left of the card: {border}"
    # The application icon is really painted (the PNG is at least 6 colours).
    icon_x = int(x0 - scale + PAD_X * scale)
    icon_box = (icon_x, int(y0), int(icon_x + 16 * scale), int(y0 + 24 * scale))
    colors = len(set(image.crop(icon_box).getdata()))
    assert colors >= 6, f"application icon not painted ({colors} colours)"
    # Title text exists to the right of the icon: dark ink pixels.
    text_box = (int(icon_x + 22 * scale), int(y0), int(x1 - 8 * scale), int(y0 + 22 * scale))
    ink = sum(1 for p in image.crop(text_box).getdata() if sum(p) < 560)
    assert ink >= 40, f"title text not painted ({ink} ink pixels)"
    print(f"card ok bbox={box} scale={scale} colors={colors} ink={ink}")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        print(f"luna task preview check failed: {error}", file=sys.stderr)
        sys.exit(1)
