"""Pixel checks for scripts/smoke_luna_taskbar_menu.sh (real labwc captures)."""
import sys
from pathlib import Path

from PIL import Image, ImageChops

runtime = Path(sys.argv[1])


def load(name):
    return Image.open(runtime / name).convert("RGB")


def changed(a, b):
    diff = ImageChops.difference(load(a), load(b))
    return sum(pixel != (0, 0, 0) for pixel in diff.getdata())


icon = load("icon.png")
colors = len(set(icon.getdata()))
assert icon.size == (16, 16) and colors >= 6, f"task icon not painted ({colors} colors)"
hidden = changed("win-visible.png", "win-minimized.png")
assert hidden > 2000, f"Minimize did not hide the real window ({hidden} pixels)"
shown = changed("win-minimized.png", "win-restored.png")
assert shown > 2000, f"Restore did not return the real window ({shown} pixels)"
menu = changed("desktop-plain.png", "desktop-menu.png")
assert menu > 1500, f"the desktop root menu did not appear ({menu} pixels)"
print(f"LX5/LX6 pixels: icon colors={colors} minimize={hidden} restore={shown} root-menu={menu}")
