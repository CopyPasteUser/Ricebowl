"""Windows 10 Settings metadata, categories, and tile/taskbar preferences."""
from __future__ import annotations

from dataclasses import dataclass
import copy
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from . import input_tabs, ui_catalog

# One template for both modes. ACCENT is replaced in win10_css(); the other words
# come from _PALETTES. Square corners and flat fills throughout; only the toggle
# switch and the radio dots are round, as in the original design language.
_CSS_TEMPLATE = """
window.ricespice-win10 { background-color: PAGE; color: INK; }
window.ricespice-win10 * { text-shadow: none; -gtk-icon-shadow: none; box-shadow: none; }
window.ricespice-win10 scrolledwindow, window.ricespice-win10 viewport { background-color: PAGE; }
window.ricespice-win10 .ricespice-nav { background-color: NAV; padding: 10px 0; }
window.ricespice-win10 .ricespice-nav button {
  background-image: none; background-color: transparent; color: INK; border: none;
  border-left: 4px solid transparent; border-radius: 0; padding: 10px 12px; font-weight: normal;
}
window.ricespice-win10 .ricespice-nav button:hover { background-color: HOVER; }
window.ricespice-win10 .ricespice-nav button:checked {
  background-color: transparent; color: INK; font-weight: normal; border-left-color: ACCENT;
}
window.ricespice-win10 .ricespice-nav button:checked:hover { background-color: HOVER; }
window.ricespice-win10 .ricespice-nav button:focus { outline: 2px solid INK; outline-offset: -3px; }
window.ricespice-win10 .win10-nav-category { font-weight: 600; font-size: 15px; padding: 10px 16px 8px 16px; }
window.ricespice-win10 .win10-nav-search { margin: 4px 14px 8px 14px; }
window.ricespice-win10 .ricespice-content { background-color: PAGE; padding: 22px 30px; }
window.ricespice-win10 .ricespice-title { font-size: 26px; font-weight: 300; color: INK; margin-bottom: 8px; }
window.ricespice-win10 .ricespice-section, window.ricespice-win10 .meridian-group-title {
  font-size: 19px; font-weight: 400; color: INK; margin: 16px 0 4px 0;
}
window.ricespice-win10 .ricespice-desc, window.ricespice-win10 .ricespice-note,
window.ricespice-win10 .meridian-footnote, window.ricespice-win10 .meridian-row-sub,
window.ricespice-win10 .win10-tile-sub { color: MUTED; font-size: 12px; }
window.ricespice-win10 .ricespice-card {
  background-color: transparent; border: none; border-radius: 0; padding: 0;
}
window.ricespice-win10 .meridian-row { padding: 7px 0; min-height: 34px; }
window.ricespice-win10 .meridian-row-label { color: INK; }
window.ricespice-win10 .meridian-row-value { color: MUTED; }
window.ricespice-win10 .meridian-battery-percent { font-size: 26px; font-weight: 300; color: INK; }
window.ricespice-win10 .ricespice-state {
  background-color: NAV; color: INK; border-top: 1px solid LINE; padding: 8px 30px;
}
window.ricespice-win10 .ricespice-content button, window.ricespice-win10 .ricespice-action {
  background-image: none; background-color: BUTTON; color: INK; border: 2px solid transparent;
  border-radius: 0; padding: 5px 14px; font-weight: normal;
}
window.ricespice-win10 .ricespice-content button:hover { border-color: EDGE; }
window.ricespice-win10 .ricespice-content button:active { background-color: PRESSED; }
window.ricespice-win10 .ricespice-content button:focus { border-color: INK; }
window.ricespice-win10 .ricespice-content button:disabled { color: EDGE; }
window.ricespice-win10 .ricespice-content button.suggested-action,
window.ricespice-win10 .ricespice-content button.win10-chosen { background-color: ACCENT; color: ONACCENT; }
window.ricespice-win10 .ricespice-content button.win10-link {
  background-color: transparent; border-color: transparent; padding: 3px 0; color: LINK;
}
window.ricespice-win10 .ricespice-content button.win10-link:hover { color: MUTED; }
window.ricespice-win10 .ricespice-content button.win10-link:focus { border-color: INK; }
window.ricespice-win10 entry, window.ricespice-win10 spinbutton, window.ricespice-win10 textview text {
  background-image: none; background-color: FIELD; color: INK; border: 2px solid EDGE;
  border-radius: 0; padding: 4px 8px; caret-color: INK;
}
window.ricespice-win10 spinbutton entry { border: none; }
window.ricespice-win10 entry:focus, window.ricespice-win10 spinbutton:focus { border-color: ACCENT; }
window.ricespice-win10 entry selection { background-color: ACCENT; color: ONACCENT; }
window.ricespice-win10 .ricespice-content combobox button { background-color: FIELD; border-color: EDGE; padding: 4px 10px; }
window.ricespice-win10 .ricespice-content combobox button:hover { border-color: INK; }
window.ricespice-win10 switch {
  background-image: none; background-color: transparent; border: 2px solid INK; border-radius: 11px;
  min-width: 40px; min-height: 16px; font-size: 1px; color: transparent;
}
window.ricespice-win10 switch:checked { background-color: ACCENT; border-color: ACCENT; }
window.ricespice-win10 switch:disabled { border-color: EDGE; }
window.ricespice-win10 switch:focus { outline: 2px solid INK; outline-offset: 2px; }
window.ricespice-win10 switch slider {
  background-image: none; background-color: INK; border: none; border-radius: 5px;
  min-width: 10px; min-height: 10px; margin: 3px;
}
window.ricespice-win10 switch:checked slider { background-color: ONACCENT; }
window.ricespice-win10 scale trough { background-color: EDGE; border: none; border-radius: 0; min-height: 2px; min-width: 2px; }
window.ricespice-win10 scale highlight { background-image: none; background-color: ACCENT; border: none; border-radius: 0; }
window.ricespice-win10 scale slider {
  background-image: none; background-color: ACCENT; border: none; border-radius: 4px;
  min-width: 8px; min-height: 24px; margin: -11px 0;
}
window.ricespice-win10 check, window.ricespice-win10 radio {
  background-image: none; background-color: transparent; border: 2px solid INK; color: INK;
}
window.ricespice-win10 check:not(:checked), window.ricespice-win10 radio { -gtk-icon-source: none; }
window.ricespice-win10 check { border-radius: 0; }
window.ricespice-win10 radio { border-radius: 50%; }
window.ricespice-win10 check:checked { background-color: ACCENT; border-color: ACCENT; color: ONACCENT; }
window.ricespice-win10 radio:checked {
  border-color: ACCENT; background-image: radial-gradient(circle, INK 45%, transparent 50%);
}
window.ricespice-win10 progressbar trough { background-color: LINE; border: none; border-radius: 0; min-height: 4px; }
window.ricespice-win10 progressbar progress { background-image: none; background-color: ACCENT; border: none; border-radius: 0; min-height: 4px; }
window.ricespice-win10 scrollbar { background-color: PAGE; border: none; }
window.ricespice-win10 scrollbar slider { background-color: EDGE; border-radius: 0; min-width: 6px; min-height: 30px; }
window.ricespice-win10 notebook, window.ricespice-win10 notebook > stack { background-color: PAGE; border: none; }
window.ricespice-win10 notebook > header { background-color: PAGE; border: none; }
window.ricespice-win10 notebook tab { background-image: none; background-color: PAGE; border: none; padding: 6px 12px; color: MUTED; }
window.ricespice-win10 notebook tab:checked { color: INK; border-bottom: 3px solid ACCENT; }
window.ricespice-win10 list, window.ricespice-win10 row { background-color: transparent; color: INK; }
window.ricespice-win10 row:hover { background-color: HOVER; }
window.ricespice-win10 row:selected { background-color: BUTTON; border-left: 4px solid ACCENT; }
window.ricespice-win10 separator { background-color: LINE; }
window.ricespice-win10 .win10-home-title { font-size: 26px; font-weight: 300; margin: 16px 0 6px 0; }
window.ricespice-win10 .ricespice-content button.win10-home-tile {
  background-color: transparent; border: 2px solid transparent; padding: 14px 12px; min-width: 230px; min-height: 62px;
}
window.ricespice-win10 .ricespice-content button.win10-home-tile:hover { border-color: EDGE; }
window.ricespice-win10 .ricespice-content button.win10-home-tile:focus { border-color: INK; }
window.ricespice-win10 .win10-home-tile image { color: LINK; }
window.ricespice-win10 .win10-tile-title { font-size: 15px; }
window.ricespice-win10 flowboxchild { background-color: transparent; padding: 0; }
window.ricespice-win10 .win10-update-hero { padding: 8px 0 10px 0; }
window.ricespice-win10 .win10-update-headline { font-size: 22px; font-weight: 300; color: INK; }
window.ricespice-win10 .win10-update-list-wrap {
  border: 1px solid LINE; background-color: NAV; padding: 2px 10px;
}
window.ricespice-win10 .win10-update-row { padding: 6px 4px; border-bottom: 1px solid LINE; }
window.ricespice-win10 .win10-update-pkg-name { font-weight: 600; color: INK; }
window.ricespice-win10 .win10-update-pkg-ver { color: MUTED; font-size: 11.5px; }
window.ricespice-win10 .win10-update-pkg-sub { color: MUTED; font-size: 11px; }
window.ricespice-win10 .win10-update-source {
  border: 1px solid EDGE; color: MUTED; font-size: 10px; font-weight: 600;
  padding: 1px 6px; border-radius: 0;
}
window.ricespice-win10 .win10-update-badge-sec {
  background-color: ACCENT; color: ONACCENT; font-size: 10px; font-weight: 600;
  padding: 2px 6px; border-radius: 0;
}
window.ricespice-win10 .meridian-row-sep {
  background-color: LINE; min-height: 1px; margin: 4px 0;
}
"""

_PALETTES = {
    "dark": {
        "PAGE": "#000000", "NAV": "#1f1f1f", "INK": "#ffffff", "MUTED": "#a6a6a6",
        "HOVER": "#333333", "LINE": "#333333", "EDGE": "#767676", "FIELD": "#000000",
        "BUTTON": "#333333", "PRESSED": "#666666",
    },
    "light": {
        "PAGE": "#ffffff", "NAV": "#f2f2f2", "INK": "#000000", "MUTED": "#5d5d5d",
        "HOVER": "#dadada", "LINE": "#cccccc", "EDGE": "#858585", "FIELD": "#ffffff",
        "BUTTON": "#cccccc", "PRESSED": "#999999",
    },
}

DEFAULT_WIN10_PREFS: dict[str, Any] = {
    "dark_mode": True,
    "accent": "#0078d7",
    "search_bar_mode": False,
    "taskbar_labels": False,
    "titlebar_accent": False,
    "show_desktop_icons": True,
    "desktop_icons": ["trash", "computer", "files", "network"],
}

# Shortcuts the Windows 10 desktop can show: shell action and label.
WIN10_DESKTOP_ICONS = (
    ("computer", "This PC"),
    ("files", "User's Files"),
    ("network", "Network"),
    ("trash", "Recycle Bin"),
    ("documents", "Documents"),
)

WIN10_ACCENTS: tuple[tuple[str, str], ...] = (
    ("Blue", "#0078d7"),
    ("Teal", "#0099bc"),
    ("Mint", "#00b294"),
    ("Green", "#10893e"),
    ("Red", "#e81123"),
    ("Magenta", "#c239b3"),
    ("Purple", "#881798"),
    ("Orange", "#ff8c00"),
    ("Gold", "#ffb900"),
    ("Rust", "#da3b01"),
    ("Rose", "#ea005e"),
    ("Violet", "#8764b8"),
    ("Navy", "#0063b1"),
    ("Moss", "#486860"),
    ("Steel", "#68768a"),
    ("Gray", "#5d5a58"),
)


def _prefs_path(env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    cfg = source.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(cfg) / "ricebowl" / "win10_prefs.json"


def load_win10_prefs(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    prefs = copy.deepcopy(DEFAULT_WIN10_PREFS)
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


def with_desktop_icon(prefs: Mapping[str, Any], action: str, shown: bool) -> list[str]:
    """The saved desktop shortcuts after switching ``action`` on or off."""
    saved = prefs.get("desktop_icons")
    actions = [item for item in saved if item != action] if isinstance(saved, list) else []
    return [*actions, action] if shown else actions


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


def _channels(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _luminance(color: str) -> float:
    parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
             for c in (value / 255 for value in _channels(color))]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first: str, second: str) -> float:
    """WCAG contrast ratio of two #rrggbb colours."""
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def readable_on(color: str, page: str, minimum: float = 4.5) -> str:
    """``color`` moved towards white or black until text in it is readable on ``page``."""
    target = 255 if _luminance(page) < 0.2 else 0
    for step in range(21):
        mixed = "#" + "".join(
            f"{round(value + (target - value) * step / 20):02x}" for value in _channels(color))
        if contrast(mixed, page) >= minimum:
            return mixed
    return mixed


def win10_css(prefs: Mapping[str, Any] | None = None) -> str:
    data = prefs if prefs is not None else load_win10_prefs()
    accent = str(data.get("accent", "#0078d7") or "#0078d7").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = "#0078d7"
    words = dict(_PALETTES["dark" if data.get("dark_mode", True) else "light"])
    words["ACCENT"] = accent
    words["ONACCENT"] = max(("#ffffff", "#000000"), key=lambda ink: contrast(ink, accent))
    if contrast("#ffffff", accent) >= 4.0:
        words["ONACCENT"] = "#ffffff"
    words["LINK"] = readable_on(accent, words["PAGE"])
    return re.sub(r"\b[A-Z]{3,}\b", lambda m: words.get(m.group(0), m.group(0)), _CSS_TEMPLATE)


# Page ids are shared with the Meridian view where both show the same real
# backend page; "colors", "desktopicons", and "taskbar" are drawn by ten_settings_view.
WIN10_SECTIONS = (
    ("displays", "Display", "Displays, scaling, night light and arrangement"),
    ("sound", "Sound", "Output, input and volume"),
    ("notifications", "Notifications & actions", "Notification service and inbox"),
    ("focus", "Focus assist", "Silence notification banners"),
    ("battery", "Power & sleep", "Battery, screen and sleep timers"),
    ("about", "About", "Device and system information"),
    ("bluetooth", "Bluetooth & other devices", "Adapter and paired devices"),
    ("printers", "Printers & scanners", "Print queues and default printer"),
    *input_tabs.WIN10_SECTIONS,
    ("network", "Status", "NetworkManager connections and VPN"),
    ("wallpaper", "Background", "Desktop picture and desktop icons"),
    ("colors", "Colors", "Dark mode and accent color"),
    ("desktopicons", "Desktop icons", "Shortcuts and files on the desktop"),
    ("widgets", "Desktop widgets", "Desktop widgets and weather location"),
    ("lockscreen", "Lockscreen", "Lock now and screen timeouts"),
    ("appearance", "Themes", "Choose the desktop rice"),
    ("taskbar", "Taskbar", "Search box and window labels"),
    ("defaults", "Default apps", "Browser, mail, file manager and terminal"),
    ("users", "Your info", "Picture, account and startup programs"),
    ("fingerprint", "Sign-in options", "Fingerprint reader"),
    ("timezone", "Date & time", "Clock and time zone"),
    ("region", "Language & region", "System locale and keyboard layout"),
    ("accessibility", "Ease of Access", "Assistive preferences"),
    ("updates", "System updates", "Pending package updates"),
)

# Pages without a counterpart in the shared settings code.
WIN10_OWN_PAGES = ("wallpaper", "colors", "desktopicons", "taskbar")

PAGE_ICONS = {
    "displays": "video-display-symbolic", "sound": "audio-volume-high-symbolic",
    "notifications": "preferences-system-notifications-symbolic",
    "focus": "weather-clear-night-symbolic", "battery": "battery-good-symbolic",
    "about": "dialog-information-symbolic", "bluetooth": "bluetooth-active-symbolic",
    "printers": "printer-symbolic", "keyboard": "input-keyboard-symbolic",
    "mouse": "input-mouse-symbolic", "touchpad": "input-touchpad-symbolic",
    "controller": "input-gaming-symbolic", "touch": "input-tablet-symbolic",
    "keybinds": "preferences-desktop-keyboard-shortcuts-symbolic",
    "network": "network-wireless-symbolic",
    "wallpaper": "image-x-generic-symbolic", "colors": "preferences-color-symbolic",
    "desktopicons": "user-desktop-symbolic",
    "widgets": "view-app-grid-symbolic",
    "lockscreen": "system-lock-screen-symbolic", "appearance": "applications-graphics-symbolic",
    "taskbar": "view-continuous-symbolic", "defaults": "view-list-symbolic",
    "users": "avatar-default-symbolic", "fingerprint": "dialog-password-symbolic",
    "timezone": "preferences-system-time-symbolic",
    "region": "preferences-desktop-locale-symbolic",
    "accessibility": "preferences-desktop-accessibility-symbolic",
    "updates": "software-update-available-symbolic",
}

PAGE_ALIASES = {
    "audio": "sound", "power": "battery", "input": "keyboard", "trackpad": "touchpad", "wifi": "network", "help": "about", "dock": "taskbar",
}

_SEARCH_KEYWORDS = {
    "displays": "monitor resolution scale screen brightness bildschirm auflösung mirror projector beamer spiegeln",
    "sound": "audio volume speakers microphone mute lautstärke mikrofon",
    "notifications": "alerts banners inbox mitteilungen",
    "focus": "do not disturb quiet nicht stören",
    "battery": "suspend energy akku energie standby game mode gaming spielemodus",
    "about": "hardware cpu ram kernel version info",
    "bluetooth": "headset pair kopfhörer koppeln",
    "printers": "cups queue drucker",
    **input_tabs.WIN10_KEYWORDS,
    "network": "wi-fi wifi wlan internet ethernet vpn firewall",
    "wallpaper": "picture desktop icons hintergrundbild symbole",
    "colors": "dark mode light accent dunkel hell akzent farbe",
    "desktopicons": "recycle bin this pc network shortcut papierkorb symbole verknüpfung",
    "widgets": "widget calendar weather vitals wetter uhr kalender",
    "lockscreen": "password timeout sperren",
    "appearance": "rice meridian luna theme design",
    "taskbar": "search labels suche leiste",
    "defaults": "browser mail terminal standardprogramme",
    "users": "account password picture autostart startup login konto",
    "fingerprint": "finger hello fingerabdruck anmeldung",
    "timezone": "clock ntp uhr zeit datum",
    "region": "locale format sprache",
    "accessibility": "contrast text size barrierefreiheit",
    "updates": "upgrade packages apt pacman dnf zypper apk xbps flatpak aur software firmware bios windows update aktualisierung pakete",
}

@dataclass(frozen=True)
class Win10SettingsCategory:
    key: str
    title: str
    subtitle: str
    icon_name: str
    pages: tuple[str, ...]


WIN10_CATEGORIES: tuple[Win10SettingsCategory, ...] = (
    Win10SettingsCategory("system", "System", "Display, sound, notifications, power",
                          "computer-symbolic",
                          ("displays", "sound", "notifications", "focus", "battery", "about")),
    Win10SettingsCategory("devices", "Devices", "Bluetooth and printers",
                          "printer-symbolic", ("bluetooth", "printers")),
    Win10SettingsCategory("input", input_tabs.TITLE, "Keyboard, mouse, controller",
                          "input-keyboard-symbolic", input_tabs.WIN10_PAGES),
    Win10SettingsCategory("network", "Network & Internet", "Wi-Fi, VPN",
                          "network-wireless-symbolic", ("network",)),
    Win10SettingsCategory("personalization", "Personalization", "Background, lock screen, colors",
                          "preferences-desktop-wallpaper-symbolic",
                          ("wallpaper", "colors", "desktopicons", "widgets", "lockscreen", "appearance", "taskbar")),
    Win10SettingsCategory("apps", "Apps", "Default apps", "view-list-symbolic", ("defaults",)),
    Win10SettingsCategory("accounts", "Accounts", "Your info, sign-in options",
                          "avatar-default-symbolic", ("users", "fingerprint")),
    Win10SettingsCategory("time_language", "Time & Language", "Date, region, keyboard layout",
                          "preferences-desktop-locale-symbolic", ("timezone", "region")),
    Win10SettingsCategory("ease", "Ease of Access", "Assistive preferences",
                          "preferences-desktop-accessibility-symbolic", ("accessibility",)),
    Win10SettingsCategory("updates", "Update & Security", "Pending package updates",
                          "software-update-available-symbolic", ("updates",)),
)


def resolve_page(page: str) -> str:
    """Map a shell, Luna or generic page id to a Windows 10 page (or ``home``)."""
    return PAGE_ALIASES.get(page, page)


def category_for_page(page: str) -> Win10SettingsCategory | None:
    return next((item for item in WIN10_CATEGORIES if page in item.pages), None)


def search_pages(query: str, *, lang: str | None = None) -> list[str]:
    """Pages whose title, description, category or keywords contain every word of ``query``."""
    words = query.casefold().split()
    if not words:
        return []
    active = lang if lang is not None else ui_catalog.language()
    found = []
    for key, title, description in WIN10_SECTIONS:
        category = category_for_page(key)
        texts = [title, description, category.title if category else ""]
        haystack = " ".join(
            [key, _SEARCH_KEYWORDS.get(key, "")] + texts
            + [ui_catalog.translate(text, active) for text in texts if text]).casefold()
        if all(word in haystack for word in words):
            found.append(key)
    return found
