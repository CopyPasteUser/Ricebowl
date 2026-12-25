"""Windows 10 Wayland keybinds for labwc."""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET

WIN10_KEYBINDS: tuple[tuple[str, str, str, bool], ...] = (
    ("Super_L", "Execute", "riceplate-native --desktop-command start-menu", True),
    ("W-s", "Execute", "riceplate-native --desktop-command spotlight", False),
    ("W-space", "Execute", "riceplate-native --desktop-command spotlight", False),
    ("W-e", "Execute", "riceplate-native --desktop-command finder", False),
    ("W-i", "Execute", "ricebowl de settings", False),
    ("W-r", "Execute", "riceplate-native --desktop-command run", False),
    ("W-a", "Execute", "riceplate-native --desktop-command notif-center", False),
    ("W-l", "Execute", "ricebowl de lock", False),
    ("W-d", "Execute", "riceplate-native --desktop-command show-desktop", False),
    ("W-Tab", "Execute", "riceplate-native --desktop-command mission-control", False),
    ("A-Tab", "Execute", "riceplate-native --desktop-command app-switcher-alt", False),
    ("A-S-Tab", "Execute", "riceplate-native --desktop-command app-switcher-alt-back", False),
    ("W-Left", "SnapToEdge", "left", False),
    ("W-Right", "SnapToEdge", "right", False),
    ("W-Up", "ToggleMaximize", "", False),
    ("W-Down", "Unmaximize", "", False),
    ("W-C-Left", "GoToDesktop", "left", False),
    ("W-C-Right", "GoToDesktop", "right", False),
    ("Print", "Execute", "ricebowl de screenshot --shot-ui", False),
    ("W-S-s", "Execute", "ricebowl de screenshot --shot-ui", False),
    ("W-v", "Execute", "ricebowl de clip --clip-op gui", False),
    ("W-period", "Execute", "ricebowl de emoji", False),
    ("W-semicolon", "Execute", "ricebowl de emoji", False),
)

_LABELS = {
    "start-menu": "Open Start",
    "spotlight": "Search apps and files",
    "finder": "Open the file manager",
    "settings": "Open Settings",
    "run": "Run a program or open a path",
    "notif-center": "Open the Action Center",
    "lock": "Lock the screen",
    "show-desktop": "Show the desktop",
    "mission-control": "Open Task View",
    "app-switcher-alt": "Switch windows",
    "app-switcher-alt-back": "Switch windows backwards",
    "left": "Snap the window left",
    "right": "Snap the window right",
    "up": "Snap the window up",
    "down": "Snap the window down",
    "maximize": "Maximize window",
    "unmaximize": "Restore window",
    "desk-left": "Previous virtual desktop",
    "desk-right": "Next virtual desktop",
    "control-center": "Open quick settings",
    "super-tap": "Open Start",
    "ricefield": "Open the file manager",
    "phantom": "Open the terminal",
    "--shot-ui": "Take a screenshot",
    "gui": "Open clipboard history",
    "emoji": "Open the emoji picker",
    **{name: "Open Task Manager" for name in (
        "taskotto", "gnome-system-monitor", "xfce4-taskmanager", "mate-system-monitor", "lxtask")},
}
_KEY_NAMES = {"W": "Win", "A": "Alt", "S": "Shift", "C": "Ctrl", "Super_L": "Win", "Super_R": "Win",
              "Control_R": "Right Ctrl", "Escape": "Esc", "Return": "Enter",
              "Left": "←", "Right": "→", "Up": "↑", "Down": "↓", "period": ".",
              "semicolon": ";", "space": "Space"}


def label_of(command: str, action: str = "") -> str:
    """The name of what a shortcut does, from its action or command."""
    if action == "ToggleMaximize":
        return _LABELS["maximize"]
    if action == "Unmaximize":
        return _LABELS["unmaximize"]
    if action == "GoToDesktop":
        return _LABELS["desk-left" if command == "left" else "desk-right"]
    return _LABELS[os.path.basename(command.split()[-1])]


def readable_keys(key: str) -> str:
    """``W-S-s`` as ``Win + Shift + S``."""
    return " + ".join(_KEY_NAMES.get(part, part.upper() if len(part) == 1 else part)
                      for part in key.split("-"))


def shortcut_list() -> list[tuple[str, str]]:
    """(label, readable keys) of every Windows 10 keybind, for the settings page."""
    return [(label_of(command, action), readable_keys(key))
            for key, action, command, _release in _keybinds()]


def _keybinds() -> tuple[tuple[str, str, str, bool], ...]:
    """WIN10_KEYBINDS plus Ctrl+Shift+Esc when a task manager is installed."""
    from . import luna_hotkeys

    manager = luna_hotkeys.task_manager()
    if not manager:
        return WIN10_KEYBINDS
    return WIN10_KEYBINDS + (("C-S-Escape", "Execute", manager, False),)


def _replaced_commands() -> dict[str, set[str]]:
    """Base-rc commands that make room for this rice's own ones."""
    from . import helpers

    return {"Print": {"ricebowl de shot --clipboard"},
            "W-space": helpers.known_commands("launcher")}


def _keybind_command(kb: ET.Element) -> str | None:
    action = kb.find("action")
    if action is None or action.get("name") != "Execute":
        return None
    cmd = action.get("command")
    if cmd is None:
        cmd_el = action.find("command")
        cmd = cmd_el.text if cmd_el is not None else None
    return cmd.strip() if cmd else None


def apply_win10_keybinds(keyboard: ET.Element) -> None:
    """Attach Windows 10 keybinds to a labwc <keyboard> element."""
    from . import window_chrome

    existing: dict[str, list[ET.Element]] = {}
    for kb in list(keyboard.findall("keybind")):
        key = kb.get("key")
        if key:
            existing.setdefault(key, []).append(kb)
    replaced_commands = _replaced_commands()
    has_release = window_chrome.labwc_has_on_release()
    for key, action_name, command, on_release in _keybinds():
        replaced = replaced_commands.get(key)
        if key in existing:
            if replaced and all(_keybind_command(kb) in replaced for kb in existing[key]):
                for kb in existing.pop(key):
                    keyboard.remove(kb)
            else:
                continue
        if key in ("Super_L", "Super_R") and on_release and not has_release:
            for super_key in ("Super_L", "Super_R"):
                if super_key in existing:
                    continue
                kb = ET.SubElement(keyboard, "keybind", key=super_key)
                action = ET.SubElement(kb, "action", name="Execute")
                ET.SubElement(action, "command").text = window_chrome.SUPER_TAP_COMMAND
            continue
        attrs = {"key": key}
        if on_release:
            attrs["onRelease"] = "yes"
        kb = ET.SubElement(keyboard, "keybind", **attrs)
        action = ET.SubElement(kb, "action", name=action_name)
        if action_name == "Execute":
            ET.SubElement(action, "command").text = command
        elif action_name == "SnapToEdge" and command:
            ET.SubElement(action, "direction").text = command
        elif action_name == "GoToDesktop" and command:
            action.set("to", command)
    if not has_release:
        window_chrome._add_super_cancel(keyboard)
