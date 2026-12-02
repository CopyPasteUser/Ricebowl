"""Pixel checks for scripts/smoke_luna_tray_popups.sh (real labwc captures)."""
import sys
from pathlib import Path

from PIL import Image, ImageChops

runtime, out = Path(sys.argv[1]), Path(sys.argv[2])
BEIGE = (0xEC, 0xE9, 0xD8)


def load(path):
    return Image.open(path).convert("RGB")


def count(image, box, predicate):
    region = image.crop(box)
    return sum(1 for pixel in region.getdata() if predicate(pixel))


closed = load(runtime / "closed.png")
volume = load(out / "xp-luna-volume-popup.png")
dismissed = load(runtime / "dismissed.png")
network = load(out / "xp-luna-network-popup.png")

# Popup surface 288x240 at (728, 490); the volume card (volume + brightness
# columns, output devices) is its bottom-right 232x238.
card = (784, 492, 1016, 730)
beige_open = count(volume, card, lambda p: p == BEIGE)
beige_closed = count(closed, card, lambda p: p == BEIGE)
assert beige_open > 20000 and beige_closed < 500, (beige_open, beige_closed)
left_of_card = (728, 490, 776, 730)
assert count(volume, left_of_card, lambda p: p == BEIGE) < 200, "card is not corner-anchored"

# Honest states (no WirePlumber / backlight in the disposable session): the
# brightness column has no slider thumb and the device area names the problem
# instead of listing a made-up device; the column stays plain beige.
thumbs = count(volume, (784 + 124, 492 + 28, 784 + 224, 492 + 130), lambda p: p == (0xE0, 0xB0, 0x30))
assert thumbs == 0, "brightness fill drawn without a backlight device"

residue = sum(1 for p in ImageChops.difference(closed.crop((728, 490, 1024, 730)),
                                               dismissed.crop((728, 490, 1024, 730))).getdata()
              if p != (0, 0, 0))
assert residue < 400, f"popup did not dismiss on an outside click ({residue} pixels left)"

blue_title = count(network, (730, 492, 1016, 518), lambda p: p[2] > 190 and p[0] < 110)
beige_net = count(network, (730, 520, 1016, 725), lambda p: p == BEIGE)
assert blue_title > 2500 and beige_net > 3000, (blue_title, beige_net)
print(f"tray popups pixels: volume-beige={beige_open} dismiss-residue={residue} "
      f"network-title={blue_title} network-body={beige_net}")
