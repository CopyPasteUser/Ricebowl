"""Windows 10 Settings metadata, categories, and tile/taskbar preferences."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

WIN10_DARK_CSS = """
.ricespice-win10 {
    background-color: #1f1f1f;
    color: #ffffff;
}
.ricespice-win10 .ricespice-nav {
    background-color: #252525;
    border-right: 1px solid #333333;
}
.ricespice-win10 button {
    border-radius: 0px;
}
.ricespice-win10 button.suggested-action {
    background-color: #0078d7;
    color: #ffffff;
}
.win10-home-title {
    font-size: 24px;
    font-weight: 300;
    margin-bottom: 12px;
}
.win10-home-tile {
    min-width: 210px;
    min-height: 76px;
    background-color: #262626;
    border: 1px solid #333333;
    padding: 10px;
}
.win10-home-tile:hover {
    border-color: #0078d7;
    background-color: #2d2d2d;
}
.win10-tile-sub {
    color: #aaaaaa;
    font-size: 11px;
}
.ricespice-win10 row:selected {
    border-left: 3px solid #0078d7;
    background-color: #2d2d2d;
}
"""

WIN10_LIGHT_CSS = """
.ricespice-win10 {
    background-color: #f3f3f3;
    color: #111111;
}
.ricespice-win10 .ricespice-nav {
    background-color: #e6e6e6;
    border-right: 1px solid #d0d0d0;
}
.ricespice-win10 button {
    border-radius: 0px;
}
.ricespice-win10 button.suggested-action {
    background-color: #0078d7;
    color: #ffffff;
}
.win10-home-title {
    font-size: 24px;
    font-weight: 300;
    margin-bottom: 12px;
}
.win10-home-tile {
    min-width: 210px;
    min-height: 76px;
    background-color: #ffffff;
    border: 1px solid #d6d6d6;
    padding: 10px;
}
.win10-home-tile:hover {
    border-color: #0078d7;
    background-color: #eef5fc;
}
.win10-tile-sub {
    color: #555555;
    font-size: 11px;
}
.ricespice-win10 row:selected {
    border-left: 3px solid #0078d7;
    background-color: #dce9f7;
}
"""

DEFAULT_WIN10_PREFS: dict[str, Any] = {
    "dark_mode": True,
    "accent": "#0078d7",
    "search_bar_mode": False,
    "taskbar_labels": False,
    "titlebar_accent": False,
}

WIN10_ACCENTS: tuple[tuple[str, str], ...] = (
    ("Blue", "#0078d7"),
    ("Teal", "#0099bc"),
    ("Mint", "#00b294"),
    ("Green", "#10893e"),
    ("Red", "#e81123"),
    ("Magenta", "#c239b3"),
    ("Purple", "#881798"),
    ("Orange", "#ff8c00"),
)


def _prefs_path(env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    cfg = source.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(cfg) / "ricebowl" / "win10_prefs.json"


def load_win10_prefs(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    prefs = dict(DEFAULT_WIN10_PREFS)
    path = _prefs_path(env)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key in DEFAULT_WIN10_PREFS:
                if key in raw:
                    prefs[key] = raw[key]
    except Exception:
        pass
    return prefs


def save_win10_prefs(patch: Mapping[str, Any], env: Mapping[str, str] | None = None) -> dict[str, Any]:
    prefs = load_win10_prefs(env)
    for key in DEFAULT_WIN10_PREFS:
        if key in patch:
            prefs[key] = patch[key]
    path = _prefs_path(env)
    # The Rust shell keeps its own keys (pins, tiles) in the same file.
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        existing = None
    stored = {**existing, **prefs} if isinstance(existing, dict) else prefs
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(stored, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return prefs


def win10_css(prefs: Mapping[str, Any] | None = None) -> str:
    data = prefs if prefs is not None else load_win10_prefs()
    css = WIN10_DARK_CSS if data.get("dark_mode", True) else WIN10_LIGHT_CSS
    accent = str(data.get("accent", "#0078d7") or "#0078d7").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = "#0078d7"
    return css.replace("#0078d7", accent)

WIN10_SECTIONS = (
    ("appearance", "Personalization", "Background, colors, taskbar and live rice"),
    ("displays", "System", "Displays, scaling and arrangement"),
    ("audio", "Sound", "Audio devices and media playback"),
    ("notifications", "Notifications", "Alerts and Focus assist"),
    ("power", "Power & sleep", "Lock and suspend via system services"),
    ("bluetooth", "Devices", "Bluetooth, mouse and keyboard"),
    ("network", "Network & Internet", "NetworkManager connectivity and Wi-Fi"),
    ("defaults", "Default apps", "Browser, mail, file manager and terminal"),
    ("users", "Accounts", "Your info, picture and fingerprint"),
    ("region", "Time & Language", "System locale and keyboard layout"),
    ("input", "Input", "Pointer and keyboard preferences"),
    ("keybinds", "Shortcuts", "View, customize or disable session keybinds"),
    ("accessibility", "Ease of Access", "Assistive preferences"),
    ("updates", "Update & Security", "Pending package updates"),
)


@dataclass(frozen=True)
class Win10SettingsCategory:
    key: str
    title: str
    subtitle: str
    icon_name: str
    target_section: str


WIN10_CATEGORIES: tuple[Win10SettingsCategory, ...] = (
    Win10SettingsCategory("system", "System", "Display, sound, notifications, power", "preferences-system", "displays"),
    Win10SettingsCategory("devices", "Devices", "Bluetooth, mouse, keyboard", "input-mouse", "bluetooth"),
    Win10SettingsCategory("network", "Network & Internet", "Wi-Fi, network status", "network-wireless", "network"),
    Win10SettingsCategory("personalization", "Personalization", "Background, colors, lock screen, taskbar", "preferences-desktop-wallpaper", "appearance"),
    Win10SettingsCategory("apps", "Apps", "Default apps, optional features", "applications-other", "defaults"),
    Win10SettingsCategory("accounts", "Accounts", "Your info, picture, fingerprint", "system-users", "users"),
    Win10SettingsCategory("time_language", "Time & Language", "Language, keyboard layout", "preferences-desktop-locale", "region"),
    Win10SettingsCategory("updates", "Update & Security", "Updates, recovery, backup", "system-software-update", "updates"),
)


def category_for_key(key: str) -> Win10SettingsCategory | None:
    for item in WIN10_CATEGORIES:
        if item.key == key:
            return item
    return None
