"""Windows 10 Wayland keybinds for labwc."""
from __future__ import annotations

import xml.etree.ElementTree as ET

WIN10_KEYBINDS: tuple[tuple[str, str, str], ...] = (
    ("Super_L", "Execute", "ricebowl de panel-ipc --action start-menu"),
    ("W-s", "Execute", "ricebowl de panel-ipc --action search"),
    ("W-e", "Execute", "ricefield"),
    ("W-i", "Execute", "ricebowl de settings"),
    ("W-a", "Execute", "ricebowl de panel-ipc --action action-center"),
    ("W-l", "Execute", "ricebowl de lock"),
    ("W-d", "ToggleShowDesktop", ""),
    ("W-Tab", "Execute", "ricebowl de panel-ipc --action task-view"),
    ("A-Tab", "Execute", "ricebowl de panel-ipc --action app-switcher"),
    ("A-S-Tab", "Execute", "ricebowl de panel-ipc --action app-switcher-back"),
    ("W-Left", "SnapToEdge", "left"),
    ("W-Right", "SnapToEdge", "right"),
    ("W-Up", "SnapToEdge", "up"),
    ("W-Down", "SnapToEdge", "down"),
    ("W-S-s", "Execute", "ricebowl de screenshot --shot-ui"),
    ("W-v", "Execute", "ricebowl de clip --clip-op gui"),
    ("W-period", "Execute", "ricebowl de emoji"),
)


def apply_win10_keybinds(keyboard: ET.Element) -> None:
    """Attach Windows 10 keybinds to a labwc <keyboard> element."""
    existing = {kb.get("key") for kb in keyboard.findall("keybind")}
    for key, action_name, command in WIN10_KEYBINDS:
        if key in existing:
            continue
        kb = ET.SubElement(keyboard, "keybind", key=key)
        action = ET.SubElement(kb, "action", name=action_name)
        if action_name == "Execute":
            ET.SubElement(action, "command").text = command
        elif action_name == "SnapToEdge" and command:
            ET.SubElement(action, "direction").text = command
