"""Pixel checks for scripts/smoke_luna_tray_popups.sh (real labwc captures)."""
import sys
from pathlib import Path

from PIL import Image, ImageChops

runtime, out = Path(sys.argv[1]), Path(sys.argv[2])
has_battery = len(sys.argv) > 3 and sys.argv[3] == "1"
BEIGE = (0xEC, 0xE9, 0xD8)
BALLOON = (0xFF, 0xFF, 0xE1)
STRIP = (0xDF, 0xEA, 0xF8)
SEPARATOR = (0xB4, 0xC9, 0xE8)


def load(path):
    return Image.open(path).convert("RGB")


def count(image, box, predicate):
    region = image.crop(box)
    return sum(1 for pixel in region.getdata() if predicate(pixel))


def dark(pixel):
    return max(pixel) < 0x90


closed = load(runtime / "closed.png")
volume = load(out / "xp-luna-volume-popup.png")
dismissed = load(runtime / "dismissed.png")
network = load(out / "xp-luna-network-popup.png")
osd = load(out / "xp-luna-mic-mute-osd.png")

# Popup surface 288x240 at (728, 490). The volume card is its bottom-right
# 232x238: slider, output devices, Mute and the Sound link. Brightness is not
# on it any more (it moved to the power card), so its old right-hand column
# must carry no brightness fill colour.
card = (784, 492, 1016, 730)
beige_open = count(volume, card, lambda p: p == BEIGE)
beige_closed = count(closed, card, lambda p: p == BEIGE)
assert beige_open > 20000 and beige_closed < 500, (beige_open, beige_closed)
left_of_card = (728, 490, 776, 730)
assert count(volume, left_of_card, lambda p: p == BEIGE) < 200, "card is not corner-anchored"
brightness_fill = count(volume, card, lambda p: p == (0xE0, 0xB0, 0x30))
assert brightness_fill == 0, "brightness is drawn on the volume card"
# The title is a centred line at the top and the Mute / Sound row sits at the
# bottom; both are real text, not an empty beige slab.
assert count(volume, (784 + 60, 492 + 8, 784 + 172, 492 + 24), dark) > 40, "volume title missing"
assert count(volume, (784 + 4, 492 + 216, 1016 - 4, 492 + 236), dark) > 60, "Mute row missing"

residue = sum(1 for p in ImageChops.difference(closed.crop((728, 490, 1024, 730)),
                                               dismissed.crop((728, 490, 1024, 730))).getdata()
              if p != (0, 0, 0))
assert residue < 400, f"popup did not dismiss on an outside click ({residue} pixels left)"

# Wi-Fi card (the whole 288x240 surface). Title bar blue; two-line status strip
# (y 28..56) whose separator line is never overwritten by text; the list
# (y 58..168) is never a blank white box: with no adapter it explains itself.
blue_title = count(network, (730, 492, 1016, 518), lambda p: p[2] > 190 and p[0] < 110)
beige_net = count(network, (730, 520, 1016, 725), lambda p: p == BEIGE)
assert blue_title > 2500 and beige_net > 2500, (blue_title, beige_net)
strip = count(network, (730, 520, 1016, 545), lambda p: p == STRIP)
assert strip > 4000, f"status strip not painted ({strip})"
separator = count(network, (736, 490 + 55, 1008, 490 + 56), lambda p: p == SEPARATOR)
assert separator > 250, f"status strip separator overwritten ({separator})"
strip_text = count(network, (736, 520, 1008, 545), dark)
assert strip_text > 80, "status strip has no text"
list_text = count(network, (736, 490 + 60, 1008, 490 + 166), dark)
assert list_text > 200, f"empty Wi-Fi list shows no explanation ({list_text})"

# Fn-key notice on Luna: a pale-yellow balloon card with a dark/red border and
# an icon (no tail or close mark: platform limit, see osd.rs).
balloon = count(osd, (760, 16, 1008, 86), lambda p: p == BALLOON)
assert balloon > 6000, f"Fn-key notice is not drawn as a balloon ({balloon})"
icon = count(osd, (772, 37, 800, 65), lambda p: p[0] > 0xA0 and p[1] < 0x40 or p[2] > 0xB0 and p[0] < 0x50)
assert icon > 300, f"Fn-key notice has no icon ({icon})"

power_note = ""
if has_battery:
    power = load(out / "xp-luna-power-popup.png")
    power_card = (784, 562, 1016, 730)
    assert count(power, power_card, lambda p: p == BEIGE) > 15000, "power card missing"
    assert count(power, (784, 492, 1016, 556), lambda p: p == BEIGE) < 200, "power card not corner-anchored"
    assert count(power, (792, 562 + 114, 1008, 562 + 136), dark) > 20, "brightness row missing"
    power_note = " power-card=ok"
print(f"tray popups pixels: volume-beige={beige_open} dismiss-residue={residue} "
      f"network-title={blue_title} network-body={beige_net} strip-text={strip_text} "
      f"list-text={list_text} balloon={balloon}{power_note}")
