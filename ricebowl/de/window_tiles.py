"""Windows in halves and corners with Super+arrows, the same in every rice.

``riceplate-native`` remembers where it put each window and answers a hidden key for the
next half or corner. Only the private labwc configuration knows these keys, and no keyboard
has them. The order is that of ``Tile::ALL`` in ``window_tiling.rs``.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

COMMAND = "riceplate-native --desktop-command tile-"
# (key of the rice, direction); the owner's own shortcut on such a key goes first.
ARROWS = (("W-Left", "left"), ("W-Right", "right"), ("W-Up", "up"), ("W-Down", "down"))
HALVES = (("F25", "left"), ("F26", "right"), ("F27", "up"), ("F28", "down"))
CORNERS = (("F29", "ricebowl-top-left", "0%", "0%"), ("F30", "ricebowl-top-right", "50%", "0%"),
           ("F31", "ricebowl-bottom-left", "0%", "50%"),
           ("F32", "ricebowl-bottom-right", "50%", "50%"))
KEYS = frozenset(row[0] for row in (*HALVES, *CORNERS))
HINT = ("Super + arrow puts a window into one half of the screen. A second arrow takes it into "
        "the corner: first up, then left.")


def _bind(keyboard: ET.Element, key: str, action: str, name: str, value: str) -> None:
    binding = ET.SubElement(keyboard, "keybind", key=key)
    ET.SubElement(ET.SubElement(binding, "action", name=action), name).text = value


def remove(root: ET.Element) -> bool:
    """Take out exactly what ``apply`` adds."""
    found = False
    for keyboard in root.findall("keyboard"):
        for binding in keyboard.findall("keybind"):
            if binding.get("key") in KEYS:
                keyboard.remove(binding)
                found = True
    names = {name for _key, name, _x, _y in CORNERS}
    for regions in root.findall("regions"):
        for region in regions.findall("region"):
            if region.get("name") in names:
                regions.remove(region)
                found = True
        if found and not len(regions):
            root.remove(regions)
    return found


def apply(root: ET.Element) -> None:
    """Add the four corners and the hidden keys to a private labwc configuration."""
    remove(root)
    keyboard = root.find("keyboard")
    if keyboard is None:
        keyboard = ET.SubElement(root, "keyboard")
    regions = root.find("regions")
    if regions is None:
        regions = ET.SubElement(root, "regions")
    for key, direction in HALVES:
        _bind(keyboard, key, "SnapToEdge", "direction", direction)
    for key, name, x, y in CORNERS:
        ET.SubElement(regions, "region", name=name, x=x, y=y, width="50%", height="50%")
        _bind(keyboard, key, "SnapToRegion", "region", name)
