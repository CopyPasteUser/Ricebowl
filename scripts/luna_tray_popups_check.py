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

# Popup surface 288x240 at (728, 490); the volume card is its bottom-right 128x178.
card = (888, 552, 1016, 730)
beige_open = count(volume, card, lambda p: p == BEIGE)
beige_closed = count(closed, card, lambda p: p == BEIGE)
assert beige_open > 8000 and beige_closed < 500, (beige_open, beige_closed)
left_of_card = (728, 490, 880, 730)
assert count(volume, left_of_card, lambda p: p == BEIGE) < 200, "card is not corner-anchored"

residue = sum(1 for p in ImageChops.difference(closed.crop((728, 490, 1024, 730)),
                                               dismissed.crop((728, 490, 1024, 730))).getdata()
              if p != (0, 0, 0))
assert residue < 400, f"popup did not dismiss on an outside click ({residue} pixels left)"

blue_title = count(network, (730, 492, 1016, 518), lambda p: p[2] > 190 and p[0] < 110)
beige_net = count(network, (730, 520, 1016, 725), lambda p: p == BEIGE)
assert blue_title > 2500 and beige_net > 3000, (blue_title, beige_net)
print(f"tray popups pixels: volume-beige={beige_open} dismiss-residue={residue} "
      f"network-title={blue_title} network-body={beige_net}")
