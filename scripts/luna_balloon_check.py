"""Pixel checks for scripts/smoke_luna_balloon.sh (real labwc captures)."""
import os
import sys
from pathlib import Path

from PIL import Image

out = Path(sys.argv[1])
BALLOON = (0xFF, 0xFF, 0xE1)
REGION = (600, 300, 1024, 735)  # above the taskbar, right half
CARD = (784, 492, 1016, 730)  # the whole painted volume card (luna_popups card_rect(Volume)), bottom-right of the 288x240 popup surface


def count(name, color, box=REGION):
    image = Image.open(out / f"xp-luna-balloon-{name}.png").convert("RGB").crop(box)
    getter = getattr(image, "get_flattened_data", None) or image.getdata
    return sum(1 for pixel in getter() if pixel == color)


shown = count("shown", BALLOON)
over_card = count("under-volume", BALLOON, CARD)
expired = count("expired", BALLOON)
critical = count("critical", BALLOON)
print(f"balloon px shown={shown} over-volume-card={over_card} "
      f"after-timeout={expired} critical-after-12s={critical}")
assert shown > 8000, "no balloon painted"
assert expired < 50, f"balloon did not expire ({expired} px)"
assert critical > 8000, f"critical balloon was dismissed ({critical} px)"
# The XP volume card belongs above a balloon: P0-7 put the Luna tray popups on
# the overlay layer (Mako stays on top). Enforced by default;
# BALLOON_REQUIRE_CARD_ABOVE=0 skips it for diagnosis only.
if os.environ.get("BALLOON_REQUIRE_CARD_ABOVE") != "0":
    assert over_card < 3000, f"balloon paints over the volume card ({over_card} px)"
