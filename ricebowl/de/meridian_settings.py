"""Meridian System Settings view data, search, live preference I/O and styling (M8-3).

Reuses RiceBowl's existing service backends (settings_backend, notifications,
energy_policy, preferences, touch_settings, wayland_displays, audio_devices,
recipes) without duplicating any backend or faking hardware state.
"""

from __future__ import annotations

import json
import os
import re
import platform
import socket
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import input_tabs, ui_catalog

MERIDIAN_SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("wifi", "Wi-Fi", "Wireless radio and nearby networks"),
    ("bluetooth", "Bluetooth", "Adapter power and paired devices"),
    ("network", "Network", "Wired and wireless connectivity"),
    ("notifications", "Notifications", "Notification banners and Do Not Disturb"),
    ("sound", "Sound", "Output volume, mute, and audio devices"),
    ("focus", "Focus", "Do Not Disturb and notification silencing"),
    ("displays", "Display", "Monitors, scaling, and arrangement"),
    ("wallpaper", "Desktop & Screen Saver", "Wallpaper and Light/Dark appearance"),
    ("widgets", "Desktop Widgets", "Desktop widgets, visibility, and weather location"),
    ("battery", "Battery", "Power mode, lid behavior, and display sleep"),
    ("lockscreen", "Lock Screen", "Screen lock timeout and lock security"),
    ("users", "Users & Groups", "Account details, groups and password"),
    ("fingerprint", "Fingerprint", "Fingerprints for unlocking, if your computer has a reader"),
    (input_tabs.PAGE, input_tabs.TITLE, input_tabs.DESCRIPTION),
    ("accessibility", "Accessibility", "Cursor size, text scale, high contrast and screen reader"),
    ("printers", "Printers", "Print queues and the default printer"),
    ("region", "Language & Region", "Display language, formats, time format and first weekday"),
    ("timezone", "Date & Time", "Clock, timezone, and automatic time sync"),
    ("dock", "Dock & Menu Bar", "Dock size, edge, magnification, auto-hide, and Hot Corners"),
    ("defaults", "Default Apps", "Web browser, mail, file manager, and terminal"),
    ("about", "General · About", "Hardware, operating system, and RiceBowl version"),
    ("updates", "Software Update", "Check for and install software updates"),
)

# Optional-hardware panes: reachable from their parent pane and from search, but
# without a sidebar row or Show All tile of their own (a reader is not on every PC).
SUBPAGES: frozenset[str] = frozenset({"fingerprint"})
SUBPAGE_PARENT: dict[str, str] = {"fingerprint": "lockscreen"}

# Big Sur "Show All" grid: rows of panes, in order. Every key is a section above.
MERIDIAN_HOME_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Personal", ("wallpaper", "widgets", "dock", "notifications", "focus", "lockscreen", "region",
                  "accessibility")),
    ("Hardware", ("displays", "sound", "battery", "input", "printers", "bluetooth")),
    ("Internet & System", ("wifi", "network", "users", "defaults", "timezone", "about", "updates")),
)

HOME_PAGE = "home"

PAGE_ALIASES: dict[str, str] = {
    "audio": "sound",
    "power": "battery",
    "appearance": "wallpaper",
    "taskbar": "dock",
    "help": "about",
}

_SEARCH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "wifi": ("wlan", "wireless", "ssid", "internet"),
    "bluetooth": ("headset", "audio", "wireless", "pair"),
    "network": ("ethernet", "vpn", "ip", "connection", "firewall", "ufw"),
    "notifications": ("alerts", "banners", "mako", "inbox"),
    "sound": ("audio", "volume", "speakers", "microphone", "mute"),
    "focus": ("dnd", "do not disturb", "quiet", "silence", "nicht stören"),
    "displays": ("monitor", "resolution", "scale", "hidpi", "screen", "mirror", "projector",
                 "beamer", "spiegeln"),
    "wallpaper": ("background", "dark mode", "light mode", "appearance", "theme", "rice",
                  "desktop icons", "symbole", "papierkorb", "trash", "downloads",
                  "window buttons", "titlebar", "traffic lights", "fensterknöpfe", "titelleiste"),
    "widgets": ("widget", "clock", "calendar", "weather", "vitals", "media", "wetter", "uhr", "kalender",
                "storage", "disk", "network", "notes", "sticky", "timer", "pomodoro", "updates",
                "speicher", "notizen", "fokus"),
    "battery": ("power", "suspend", "sleep", "energy", "akku", "game mode", "gaming", "spielemodus"),
    "lockscreen": ("lock", "password", "swaylock", "timeout", "sperrbildschirm"),
    "input": (input_tabs.KEYWORDS,),
    "accessibility": ("cursor", "text size", "contrast", "orca", "screen reader", "zoom",
                      "bedienungshilfen", "barrierefreiheit"),
    "printers": ("print", "printer", "cups", "queue", "scanner", "drucker"),
    "timezone": ("clock", "time", "date", "ntp", "uhrzeit"),
    "dock": ("menubar", "menu bar", "magnification", "autohide", "hot corners", "leiste"),
    "users": ("account", "password", "groups", "login", "name", "benutzer"),
    "fingerprint": ("touch", "unlock", "fprintd", "finger", "reader", "fingerabdruck"),
    "region": ("language", "locale", "format", "sprache", "region", "24-hour", "first day of week"),
    "defaults": ("default", "browser", "mail", "email", "files", "terminal", "standardprogramme", "mimeapps"),
    "updates": ("update", "upgrade", "apt", "pacman", "dnf", "zypper", "apk", "xbps",
                "flatpak", "aur", "ricecooker", "software", "windows update", "aktualisierung"),
    "about": ("general", "system", "hardware", "cpu", "ram", "memory", "kernel", "os", "über"),
}

DOCK_POSITIONS = ("bottom", "left", "right")
HOT_CORNER_ACTIONS = ("none", "mission-control", "launchpad", "show-desktop", "lock-screen")

# Authentic macOS System Settings sidebar icon badges: (icon-name, color-class, group-break-after)
MERIDIAN_SIDEBAR_BADGES: dict[str, tuple[str, str, bool]] = {
    "wifi": ("network-wireless-symbolic", "meridian-badge-blue", False),
    "bluetooth": ("bluetooth-active-symbolic", "meridian-badge-blue", False),
    "network": ("network-wired-symbolic", "meridian-badge-blue", True),
    "notifications": ("preferences-system-notifications-symbolic", "meridian-badge-red", False),
    "sound": ("audio-volume-high-symbolic", "meridian-badge-pink", False),
    "focus": ("weather-clear-night-symbolic", "meridian-badge-purple", True),
    "displays": ("video-display-symbolic", "meridian-badge-blue", False),
    "wallpaper": ("preferences-desktop-wallpaper-symbolic", "meridian-badge-cyan", True),
    "widgets": ("view-app-grid-symbolic", "meridian-badge-cyan", True),
    "battery": ("battery-full-symbolic", "meridian-badge-green", False),
    "lockscreen": ("system-lock-screen-symbolic", "meridian-badge-slate", True),
    "input": ("input-keyboard-symbolic", "meridian-badge-slate", False),
    "accessibility": ("preferences-desktop-accessibility-symbolic", "meridian-badge-blue", False),
    "printers": ("printer-symbolic", "meridian-badge-slate", False),
    "users": ("system-users-symbolic", "meridian-badge-blue", False),
    "fingerprint": ("auth-fingerprint-symbolic", "meridian-badge-red", False),
    "region": ("preferences-desktop-locale-symbolic", "meridian-badge-blue", False),
    "timezone": ("preferences-system-time-symbolic", "meridian-badge-blue", False),
    "dock": ("view-grid-symbolic", "meridian-badge-indigo", True),
    "defaults": ("applications-system-symbolic", "meridian-badge-blue", False),
    "about": ("emblem-system-symbolic", "meridian-badge-slate", False),
    "updates": ("software-update-available-symbolic", "meridian-badge-slate", False),
}

_MERIDIAN_BADGE_CSS = """
window.ricespice-meridian .meridian-segments {
  background-color: rgba(128,128,140,0.18); border-radius: 8px; padding: 2px; margin: 0 0 10px 0;
}
window.ricespice-meridian .meridian-segments button {
  background-image: none; background-color: transparent; border-color: transparent;
  box-shadow: none; border-radius: 6px; padding: 3px 12px; min-height: 20px;
  font-size: 12.5px; font-weight: 500;
}
window.ricespice-meridian .meridian-segments button:hover { background-color: rgba(128,128,140,0.14); }
window.ricespice-meridian .meridian-toolbar { padding: 10px 14px 8px 14px; }
window.ricespice-meridian .meridian-toolbar button {
  min-width: 26px; min-height: 22px; padding: 2px 8px; border-radius: 6px;
  background-color: transparent; border-color: transparent; box-shadow: none;
}
window.ricespice-meridian .meridian-toolbar button:hover { background-color: rgba(128,128,140,0.18); }
window.ricespice-meridian .meridian-toolbar button:disabled { opacity: 0.35; }
window.ricespice-meridian button:disabled { opacity: 0.45; }
window.ricespice-meridian .meridian-toolbar-title { font-size: 13px; font-weight: 700; }
window.ricespice-meridian .meridian-pane-header { padding: 4px 0 6px 0; margin-bottom: 6px; }
window.ricespice-meridian .meridian-pane-title { font-size: 20px; font-weight: 700; }
window.ricespice-meridian .meridian-pane-desc { font-size: 12.5px; opacity: 0.68; }
window.ricespice-meridian .meridian-badge-large {
  border-radius: 11px; min-width: 52px; min-height: 52px; padding: 0;
}
window.ricespice-meridian .meridian-update-hero { padding: 2px 0; }
window.ricespice-meridian .meridian-update-scroll { background: transparent; }
window.ricespice-meridian .meridian-update-item {
  padding: 6px 10px; border-bottom: 1px solid rgba(128,128,140,0.18);
}
window.ricespice-meridian .meridian-update-ver { font-size: 11.5px; opacity: 0.62; }
window.ricespice-meridian .meridian-source-pill {
  background-color: rgba(128,128,140,0.18); font-size: 10.5px; font-weight: 600;
  padding: 2px 8px; border-radius: 999px;
}
window.ricespice-meridian .meridian-update-pill {
  background-color: #d70015; color: #ffffff; font-size: 10.5px; font-weight: 600;
  padding: 2px 8px; border-radius: 999px;
}
window.ricespice-meridian .meridian-tile {
  background: transparent; border: none; box-shadow: none; padding: 8px 6px; border-radius: 10px;
  min-width: 96px;
}
window.ricespice-meridian .meridian-tile:hover { background-color: rgba(128,128,140,0.16); }
window.ricespice-meridian .meridian-tile:focus { background-color: rgba(10,132,255,0.22); }
window.ricespice-meridian .meridian-tile .meridian-badge {
  border-radius: 11px; min-width: 44px; min-height: 44px; padding: 8px;
}
window.ricespice-meridian .meridian-tile label { font-size: 12px; }
window.ricespice-meridian .meridian-profile {
  padding: 6px 6px 12px 6px; margin-bottom: 6px;
  border-bottom: 1px solid rgba(128,128,140,0.22);
}
window.ricespice-meridian .meridian-profile-button {
  background: none; border: none; box-shadow: none; padding: 0; margin: 0;
  border-radius: 10px;
}
window.ricespice-meridian .meridian-profile-button:hover { background-color: rgba(128,128,140,0.14); }
window.ricespice-meridian .meridian-profile-button:focus { outline: 2px solid #2b6ef2; outline-offset: -2px; }
window.ricespice-meridian .meridian-avatar {
  background: linear-gradient(180deg, #5ea5ff, #2b6ef2); color: #ffffff;
  border-radius: 9999px; min-width: 38px; min-height: 38px;
  font-size: 16px; font-weight: 700;
}
window.ricespice-meridian .meridian-profile-name { font-size: 13.5px; font-weight: 700; }
window.ricespice-meridian .meridian-profile-sub { font-size: 11px; opacity: 0.72; }
window.ricespice-meridian .meridian-nav-sep {
  min-height: 1px; margin: 6px 8px; background-color: rgba(128,128,140,0.22);
}
window.ricespice-meridian .meridian-badge {
  border-radius: 6px; min-width: 22px; min-height: 22px; padding: 3px; color: #ffffff;
}
window.ricespice-meridian .meridian-badge-blue { background-color: #2b6ef2; }
window.ricespice-meridian .meridian-badge-red { background-color: #e5484d; }
window.ricespice-meridian .meridian-badge-pink { background-color: #e64980; }
window.ricespice-meridian .meridian-badge-purple { background-color: #7c5dfa; }
window.ricespice-meridian .meridian-badge-cyan { background-color: #0ea5e9; }
window.ricespice-meridian .meridian-badge-green { background-color: #28b84b; }
window.ricespice-meridian .meridian-badge-slate { background-color: #6b7280; }
window.ricespice-meridian .meridian-badge-indigo { background-color: #4f46e5; }
window.ricespice-meridian .meridian-group-title {
  font-size: 13px; font-weight: 700; margin-top: 8px; margin-bottom: 4px; opacity: 0.92;
}
window.ricespice-meridian .meridian-row { padding: 6px 0; min-height: 30px; }
window.ricespice-meridian notebook { border: none; background: transparent; }
window.ricespice-meridian notebook > header { background: transparent; border: none; box-shadow: none; }
window.ricespice-meridian notebook > header > tabs > tab {
  background: transparent; border: none; border-radius: 6px; padding: 4px 14px; margin: 0 2px 6px 0;
  min-height: 22px; opacity: 0.75;
}
window.ricespice-meridian notebook > header > tabs > tab:checked {
  background-color: rgba(128,128,140,0.22); opacity: 1; font-weight: 600;
}
window.ricespice-meridian notebook > stack { border: none; background: transparent; }
window.ricespice-meridian .meridian-row-label { font-size: 13px; font-weight: 500; }
window.ricespice-meridian .meridian-row-sub { font-size: 11.5px; opacity: 0.68; }
window.ricespice-meridian .meridian-row-value { font-size: 12.5px; opacity: 0.78; }
window.ricespice-meridian .meridian-battery-percent { font-size: 28px; font-weight: 300; }
window.ricespice-meridian .meridian-row-sep {
  min-height: 1px; margin: 6px 0; background-color: rgba(128,128,140,0.20);
}
"""

MERIDIAN_LIGHT_CSS = """
window.ricespice-meridian {
  background-color: #f5f5f7; color: #1d1d1f; font-family: "Inter", sans-serif; font-size: 13px;
}
window.ricespice-meridian .ricespice-nav {
  background-color: #ececef; border-right: 1px solid rgba(0,0,0,0.09); padding: 14px 10px;
}
window.ricespice-meridian .ricespice-nav togglebutton {
  background-image: none; background-color: transparent; color: #1d1d1f; border: none;
  box-shadow: none; border-radius: 8px; padding: 8px 12px; margin: 1px 0; font-weight: 500;
}
window.ricespice-meridian .ricespice-nav togglebutton:hover {
  background-color: rgba(0,0,0,0.06);
}
window.ricespice-meridian .ricespice-nav togglebutton:checked {
  background-color: #2b6ef2; color: #ffffff; font-weight: 600;
}
window.ricespice-meridian .meridian-search {
  background-color: #ffffff; color: #1d1d1f; border: 1px solid rgba(0,0,0,0.14);
  border-radius: 9px; padding: 7px 11px; margin-bottom: 12px; box-shadow: inset 0 1px 2px rgba(0,0,0,0.04);
}
window.ricespice-meridian .meridian-search:focus {
  border-color: #2b6ef2; box-shadow: 0 0 0 3px rgba(43,110,242,0.24);
}
window.ricespice-meridian .ricespice-content {
  background-color: #f5f5f7; padding: 24px 30px;
}
window.ricespice-meridian .meridian-scroll, window.ricespice-meridian .meridian-scroll.view { background-color: #f5f5f7; background-image: none; }
window.ricespice-meridian .ricespice-title {
  color: #1d1d1f; font-size: 21px; font-weight: 700; margin-bottom: 2px;
}
window.ricespice-meridian .ricespice-desc {
  color: #636975; font-size: 12.5px; margin-bottom: 14px;
}
window.ricespice-meridian .ricespice-section {
  color: #1d1d1f; font-size: 13.5px; font-weight: 600; margin-top: 10px; margin-bottom: 4px;
}
window.ricespice-meridian .ricespice-note {
  color: #5b6270; font-size: 12.5px;
}
window.ricespice-meridian .meridian-footnote {
  color: #6e7480; font-size: 11.5px; margin: 0 4px 12px 4px;
}
window.ricespice-meridian .meridian-toolbar-row { margin-bottom: 10px; }
window.ricespice-meridian .ricespice-card {
  background-color: #ffffff; border: 1px solid rgba(0,0,0,0.08); border-radius: 12px;
  padding: 16px 18px; margin-bottom: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.04);
}
window.ricespice-meridian button {
  background-image: none; background-color: #ffffff; color: #1d1d1f;
  border: 1px solid rgba(0,0,0,0.15); border-radius: 8px; padding: 7px 14px;
  font-weight: 500; box-shadow: 0 1px 1px rgba(0,0,0,0.04);
}
window.ricespice-meridian button:hover { background-color: #f0f2f6; }
window.ricespice-meridian button.suggested-action {
  background-color: #2b6ef2; color: #ffffff; border-color: #1f5ad1; font-weight: 600;
}
window.ricespice-meridian button.suggested-action:hover { background-color: #1f5fe0; }
window.ricespice-meridian entry {
  background-color: #ffffff; color: #1d1d1f; border: 1px solid rgba(0,0,0,0.16);
  border-radius: 8px; padding: 6px 10px;
}
window.ricespice-meridian entry:focus {
  border-color: #2b6ef2; box-shadow: 0 0 0 3px rgba(43,110,242,0.22);
}
window.ricespice-meridian switch {
  border-radius: 9999px; background-color: #d2d6de; border: none; min-width: 40px; min-height: 22px;
}
window.ricespice-meridian switch:checked { background-color: #2b6ef2; }
window.ricespice-meridian switch slider {
  border-radius: 9999px; background-color: #ffffff; margin: 2px; min-width: 18px; min-height: 18px;
}
window.ricespice-meridian .ricespice-state {
  background-color: #ececef; color: #1d1d1f; border-top: 1px solid rgba(0,0,0,0.09); padding: 9px 18px;
}
window.ricespice-meridian scale trough {
  background-image: none; background-color: #d2d6de; border: none; border-radius: 2px; min-height: 4px;
}
window.ricespice-meridian scale highlight {
  background-image: none; background-color: #2b6ef2; border: none; border-radius: 2px;
}
window.ricespice-meridian scale slider {
  background-image: none; background-color: #ffffff; border: 1px solid rgba(0,0,0,0.16); border-radius: 9999px;
  min-width: 18px; min-height: 18px; margin: -8px 0; box-shadow: 0 1px 3px rgba(0,0,0,0.28);
}
window.ricespice-meridian check:not(:checked):not(:indeterminate) {
  background-image: none; background-color: #ffffff; border: 1px solid rgba(0,0,0,0.28); border-radius: 4px;
}
window.ricespice-meridian .meridian-segments button:checked {
  background-color: #ffffff; color: #1d1d1f; box-shadow: 0 1px 2px rgba(0,0,0,0.25);
}
""" + _MERIDIAN_BADGE_CSS

MERIDIAN_DARK_CSS = """
window.ricespice-meridian {
  background-color: #1b1e24; color: #eef1f6; font-family: "Inter", sans-serif; font-size: 13px;
}
window.ricespice-meridian .ricespice-nav {
  background-color: #22262f; border-right: 1px solid rgba(255,255,255,0.08); padding: 14px 10px;
}
window.ricespice-meridian .ricespice-nav togglebutton {
  background-image: none; background-color: transparent; color: #e5e9f0; border: none;
  box-shadow: none; border-radius: 8px; padding: 8px 12px; margin: 1px 0; font-weight: 500;
}
window.ricespice-meridian .ricespice-nav togglebutton:hover {
  background-color: rgba(255,255,255,0.08);
}
window.ricespice-meridian .ricespice-nav togglebutton:checked {
  background-color: #2b6ef2; color: #ffffff; font-weight: 600;
}
window.ricespice-meridian .meridian-search {
  background-color: #171a20; color: #eef1f6; border: 1px solid rgba(255,255,255,0.12);
  border-radius: 9px; padding: 7px 11px; margin-bottom: 12px;
}
window.ricespice-meridian .meridian-search:focus {
  border-color: #5a96ff; box-shadow: 0 0 0 3px rgba(90,150,255,0.28);
}
window.ricespice-meridian .ricespice-content {
  background-color: #1b1e24; padding: 24px 30px;
}
window.ricespice-meridian .meridian-scroll, window.ricespice-meridian .meridian-scroll.view { background-color: #1b1e24; background-image: none; }
window.ricespice-meridian .ricespice-title {
  color: #f5f7fa; font-size: 21px; font-weight: 700; margin-bottom: 2px;
}
window.ricespice-meridian .ricespice-desc {
  color: #9da7b8; font-size: 12.5px; margin-bottom: 14px;
}
window.ricespice-meridian .ricespice-section {
  color: #eef1f6; font-size: 13.5px; font-weight: 600; margin-top: 10px; margin-bottom: 4px;
}
window.ricespice-meridian .ricespice-note {
  color: #aeb7c6; font-size: 12.5px;
}
window.ricespice-meridian .meridian-footnote {
  color: #98a2b3; font-size: 11.5px; margin: 0 4px 12px 4px;
}
window.ricespice-meridian .meridian-toolbar-row { margin-bottom: 10px; }
window.ricespice-meridian .ricespice-card {
  background-color: #252a34; color: #eef1f6; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px;
  padding: 16px 18px; margin-bottom: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.26);
}
window.ricespice-meridian label,
window.ricespice-meridian checkbutton,
window.ricespice-meridian checkbutton label,
window.ricespice-meridian radiobutton,
window.ricespice-meridian radiobutton label {
  color: #eef1f6;
}
window.ricespice-meridian combobox,
window.ricespice-meridian combobox button,
window.ricespice-meridian combobox cellview,
window.ricespice-meridian spinbutton,
window.ricespice-meridian treeview,
window.ricespice-meridian .view {
  background-color: #171a20; color: #eef1f6; border-color: rgba(255,255,255,0.14);
}
window.ricespice-meridian scale,
window.ricespice-meridian scale value {
  color: #eef1f6;
}
window.ricespice-meridian notebook > header {
  background-color: #22262f; border-color: rgba(255,255,255,0.08);
}
window.ricespice-meridian notebook > header > tabs > tab {
  background-color: #22262f; color: #aeb7c6; border-color: transparent;
}
window.ricespice-meridian notebook > header > tabs > tab:checked {
  background-color: #2e3442; color: #ffffff;
}
window.ricespice-meridian .meridian-row-label,
window.ricespice-meridian .meridian-pane-title,
window.ricespice-meridian .meridian-home-tile label,
window.ricespice-meridian .meridian-tile-label {
  color: #eef1f6;
}
window.ricespice-meridian .meridian-row-sub,
window.ricespice-meridian .meridian-group-title,
window.ricespice-meridian .meridian-pane-desc {
  color: #aeb7c6;
}
window.ricespice-meridian .meridian-home-tile {
  background-color: #252a34; color: #eef1f6; border-color: rgba(255,255,255,0.08);
}
window.ricespice-meridian .meridian-home-tile:hover {
  background-color: #2e3442;
}
window.ricespice-meridian button {
  background-image: none; background-color: #2e3442; color: #eef1f6;
  border: 1px solid rgba(255,255,255,0.12); border-radius: 8px; padding: 7px 14px; font-weight: 500;
}
window.ricespice-meridian button:hover { background-color: #384051; }
window.ricespice-meridian button.suggested-action {
  background-color: #2b6ef2; color: #ffffff; border-color: #3d7cf5; font-weight: 600;
}
window.ricespice-meridian button.suggested-action:hover { background-color: #3b7bf6; }
window.ricespice-meridian entry {
  background-color: #171a20; color: #eef1f6; border: 1px solid rgba(255,255,255,0.14);
  border-radius: 8px; padding: 6px 10px;
}
window.ricespice-meridian entry:focus {
  border-color: #5a96ff; box-shadow: 0 0 0 3px rgba(90,150,255,0.28);
}
window.ricespice-meridian switch {
  border-radius: 9999px; background-color: #3d4555; border: none; min-width: 40px; min-height: 22px;
}
window.ricespice-meridian switch:checked { background-color: #2b6ef2; }
window.ricespice-meridian switch slider {
  border-radius: 9999px; background-color: #ffffff; margin: 2px; min-width: 18px; min-height: 18px;
}
window.ricespice-meridian .ricespice-state {
  background-color: #22262f; color: #eef1f6; border-top: 1px solid rgba(255,255,255,0.08); padding: 9px 18px;
}
window.ricespice-meridian scale trough {
  background-image: none; background-color: #3d4555; border: none; border-radius: 2px; min-height: 4px;
}
window.ricespice-meridian scale highlight {
  background-image: none; background-color: #2b6ef2; border: none; border-radius: 2px;
}
window.ricespice-meridian scale slider {
  background-image: none; background-color: #ffffff; border: 1px solid rgba(0,0,0,0.16); border-radius: 9999px;
  min-width: 18px; min-height: 18px; margin: -8px 0; box-shadow: 0 1px 3px rgba(0,0,0,0.28);
}
window.ricespice-meridian check:not(:checked):not(:indeterminate) {
  background-image: none; background-color: #171a20; border: 1px solid rgba(255,255,255,0.32); border-radius: 4px;
}
window.ricespice-meridian .meridian-segments button:checked {
  background-color: #636876; color: #ffffff; box-shadow: 0 1px 2px rgba(0,0,0,0.25);
}
""" + _MERIDIAN_BADGE_CSS


def resolve_page(page: str) -> str:
    """Map any Meridian, Luna, or generic settings page key to a Meridian section key
    (or ``home``, the Show All grid)."""
    page = input_tabs.resolve(page)
    valid = {item[0] for item in MERIDIAN_SECTIONS} | {HOME_PAGE}
    if page in valid:
        return page
    return PAGE_ALIASES.get(page, page)


def meridian_search_matches(query: str, *, lang: str | None = None) -> list[str]:
    """Return matching Meridian sidebar section keys for *query* (English and German)."""
    needle = " ".join(query.strip().lower().split())
    if not needle:
        return [key for key, _, _ in MERIDIAN_SECTIONS]
    active_lang = lang if lang is not None else ui_catalog.language()
    out: list[str] = []
    for key, title, desc in MERIDIAN_SECTIONS:
        haystack = " ".join((
            key,
            title.lower(),
            desc.lower(),
            ui_catalog.translate(title, active_lang).lower(),
            ui_catalog.translate(desc, active_lang).lower(),
            " ".join(_SEARCH_KEYWORDS.get(key, ())),
        ))
        if all(part in haystack for part in needle.split()):
            out.append(key)
    return out


def _config_dir(env: Mapping[str, str] | None = None, *, create: bool = False) -> Path | None:
    source = os.environ if env is None else env
    raw = source.get("XDG_CONFIG_HOME")
    if raw:
        root = Path(raw)
    else:
        home = source.get("HOME")
        if not home:
            return None
        root = Path(home) / ".config"
    if not root.is_absolute():
        return None
    target = root / "ricebowl"
    if create:
        target.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        info = os.lstat(target)
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        return None
    return target


def _read_private_json(path: Path, max_bytes: int = 4096) -> dict[str, Any] | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            meta = os.fstat(stream.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid()
                    or meta.st_mode & 0o077 or meta.st_size > max_bytes):
                return None
            data = json.loads(stream.read(max_bytes + 1).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_private_json(path: Path, payload: Mapping[str, Any]) -> None:
    raw = (json.dumps(payload, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)


def load_dock_prefs(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Read Meridian Dock preferences (meridian-dock-prefs.json) with safe defaults."""
    defaults = {
        "version": 1,
        "position": "bottom",
        "icon_size": 48,
        "magnification": False,
        "magnification_max": 1.6,
        "auto_hide": False,
        "show_trash": True,
        "show_running_apps": True,
        "show_indicators": True,
    }
    cfg = _config_dir(env)
    if cfg is None:
        return defaults
    data = _read_private_json(cfg / "meridian-dock-prefs.json")
    if not data or data.get("version") != 1:
        return defaults
    pos = data.get("position")
    if pos in DOCK_POSITIONS:
        defaults["position"] = pos
    # On disk the shell's vocabulary is tile_size/magnification_scale; icon_size and
    # magnification_max are accepted for files written by older Settings versions.
    size = data.get("tile_size", data.get("icon_size"))
    if isinstance(size, int) and not isinstance(size, bool):
        defaults["icon_size"] = max(32, min(96, size))
    if isinstance(data.get("magnification"), bool):
        defaults["magnification"] = data["magnification"]
    mag_max = data.get("magnification_scale", data.get("magnification_max"))
    if isinstance(mag_max, (int, float)) and not isinstance(mag_max, bool):
        defaults["magnification_max"] = round(max(1.0, min(2.0, float(mag_max))), 2)
    if isinstance(data.get("auto_hide"), bool):
        defaults["auto_hide"] = data["auto_hide"]
    for key in ("show_trash", "show_running_apps", "show_indicators"):
        if isinstance(data.get(key), bool):
            defaults[key] = data[key]
    return defaults


def save_dock_prefs(prefs: Mapping[str, Any], env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Validate and atomically write meridian-dock-prefs.json (live-reloaded by RicePlate)."""
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    pos = str(prefs.get("position", "bottom"))
    if pos not in DOCK_POSITIONS:
        raise ValueError("Unsupported Dock position")
    icon_size = max(32, min(96, int(prefs.get("icon_size", 48))))
    cleaned = {
        "version": 1,
        "position": pos,
        "icon_size": icon_size,
        "magnification": bool(prefs.get("magnification", True)),
        "magnification_max": round(max(1.0, min(2.0, float(prefs.get("magnification_max", 1.6)))), 2),
        "auto_hide": bool(prefs.get("auto_hide", False)),
        "show_trash": bool(prefs.get("show_trash", True)),
        "show_running_apps": bool(prefs.get("show_running_apps", True)),
        "show_indicators": bool(prefs.get("show_indicators", True)),
    }
    # The Rust shell rejects unknown keys, so the file uses its field names.
    on_disk = {
        "version": 1,
        "position": cleaned["position"],
        "tile_size": cleaned["icon_size"],
        "auto_hide": cleaned["auto_hide"],
        "magnification": cleaned["magnification"],
        "magnification_scale": cleaned["magnification_max"],
        "show_trash": cleaned["show_trash"],
        "show_running_apps": cleaned["show_running_apps"],
        "show_indicators": cleaned["show_indicators"],
    }
    _write_private_json(cfg / "meridian-dock-prefs.json", on_disk)
    return cleaned


HOT_CORNER_DEFAULT_DWELL_MS = 150
HOT_CORNER_MAX_DWELL_MS = 2000


def load_hot_corners(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Read Meridian Hot Corners (meridian-hot-corners.json), defaulting all corners to none."""
    defaults = {
        "version": 1,
        "top_left": "none",
        "top_right": "none",
        "bottom_left": "none",
        "bottom_right": "none",
        "dwell_ms": HOT_CORNER_DEFAULT_DWELL_MS,
    }
    cfg = _config_dir(env)
    if cfg is None:
        return defaults
    data = _read_private_json(cfg / "meridian-hot-corners.json")
    if not data or data.get("version") != 1:
        return defaults
    dwell = data.get("dwell_ms")
    if type(dwell) is int and 0 <= dwell <= HOT_CORNER_MAX_DWELL_MS:
        defaults["dwell_ms"] = dwell
    for key in ("top_left", "top_right", "bottom_left", "bottom_right"):
        val = data.get(key)
        if val in HOT_CORNER_ACTIONS:
            defaults[key] = val
    return defaults


def save_hot_corners(corners: Mapping[str, Any], env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Validate and atomically save meridian-hot-corners.json."""
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    cleaned: dict[str, Any] = {"version": 1}
    for key in ("top_left", "top_right", "bottom_left", "bottom_right"):
        val = str(corners.get(key, "none"))
        if val not in HOT_CORNER_ACTIONS:
            raise ValueError(f"Unsupported hot-corner action: {val}")
        cleaned[key] = val
    dwell = corners.get("dwell_ms", HOT_CORNER_DEFAULT_DWELL_MS)
    if type(dwell) is not int or not 0 <= dwell <= HOT_CORNER_MAX_DWELL_MS:
        raise ValueError(f"Unsupported hot-corner dwell time: {dwell!r}")
    cleaned["dwell_ms"] = dwell
    _write_private_json(cfg / "meridian-hot-corners.json", cleaned)
    return cleaned


APPEARANCE_MODES = ("system", "light", "dark", "auto")
DEFAULT_AUTO_FROM = "19:00"
DEFAULT_AUTO_TO = "07:00"
_CLOCK_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def load_appearance_mode(env: Mapping[str, str] | None = None) -> str:
    """Return 'system', 'light', 'dark' or 'auto' from meridian-appearance.json."""
    cfg = _config_dir(env)
    if cfg is None:
        return "system"
    data = _read_private_json(cfg / "meridian-appearance.json")
    if data and data.get("version") == 1 and data.get("mode") in APPEARANCE_MODES:
        return str(data["mode"])
    return "system"


def load_appearance_auto(env: Mapping[str, str] | None = None) -> tuple[str, str]:
    """Dark-mode window (from, to) used when the mode is 'auto'."""
    cfg = _config_dir(env)
    data = _read_private_json(cfg / "meridian-appearance.json") if cfg else None
    if not data or data.get("version") != 1:
        return DEFAULT_AUTO_FROM, DEFAULT_AUTO_TO
    start, end = data.get("auto_from"), data.get("auto_to")
    if (isinstance(start, str) and isinstance(end, str) and _CLOCK_RE.match(start)
            and _CLOCK_RE.match(end) and start != end):
        return start, end
    return DEFAULT_AUTO_FROM, DEFAULT_AUTO_TO


DEFAULT_ACCENT = "#2b6ef2"
# Original accent choices (name, label, colour). The first one is the default.
ACCENTS: tuple[tuple[str, str, str], ...] = (
    ("blue", "Blue", "#2b6ef2"),
    ("purple", "Purple", "#8f5bd6"),
    ("pink", "Pink", "#e5558a"),
    ("red", "Red", "#e04b4b"),
    ("orange", "Orange", "#ee8a1f"),
    ("yellow", "Yellow", "#d8a30a"),
    ("green", "Green", "#2fa44f"),
    ("graphite", "Graphite", "#6b7280"),
)
_ACCENT_RE = re.compile(r"^#[0-9a-f]{6}$")


# Boolean switches stored next to the mode: the first two are Settings > Appearance switches,
# the last two are the documented opt-outs (read by the session setup).
APPEARANCE_FLAGS = ("reduce_motion", "reduce_transparency", "cursor_theme", "app_font_inter")
WINDOW_BUTTON_SIDES = ("right", "left")
DEFAULT_WINDOW_BUTTONS = "right"


def _appearance_file(env: Mapping[str, str] | None) -> dict[str, Any]:
    cfg = _config_dir(env)
    data = _read_private_json(cfg / "meridian-appearance.json") if cfg else None
    return data if data and data.get("version") == 1 else {}


def load_appearance_accent(env: Mapping[str, str] | None = None) -> str:
    """The saved accent colour as ``#rrggbb`` (the default blue when none is saved)."""
    value = _appearance_file(env).get("accent")
    if isinstance(value, str) and _ACCENT_RE.match(value.lower()):
        return value.lower()
    return DEFAULT_ACCENT


def load_window_buttons(env: Mapping[str, str] | None = None) -> str:
    """Return saved Meridian window-button side ('left' or 'right'; default 'right')."""
    value = _appearance_file(env).get("window_buttons")
    return "left" if value == "left" else DEFAULT_WINDOW_BUTTONS


def apply_window_buttons_live(side: str, env: Mapping[str, str] | None = None) -> bool:
    """Update ``<theme><titlebar><layout>`` in a running labwc >= 0.8 Meridian session."""
    import shutil
    import subprocess
    import xml.etree.ElementTree as ET
    from . import window_chrome

    if side not in WINDOW_BUTTON_SIDES or not window_chrome.labwc_has_titlebar_layout():
        return False
    source = os.environ if env is None else env
    raw_dir = source.get("RICEBOWL_DE_SESSION_CONFIG", "")
    if not raw_dir:
        return False
    cfg_dir = Path(raw_dir)
    rc_path = cfg_dir / "rc.xml"
    if not cfg_dir.is_absolute() or not cfg_dir.name.startswith("ricebowl-labwc-") or not rc_path.is_file():
        return False
    try:
        root = ET.fromstring(rc_path.read_text(encoding="utf-8"))
        theme = root.find("theme")
        if theme is None:
            return False
        if theme.findtext("name") not in (
            window_chrome.MERIDIAN_THEME_NAME,
            window_chrome.MERIDIAN_DARK_THEME_NAME,
        ):
            return False
        titlebar = theme.find("titlebar")
        if titlebar is None:
            titlebar = ET.SubElement(theme, "titlebar")
        layout = titlebar.find("layout")
        if layout is None:
            layout = ET.SubElement(titlebar, "layout")
        layout.text = (
            window_chrome.MERIDIAN_TITLEBAR_LAYOUT_LEFT
            if side == "left"
            else window_chrome.MERIDIAN_TITLEBAR_LAYOUT_RIGHT
        )
        text = ET.tostring(root, encoding="unicode")
        tmp = rc_path.with_name(".rc.xml.tmp")
        tmp.unlink(missing_ok=True)
        with os.fdopen(
            os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
            "w", encoding="utf-8",
        ) as fh:
            fh.write(text)
        os.replace(tmp, rc_path)
        labwc = shutil.which("labwc")
        if labwc:
            subprocess.run(
                [labwc, "--reconfigure"], check=False, timeout=5,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        return True
    except (OSError, ET.ParseError, subprocess.SubprocessError):
        return False


def save_window_buttons(side: str, env: Mapping[str, str] | None = None) -> str:
    """Save Meridian window-button side ('left' or 'right') and refresh live layers."""
    if side not in WINDOW_BUTTON_SIDES:
        raise ValueError("Window buttons must be left or right")
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    existing = _appearance_file(env)
    body: dict[str, Any] = {"version": 1, "mode": load_appearance_mode(env)}
    accent = load_appearance_accent(env)
    if accent != DEFAULT_ACCENT:
        body["accent"] = accent
    if body["mode"] == "auto":
        body["auto_from"], body["auto_to"] = load_appearance_auto(env)
    for key in APPEARANCE_FLAGS:
        current = existing.get(key)
        if isinstance(current, bool):
            body[key] = current
    body["window_buttons"] = side
    _write_private_json(cfg / "meridian-appearance.json", body)
    try:
        from . import active_theme, meridian_appearance, recipes
        run_env = os.environ if env is None else env
        meridian_appearance.refresh_session_button_layout(side, run_env)
        apply_window_buttons_live(side, run_env)
        active_theme.sync_best_effort(recipes.load("meridian"), run_env)
    except Exception:  # noqa: BLE001 - saving must never fail because of optional live hooks
        pass
    return side


def _save_appearance(mode: str, accent: str | None, env: Mapping[str, str] | None,
                     auto: tuple[str, str] | None = None) -> None:
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    body: dict[str, Any] = {"version": 1, "mode": mode}
    if accent is not None and accent != DEFAULT_ACCENT:
        body["accent"] = accent
    # Keep the other owner choices that live in the same file (Reduce motion, Reduce
    # transparency, window_buttons and the two documented opt-outs) when mode or accent change.
    existing = _appearance_file(env)
    for key in APPEARANCE_FLAGS:
        if isinstance(existing.get(key), bool):
            body[key] = existing[key]
    if existing.get("window_buttons") in WINDOW_BUTTON_SIDES:
        body["window_buttons"] = existing["window_buttons"]
    if mode == "auto":
        start, end = auto or load_appearance_auto(env)
        body["auto_from"], body["auto_to"] = start, end
    _write_private_json(cfg / "meridian-appearance.json", body)
    _refresh_ricefield()
    try:
        from . import meridian_appearance, recipes
        run_env = os.environ if env is None else env
        dark = mode == "dark" if mode in ("dark", "light") else meridian_appearance.prefers_dark(
            recipes.load("meridian"), run_env
        )
        meridian_appearance.refresh_session_scheme(dark, run_env)
        from . import active_theme
        active_theme.sync_best_effort(recipes.load("meridian"), run_env)
        # Live-refresh session Mako banner colors if running inside a session.
        try:
            from . import notification_prefs
            session_cfg = run_env.get("RICEBOWL_DE_SESSION_CONFIG")
            if session_cfg and Path(session_cfg).is_dir():
                mako_cfg = Path(session_cfg) / "mako" / "config"
                if mako_cfg.is_file() and not mako_cfg.is_symlink():
                    rendered = notification_prefs.render_session(
                        None, luna=False, meridian=True, meridian_dark=dark
                    )
                    if rendered:
                        _write(mako_cfg, rendered)
                    if shutil.which("makoctl"):
                        subprocess.run(
                            ["makoctl", "reload"],
                            stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=3,
                            check=False,
                        )
        except Exception:  # noqa: BLE001 - optional live reload
            pass
    except Exception:  # noqa: BLE001 - appearance saving must never fail because of this
        pass


def _refresh_ricefield() -> None:
    """Let RiceField follow a light/dark or accent change live (its profile is hot-reloaded)."""
    try:
        from . import recipes, riceprofile
        riceprofile.refresh_current(recipes.load("meridian"))
    except Exception:  # noqa: BLE001 - appearance saving must never fail because of this
        pass


def save_appearance_mode(mode: str, env: Mapping[str, str] | None = None,
                         auto: tuple[str, str] | None = None) -> str:
    """Atomically save Meridian light/dark/system/auto preference (live-reloaded by RicePlate).

    ``auto`` is the dark window ``(from, to)`` as HH:MM and only applies to mode ``auto``.
    """
    if mode not in APPEARANCE_MODES:
        raise ValueError("Appearance mode must be system, light, dark, or auto")
    if auto is not None:
        if (len(auto) != 2 or not all(isinstance(item, str) and _CLOCK_RE.match(item) for item in auto)
                or auto[0] == auto[1]):
            raise ValueError("Auto appearance needs two different times as HH:MM")
    _save_appearance(mode, load_appearance_accent(env), env, auto)
    return mode


def load_appearance_flag(name: str, env: Mapping[str, str] | None = None) -> bool:
    """A saved Appearance switch. Reduce motion and Reduce transparency default to off."""
    if name not in APPEARANCE_FLAGS:
        raise ValueError(f"Unknown appearance switch: {name}")
    value = _appearance_file(env).get(name)
    default = name in ("cursor_theme", "app_font_inter")
    return value if isinstance(value, bool) else default


def save_appearance_flag(name: str, value: bool, env: Mapping[str, str] | None = None) -> bool:
    """Save one Appearance switch, keeping mode, accent and the other switches."""
    if name not in APPEARANCE_FLAGS:
        raise ValueError(f"Unknown appearance switch: {name}")
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    data = dict(_appearance_file(env))
    body: dict[str, Any] = {"version": 1, "mode": load_appearance_mode(env)}
    accent = load_appearance_accent(env)
    if accent != DEFAULT_ACCENT:
        body["accent"] = accent
    if body["mode"] == "auto":
        body["auto_from"], body["auto_to"] = load_appearance_auto(env)
    for key in APPEARANCE_FLAGS:
        current = data.get(key)
        if isinstance(current, bool):
            body[key] = current
    if data.get("window_buttons") in WINDOW_BUTTON_SIDES:
        body["window_buttons"] = data["window_buttons"]
    body[name] = bool(value)
    _write_private_json(cfg / "meridian-appearance.json", body)
    if name == "reduce_motion":
        try:
            from . import meridian_appearance
            meridian_appearance.refresh_session_animations(
                bool(value), os.environ if env is None else env
            )
        except Exception:  # noqa: BLE001 - saving must never fail because of optional live hooks
            pass
    return bool(value)


def save_appearance_accent(accent: str, env: Mapping[str, str] | None = None) -> str:
    """Save the accent colour, keeping the light/dark choice (live-reloaded by RicePlate)."""
    accent = str(accent).lower()
    if not _ACCENT_RE.match(accent):
        raise ValueError("Accent must be a #rrggbb colour")
    _save_appearance(load_appearance_mode(env), accent, env)
    return accent


def accent_css(css: str, accent: str) -> str:
    """Re-colour the blue of a Meridian stylesheet to ``accent`` (hover/border derived)."""
    if accent == DEFAULT_ACCENT:
        return css
    red, green, blue = (int(accent[i:i + 2], 16) for i in (1, 3, 5))

    def shade(factor: float) -> str:
        return "#%02x%02x%02x" % tuple(round(c * factor) for c in (red, green, blue))

    return (css.replace("#2b6ef2", accent).replace("#1f5ad1", shade(0.82))
            .replace("#1f5fe0", shade(0.88)).replace("#5ea5ff", shade(1.0))
            .replace("#5a96ff", shade(1.0)).replace("#3d7cf5", accent)
            .replace("#3b7bf6", accent)
            .replace("rgba(43,110,242", f"rgba({red},{green},{blue}")
            .replace("rgba(90,150,255", f"rgba({red},{green},{blue}"))


def about_info(env: Mapping[str, str] | None = None) -> list[tuple[str, str]]:
    """Read real read-only hardware/OS/session facts for General -> About (no faked fields)."""
    source = os.environ if env is None else env
    os_name = "Linux"
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("PRETTY_NAME="):
                os_name = line.split("=", 1)[1].strip().strip('"')
                break
    except OSError:
        pass
    cpu = "Unavailable"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            low = line.lower()
            if low.startswith("model name") or low.startswith("hardware"):
                parts = line.split(":", 1)
                if len(parts) == 2 and parts[1].strip():
                    cpu = parts[1].strip()
                    break
    except OSError:
        pass
    mem = "Unavailable"
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("memtotal:"):
                kb = int(line.split()[1])
                mem = f"{kb / (1024 * 1024):.1f} GiB"
                break
    except (OSError, ValueError, IndexError):
        pass
    running = source.get("RICEBOWL_DE_RECIPE") or "Not in RiceBowl Wayland session"
    if running.startswith("/"):
        running = Path(running).stem
    return [
        ("Computer Name", socket.gethostname()),
        ("Operating System", os_name),
        ("Kernel", platform.release()),
        ("Processor", cpu),
        ("Memory", mem),
        ("Desktop Session", source.get("XDG_SESSION_TYPE", "unknown")),
        ("Active Rice", running),
    ]


DEFAULT_SHORTCUTS: dict[str, str] = {
    # Finder is the file manager (Super+E). A bare Super tap belongs to Spotlight below.
    "finder": "W-e",
    # labwc 0.7 reports only the press of a modifier, so a bare Ctrl would fire on every Ctrl+C.
    "ricebowl_menu": "C-A-m",
    # Spotlight / App Finder uses bare Super_L (native onRelease="yes" on labwc >= 0.7.2,
    # deferred tap fallback on 0.7.1). Super+Space always opens it too.
    "spotlight": "Super_L",
    "control_center": "Control_R",
    "launchpad": "F4",
    "mission_control": "C-Up",
    "notif_center": "",
    "lock_screen": "W-C-q",
}
_SHORTCUT_KEY_ALLOWED = set(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_+"
)


def _valid_shortcut(value: object) -> bool:
    if not isinstance(value, str) or len(value) > 40:
        return False
    return all(ch in _SHORTCUT_KEY_ALLOWED for ch in value)


def load_shortcuts(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Read owner-private Meridian shortcuts override (`meridian-shortcuts.json`)."""
    result = dict(DEFAULT_SHORTCUTS)
    cfg = _config_dir(env)
    if cfg is None:
        return result
    data = _read_private_json(cfg / "meridian-shortcuts.json")
    if data is None:
        return result
    for key in DEFAULT_SHORTCUTS:
        val = data.get(key)
        if _valid_shortcut(val):
            result[key] = str(val)
    # Finder is the file manager and never a bare Super tap: an older build (and the Keyboard
    # page saving an empty field) left "" or Super_L there, which would leave Super+E unbound.
    if result["finder"] in ("", "Super_L", "Super_R"):
        result["finder"] = DEFAULT_SHORTCUTS["finder"]
    return result


DESKTOP_ICON_KEYS: tuple[str, ...] = (
    "files",
    "trash",
    "home",
    "downloads",
    "pictures",
    "music",
    "drives",
    "removable_drives",
)
DEFAULT_DESKTOP_ICONS: dict[str, bool] = {
    "files": True,
    "trash": True,
    "home": False,
    "downloads": False,
    "pictures": False,
    "music": False,
    "drives": False,
    "removable_drives": True,
}


def load_desktop_icons(env: Mapping[str, str] | None = None) -> dict[str, bool]:
    """Read owner-private Meridian desktop icon visibility (`meridian-desktop-icons.json`)."""
    result = dict(DEFAULT_DESKTOP_ICONS)
    cfg = _config_dir(env)
    if cfg is None:
        return result
    data = _read_private_json(cfg / "meridian-desktop-icons.json")
    if data is None:
        return result
    for key in DESKTOP_ICON_KEYS:
        val = data.get(key)
        if type(val) is bool:
            result[key] = val
    return result


def _load_hidden_actions_raw(data: dict | None) -> list[str]:
    raw = data.get("hidden_actions") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    return sorted({str(x) for x in raw if isinstance(x, str) and 1 <= len(x) <= 64})


def load_hidden_actions(env: Mapping[str, str] | None = None) -> set[str]:
    """Read hidden built-in desktop icon action IDs from ``meridian-desktop-icons.json``."""
    cfg = _config_dir(env)
    if cfg is None:
        return set()
    data = _read_private_json(cfg / "meridian-desktop-icons.json")
    return set(_load_hidden_actions_raw(data))


def set_desktop_icon_hidden(
    action: str,
    hidden: bool,
    env: Mapping[str, str] | None = None,
    notify: bool = True,
) -> set[str]:
    """Hide or show a built-in desktop icon by action ID (0600, atomic) and notify the shell."""
    key = str(action or "").strip()
    if not key or len(key) > 64:
        raise ValueError("Invalid desktop icon action")
    cfg = _config_dir(env)
    if cfg is None:
        raise RuntimeError("Owner-private RiceBowl config directory is unavailable")
    path = cfg / "meridian-desktop-icons.json"
    existing = _read_private_json(path) or {}
    merged = load_desktop_icons(env)
    hidden_set = set(_load_hidden_actions_raw(existing))
    if hidden:
        hidden_set.add(key)
    else:
        hidden_set.discard(key)
    # Keep named boolean in sync when applicable.
    action_to_flag = {
        "documents": "files",
        "trash": "trash",
        "files": "home",
        "downloads": "downloads",
        "pictures": "pictures",
        "music": "music",
        "computer": "drives",
        "network": "network",
    }
    if key in action_to_flag:
        merged[action_to_flag[key]] = not hidden
    payload: dict[str, object] = {"version": 1, **merged}
    if hidden_set:
        payload["hidden_actions"] = sorted(hidden_set)
    _write_private_json(path, payload)
    if notify:
        from .desktop_icons import notify_shell
        notify_shell()
    return hidden_set


def save_desktop_icons(changes: Mapping[str, object],
                       env: Mapping[str, str] | None = None) -> dict[str, bool]:
    """Persist owner-private Meridian desktop icon visibility (0600, atomic)."""
    if not isinstance(changes, Mapping):
        raise ValueError("Desktop icon settings must be a mapping")
    unknown = set(changes) - set(DESKTOP_ICON_KEYS)
    if unknown:
        raise ValueError(f"Unknown desktop icon keys: {sorted(unknown)}")
    merged = load_desktop_icons(env)
    for key, val in changes.items():
        if type(val) is not bool:
            raise ValueError(f"Desktop icon {key!r} must be a boolean")
        merged[key] = val
    cfg = _config_dir(env)
    if cfg is None:
        raise RuntimeError("Owner-private RiceBowl config directory is unavailable")
    existing = _read_private_json(cfg / "meridian-desktop-icons.json")
    hidden = _load_hidden_actions_raw(existing)
    payload: dict[str, object] = {"version": 1, **merged}
    if hidden:
        payload["hidden_actions"] = hidden
    _write_private_json(cfg / "meridian-desktop-icons.json", payload)
    return merged


def save_shortcuts(shortcuts: Mapping[str, str], env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Save owner-private Meridian shortcuts and reconfigure the active labwc session if running."""
    cfg = _config_dir(env)
    if cfg is None:
        raise RuntimeError("Owner-private RiceBowl config directory is unavailable")
    merged = load_shortcuts(env)
    for key in DEFAULT_SHORTCUTS:
        if key in shortcuts:
            val = str(shortcuts[key]).strip()
            if not _valid_shortcut(val):
                raise ValueError(f"Invalid shortcut key: {val}")
            merged[key] = val
    _write_private_json(cfg / "meridian-shortcuts.json", {"version": 1, **merged})
    apply_shortcuts_live(env)
    return merged


CUSTOM_SHORTCUT_MARKER = "env RICEBOWL_CUSTOM_SHORTCUT=1 "
MAX_CUSTOM_SHORTCUTS = 20
_MAX_CUSTOM_COMMAND = 300


def reserved_shortcut_keys(env: Mapping[str, str] | None = None) -> set[str]:
    """Keys the shell itself owns; a custom shortcut may not take them over."""
    from . import window_chrome

    keys = {key for key, _cmd in window_chrome._meridian_execute_keybinds(env, include_custom=False)}
    keys |= {key for key, _cmd in window_chrome.MERIDIAN_EXECUTE_KEYBINDS}
    keys |= {key for key, _name, _attrs in window_chrome.MERIDIAN_LABWC_KEYBINDS}
    return keys


def _clean_custom_shortcuts(items: object, reserved: set[str],
                            rice: str = "Meridian") -> list[dict[str, str]]:
    if not isinstance(items, list) or len(items) > MAX_CUSTOM_SHORTCUTS:
        raise ValueError(f"At most {MAX_CUSTOM_SHORTCUTS} custom shortcuts are supported")
    cleaned: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            raise ValueError("Custom shortcut must be a key and a command")
        key, command = item.get("key"), item.get("command")
        if not isinstance(key, str) or not key.strip() or not _valid_shortcut(key.strip()):
            raise ValueError(f"Invalid shortcut key: {key!r}")
        key = key.strip()
        if key in reserved:
            raise ValueError(f"{key} is already used by {rice}")
        if key in seen:
            raise ValueError(f"{key} is used twice")
        if (not isinstance(command, str) or not command.strip()
                or len(command.strip()) > _MAX_CUSTOM_COMMAND
                or any(ord(ch) < 32 or ord(ch) == 127 for ch in command)):
            raise ValueError(f"Invalid command for {key}")
        seen.add(key)
        cleaned.append({"key": key, "command": command.strip()})
    return cleaned


def load_custom_shortcuts(env: Mapping[str, str] | None = None) -> list[dict[str, str]]:
    """User-defined shortcuts (`meridian-custom-shortcuts.json`); invalid files give none."""
    cfg = _config_dir(env)
    data = _read_private_json(cfg / "meridian-custom-shortcuts.json") if cfg else None
    if not data or data.get("version") != 1:
        return []
    try:
        return _clean_custom_shortcuts(data.get("shortcuts"), reserved_shortcut_keys(env))
    except ValueError:
        return []


def save_custom_shortcuts(items: object, env: Mapping[str, str] | None = None) -> list[dict[str, str]]:
    """Validate, save owner-private and apply to the running labwc session."""
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise RuntimeError("Owner-private RiceBowl config directory is unavailable")
    cleaned = _clean_custom_shortcuts(items, reserved_shortcut_keys(env))
    _write_private_json(cfg / "meridian-custom-shortcuts.json",
                        {"version": 1, "shortcuts": cleaned})
    apply_shortcuts_live(env)
    return cleaned


def apply_shortcuts_live(env: Mapping[str, str] | None = None) -> bool:
    """Update the running Meridian session's private rc.xml and call `labwc --reconfigure`."""
    import shutil
    import subprocess
    import xml.etree.ElementTree as ET
    from . import shell_keys, window_chrome

    source = os.environ if env is None else env
    raw_dir = source.get("RICEBOWL_DE_SESSION_CONFIG", "")
    if not raw_dir:
        return False
    cfg_dir = Path(raw_dir)
    rc_path = cfg_dir / "rc.xml"
    if not cfg_dir.is_absolute() or not cfg_dir.name.startswith("ricebowl-labwc-") or not rc_path.is_file():
        return False
    try:
        root = ET.fromstring(rc_path.read_text(encoding="utf-8"))
        keyboard = root.find("keyboard")
        if keyboard is None:
            keyboard = ET.SubElement(root, "keyboard")
        window_chrome._apply_meridian_keybinds(keyboard, env=source)
        shell_keys.apply(keyboard, "meridian", source)
        text = ET.tostring(root, encoding="unicode")
        tmp = rc_path.with_name(".rc.xml.tmp")
        tmp.unlink(missing_ok=True)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, rc_path)
        labwc = shutil.which("labwc")
        if labwc:
            subprocess.run([labwc, "--reconfigure"], check=False, timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, ET.ParseError, subprocess.SubprocessError):
        return False


_GLYPH_MODS = {"W": "\u2318", "C": "\u2303", "A": "\u2325", "S": "\u21e7"}
_GLYPH_KEYS = {
    "space": "Space", "Up": "\u2191", "Down": "\u2193", "Left": "\u2190", "Right": "\u2192",
    "Return": "\u21a9", "Escape": "\u238b", "Tab": "\u21e5", "Super_L": "\u2318",
    "Super_R": "Right \u2318", "Control_R": "Right \u2303", "Control_L": "Left \u2303",
    "Alt_R": "Right \u2325", "Alt_L": "Left \u2325",
}


def shortcut_glyphs(value: str) -> str:
    """Show a labwc key spec (``W-C-q``) with modifier symbols (``\u2318\u2303Q``); empty is Off."""
    if not value:
        return "Off"
    parts = value.split("-")
    key = parts[-1]
    mods = "".join(_GLYPH_MODS.get(mod, mod + "-") for mod in parts[:-1])
    shown = _GLYPH_KEYS.get(key, key.upper() if len(key) == 1 else key)
    return f"{mods}{shown}" if not mods or len(shown) == 1 or shown[0] in "\u2191\u2193\u2190\u2192\u21a9\u238b\u21e5" \
        else f"{mods} {shown}"
