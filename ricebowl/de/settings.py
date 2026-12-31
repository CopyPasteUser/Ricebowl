"""On-demand RiceSpice GTK settings window for the experimental Wayland DE.

Real services are queried only when their page is opened or refreshed; this
program exits on close and does not replace a distribution settings daemon.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from ricebowl import display_guard
from . import media

from . import settings_instance
from . import controller_settings, input_tabs, input_view, touch_settings
from . import audio_devices, clip, night_shift, rice_sounds, system_sounds, daily_settings, default_apps, keyboard_layout, language_prefs, shell_keys, display_power, display_presets, energy_policy, display_mirror, display_restore, network_details, network_enrollment, ricepop_i18n
from . import notifications, preferences, recipes, luna_hotkeys, luna_panel_settings, luna_taskbar_settings, window_tiles
from . import settings_backend as backend, wayland_displays, wallpaper_prefs, live, daily_tools
from . import bluetooth_pairing, input_method, lock, lock_scene, login_items, meridian_appearance, profile_picture, meridian_settings, ten_settings, ten_settings_view, phantom_settings_view, ui_catalog, desktop_shortcuts, renderer_prefs, rice_switcher, luna_quick_launch, wallpaper_gallery_view, screen_wallpapers
from . import luna_control_panel as cpl
from . import system_switches_view as switches
from .ui_catalog import translate as _


HOT_CORNER_LABELS = (
    ("none", "Off"),
    ("mission-control", "Mission Control"),
    ("launchpad", "Launchpad"),
    ("show-desktop", "Desktop"),
    ("lock-screen", "Lock Screen"),
)
HOT_CORNER_DWELLS = (
    (0, "Immediately"), (150, "Short (0.15 s)"), (400, "Medium (0.4 s)"), (1000, "Long (1 s)"),
)

SECTIONS = (
    ("network", "Network", "NetworkManager connectivity and Wi-Fi radio"),
    ("audio", "Sound", "Audio devices and media playback"),
    ("notifications", "Notifications", "RicePop alerts and Do Not Disturb"),
    ("bluetooth", "Bluetooth", "Adapter and paired devices"),
    ("displays", "Displays", "Monitors, scaling and arrangement"),
    (input_tabs.PAGE, input_tabs.TITLE, "Keyboard, mouse, touchpad and controller"),
    ("keybinds", "Keyboard shortcuts", "View, customize or disable session keybinds"),
    ("accessibility", "Accessibility", "Assistive preferences"),
    ("timezone", "Date & time", "System clock and timezone preferences"),
    ("power", "Power & security", "Lock and suspend via system services"),
    ("appearance", "Rice & appearance", "Next-login shell recipe selection"),
    ("region", "Language & region", "System locale and keyboard layout"),
    ("users", "User accounts", "Current user and password"),
    ("updates", "Updates", "Pending package updates"),
    ("printers", "Printers", "CUPS print queues and default printer"),
    ("defaults", "Default programs", "Browser, mail, file manager and terminal"),
)


PHANTOM_SECTIONS = (
    ("appearance", "Rice & appearance", "Rice, icons, terminal and graphics"),
    ("wallpaper", "Wallpaper", "Desktop background and daily image"),
    ("widgets", "Desktop", "Icons, widgets, clock and weather"),
    ("displays", "Displays", "Monitors, scaling and arrangement"),
    ("network", "Network", "NetworkManager connectivity and Wi-Fi radio"),
    ("bluetooth", "Bluetooth", "Adapter and paired devices"),
    ("notifications", "Notifications", "RicePop alerts and Do Not Disturb"),
    ("audio", "Sound", "Audio devices, effects and media playback"),
    (input_tabs.PAGE, input_tabs.TITLE, input_tabs.DESCRIPTION),
    ("accessibility", "Accessibility", "Assistive preferences"),
    ("printers", "Printers", "CUPS print queues and default printer"),
    ("power", "Power & lock", "Screen lock, standby and energy profile"),
    ("fingerprint", "Fingerprint", "Biometric unlock sensor enrollment"),
    ("users", "User accounts", "Current user, avatar and password"),
    ("timezone", "Date & time", "System clock and timezone preferences"),
    ("region", "Language & region", "System locale and keyboard layout"),
    ("defaults", "Default programs", "Browser, mail, file manager and terminal"),
    ("updates", "Updates", "Pending package updates"),
    ("about", "About system", "Device, kernel and RiceBowl version"),
)

PHANTOM_GROUPS = (
    ("01 // LOOK", ("appearance", "wallpaper", "widgets", "displays")),
    ("02 // COMMS", ("network", "bluetooth", "notifications")),
    ("03 // GEAR", ("input", "audio", "accessibility", "printers")),
    ("04 // CORE", ("power", "fingerprint", "users", "timezone", "region", "defaults", "updates", "about")),
)

# Pages of other rices whose settings Phantom keeps in one place only.
PHANTOM_ALIASES = {"taskbar": "widgets", "lockscreen": "power", "battery": "power",
                   "focus": "notifications", "home": "appearance"}

PHANTOM_PAGE_ICONS = {
    "appearance": "app_settings.png",
    "wallpaper": "app_photo_gallery.png",
    "widgets": "asset_workspace_1.png",
    "displays": "sys_display.png",
    "timezone": "tray_clock.png",
    "region": "app_browser.png",
    "defaults": "app_store.png",
    "network": "tray_wifi.png",
    "bluetooth": "tray_bluetooth.png",
    "notifications": "app_chat_messenger.png",
    "audio": "tray_volume.png",
    "input": "sys_input.png",
    "accessibility": "sys_access.png",
    "printers": "sys_printer.png",
    "power": "sys_power.png",
    "fingerprint": "sys_fingerprint.png",
    "users": "sys_user.png",
    "updates": "sys_updates.png",
    "about": "app_sys_monitor.png",
}

# Same native Linux backends, but Luna's familiar Control Panel category
# organization and layout. No XFCE configuration is changed from this view.
LUNA_SECTIONS = (
    # P2-6: plain-language subtitles (what the user can do, not the backend).
    ("appearance", "Appearance and Themes", "Change how the desktop looks the next time you log in"),
    ("network", "Network and Internet Connections", "Connect to Wi-Fi and manage saved networks"),
    ("audio", "Sounds and Audio Devices", "Change the volume and choose speakers or a microphone"),
    ("displays", "Display", "Change the screen resolution and size of items; a trial undoes itself unless you keep it"),
    (input_tabs.PAGE, input_tabs.TITLE, "Set up the keyboard, mouse, touchpad and game controller"),
    ("keybinds", "Keyboard shortcuts", "View, customize or disable session keybinds"),
    ("bluetooth", "Bluetooth Devices", "Connect headsets, phones and other wireless devices"),
    ("power", "Power Options", "Choose when the screen turns off and when the computer stands by"),
    ("timezone", "Date, Time and Regional Options", "Set the time zone and keep the clock correct"),
    ("accessibility", "Accessibility Options", "Make the computer easier to see and use"),
    ("notifications", "Notifications", "Choose how messages from programs are shown"),
    ("taskbar", "Taskbar and Start Menu", "Change the clock, the taskbar and the notification area"),
    ("region", "Language and Regional Settings", "Change the language and the keyboard layout"),
    ("users", "User Accounts", "Change your password"),
    ("updates", "Automatic Updates", "See which updates are ready to install"),
    ("printers", "Printers and Faxes", "See your printers and choose the default one"),
    ("defaults", "Default Programs", "Choose the programs that open web pages, e-mail, folders and the terminal"),
    ("help", "Help and Support", "Learn how this desktop works and where to find each setting"),
)

LUNA_ICONS = {
    "appearance": "preferences-desktop-theme",
    "network": "network-workgroup",
    "audio": "audio-card",
    "displays": "video-display",
    "input": "input-mouse",
    "keybinds": "preferences-desktop-keyboard-shortcuts",
    "bluetooth": "bluetooth",
    "power": "preferences-system-power",
    "timezone": "preferences-system-time",
    "accessibility": "preferences-desktop-accessibility",
    "notifications": "preferences-desktop-notification",
    "taskbar": "preferences-desktop",
    "region": "preferences-desktop-locale",
    "users": "system-users",
    "updates": "system-software-update",
    "printers": "printer",
    "defaults": "preferences-desktop-default-applications",
    "help": "help-browser",
    "maintenance": "utilities-system-monitor",
}




# Use RiceBowl's original Luna artwork, not host-dependent icon-theme names.
LUNA_ICON_FILES = {
    "appearance": "ricehub-luna-cp-appearance.svg",
    "network": "ricehub-luna-cp-network.svg",
    "audio": "ricehub-luna-cp-audio.svg",
    "displays": "ricehub-luna-task-video-display.svg",
    "input": "ricehub-luna-task-input-mouse.svg",
    "keybinds": "ricehub-luna-task-input-keyboard.svg",
    "bluetooth": "ricehub-luna-task-bluetooth.svg",
    "power": "ricehub-luna-task-battery.svg",
    "timezone": "ricehub-luna-task-preferences-system-time.svg",
    "accessibility": "ricehub-luna-cp-accessibility.svg",
    "notifications": "ricehub-luna-task-preferences-desktop-notification.svg",
    "taskbar": "ricehub-luna-task-preferences-system-windows.svg",
    "region": "ricehub-luna-cp-regional.svg",
    "users": "ricehub-luna-cp-accounts.svg",
    "updates": "ricehub-luna-task-system-software-install.svg",
    "printers": "ricehub-luna-task-printer.svg",
    "defaults": "ricehub-luna-task-preferences-desktop-default-applications.svg",
    "help": "help-browser.svg",
    # Category-only icon (not a page): Performance and Maintenance.
    "maintenance": "ricehub-luna-cp-performance.svg",
}
LUNA_ICON_DIR = (Path(__file__).resolve().parents[2] /
                 "assets/icons/RiceHub-Luna-Icons/scalable/apps")


# Luna's navigation is a separate presentation of the same service-backed pages.
# Keep these keys stable: CLI deep links and backend dispatch depend on them.
LUNA_GROUPS = (
    ("Appearance & desktop", ("appearance", "displays", "taskbar")),
    ("Hardware & connectivity", ("input", "keybinds", "network", "audio", "bluetooth", "printers")),
    ("System & accessibility", ("power", "timezone", "region", "users",
                                "notifications", "accessibility", "defaults")),
    # XP's "See Also" task box.
    ("See Also", ("updates", "help")),
)

# Explorer-style XP overview. Every item is a real native settings page;
# categories are navigation only and do not execute service commands.
# Keep each destination in exactly one category and retain the public page IDs.
LUNA_CONTROL_CATEGORIES = (
    ("appearance", "Appearance and Themes", "appearance",
     "Desktop style, monitors and taskbar", ("appearance", "displays", "taskbar")),
    ("network", "Network and Internet Connections", "network",
     "Wi-Fi, saved connections and Bluetooth", ("network", "bluetooth")),
    ("sound", "Sounds, Speech, and Audio Devices", "audio",
     "Playback, recording and notifications", ("audio", "notifications")),
    ("hardware", "Input and Other Hardware", "input",
     "Keyboard, mouse, controller and printers", ("input", "keybinds", "printers")),
    ("maintenance", "Performance and Maintenance", "maintenance",
     "Power, date and time, language and updates",
     ("power", "timezone", "region", "updates", "defaults", "help")),
    ("accounts", "User Accounts", "users",
     "Current user and password", ("users",)),
    ("accessibility", "Accessibility Options", "accessibility",
     "Make the desktop easier to use", ("accessibility",)),
)


WORKING_TEXT = "Working with system services…"
LIVE_WALLPAPER_NOTE = ("A video or GIF plays as a live wallpaper in a loop, without sound. "
                       "It pauses while the desktop is covered or the screen is off.")


_PROFILE_KIND_WORDS = {
    "802-3-ethernet": "Ethernet", "ethernet": "Ethernet",
    "802-11-wireless": "Wi-Fi", "wifi": "Wi-Fi",
    "vpn": "VPN", "wireguard": "WireGuard",
}


def _profile_kind(kind: str) -> str:
    """A saved profile's NetworkManager type as a word a person reads (not the nmcli id)."""
    if ui_catalog.language() == "en":
        return kind  # English keeps the type id exactly as the service reported it
    return _(_PROFILE_KIND_WORDS.get(kind, kind))


def denial_or_error_text(exc: BaseException) -> str:
    """One user-visible wording for every polkit/NetworkManager refusal."""
    if isinstance(exc, backend.SettingsDenied):
        return str(exc)
    return f"Unavailable or denied: {exc}"


def _or_error(read: Callable[[], object]) -> Callable[[], object]:
    """A page's first read: hand a refusal to the page, so it can say so in its body."""
    def work():
        try:
            return read()
        except Exception as exc:  # noqa: BLE001 - shown to the user by the page
            return exc
    return work


def luna_category_pages(category: str) -> tuple[str, ...]:
    """Resolve only known native page IDs; a category cannot launch a command."""
    for key, _title, _icon, _help, pages in LUNA_CONTROL_CATEGORIES:
        if key == category:
            return pages
    raise ValueError("Unknown Control Panel category")


# Search only real destinations, but index the controls that users naturally
# look for instead of relying on long page names. Purely local, no I/O.
LUNA_SEARCH_HINTS = {
    "network": "wifi wlan ethernet vpn connections firewall ufw security",
    "audio": "volume speaker microphone recording playback sounds speech",
    "displays": "monitor resolution scale scaling screen mirror projector beamer spiegeln",
    "input": input_tabs.KEYWORDS,
    "taskbar": "clock clock format time format 12h 24h 12-hour 24-hour tray start",
    "power": "battery suspend energy profile lock performance maintenance game gaming spielemodus",
    "timezone": "clock synchronization ntp time zone",
    "notifications": "alerts banners do not disturb",
    "region": "language locale keyboard layout regional",
    "users": "account password user name login",
    "updates": "apt upgrade software packages firmware bios",
    "printers": "printer print cups fax default",
    "defaults": "default programs standardprogramme browser mail e-mail file manager terminal mimeapps "
                "startup autostart login",
    "help": "support start menu search keyboard shortcuts how do i about",
}


def luna_search_matches(query: str) -> tuple[str, ...]:
    """Match all user-entered words against real categories and supported tasks."""
    terms = query.strip().casefold().split()
    if not terms:
        return tuple(key for key, _title, _description in LUNA_SECTIONS)
    # German sessions search the German titles too (P1-1), English still works.
    return tuple(
        key for key, title, description in LUNA_SECTIONS
        if all(term in " ".join((key, title, description, _(title), _(description),
                                LUNA_SEARCH_HINTS.get(key, ""))).casefold()
               for term in terms)
    )



def _ricepop_accessible_action_name(action: str, app: str, summary: str) -> str:
    """Give AT-SPI buttons the notification context hidden by compact GTK labels.

    All values originate from the bounded, owner-verified, explicitly opened
    inbox. Do not include the private body, D-Bus owner or numeric notification
    ID: they do not help a screen reader distinguish actionable messages.
    """
    return ricepop_i18n.text("accessible_action", action=action, app=app, summary=summary)


def _ricepop_set_accessible_name(button, action: str, app: str, summary: str) -> None:
    if button is None:
        return
    get_accessible = getattr(button, "get_accessible", None)
    if callable(get_accessible):
        get_accessible().set_name(_ricepop_accessible_action_name(action, app, summary))


def _gtk_modules():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    return Gtk, Gdk, GLib


CSS = b"""
.ricespice-window { background: #eff3f7; color: #203249; }
.ricespice-nav { background: #182b43; padding: 16px 9px; }
.ricespice-brand { color: #dfeffa; font-size: 19px; font-weight: 700; margin: 9px 12px 19px; }
.ricespice-nav button { background: transparent; box-shadow: none; border: none;
  border-radius: 7px; color: #dce7ef; text-shadow: none; padding: 12px 13px; }
.ricespice-nav button:checked { background: #427daf; color: white; font-weight: 700; }
.ricespice-content { padding: 29px 32px; }
.ricespice-title { font-size: 25px; font-weight: 700; color: #1b354e; }
.ricespice-desc { color: #5b7288; margin-bottom: 16px; }
.ricespice-section { color: #294561; font-weight: 700; margin: 13px 0 5px; }
.ricespice-note { color: #65788b; }
.ricespice-action { background: #2b6697; color: #fff; padding: 9px 14px;
  border-radius: 6px; text-shadow: none; }
.ricespice-action:hover { background: #377eaf; }
.ricespice-state { padding: 8px 32px 10px; color: #244c6e; background: #eff3f7;
  border-top: 1px solid #d3dde7; }
"""

# Applied only to Phantom (Noir-Comic). Other rices retain their existing appearance.
PHANTOM_CSS = b"""
messagedialog, messagedialog .background, .phantom-dialog, .phantom-dialog > box {
  background: #0a0a0c; color: #ffffff;
  font-family: "Inter", "Liberation Sans", sans-serif; font-size: 13px;
}
.phantom-dialog { border: 2px solid #d90416; }
messagedialog label, .phantom-dialog label { color: #ffffff; }
messagedialog button, .phantom-dialog button {
  background: #2a2a38; color: #ffffff; text-shadow: none;
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  letter-spacing: 0.03em; font-size: 14px;
  border: 1.5px solid #c8c8d8; border-radius: 0; padding: 7px 14px; margin: 4px;
}
messagedialog button:hover, messagedialog button:focus,
.phantom-dialog button:hover, .phantom-dialog button:focus {
  background: #d90416; border-color: #ffffff;
}
.phantom-dialog button:disabled { background: #1c1c24; color: #8a8a96; border-color: #3d3d4a; }
.phantom-dialog button:disabled label { color: #8a8a96; }
.phantom-dialog entry {
  background: #141418; color: #ffffff; caret-color: #ffffff;
  border: 2px solid #ffffff; border-radius: 0; box-shadow: none; min-height: 32px;
}
.phantom-dialog entry:focus { border-color: #d90416; }
.phantom-dialog entry:disabled { color: #8a8a96; border-color: #5a5a64; }
.phantom-dialog radio, .phantom-dialog check {
  background: #ffffff; border: 2px solid #ffffff; color: #d90416; box-shadow: none;
}
.phantom-dialog radio, .phantom-dialog check, .ricespice-phantom check {
  -gtk-icon-source: none; min-width: 14px; min-height: 14px;
}
.phantom-dialog radio { border-radius: 9px; }
.phantom-dialog radio:checked, .phantom-dialog check:checked, .ricespice-phantom check:checked {
  background: #d90416; color: #ffffff; border-color: #ffffff;
}
.ricespice-phantom .phantom-update-actions {
  background: #141418; border: 2px solid #ffffff; border-left: 6px solid #d90416;
  padding: 8px 14px; margin: 2px 0 4px 0;
}
.ricespice-phantom .phantom-update-status {
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 15px; letter-spacing: 0.04em; color: #ffffff;
}
.ricespice-phantom .phantom-update-scroll {
  background: transparent;
}
.ricespice-phantom .phantom-update-pkg {
  background: #141418; border-left: 3px solid #d90416; padding: 6px 10px;
}
.ricespice-phantom .phantom-update-name {
  font-weight: bold; color: #ffffff;
}
.ricespice-phantom .phantom-update-ver {
  color: #b4b4c0; font-size: 11px;
}
.ricespice-phantom .phantom-update-source {
  background: #ffffff; color: #0a0a0c; font-weight: bold; font-size: 10px;
  padding: 2px 6px; border: 1px solid #0a0a0c;
}
.ricespice-phantom .phantom-update-sec {
  background: #d90416; color: #ffffff; font-weight: bold; font-size: 10px;
  padding: 2px 7px; border: 1px solid #ffffff;
}
.ricespice-phantom .phantom-update-bar trough {
  background: #1c1c24; border: 2px solid #ffffff; border-radius: 0; min-height: 10px;
}
.ricespice-phantom .phantom-update-bar progress {
  background: #d90416; border-radius: 0; min-height: 10px;
}
.phantom-dialog check:checked, .ricespice-phantom check:checked {
  -gtk-icon-source: -gtk-icontheme("object-select-symbolic");
}
.ricespice-phantom.ricespice-window,
.ricespice-phantom.ricespice-window > box {
  background: #0a0a0c; color: #ffffff;
  font-family: "Inter", "Liberation Sans", sans-serif; font-size: 12px;
}
.ricespice-phantom headerbar {
  background: #0a0a0c; color: #ffffff;
  border-bottom: 3px solid #d90416; box-shadow: none;
}
.ricespice-phantom headerbar button {
  background: #141418; color: #ffffff;
  border: 2px solid #ffffff; border-radius: 0;
}
.ricespice-phantom scrolledwindow,
.ricespice-phantom viewport,
.ricespice-phantom stack {
  background: transparent; color: #ffffff;
}
.ricespice-phantom .ricespice-nav {
  background: transparent;
  border-right: none;
  padding: 14px 16px 14px 10px;
}
.ricespice-phantom .ricespice-brand {
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 20px; color: #ffffff; letter-spacing: 0.08em;
  text-shadow: -2px -2px 0 #0a0a0c, 2px -2px 0 #0a0a0c, -2px 2px 0 #0a0a0c, 2px 2px 0 #0a0a0c;
  border-bottom: 3px solid #d90416; padding-bottom: 8px; margin-bottom: 12px;
}
.ricespice-phantom .phantom-headerbar {
  background: #0a0a0c; color: #ffffff;
  border-bottom: 3px solid #d90416; box-shadow: none;
  min-height: 48px; padding: 0 10px;
}
.ricespice-phantom .phantom-headerbar button.titlebutton {
  background: #141418; color: #ffffff;
  border: 2px solid #ffffff; border-radius: 0;
  min-width: 28px; min-height: 28px; margin: 4px 2px;
}
.ricespice-phantom .phantom-headerbar button.titlebutton:hover {
  background: #d90416; color: #ffffff;
}
.ricespice-phantom .phantom-topbar {
  background: #0a0a0c; padding: 8px 16px;
}
.ricespice-phantom .phantom-top-cat {
  background: transparent; color: #ffffff;
  border: none; border-radius: 0; box-shadow: none;
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 16px; letter-spacing: 0.08em;
  min-height: 42px; padding: 6px 20px; margin: 0 4px;
}
.ricespice-phantom .ricespice-nav button {
  background: transparent; color: #ffffff;
  border: none; border-radius: 0; box-shadow: none;
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 14px; letter-spacing: 0.06em;
  min-height: 40px; padding: 6px 16px 6px 44px; margin: 3px 4px;
}
.ricespice-phantom .ricespice-nav button:hover {
  background: transparent; color: #ff2838;
}
.ricespice-phantom .ricespice-nav button:checked {
  background: transparent; color: #ffffff;
  text-shadow: -1px -1px 0 #0a0a0c, 1px -1px 0 #0a0a0c, -1px 1px 0 #0a0a0c, 1px 1px 0 #0a0a0c;
}
.ricespice-phantom .ricespice-cat-header {
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 11px; letter-spacing: 0.09em; color: #ffebec;
  background: #0a0a0c; border-left: 5px solid #d90416;
  border-bottom: 1px solid #d90416;
  padding: 2px 8px; margin: 8px 6px 3px 2px;
}
.ricespice-phantom .ricespice-content {
  background: transparent; color: #ffffff; padding: 10px 18px 40px 14px;
}
.ricespice-phantom label { color: #ffffff; }
.ricespice-phantom .ricespice-title {
  background: #0a0a0c; color: #ffffff;
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 24px; letter-spacing: 0.05em;
  text-shadow: -2px -2px 0 #000000, 2px -2px 0 #000000, -2px 2px 0 #000000, 2px 2px 0 #000000;
  border: 2px solid #ffffff; border-left: 8px solid #d90416;
  box-shadow: 4px 4px 0 #d90416;
  padding: 8px 14px; margin-bottom: 12px;
}
.ricespice-phantom .ricespice-section {
  background: #ffffff; color: #0a0a0c;
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 15px; letter-spacing: 0.08em;
  text-shadow: none;
  border: none; border-left: 7px solid #d90416;
  padding: 5px 12px; margin: 0 0 12px;
}
.ricespice-phantom .phantom-card { padding: 24px 32px 26px 24px; }
.ricespice-phantom .phantom-tag {
  color: #0a0a0c; font-family: "Anton", "Inter Display", "Inter", sans-serif;
  font-size: 16px; letter-spacing: 0.05em; padding: 5px 20px 7px 18px;
}
.ricespice-phantom .phantom-item-row {
  border-bottom: 1px solid #3a3a44; padding: 6px 4px 7px;
}
.ricespice-phantom .phantom-item-row:hover { border-bottom-color: #d90416; }
.ricespice-phantom .phantom-row-label { font-size: 14px; color: #ffffff; }
.ricespice-phantom button.phantom-cut {
  background: none; border: none; box-shadow: none; outline: none;
  color: #ffffff; padding: 8px 22px 12px 20px; min-height: 18px;
}
.ricespice-phantom button.phantom-tab {
  background: none; border: none; box-shadow: none; outline: none; color: #ffffff;
  padding: 13px 20px 14px 17px; margin: 0 -5px 0 0; min-height: 16px;
  font-family: "Anton", "Inter Display", "Inter", sans-serif; font-size: 14px;
}
.ricespice-phantom .phantom-tab-number { color: #d90416; font-size: 11px; }
.ricespice-phantom button.phantom-tab:checked .phantom-tab-number { color: #ffffff; }
.ricespice-phantom button.phantom-cut:disabled { background: none; color: #8a8a96; }
.ricespice-phantom .rice-choice {
  background: #0a0a0c; border: 2px solid #5a5a64; box-shadow: none; padding: 8px;
}
.ricespice-phantom .rice-choice:hover { border-color: #ffffff; }
.ricespice-phantom .rice-choice.suggested-action {
  background: #d90416; border-color: #ffffff; box-shadow: 5px 5px 0 #ffffff;
}
.ricespice-phantom flowboxchild { outline: none; }
.ricespice-phantom flowboxchild:selected { background: #d90416; color: #ffffff; }
.ricespice-phantom .meridian-row-value { font-size: 14px; color: #ffffff; }
.ricespice-phantom .ricespice-desc,
.ricespice-phantom .ricespice-note,
.ricespice-phantom .dim-label { color: #c8c8d2; font-size: 13px; }
.ricespice-phantom separator {
  background: #3d3d4e; min-height: 1px; min-width: 1px;
}
.ricespice-phantom list,
.ricespice-phantom listbox { background: none; border: none; }
.ricespice-phantom list row,
.ricespice-phantom listbox row {
  background: none; color: #ffffff; border-bottom: 1px solid #3a3a44; padding: 8px 6px;
}
.ricespice-phantom list row:hover,
.ricespice-phantom listbox row:hover {
  background: #2d1419; color: #ffffff;
}
.ricespice-phantom list row:selected,
.ricespice-phantom listbox row:selected {
  background: #d90416; color: #ffffff;
}
.ricespice-phantom button,
.ricespice-phantom .ricespice-action {
  background: #2a2a38; color: #ffffff;
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  letter-spacing: 0.03em; font-size: 14px;
  border: 1.5px solid #c8c8d8; border-radius: 0;
  padding: 7px 14px; text-shadow: none;
  box-shadow: 2px 2px 0 #0a0a0c;
}
.ricespice-phantom button:hover,
.ricespice-phantom .ricespice-action:hover,
.ricespice-phantom button.suggested-action {
  background: #e60012; color: #ffffff; border-color: #ffffff;
  box-shadow: 3px 3px 0 #0a0a0c;
}
.ricespice-phantom button:disabled {
  background: #1c1c24; color: #6e6e7e; border-color: #3d3d4a;
  box-shadow: none;
}
.ricespice-phantom .ricespice-state {
  background: #0a0a0c; color: #ffffff;
  font-family: "Anton", "Inter Display", "Inter", sans-serif;
  letter-spacing: 0.05em;
  border-top: 2px solid #d90416; padding: 6px 14px;
}
.ricespice-phantom entry {
  background: #141418; color: #ffffff; caret-color: #d90416;
  border: 2px solid #ffffff; border-radius: 0;
}
.ricespice-phantom entry:focus { border-color: #d90416; }
.ricespice-phantom switch {
  background: #2b2b32; color: #ffffff;
  border: 2px solid #ffffff; border-radius: 0;
}
.ricespice-phantom switch:checked {
  background: #d90416; border-color: #ffffff;
}
.ricespice-phantom switch slider {
  background: #ffffff; border: 1px solid #0a0a0c; border-radius: 0;
}
.ricespice-phantom checkbutton check,
.ricespice-phantom radiobutton radio {
  background: #141418; border: 2px solid #ffffff; border-radius: 0;
}
.ricespice-phantom checkbutton:checked check,
.ricespice-phantom radiobutton:checked radio {
  background: #d90416; color: #ffffff; border-color: #ffffff;
}
.ricespice-phantom combobox button.combo {
  background: #2a2a32; color: #ffffff; font-family: "Inter", "Liberation Sans", sans-serif;
  border: none; border-bottom: 2px solid #ffffff; border-radius: 0; box-shadow: none;
}
.ricespice-phantom combobox button.combo:hover { background: #d90416; }
.ricespice-phantom popover,
.ricespice-phantom menu {
  background: #0a0a0c; color: #ffffff;
  border: 2px solid #ffffff; border-radius: 0;
}
.ricespice-phantom menuitem {
  background: #0a0a0c; color: #ffffff; padding: 6px 12px;
}
.ricespice-phantom menuitem:hover {
  background: #d90416; color: #ffffff;
}
.ricespice-phantom notebook header {
  background: #0a0a0c; border-bottom: 2px solid #d90416;
}
.ricespice-phantom notebook tab {
  background: #141418; color: #b8b8c0;
  border: 1px solid #44444c; border-radius: 0; padding: 6px 12px;
}
.ricespice-phantom notebook tab:checked {
  background: #d90416; color: #ffffff; border-color: #ffffff;
}
.ricespice-phantom scale { padding: 12px 10px; }
.ricespice-phantom scale trough {
  background: #3a3a44; border: 2px solid #ffffff; border-radius: 0; min-height: 10px;
}
.ricespice-phantom scale highlight { background: #d90416; border-radius: 0; }
.ricespice-phantom scale slider {
  background: none; border: none; box-shadow: none; min-width: 26px; min-height: 26px; margin: -8px;
}
.ricespice-phantom .meridian-row {
  padding: 8px 6px;
}
.ricespice-phantom .meridian-row-label {
  font-family: "Inter", "Liberation Sans", sans-serif;
  font-size: 14px; color: #ffffff;
}
.ricespice-phantom .meridian-row-sub {
  font-family: "Inter", "Liberation Sans", sans-serif;
  font-size: 12px; color: #b4b4c6;
}
.ricespice-phantom .meridian-row-sep {
  background: #3a3a44; min-height: 1px; margin: 2px 4px;
}
.ricespice-phantom .ricespice-state {
  background: #0a0a0c; color: #ffffff;
  border-top: 2px solid #d90416; padding: 8px 24px;
}
"""

# Applied only to XP Luna. Other rices retain their existing appearance.
LUNA_CSS = b"""
.ricespice-luna.ricespice-window {
  background: #f8f8f5; color: #202636;
  font-family: "Tahoma", "Liberation Sans", sans-serif; font-size: 12px;
}
.ricespice-luna .luna-header {
  /* XP Explorer content banner, never a second window-manager caption. */
  background: #ffffff; border-bottom: 1px solid #a9bfdc;
  border-top: 3px solid #f2bb65; padding: 10px 18px 9px;
}
.ricespice-luna .luna-header-title {
  color: #174b8c; font-size: 16px; font-weight: bold;
  text-shadow: none;
}
.ricespice-luna .luna-header-subtitle {
  color: #526981; font-size: 11px;
}
.ricespice-luna .luna-toolbar {
  background: #f0eee8; padding: 5px 11px;
  border-bottom: 1px solid #a4b0c0;
  border-top: 1px solid #ffffff;
}
.ricespice-luna .luna-toolbar button {
  border: 1px solid #8ca7cb; border-radius: 3px;
  padding: 5px 11px; color: #164580; text-shadow: none;
  background-image: linear-gradient(to bottom, #ffffff, #dbe7f7);
}
.ricespice-luna .luna-toolbar button:hover {
  background: #d0e2fa; border-color: #447dc0;
}
.ricespice-luna .luna-breadcrumb { color: #355782; font-weight: bold; }
.ricespice-luna .luna-search {
  background: #ffffff; color: #1d2835;
  border: 1px solid #839cbf; border-radius: 3px;
  padding: 6px 8px;
}
.ricespice-luna .luna-side-scroll {
  background: #dce7f8; border-right: 1px solid #8199ba;
}
.ricespice-luna .ricespice-nav {
  background: #dce7f8; padding: 10px 9px 18px;
}
.ricespice-luna .ricespice-brand {
  color: #1b427d; font-size: 12px; font-weight: bold;
  margin: 1px 9px 11px;
}
.ricespice-luna .luna-nav-heading {
  color: #174a91; font-size: 11px; font-weight: bold;
  background: #c4d8f3; border-top: 1px solid #ffffff;
  border-bottom: 1px solid #9ab5da; padding: 5px 7px;
  margin: 12px 0 4px;
}
.ricespice-luna .ricespice-nav button {
  background: transparent; color: #1d417c; text-shadow: none;
  border: 1px solid transparent; border-radius: 3px;
  box-shadow: none; padding: 8px 8px; font-weight: normal;
}
.ricespice-luna .ricespice-nav button:hover {
  background: #d9e7fa; border-color: #a9c1e0;
}
.ricespice-luna .ricespice-nav button:checked {
  background-image: linear-gradient(to bottom, #4a83d3, #2e63b3);
  color: #ffffff; border-color: #1a4a95;
}
.ricespice-luna .ricespice-content { padding: 16px 19px; background: #ffffff; }
.ricespice-luna .ricespice-title {
  font-size: 21px; font-weight: bold; color: #153e80;
}
.ricespice-luna .ricespice-desc {
  color: #586577; margin-bottom: 10px;
}
.ricespice-luna .ricespice-section {
  color: #1c4e92; font-weight: bold; margin: 12px 0 5px;
}
.ricespice-luna .ricespice-note { color: #586577; }
.ricespice-luna .ricespice-state { padding: 6px 19px; color: #2a4b75; background: #ffffff;
  border-top: 1px solid #a9bfdc; }
.ricespice-luna .luna-category-row {
  background: transparent; border: 1px solid transparent;
  box-shadow: none; border-radius: 0;
  padding: 8px 7px; text-shadow: none;
}
.ricespice-luna .luna-category-row:hover {
  background: #eaf3ff; border-color: #bbd1ed;
}
.ricespice-luna .luna-control-group {
  background: transparent; border: 1px solid transparent; padding: 8px 6px;
  border-radius: 0; box-shadow: none; text-shadow: none;
}
.ricespice-luna .luna-control-group:hover {
  background: #ecf3ff; border-color: #b5cbed;
}
.ricespice-luna .luna-classic-row { padding: 6px 5px; }
.ricespice-luna .luna-view-switch {
  background: transparent; box-shadow: none; border: none; border-radius: 2px;
  color: #154b97; text-decoration: underline; text-shadow: none;
  padding: 7px 8px;
}
.ricespice-luna .luna-view-switch:hover { background: #d8e6fa; }
.ricespice-luna .luna-control-group:focus,
.ricespice-luna .luna-view-switch:focus,
.ricespice-luna .luna-search:focus {
  outline: 2px solid #f0a23b; outline-offset: -2px;
}
.ricespice-luna button:focus {
  outline-style: solid; outline-color: #f0a23b; outline-width: 2px;
  outline-offset: -2px;
}
.ricespice-luna check:not(:checked):not(:indeterminate) {
    background-image: none; background-color: #ffffff; border: 1px solid #1d5281; border-radius: 0;
}
.ricespice-luna .luna-divider {
  background: #ccd6e3; margin-top: 11px; margin-bottom: 3px;
}
.ricespice-luna .luna-category-title {
  color: #1555a1; font-weight: bold; font-size: 13px;
}
.ricespice-luna .luna-category-detail {
  color: #5d6a77; font-size: 11px;
}
.ricespice-luna .ricespice-action {
  background-image: linear-gradient(to bottom, #fcfdff, #ccddf5);
  color: #173f79; text-shadow: none;
  border: 1px solid #7899c7; border-radius: 3px;
  box-shadow: inset 1px 1px #fff; padding: 7px 11px;
}
.ricespice-luna .ricespice-action:hover { background: #bdd5f9; }
/* Every command button on a Luna page is an XP push button (white to beige,
   dark-blue rounded edge), never the host theme's dark default button. */
.ricespice-luna .luna-button-row button, .ricespice-luna .luna-button-flow button,
.ricespice-luna notebook button {
  background-image: linear-gradient(to bottom, #ffffff, #f3f1ea 60%, #e3dfd1);
  border: 1px solid #003c74; border-radius: 3px; box-shadow: none;
  color: #000000; padding: 3px 12px; min-height: 21px; text-shadow: none;
}
.ricespice-luna .luna-button-row button:hover, .ricespice-luna .luna-button-flow button:hover,
.ricespice-luna notebook button:hover {
  box-shadow: inset 0 -2px #f8b33a, inset 0 2px #ffd38a;
}
.ricespice-luna .luna-button-row button:disabled, .ricespice-luna notebook button:disabled {
  color: #aca899; border-color: #c9c7ba; background-image: none; background-color: #f5f4ea;
}
/* Standalone Luna dialogs are siblings of RiceSpice, not descendants of
   its main content box. Reuse the era widgets without drawing a titlebar. */
.luna-owned-dialog {
  background-color: #ece9d8; color: #1d2531;
  font-family: "Tahoma", "Liberation Sans", sans-serif; font-size: 12px;
}
.luna-owned-dialog button {
  background-image: linear-gradient(to bottom, #fffefd, #e5e3d8);
  border: 1px solid #8993a2; border-radius: 3px;
  box-shadow: inset 1px 1px #ffffff;
  color: #252d3b; padding: 4px 11px; text-shadow: none;
}
.luna-owned-dialog button:hover { border-color: #4375ae; background: #f2f8ff; }
.luna-owned-dialog button:focus, .luna-owned-dialog entry:focus,
.luna-owned-dialog notebook tab:focus {
  outline: 2px solid #e9a343; outline-offset: -2px;
}
.luna-owned-dialog entry, .luna-owned-dialog textview {
  background-color: #ffffff; border: 1px solid #8c9aab;
  color: #273243;
}
.luna-owned-dialog notebook > header {
  background: #ece9d8; border-bottom: 1px solid #9eaabd;
}
.luna-owned-dialog notebook tab {
  padding: 5px 12px; background: #dbdacf;
  border: 1px solid #9da6b5; border-radius: 3px 3px 0 0;
}
.luna-owned-dialog notebook tab:checked { background: #ffffff; color: #173f7d; }
"""


RICE_NAMES = {"classic": "Classic", "chrome": "Chrome", "xp-luna-columns": "Luna", "win10": "Cobalt"}
RICE_NAMES["meridian"] = "Meridian"
RICE_NAMES["phantom"] = "Phantom"
# Released rices, in menu order, by their shown names (Phase 2U scope).
_RELEASED_NAMES = ("Meridian", "Luna", "Cobalt", "Phantom")
RELEASED_RICES = tuple(
    token for name in _RELEASED_NAMES for token, label in RICE_NAMES.items() if label == name
)


def _rice_label(token: str) -> str:
    return RICE_NAMES.get(token, token)


def _rice_wallpaper() -> str:
    """The wallpaper the running rice shows while the owner has chosen none, or ""."""
    try:
        token = os.environ.get("RICEBOWL_DE_RECIPE") or recipes.selected_recipe() or "classic"
        path, _mode = wallpaper_prefs.for_recipe(recipes.load(token), os.environ)
    except (OSError, recipes.RecipeError):
        return ""
    return str(path) if path.is_file() else ""


def appearance_model(environ=None) -> dict:
    """Running rice, saved next-login choice and selectable rices, all from real state.

    The running rice is ``RICEBOWL_DE_RECIPE`` of this session (an imported rice
    arrives as a private file path, reduced to its id). With no saved selection
    a native full login starts XP Luna, so that is the truthful next-login rice
    and not "classic".
    """
    explicit_env = environ is not None
    environ = os.environ if environ is None else environ
    state = recipes._read_selection(recipes._private_recipe_dir(create=False)) \
        if recipes._private_recipe_dir(create=False).exists() else None
    saved = state["active"] if state else None
    running = environ.get("RICEBOWL_DE_RECIPE")
    if not explicit_env:
        live_st = live_rice_status()
        if isinstance(live_st, dict) and isinstance(live_st.get("active"), str) and live_st["active"]:
            running = live_st["active"]
    if running:
        running = Path(running).stem if running.startswith("/") else running
    default = (recipes_default_luna(environ) if saved is None else None)
    next_login = saved or default or "classic"
    # Only the released rices are offered (owner decision, Phase 2U); the
    # others stay installed and working but hidden. Imported rices and the
    # rice that is running or saved are always listed.
    shipped = list(recipes.BUILTINS) + list(recipes.SHIPPED_PRESETS)
    tokens = [token for token in RELEASED_RICES if token in shipped]
    tokens += [recipe.recipe_id for recipe, _path in recipes.imported_recipes()]
    for token in (running, next_login):
        if token and token not in tokens:
            tokens.append(token)
    tokens = list(dict.fromkeys(tokens))
    return {
        "running": running,
        "running_text": (f"{_rice_label(running)} {_('(running)')}" if running
                         else _("no RiceBowl rice (not in a RiceBowl Wayland session)")),
        "saved": saved, "saved_or_classic": saved or "classic",
        "previous": state["previous"] if state else None,
        "next_login": next_login,
        "next_login_text": _rice_label(next_login) + (
            "" if saved else _(" (default, nothing saved yet)")),
        "choices": [(token, _rice_label(token)) for token in tokens],
    }


def save_next_login(selected: str, saved: str | None) -> None:
    """Persist the next-login rice, including an explicit "classic" over the Luna default.

    With nothing saved, ``recipes.change_selection("classic")`` is a no-op (the
    state-less value already reads as classic), yet the first-login default is
    Luna. Going through Luna first writes the selection file.
    """
    if saved is None and selected == "classic":
        recipes.change_selection("xp-luna-columns", expected_active="classic")
        recipes.change_selection("classic", expected_active="xp-luna-columns")
    else:
        recipes.change_selection(selected, expected_active=saved or "classic")
    try:
        from . import plymouth_sync
        plymouth_sync.sync_plymouth_for_recipe(selected, background=True)
    except Exception:
        pass


def live_rice_status(env=None) -> dict | None:
    """Return live supervisor status dict, or None outside a running RiceBowl session."""
    try:
        resp = live.request("status", environment=env)
    except live.LiveError:
        return None
    return resp if isinstance(resp, dict) and resp.get("ok") else None


def switch_rice_live(selected: str, *, expected_active: str | None = None, env=None) -> dict:
    """Validate and apply ``selected`` rice live via the Wayland supervisor."""
    from . import staging
    recipes.load(selected)
    digest = staging._hash(selected)
    try:
        resp = live.request(
            "apply", recipe=selected, sha256=digest, expected=expected_active, environment=env,
        )
    except live.LiveError as exc:
        raise backend.SettingsError(str(exc)) from exc
    if not resp.get("ok"):
        err = resp.get("error", {})
        raise backend.SettingsError(err.get("message", "Live rice switch failed"))
    try:
        from . import plymouth_sync
        plymouth_sync.sync_plymouth_for_recipe(selected, background=True)
    except Exception:
        pass
    return resp


def restore_rice_live(*, expected_active: str | None = None, env=None) -> dict:
    """Restore the previous live rice via the Wayland supervisor."""
    try:
        resp = live.request("restore", expected=expected_active, environment=env)
    except live.LiveError as exc:
        raise backend.SettingsError(str(exc)) from exc
    if not resp.get("ok"):
        err = resp.get("error", {})
        raise backend.SettingsError(err.get("message", "Live rice restore failed"))
    return resp


def recipes_default_luna(environ) -> str | None:
    """First-login default (see session.default_luna_applies): native, not nested."""
    if environ.get("RICEBOWL_DE_PANEL") == "native" and environ.get("RICEBOWL_DE_NESTED") == "0":
        return "xp-luna-columns"
    return None


class _PairingPrompt:
    """The dialog for a Bluetooth PIN or code; called from the pairing worker."""

    def __init__(self, page, name: str):
        self.page, self.name, self.dialog = page, name, None

    def ask(self, question) -> None:
        self.page.GLib.idle_add(self._open, question)

    def close(self) -> None:
        self.page.GLib.idle_add(self._drop)

    def _drop(self):
        dialog, self.dialog = self.dialog, None
        if dialog is not None:
            dialog.destroy()
        return False

    def _open(self, question):
        Gtk = self.page.Gtk
        self._drop()
        if self.page.closed:
            question.answer(None)
            return False
        self.dialog = dialog = self.page._dialog(title=_("Pair {}").format(self.name),
                                          transient_for=self.page.window,
                                          modal=True)
        dialog.set_default_size(380, -1)
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
        dialog.get_content_area().add(box)
        box.add(self.page._label({
            "pin": "Enter the PIN of the device. It is often on the device or in its manual.",
            "passkey": "Enter the number that the device shows.",
            "confirm": "Does the device show the same number?",
            "allow": "The device wants to pair with this computer. Allow it?",
            "show": "Type this number on the device, then press Enter there."}[question.kind]))
        entry = None
        if question.kind in ("pin", "passkey"):
            entry = Gtk.Entry(activates_default=True, max_length=16 if question.kind == "pin" else 6)
            entry.get_accessible().set_name(_("PIN or code"))
            box.add(entry)
        elif question.code:
            code = Gtk.Label(selectable=True)
            code.set_markup(f'<span size="xx-large" weight="bold">'
                            f"{self.page.GLib.markup_escape_text(question.code)}</span>")
            box.add(code)
        if question.kind != "show":
            accept = dialog.add_button(
                _("Pair" if entry is not None else "Allow" if question.kind == "allow" else "Yes"),
                Gtk.ResponseType.OK)
            dialog.set_default_response(Gtk.ResponseType.OK)
            if entry is not None:
                def check(_entry):
                    accept.set_sensitive(bluetooth_pairing.valid_answer(
                        question.kind, entry.get_text()))

                entry.connect("changed", check)
                check(entry)

        def answered(_dialog, response):
            value = None
            if response == Gtk.ResponseType.OK:
                value = entry.get_text() if entry is not None else True
            if self.dialog is dialog:
                self._drop()
            question.answer(value)

        dialog.connect("response", answered)
        dialog.show_all()
        if entry is not None:
            entry.grab_focus()
        return False


class RiceSpiceWindow(phantom_settings_view.PhantomSettingsView, ten_settings_view.Win10SettingsView, input_view.InputSettingsView, rice_switcher.RiceSwitcherView,
                      wallpaper_gallery_view.WallpaperGalleryView):
    @property
    def cards(self) -> bool:
        """Views built from cards and rows (Meridian, Windows 10), not the plain column."""
        return getattr(self, "meridian", False) or getattr(self, "win10", False)

    def __init__(self, Gtk, Gdk, GLib, *, page: str = "network",
                 luna: bool = False, meridian: bool = False, win10: bool = False,
                 phantom: bool = False):
        if sum((bool(luna), bool(meridian), bool(win10), bool(phantom))) > 1:
            raise backend.SettingsError("Choose either Luna, Meridian, Windows 10, or Phantom settings view")
        self.Gtk, self.Gdk, self.GLib = Gtk, Gdk, GLib
        self.luna = luna
        self.meridian = meridian
        self.win10 = win10
        from . import window_chrome
        self.phantom = bool(phantom) or (
            not luna and not meridian and not win10
            and (os.environ.get("RICEBOWL_DE_RECIPE") == "phantom"
                 or window_chrome.session_shows_phantom(os.environ))
        )
        self._input_tab = input_tabs.TABS[0][0]
        self._luna_sheet_tabs = {}
        page = self._input_target(page)
        if meridian:
            self.sections = meridian_settings.MERIDIAN_SECTIONS
            page = meridian_settings.resolve_page(page)
        elif win10:
            self.sections = ten_settings.WIN10_SECTIONS
            page = ten_settings.resolve_page(page)
        elif self.phantom:
            self.sections = PHANTOM_SECTIONS
        else:
            self.sections = LUNA_SECTIONS if luna else SECTIONS
        valid_pages = {section[0] for section in self.sections}
        if luna or meridian or win10:
            valid_pages.add("home")
        if page not in valid_pages:
            raise backend.SettingsError("Unknown RiceSpice settings page")
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ricespice")
        self.worker_slots = threading.BoundedSemaphore(2)
        self.generation = 0
        self.busy = False
        self.closed = False
        self.reopen_requested = False
        # (widget class name, ordinal among that class) of the page control that held keyboard
        # focus when the same page was re-rendered; restored once the new page has settled.
        self._focus_return = None
        self._ricepop_signals = None
        self._ricepop_focus_buttons = {}
        self._ricepop_rendered_digest = None
        self._ricepop_dirty = False
        self._ricepop_open_pending = False
        self._ricepop_owner_epoch = 0
        self.page = "network"
        self._selecting_nav = False
        provider = Gtk.CssProvider()
        self._css_provider = provider
        # App-scoped provider (this process only); Luna/Meridian rules scoped to each mode.
        if meridian:
            self._reload_meridian_css()
        elif win10:
            self._win10_provider = provider
            provider.load_from_data(CSS + b"\n" + ten_settings.win10_css().encode("utf-8"))
        elif self.phantom:
            provider.load_from_data(CSS + b"\n" + PHANTOM_CSS)
        else:
            provider.load_from_data(cpl.stylesheet(CSS, LUNA_CSS, luna))
        if Gdk.Screen.get_default() is not None:
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        win_title = (
            _("Control Panel") if luna
            else (_("System Settings") if meridian
                  else (_("Settings") if win10
                        else ("RICESPICE // SYSTEM SETTINGS" if self.phantom else "RiceSpice · System settings")))
        )
        GLib.set_prgname("ricebowl-settings")
        self.window = Gtk.Window(title=win_title)
        self.window.set_icon_name("ricebowl-settings")
        try:
            from . import window_anim
            window_anim.attach(self.window)
        except Exception:  # noqa: BLE001 - animation must never block settings
            pass
        self.window.set_default_size(
            960 if luna else (920 if meridian else (1000 if win10 else (1080 if self.phantom else 810))),
            660 if (luna or meridian or win10) else (760 if self.phantom else 580),
        )
        self.window.set_size_request(580 if luna else 570, 450 if luna else 400)
        self.window.get_style_context().add_class("ricespice-window")
        if luna:
            self.window.get_style_context().add_class("ricespice-luna")
        if meridian:
            self.window.get_style_context().add_class("ricespice-meridian")
        if win10:
            self.window.get_style_context().add_class("ricespice-win10")
        if self.phantom:
            self.window.get_style_context().add_class("ricespice-phantom")
            hb = Gtk.HeaderBar()
            hb.set_show_close_button(True)
            # GTK takes the window title from the bar; the artwork replaces its text.
            hb.set_title(win_title)
            hb.set_custom_title(Gtk.Label())
            hb.set_vexpand(False)
            hb.get_style_context().add_class("phantom-headerbar")
            title_area = Gtk.DrawingArea()
            title_area.set_size_request(460, 44)
            title_area.connect("draw", self._phantom_draw_headerbar)
            hb.pack_start(title_area)
            self.window.set_titlebar(hb)
        self.window.connect("destroy", self._close)
        if luna:
            self.window.connect("key-press-event", self._luna_key_press)

        root = Gtk.Box(orientation=(Gtk.Orientation.VERTICAL if (luna or self.phantom)
                                     else Gtk.Orientation.HORIZONTAL))
        self.window.add(root)
        self._phantom_cat_buttons = {}
        self._phantom_active_cat = PHANTOM_GROUPS[0][0]
        self._phantom_icon_cache = {}
        self._phantom_stamp = None
        if self.phantom:
            topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            topbar.get_style_context().add_class("phantom-topbar")
            topbar.set_app_paintable(True)
            topbar.connect("draw", self._phantom_draw_topbar)
            for cat_title, cat_keys in PHANTOM_GROUPS:
                tbtn = Gtk.ToggleButton(label=cat_title)
                tbtn.get_style_context().add_class("phantom-top-cat")
                tbtn.set_app_paintable(True)
                tbtn.connect("draw", self._phantom_draw_top_cat_button)
                tbtn.connect("clicked", lambda _b, ct=cat_title, ck=cat_keys:
                             None if self._selecting_nav else self._phantom_select_category(ct, ck))
                topbar.pack_start(tbtn, True, True, 0)
                self._phantom_cat_buttons[cat_title] = tbtn
            root.pack_start(topbar, False, False, 0)
            body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            root.pack_start(body, True, True, 0)
        self.search_entry = None
        self.breadcrumb = None
        self.nav_groups = []
        self._luna_icon_cache = {}
        self._suppress_luna_search = False
        self.luna_view = "categories"
        self.luna_flow = None
        # Bounded, view-local Explorer-style history. Routes contain only
        # allowlisted page/category IDs and local search text; no commands.
        self.luna_history: list[tuple[str, str]] = []
        self.luna_history_index = -1
        self._luna_replaying = False
        self.luna_back = None
        self.luna_forward = None
        self._luna_sheet = None
        self._luna_sheet_marks = {}
        self._luna_sheet_sections = {}
        # Generation of the view an OK press is committing for; the commit's
        # own re-render then closes the sheet instead of redrawing it.
        self._luna_close_after = None

        if luna:
            header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            header.get_style_context().add_class("luna-header")
            title = Gtk.Label(label="Choose a Control Panel task", xalign=0)
            title.get_style_context().add_class("luna-header-title")
            header.pack_start(title, False, False, 0)
            subtitle = Gtk.Label(label="Pick a task below. Changes are applied after you confirm them.", xalign=0)
            subtitle.set_line_wrap(True)  # the German sentence is longer; never clipped
            subtitle.get_style_context().add_class("luna-header-subtitle")
            header.pack_start(subtitle, False, False, 0)
            # XP shows no banner above the toolbar: "Pick a category" is the heading.
            header.set_no_show_all(True)
            root.pack_start(header, False, False, 0)

            toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            toolbar.get_style_context().add_class("luna-toolbar")
            self.luna_back = Gtk.Button(label="◀ Back")
            self.luna_back.get_accessible().set_name("Back to previous Control Panel view")
            self.luna_back.set_sensitive(False)
            self.luna_back.connect("clicked", lambda _button: self._luna_navigate(-1))
            toolbar.pack_start(self.luna_back, False, False, 0)
            self.luna_forward = Gtk.Button(label="Forward ▶")
            self.luna_forward.get_accessible().set_name("Forward to next Control Panel view")
            self.luna_forward.set_sensitive(False)
            self.luna_forward.connect("clicked", lambda _button: self._luna_navigate(1))
            toolbar.pack_start(self.luna_forward, False, False, 0)
            home = Gtk.Button(label="Home")
            home.get_accessible().set_name("Show all Control Panel settings")
            home.connect("clicked", lambda _button: self.show_home())
            toolbar.pack_start(home, False, False, 0)
            self.breadcrumb = Gtk.Label(label="All settings", xalign=0)
            self.breadcrumb.get_style_context().add_class("luna-breadcrumb")
            toolbar.pack_start(self.breadcrumb, True, True, 0)
            self.search_entry = Gtk.SearchEntry()
            self.search_entry.set_placeholder_text("Find a setting…")
            self.search_entry.set_size_request(160, -1)
            self.search_entry.set_tooltip_text("Search available Control Panel pages")
            self.search_entry.get_style_context().add_class("luna-search")
            self.search_entry.connect("changed", self._luna_search_changed)
            self.search_entry.connect("activate", self._luna_search_activate)
            toolbar.pack_end(self.search_entry, False, False, 0)
            root.pack_start(toolbar, False, False, 0)

            body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            root.pack_start(body, True, True, 0)
        elif not self.phantom:
            body = root

        navigation = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        navigation.set_size_request(210 if luna else 215, -1)
        navigation.get_style_context().add_class("ricespice-nav")
        # The navigation list scrolls in both variants: an unscrolled column of
        # every section forced the plain window taller than a 1366x768 output.
        nav_scroll = Gtk.ScrolledWindow()
        nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        if luna:
            nav_scroll.set_size_request(216, -1)
            nav_scroll.get_style_context().add_class("luna-side-scroll")
        else:
            navigation.set_vexpand(True)  # keep the dark column full height when short
        if self.phantom:
            nav_scroll.set_size_request(254, -1)
            nav_scroll.connect("draw", self._phantom_draw_sidebar)
        nav_scroll.add(navigation)
        body.pack_start(nav_scroll, False, False, 0)

        self.luna_view_switch = None
        self.luna_taskboxes = {}
        self._luna_taskbox_frames = {}
        if luna:
            box = self._luna_taskbox(navigation, cpl.TASK_PANE_TITLE)
            self.luna_view_switch = Gtk.Button(label="Switch to Classic View")
            self._luna_wrap_view_switch()
            self.luna_view_switch.get_style_context().add_class("luna-view-switch")
            self.luna_view_switch.get_accessible().set_name(
                "Switch Control Panel category or classic view")
            self.luna_view_switch.connect("clicked", self._luna_switch_view)
            box.pack_start(self.luna_view_switch, False, False, 0)
        elif meridian:
            self.search_entry = Gtk.SearchEntry()
            self.search_entry.set_placeholder_text(_("Search"))
            self.search_entry.get_style_context().add_class("meridian-search")
            self.search_entry.get_accessible().set_name("Search System Settings")
            self.search_entry.connect("changed", self._meridian_search_changed)
            self.search_entry.connect("activate", self._meridian_search_activate)
            navigation.pack_start(self.search_entry, False, False, 0)
            # macOS-style user profile card at top of sidebar; opens the profile page.
            navigation.pack_start(self._meridian_profile_card(), False, False, 0)
        elif win10:
            self._win10_build_nav_header(navigation)
        elif self.phantom:
            brand = Gtk.Label(label="★ CONFIG STAGE")
            brand.set_xalign(0)
            brand.get_style_context().add_class("ricespice-brand")
            navigation.pack_start(brand, False, False, 0)
        else:
            brand = Gtk.Label(label="RiceSpice")
            brand.set_xalign(0)
            brand.get_style_context().add_class("ricespice-brand")
            navigation.pack_start(brand, False, False, 0)

        self.nav_buttons = {}

        def add_nav(key, title, parent=navigation):
            if luna:
                button = Gtk.ToggleButton()
                label_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
                glyph = self._luna_icon(key, 18)
                label = Gtk.Label(label=title, xalign=0)
                label.set_line_wrap(True)
                # Bounded so a longer German caption wraps instead of widening
                # the task pane (it is 216 px in every language).
                label.set_max_width_chars(20)
                # The selected entry is bold, which is wider: a long German word
                # ("Internetverbindungen") must break as a last resort rather than
                # push the pane wider than on the other pages.
                from gi.repository import Pango
                label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                label_box.pack_start(glyph, False, False, 0)
                label_box.pack_start(label, True, True, 0)
                button.add(label_box)
            elif meridian:
                button = Gtk.ToggleButton()
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                icon_name, badge_cls, _sep = meridian_settings.MERIDIAN_SIDEBAR_BADGES.get(
                    key, ("emblem-system-symbolic", "meridian-badge-slate", False)
                )
                badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
                badge.get_style_context().add_class("meridian-badge")
                badge.get_style_context().add_class(badge_cls)
                img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
                badge.pack_start(img, True, True, 0)
                row_box.pack_start(badge, False, False, 0)
                lbl = Gtk.Label(label=title, xalign=0)
                row_box.pack_start(lbl, True, True, 0)
                button.add(row_box)
            elif win10:
                button = self._win10_nav_button(key, title)
            elif self.phantom:
                button = Gtk.ToggleButton(label=_(title).upper())
                button.get_child().set_xalign(0)
                button.set_app_paintable(True)
                button._phantom_key = key  # type: ignore[attr-defined]
                button.connect("draw", self._phantom_draw_nav_button)
            else:
                button = Gtk.ToggleButton(label=title)
                button.get_child().set_xalign(0)
            button.get_accessible().set_name(f"RiceSpice {title} settings")
            button.connect("clicked", lambda _button, name=key:
                           None if self._selecting_nav else self.show_page(name))
            parent.pack_start(button, False, False, 0)
            self.nav_buttons[key] = button
            if meridian and meridian_settings.MERIDIAN_SIDEBAR_BADGES.get(key, ("", "", False))[2]:
                sep = Gtk.Box()
                sep.get_style_context().add_class("meridian-nav-sep")
                parent.pack_start(sep, False, False, 0)

        if luna:
            for group_title, names in LUNA_GROUPS:
                # XP task pane: each group is a collapsible box; the
                # expander (not a bare label) is what search hides.
                taskbox = self._luna_taskbox(navigation, group_title)
                self.nav_groups.append((self._luna_taskbox_frames[group_title], names))
                for key in names:
                    title = next(item[1] for item in LUNA_SECTIONS if item[0] == key)
                    add_nav(key, title, taskbox)
        elif self.phantom:
            by_key = {key: title for key, title, _desc in self.sections}
            for _group_title, keys in PHANTOM_GROUPS:
                for key in keys:
                    if key in by_key:
                        add_nav(key, by_key[key])
            stamp = Gtk.DrawingArea()
            stamp.set_size_request(220, 112)
            stamp.connect("draw", self._phantom_draw_stage_stamp)
            navigation.pack_end(stamp, False, False, 2)
            self._phantom_stamp = stamp
        else:
            for key, title, _description in self.sections:
                if self.meridian and key in meridian_settings.SUBPAGES:
                    continue
                add_nav(key, title)

        # The status line (busy / denied / unavailable / verified readback) lives in
        # a fixed strip BELOW the scrolled page, not at the end of the scrolled
        # content: on a long page (Network) it was below the fold, so a denial of a
        # control at the top was not visible without scrolling.
        page_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.pack_start(page_column, True, True, 0)
        self.meridian_back = None
        self.meridian_title = None
        if meridian:
            self._meridian_build_toolbar(page_column, nav_scroll, navigation)
        viewport = Gtk.ScrolledWindow()
        viewport.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        if self.phantom:
            viewport.connect("draw", self._phantom_draw_starry_bg)
        page_column.pack_start(viewport, True, True, 0)
        self.status = self._label("", css="ricespice-state")
        self.status.set_no_show_all(True)
        page_column.pack_end(self.status, False, False, 0)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13)
        self.content.get_style_context().add_class("ricespice-content")
        if self.phantom:
            self.content.connect("draw", self._phantom_draw_starry_bg)
        viewport.add(self.content)
        self._meridian_narrow = False
        if meridian:
            viewport.get_style_context().add_class("meridian-scroll")
            viewport.get_child().get_style_context().add_class("meridian-scroll")
        if meridian:
            # Big Sur panes are a narrow centred column, not a stretched list.
            viewport.connect("size-allocate", self._meridian_fit_content)
            self._meridian_viewport = viewport
        if luna:
            self.window.connect("size-allocate", self._luna_size_allocate)
        if win10:
            self._win10_nav_scroll = nav_scroll
            viewport.connect("size-allocate", self._win10_fit_content)
        if page == "home" and (luna or meridian or win10):
            self.show_home()
        else:
            self.show_page(page)
        self.window.show_all()
        if meridian:
            nav_scroll.hide()
        if win10:
            self._win10_sync_nav(self.page)
        ui_catalog.translate_widget_tree(self.window, Gtk)
        if self.phantom:
            self._phantom_sync_category(self.page)
        if luna:
            self._luna_wrap_view_switch()
            self._luna_filter_sidebar("")  # show_all() revealed every task box

    def open_page(self, name: str) -> bool:
        """Re-point the open window at ``name`` (single-instance request).

        Only allowlisted page IDs of this window's own flavour are shown. The
        window is raised either way so the caller always sees the one panel.
        """
        if not self.closed:
            name = self._input_target(name)
        if getattr(self, "meridian", False):
            name = meridian_settings.resolve_page(name)
        elif getattr(self, "win10", False):
            name = ten_settings.resolve_page(name)
        elif self.phantom:
            name = PHANTOM_ALIASES.get(name, name)
        valid = {section[0] for section in self.sections} | (
            {"home"} if (self.luna or self.cards) else set())
        shown = False
        if not self.closed and name in valid:
            if name == "home":
                self.show_home()
            else:
                self.show_page(name)
            shown = True
        if not self.closed:
            self.window.present()
        return shown

    @staticmethod
    def _phantom_star(cr, cx: float, cy: float, r_out: float, r_in: float, angle: float = -0.32) -> None:
        import math
        cr.new_path()
        for i in range(10):
            r = r_out if i % 2 == 0 else r_in
            a = angle + i * math.pi / 5.0
            px = cx + r * math.cos(a)
            py = cy + r * math.sin(a)
            if i == 0:
                cr.move_to(px, py)
            else:
                cr.line_to(px, py)
        cr.close_path()

    def _phantom_draw_sidebar(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 2 or h <= 2:
            return False
        import cairo
        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgb(0.0, 0.36, 0.02, 0.04)
        grad.add_color_stop_rgb(0.55, 0.14, 0.01, 0.02)
        grad.add_color_stop_rgb(1.0, 0.04, 0.04, 0.05)
        cr.set_source(grad)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        # Subtle halftone dots along left crimson gradient.
        cr.set_source_rgba(0.02, 0.02, 0.03, 0.42)
        step = 14.0
        y = 7.0
        row = 0
        while y < h:
            x = 7.0 + (step / 2.0 if row % 2 else 0.0)
            while x < w - 16.0:
                cr.arc(x, y, 2.0, 0, 6.283185)
                cr.fill()
                x += step
            y += step
            row += 1
        # Thick white jagged/angled vertical polygonal divider on right edge (Mockup #4).
        jagged = [
            (w - 10.0, 0.0),
            (w - 3.0, h * 0.16),
            (w - 14.0, h * 0.33),
            (w - 4.0, h * 0.50),
            (w - 15.0, h * 0.68),
            (w - 5.0, h * 0.84),
            (w - 11.0, h),
        ]
        # Dark right backing wedge so the right starry pane cuts cleanly under the jagged edge.
        cr.new_path()
        cr.move_to(w, 0.0)
        for px, py in jagged:
            cr.line_to(px, py)
        cr.line_to(w, h)
        cr.close_path()
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.fill()
        # Crisp thick crimson + white jagged line.
        cr.set_line_width(9.0)
        cr.set_source_rgb(0.85, 0.02, 0.09)
        for idx, (px, py) in enumerate(jagged):
            if idx == 0:
                cr.move_to(px - 2.0, py)
            else:
                cr.line_to(px - 2.0, py)
        cr.stroke()
        cr.set_line_width(4.5)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        for idx, (px, py) in enumerate(jagged):
            if idx == 0:
                cr.move_to(px, py)
            else:
                cr.line_to(px, py)
        cr.stroke()
        return False

    def _phantom_icon_surface(self, page_key: str):
        name = PHANTOM_PAGE_ICONS.get(page_key, "app_settings.png")
        if name in self._phantom_icon_cache:
            return self._phantom_icon_cache[name]
        import cairo
        surf = None
        for base in ("/usr/lib/ricebowl-wayland/assets/icons/phantom",
                     str(Path(__file__).resolve().parents[2] / "assets" / "icons" / "phantom")):
            p = Path(base) / name
            if p.is_file():
                try:
                    surf = cairo.ImageSurface.create_from_png(str(p))
                except Exception:
                    surf = None
                break
        self._phantom_icon_cache[name] = surf
        return surf

    def _phantom_draw_headerbar(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 2 or h <= 2:
            return False
        # Full obsidian backdrop.
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        # Dramatic diagonal crimson slash sweeping across left half.
        cr.new_path()
        cr.move_to(0, 0)
        cr.line_to(290, 0)
        cr.line_to(245, h)
        cr.line_to(0, h)
        cr.close_path()
        cr.set_source_rgb(0.85, 0.02, 0.09)
        cr.fill()
        # Angled white speed slash.
        cr.new_path()
        cr.move_to(278, 0)
        cr.line_to(294, 0)
        cr.line_to(249, h)
        cr.line_to(233, h)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill()
        # Flaming star badge on far left.
        self._phantom_star(cr, 28.0, h * 0.5, 16.0, 6.5, -0.35)
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.fill_preserve()
        cr.set_line_width(2.0)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.stroke()
        self._phantom_star(cr, 28.0, h * 0.5, 8.0, 3.2, -0.35)
        cr.set_source_rgb(1.0, 0.85, 0.25)
        cr.fill()
        # Ransom-note Cutout Title: [R] ICE [S] PICE // SYSTEM CONFIG
        cr.select_font_face("Anton", 0, 0)
        # Tilted white-bordered black box for 'R'
        cr.save()
        cr.translate(58.0, h * 0.5)
        cr.rotate(-0.10)
        cr.rectangle(-12, -15, 24, 30)
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.fill_preserve()
        cr.set_line_width(2.2)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.stroke()
        cr.set_font_size(22)
        cr.move_to(-6.5, 8)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.show_text("R")
        cr.restore()
        # ICE
        cr.set_font_size(24)
        cr.move_to(75, h * 0.5 + 9)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.show_text("ICE")
        # Tilted crimson box for 'S'
        cr.save()
        cr.translate(122.0, h * 0.5)
        cr.rotate(0.08)
        cr.rectangle(-12, -15, 24, 30)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill_preserve()
        cr.set_line_width(2.2)
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.stroke()
        cr.set_font_size(22)
        cr.move_to(-6.0, 8)
        cr.set_source_rgb(0.85, 0.02, 0.09)
        cr.show_text("S")
        cr.restore()
        # PICE
        cr.set_font_size(24)
        cr.move_to(139, h * 0.5 + 9)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.show_text("PICE")
        # // SYSTEM CONFIG
        cr.set_font_size(14)
        cr.move_to(306, h * 0.5 + 6)
        cr.set_source_rgb(0.85, 0.85, 0.9)
        cr.show_text("//  SYSTEM CONFIG")
        return False

    def _phantom_draw_topbar(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 2 or h <= 2:
            return False
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        # Subtle repeating diagonal charcoal stripes across the top category strip.
        cr.set_source_rgba(0.16, 0.16, 0.20, 0.5)
        sx = -40.0
        while sx < w + 60.0:
            cr.new_path()
            cr.move_to(sx + 18, 0)
            cr.line_to(sx + 32, 0)
            cr.line_to(sx + 14, h)
            cr.line_to(sx, h)
            cr.close_path()
            cr.fill()
            sx += 64.0
        # Bottom white + crimson comic rail.
        cr.set_source_rgb(0.85, 0.02, 0.09)
        cr.rectangle(0, h - 5, w, 5)
        cr.fill()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, h - 2, w, 2)
        cr.fill()
        return False

    def _phantom_draw_top_cat_button(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 8 or h <= 8:
            return False
        active = bool(widget.get_active())
        hovered = bool(widget.get_state_flags() & self.Gtk.StateFlags.PRELIGHT)
        skew = 16.0
        # Offset hard crimson/black shadow.
        cr.new_path()
        cr.move_to(skew + 5, 6)
        cr.line_to(w - 1, 3)
        cr.line_to(w - skew - 1, h - 1)
        cr.line_to(5, h + 2)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0) if active else cr.set_source_rgb(0.85, 0.02, 0.09)
        cr.fill()
        # Slightly tilted skewed parallelogram body.
        cr.new_path()
        cr.move_to(skew, 4)
        cr.line_to(w - 5, 1)
        cr.line_to(w - skew - 5, h - 3)
        cr.line_to(0, h)
        cr.close_path()
        if active:
            cr.set_source_rgb(0.85, 0.02, 0.09)
        elif hovered:
            cr.set_source_rgb(0.28, 0.04, 0.07)
        else:
            cr.set_source_rgb(0.08, 0.08, 0.11)
        cr.fill_preserve()
        cr.set_line_width(3.0 if active else 2.0)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.stroke()
        if active:
            self._phantom_star(cr, 26.0, h * 0.5, 10.0, 4.0, -0.35)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_line_width(1.5)
            cr.set_source_rgb(0.04, 0.04, 0.05)
            cr.stroke()
        return False

    def _phantom_select_category(self, cat_title: str, cat_keys: tuple[str, ...]) -> None:
        self._phantom_active_cat = cat_title
        target = self.page if self.page in cat_keys else cat_keys[0]
        self.show_page(target)

    def _phantom_sync_category(self, page_key: str) -> None:
        active_group = PHANTOM_GROUPS[0]
        for grp in PHANTOM_GROUPS:
            if page_key in grp[1]:
                active_group = grp
                break
        self._phantom_active_cat = active_group[0]
        prev = self._selecting_nav
        self._selecting_nav = True
        try:
            for ct, tbtn in self._phantom_cat_buttons.items():
                want = ct == active_group[0]
                if tbtn.get_active() != want:
                    tbtn.set_active(want)
                tbtn.queue_draw()
            allowed = set(active_group[1])
            for key, btn in self.nav_buttons.items():
                btn.set_visible(key in allowed)
                btn.queue_draw()
        finally:
            self._selecting_nav = prev
        if self._phantom_stamp is not None:
            self._phantom_stamp.queue_draw()

    def _phantom_draw_stage_stamp(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 10 or h <= 10:
            return False
        # Giant tilted dark crimson star watermark at bottom of sidebar.
        self._phantom_star(cr, w * 0.45, h * 0.56, 62.0, 25.0, -0.45)
        cr.set_source_rgba(0.85, 0.02, 0.09, 0.25)
        cr.fill_preserve()
        cr.set_line_width(2.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.stroke()
        # Tilted stage label badge.
        cr.save()
        cr.translate(w * 0.46, h * 0.56)
        cr.rotate(-0.14)
        cr.rectangle(-76, -18, 152, 36)
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.fill_preserve()
        cr.set_line_width(2.0)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.stroke()
        cr.select_font_face("Anton", 0, 0)
        cr.set_font_size(18)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        label = getattr(self, "_phantom_active_cat", "01 // LOOK")
        ext = cr.text_extents(label)
        cr.move_to(-ext.width / 2.0, 7)
        cr.show_text(label)
        cr.restore()
        return False

    def _phantom_make_page_banner(self, title: str, description: str):
        area = self.Gtk.DrawingArea()
        area.set_size_request(-1, 84)
        area.get_style_context().add_class("phantom-banner")
        up = title.upper()
        sub = description.upper()

        def draw(widget, cr):
            alloc = widget.get_allocation()
            w, h = float(alloc.width), float(alloc.height)
            if w < 60 or h < 20:
                return False
            # Offset crimson slash backing polygon.
            cr.new_path()
            cr.move_to(12, 6)
            cr.line_to(w - 16, 2)
            cr.line_to(w - 38, h - 6)
            cr.line_to(2, h - 1)
            cr.close_path()
            cr.set_source_rgb(0.85, 0.02, 0.09)
            cr.fill()
            # Main black comic banner with crisp white outer stroke.
            cr.new_path()
            cr.move_to(22, 10)
            cr.line_to(w - 26, 6)
            cr.line_to(w - 46, h - 10)
            cr.line_to(12, h - 6)
            cr.close_path()
            cr.set_source_rgb(0.04, 0.04, 0.05)
            cr.fill_preserve()
            cr.set_line_width(3.0)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.stroke()
            # Ransom-Note Cutout first letter box.
            first = up[:1]
            rest = up[1:]
            cr.save()
            cr.translate(46.0, h * 0.44)
            cr.rotate(-0.11)
            cr.rectangle(-18, -22, 36, 44)
            cr.set_source_rgb(0.85, 0.02, 0.09)
            cr.fill_preserve()
            cr.set_line_width(2.5)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.stroke()
            cr.select_font_face("Anton", 0, 0)
            cr.set_font_size(32)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            ext = cr.text_extents(first)
            cr.move_to(-ext.width / 2.0 - ext.x_bearing, 12)
            cr.show_text(first)
            cr.restore()
            # Rest of title in giant Anton with thick black outline.
            cr.select_font_face("Anton", 0, 0)
            cr.set_font_size(30)
            cr.move_to(68, h * 0.44 + 11)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.show_text(rest)
            # Subtitle line.
            cr.set_font_size(12)
            cr.move_to(74, h - 18)
            cr.set_source_rgb(0.84, 0.84, 0.90)
            cr.show_text(f"//  {sub}")
            # Right starburst badge.
            self._phantom_star(cr, w - 76.0, h * 0.48, 22.0, 8.8, -0.3)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_line_width(2.0)
            cr.set_source_rgb(0.04, 0.04, 0.05)
            cr.stroke()
            self._phantom_star(cr, w - 76.0, h * 0.48, 12.0, 4.8, -0.3)
            cr.set_source_rgb(0.85, 0.02, 0.09)
            cr.fill()
            return False

        area.connect("draw", draw)
        return area

    def _phantom_draw_nav_button(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 8 or h <= 8:
            return False
        active = bool(widget.get_active())
        hovered = bool(widget.get_state_flags() & self.Gtk.StateFlags.PRELIGHT)
        skew = 12.0
        # Offset hard black shadow.
        cr.new_path()
        cr.move_to(skew + 4.0, 6.0)
        cr.line_to(w - 2.0, 3.0)
        cr.line_to(w - skew - 2.0, h - 1.0)
        cr.line_to(4.0, h + 1.0)
        cr.close_path()
        cr.set_source_rgb(0.02, 0.02, 0.03)
        cr.fill()
        # Skewed, slightly upward-tilted pill body.
        cr.new_path()
        cr.move_to(skew, 3.0)
        cr.line_to(w - 6.0, 0.5)
        cr.line_to(w - skew - 6.0, h - 4.0)
        cr.line_to(1.0, h - 1.5)
        cr.close_path()
        if active:
            cr.set_source_rgb(0.85, 0.02, 0.09)
        elif hovered:
            cr.set_source_rgb(0.28, 0.04, 0.07)
        else:
            cr.set_source_rgb(0.07, 0.07, 0.09)
        cr.fill_preserve()
        cr.set_line_width(2.8 if (active or hovered) else 1.8)
        cr.set_source_rgb(1.0, 1.0, 1.0) if (active or hovered) else cr.set_source_rgb(0.55, 0.55, 0.62)
        cr.stroke()
        # Real Phantom 48-icon pack PNG on the left of every nav button!
        pkey = getattr(widget, "_phantom_key", "")
        surf = self._phantom_icon_surface(pkey)
        if surf is not None:
            iw = float(surf.get_width())
            ih = float(surf.get_height())
            if iw > 0 and ih > 0:
                target = 26.0
                scale = target / max(iw, ih)
                cr.save()
                cr.translate(15.0, (h - target) * 0.5 - 1.0)
                cr.scale(scale, scale)
                cr.set_source_surface(surf, 0, 0)
                cr.paint()
                cr.restore()
        # Active pill: protruding white & crimson 5-point star across the jagged divider!
        if active:
            self._phantom_star(cr, w - 12.0, h * 0.46, 13.5, 5.4, -0.35)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_line_width(1.8)
            cr.set_source_rgb(0.04, 0.04, 0.05)
            cr.stroke()
            self._phantom_star(cr, w - 12.0, h * 0.46, 7.5, 3.0, -0.35)
            cr.set_source_rgb(0.85, 0.02, 0.09)
            cr.fill()
        return False

    def _phantom_draw_starry_bg(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 2 or h <= 2:
            return False
        # Deep obsidian right-pane backdrop (Mockup #4).
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        # Faint halftone crimson diagonal shading in the bottom-right corner.
        cr.set_source_rgba(0.55, 0.02, 0.06, 0.16)
        cr.new_path()
        cr.move_to(w * 0.55, h)
        cr.line_to(w, h * 0.25)
        cr.line_to(w, h)
        cr.close_path()
        cr.fill()
        # Subtle repeating dark-grey 5-point stars across the right pane.
        sp = 74.0
        row = 0
        y = 32.0
        while y < h + 40.0:
            x = 34.0 + (sp * 0.5 if row % 2 else 0.0)
            col = 0
            while x < w + 40.0:
                ang = -0.38 + ((row + col) % 3) * 0.18
                r_out = 21.0 if (row + col) % 2 == 0 else 15.0
                self._phantom_star(cr, x, y, r_out, r_out * 0.4, ang)
                cr.set_source_rgba(0.14, 0.14, 0.17, 0.55)
                cr.fill()
                self._phantom_star(cr, x, y, r_out * 0.52, r_out * 0.21, ang)
                cr.set_source_rgba(0.04, 0.04, 0.05, 0.85)
                cr.fill()
                x += sp
                col += 1
            y += sp * 0.88
            row += 1
        return False

    def _close(self, _window):
        self.closed = True
        self.generation += 1
        self._stop_ricepop_signals()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.Gtk.main_quit()

    def _stop_ricepop_signals(self):
        signals, self._ricepop_signals = self._ricepop_signals, None
        # Never retain stale buttons or their private notification metadata
        # when leaving the inbox/window.
        self._ricepop_focus_buttons = {}
        self._ricepop_rendered_digest = None
        self._ricepop_dirty = False
        self._ricepop_open_pending = False
        if signals is not None:
            signals.close()

    def _start_ricepop_signals(self):
        """Subscribe only once after explicit, owner-verified inbox disclosure."""
        if self._ricepop_signals is not None or self.closed or self.page != "notifications":
            return
        try:
            from gi.repository import Gio
            from .notification_watch import InboxSignals
            self._ricepop_signals = InboxSignals(Gio, self._ricepop_changed)
        except Exception:
            # The manual refresh button remains functional on older/foreign
            # environments; no hidden notification content enters this error.
            self._state(ricepop_i18n.text("live_unavailable"))

    def _ricepop_changed(self, reason: str):
        if self.closed or self.page != "notifications" or self._ricepop_signals is None:
            return
        if reason == "owner":
            # A completed backend read may already be queued on the GTK loop.
            # Invalidate its callback before clearing this owner's private rows.
            self._ricepop_owner_epoch += 1
            # Discard the disconnected owner's private rows while retaining an
            # explicit manual Refresh button if the new owner fails validation.
            self._render_notification_inbox({
                "active": [], "history": [], "truncated": False, "owner_pid": None,
                "unavailable": True,
            })
            self._state(ricepop_i18n.text("owner_changed"))
        self._ricepop_dirty = True
        self._ricepop_try_refresh()

    def _open_ricepop_inbox(self):
        """Do not lose an explicit click while another settings read is busy.

        A queued open is private, one-shot and view-local; unlike a D-Bus
        notification event it is permitted even before live subscriptions
        exist. Leaving this page or closing the window cancels it.
        """
        if self.closed or self.page != "notifications":
            return
        if self.busy:
            self._ricepop_open_pending = True
            self._state(ricepop_i18n.text("queued"))
            return
        self._ricepop_open_pending = False
        self._request_ricepop_inbox()

    def _request_ricepop_inbox(self):
        """Render only a verified snapshot for the *current* notification owner.

        Mako can restart after inspect_owned() returns but before GTK applies
        that worker's result. The NameOwnerChanged signal invalidates the old
        epoch, so an outdated response cannot resurrect previously cleared
        private messages or stale action buttons. Do not cancel/retry a
        running D-Bus action; coalesced events schedule a fresh guarded read.
        """
        owner_epoch = self._ricepop_owner_epoch

        def present(snapshot):
            if owner_epoch == self._ricepop_owner_epoch:
                self._render_notification_inbox(snapshot)

        self._background(notifications.inspect_owned, present)

    def _ricepop_try_refresh(self):
        if (not self._ricepop_dirty or self.busy or self.closed
                or self.page != "notifications" or self._ricepop_signals is None):
            return
        self._ricepop_dirty = False
        self._request_ricepop_inbox()
        # No worker slot or a closing executor can reject the attempt. Keep
        # the dirty bit for a later event rather than assuming a fresh view.
        if not self.busy:
            self._ricepop_dirty = True

    def _label(self, message: str, *, css: str = ""):
        label = self.Gtk.Label(label=_(message))
        label.set_xalign(0)
        label.set_line_wrap(True)
        label.set_selectable(True)
        if css:
            label.get_style_context().add_class(css)
        return label

    def _text(self, message: str, *, css: str = "", sheet: str = ""):
        """``sheet`` = "above": keep this text above the tabs of a Luna property sheet."""
        if self.luna and css == "ricespice-section":
            divider = self.Gtk.Separator(orientation=self.Gtk.Orientation.HORIZONTAL)
            divider.get_style_context().add_class("luna-divider")
            self.content.pack_start(divider, False, False, 0)
        label = self._label(message, css=css)
        if css == "ricespice-section" and self._luna_sheet is not None:
            self._luna_sheet_sections[label] = message
        self.content.pack_start(label, False, False, 0)
        if sheet and self._luna_sheet is not None:
            self._luna_sheet_marks[label] = sheet

    def _button(self, label: str, callback: Callable[[], None], *, primary: bool = False,
                parent=None, sheet: str = ""):
        """``sheet`` = "above"/"footer": place on a Luna property sheet outside the tabs."""
        label = _(label)
        button = self.Gtk.Button(label=label)
        button.get_accessible().set_name(label)
        if primary:
            button.get_style_context().add_class("ricespice-action")
        button.connect("clicked", lambda _button: callback())
        if self.luna and parent is None:
            # XP Control Panel commands are compact actions, not full-width bars.
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL)
            row.get_style_context().add_class("luna-button-row")
            row.pack_start(button, False, False, 0)
            self.content.pack_start(row, False, False, 0)
            if sheet and self._luna_sheet is not None:
                self._luna_sheet_marks[row] = sheet
        else:
            target = parent or self.content
            if (self.cards and isinstance(target, self.Gtk.Box)
                    and target.get_orientation() == self.Gtk.Orientation.VERTICAL):
                button.set_halign(self.Gtk.Align.START)
            target.pack_start(button, False, False, 0)
        return button

    def _state(self, message: str):
        self.status.set_text(_(message))
        self.status.set_visible(bool(message))

    def _show_content(self):
        """Finish a dynamic view with a real GTK relayout.

        On a native Wayland GtkViewport the parent may already have a valid
        allocation while newly inserted children still have GTK's sentinel
        (-1, -1, 1, 1) allocation. Explicitly invalidate the viewport after
        adding children, rather than painting a blank but mapped page.
        """
        self._luna_sheet_regroup()
        if self.luna:
            for child in self.content.get_children():
                self._luna_fit_control(child)
        if self.cards:
            # A bare action button in a narrow pane keeps its natural width (Big Sur), it is
            # not stretched into a full-width bar.
            self._meridian_regroup()
            self._meridian_natural_buttons(self.content)
        if self.phantom:
            self._phantom_layout()
        self.content.show_all()
        # P1-1: one translation pass over everything the view shows.
        ui_catalog.translate_widget_tree(self.window, self.Gtk)
        if self.luna:
            self._luna_apply_mnemonics()
            self._luna_wrap_view_switch()
            self._luna_wrap_sheet_commit()
        self.content.queue_resize()
        parent = self.content.get_parent()
        if parent is not None:
            parent.queue_resize()
        self.window.queue_resize()
        if self._focus_return is not None:
            self._restore_focus()

    def _profile_galleries_widget(self, env) -> object:
        """The user's own profile-picture folders: add or forget a folder and
        pick any picture in it. Folders are scanned on a worker thread."""
        from . import profile_galleries, profile_picture
        from gi.repository import GdkPixbuf

        box = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=6)
        title = self.Gtk.Label(label=_("Your picture folders"))
        title.set_xalign(0)
        box.pack_start(title, False, False, 0)
        folders = profile_galleries.folders()
        grids = {}
        for folder in folders:
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
            name = self.Gtk.Label(label=os.path.basename(folder.rstrip("/")) or folder)
            name.set_tooltip_text(folder)
            name.set_xalign(0)
            forget = self.Gtk.Button(label=_("Remove gallery"))
            forget.set_tooltip_text(_("The pictures stay in their folder."))
            forget.connect("clicked", lambda _b, f=folder: (profile_galleries.remove(f),
                                                            self.show_page("users")))
            row.pack_start(name, True, True, 0)
            row.pack_start(forget, False, False, 0)
            box.pack_start(row, False, False, 0)
            grid = self.Gtk.FlowBox()
            grid.set_selection_mode(self.Gtk.SelectionMode.NONE)
            grid.set_max_children_per_line(8)
            box.pack_start(grid, False, False, 0)
            grids[folder] = grid

        def filled(galleries):
            for gallery in galleries:
                grid = grids.get(gallery.folder)
                if grid is None:
                    continue
                if not gallery.reachable:
                    grid.add(self.Gtk.Label(label=_("Folder not reachable")))
                for path in gallery.pictures:
                    thumb = self.Gtk.Image()
                    try:
                        thumb.set_from_pixbuf(
                            GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 48, 48, True))
                    except Exception:  # noqa: BLE001 - an unreadable picture shows an icon
                        thumb.set_from_icon_name("image-x-generic", self.Gtk.IconSize.DND)
                    button = self.Gtk.Button()
                    button.set_image(thumb)
                    button.set_tooltip_text(os.path.basename(path))
                    button.get_accessible().set_name(os.path.basename(path))
                    button.connect("clicked", lambda _b, chosen=path: self._background(
                        lambda: profile_picture.set_picture(env, chosen),
                        lambda _t: self.show_page("users")))
                    grid.add(button)
                grid.show_all()

        if folders:
            self._background(lambda: [profile_galleries.scan(f) for f in folders], filled)

        def add_folder(_b):
            dialog = self.Gtk.FileChooserDialog(
                title=_("Choose a folder with pictures"), transient_for=self.window,
                action=self.Gtk.FileChooserAction.SELECT_FOLDER)
            dialog.add_buttons(_("Cancel"), self.Gtk.ResponseType.CANCEL,
                               _("Add"), self.Gtk.ResponseType.OK)
            chosen = dialog.get_filename() if dialog.run() == self.Gtk.ResponseType.OK else None
            dialog.destroy()
            if chosen:
                try:
                    profile_galleries.add(chosen)
                except ValueError as error:
                    self._state(_(str(error)))
                    return
                self.show_page("users")

        add = self.Gtk.Button(label=_("Add picture folder…"))
        add.connect("clicked", add_folder)
        box.pack_start(add, False, False, 0)
        return box

    def _dialog(self, **properties):
        """A dialog in the look of the current settings view."""
        dialog = self.Gtk.Dialog(**properties)
        if self.phantom:
            dialog.get_style_context().add_class("phantom-dialog")
        return dialog

    def _background(self, work: Callable[[], object], done: Callable[[object], None]):
        if self.closed:
            return
        if self.busy:
            # Never silently drop a deliberate Network/Audio/BlueZ/Power
            # action while a previous service request is in flight.
            # Automatically replaying a state-changing click would be unsafe:
            # the service state may have changed before that worker finishes.
            # RicePop's dedicated one-shot inbox-open queue is unaffected.
            self._state("System request in progress; retry this action when it finishes.")
            return
        if not self.worker_slots.acquire(blocking=False):
            self._state("Another system request is still finishing…")
            return
        self.busy = True
        serial = self.generation
        self._state(WORKING_TEXT)
        try:
            future = self.executor.submit(work)
        except RuntimeError:
            # A closing window can race a control click. Never leave the
            # bounded worker slot or busy indicator permanently latched.
            self.worker_slots.release()
            self.busy = False
            if not self.closed:
                self._state("System request unavailable: settings window is closing")
            return

        def complete(finished):
            self.worker_slots.release()
            def on_ui():
                if self.closed or serial != self.generation:
                    return False
                self.busy = False
                try:
                    done(finished.result())
                except Exception as exc:
                    self._luna_close_after = None  # a failed OK keeps the sheet open
                    self._state(denial_or_error_text(exc))
                # A read whose page states its own outcome in the body (for example
                # "Wi-Fi radio/scan unavailable") must not keep claiming that the
                # request is still running.
                if not self.busy and self.status.get_text() == _(WORKING_TEXT):
                    self._state("")
                if self._ricepop_open_pending:
                    self._open_ricepop_inbox()
                if self._ricepop_dirty:
                    self._ricepop_try_refresh()
                return False

            self.GLib.idle_add(on_ui)

        future.add_done_callback(complete)

    def _page_controls(self):
        """The focusable controls of the current page, in tree (Tab) order."""
        Gtk = self.Gtk
        kinds = (Gtk.Button, Gtk.Entry, Gtk.ComboBox, Gtk.Scale, Gtk.Switch)
        found = []

        def visit(widget):
            if isinstance(widget, kinds):
                found.append(widget)
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    visit(child)
        visit(self.content)
        return found

    def _remember_focus(self, same_view: bool):
        """Note which control of the page holds keyboard focus before the page is rebuilt.

        A write re-renders its page from the provider's state and destroys every widget,
        including the focused control; GTK then leaves the window with no focus and a keyboard
        user is sent back to the start of the window after every action (found by the real
        keyboard pass in scripts/sg2_settings_gui_driver.py). Navigating to another page is
        not a re-render: the focus is then in the sidebar or the user's choice.
        """
        self._focus_return = None
        if not same_view:
            return
        focus = self.window.get_focus()
        if focus is None or not focus.is_ancestor(self.content):
            return
        controls = self._page_controls()
        kind = type(focus)
        same = [widget for widget in controls if type(widget) is kind]
        if focus in same and focus in controls:
            self._focus_return = (kind, same.index(focus), controls.index(focus))

    def _restore_focus(self):
        """Give the rebuilt page's control at the same position the focus back, unless the
        user already moved it (focus anywhere, the sidebar included, is respected)."""
        if self._focus_return is None or self.busy:
            return                            # nothing to do, or the provider read has not settled
        (kind, ordinal, overall), self._focus_return = self._focus_return, None
        focus = self.window.get_focus()
        if focus is not None and focus is not self.window:
            return
        controls = self._page_controls()
        same = [widget for widget in controls if type(widget) is kind]
        # Same kind of control at the same position (the label may have changed: Disable ->
        # Enable). If it is gone or no longer usable (Save after a save), the nearest usable
        # control, looking backwards first: that is where the keyboard user was.
        candidates = [same[min(ordinal, len(same) - 1)]] if same else []
        candidates += controls[min(overall, len(controls) - 1)::-1] + controls[overall + 1:]
        target = next((widget for widget in candidates
                       if widget.get_sensitive() and widget.get_visible()), None)
        if target is not None:
            target.grab_focus()
            # The page was just rebuilt, so its scroll position is back at the top and the new
            # widgets have no allocation yet: GTK's own scroll-to-focus has nothing to measure.
            # Once the layout is done, bring the control into view (a control near the foot of a
            # long page, such as the Do Not Disturb switch, would otherwise be focused off screen).
            self.GLib.idle_add(self._reveal, target)

    def _reveal(self, widget):
        Gtk = self.Gtk
        if self.closed or not widget.get_mapped():
            return False
        scrolled = widget.get_ancestor(Gtk.ScrolledWindow)
        if scrolled is not None and scrolled.get_child() is not None:
            coords = widget.translate_coordinates(scrolled.get_child(), 0, 0)
            if coords is not None:
                scrolled.get_vadjustment().clamp_page(coords[1], coords[1] + widget.get_allocated_height())
        return False

    def _begin_view(self, name: str):
        """Cancel stale results and switch views without changing any system state."""
        self._remember_focus(name == self.page)
        self.generation += 1
        self.busy = False
        self._stop_ricepop_signals()
        # Release references to private inbox widget/text data on navigation.
        # The content children are destroyed below; do not retain old labels.
        self._ricepop_inbox_widgets = ()
        self.page = name
        self.luna_flow = None
        self._luna_sheet = None
        self._luna_sheet_marks = {}
        self._luna_sheet_sections = {}
        self._selecting_nav = True
        try:
            for key, button in self.nav_buttons.items():
                if button.get_active() != (key == name):
                    button.set_active(key == name)
        finally:
            self._selecting_nav = False
        for widget in tuple(self.content.get_children()):
            widget.destroy()
        if getattr(self, "meridian", False):
            self._meridian_narrow = name != "home"
            self._meridian_fit_content(self._meridian_viewport, None)
        self._state("")
        if self.breadcrumb is not None:
            title = next((text for key, text, _desc in LUNA_SECTIONS if key == name),
                         "Search results" if name == "search" else "All settings")
            self.breadcrumb.set_text(title)

    def _luna_clear_search(self):
        if self.search_entry is None or not self.search_entry.get_text():
            return
        self._suppress_luna_search = True
        try:
            self.search_entry.set_text("")
        finally:
            self._suppress_luna_search = False
        self._luna_filter_sidebar("")

    def _luna_filter_sidebar(self, query: str):
        if not query:
            # XP's task pane is short: without a search it shows the group of the
            # open page (none on the category view) and "See Also", not every page.
            focus = getattr(self, "_luna_focus_page", None)
            see_also = LUNA_GROUPS[-1][1]
            for button in self.nav_buttons.values():
                button.set_visible(True)
            for heading, keys in self.nav_groups:
                heading.set_visible(keys == see_also or focus in keys)
            return
        visible = set(luna_search_matches(query))
        for key, button in self.nav_buttons.items():
            button.set_visible(key in visible)
        for heading, keys in self.nav_groups:
            heading.set_visible(any(key in visible for key in keys))

    def _luna_search_changed(self, entry):
        if self._suppress_luna_search:
            return
        query = entry.get_text().strip()
        self._luna_filter_sidebar(query)
        if query:
            self.show_search_results(query)
        else:
            self.show_home()

    def _luna_search_activate(self, _entry):
        """Enter opens only the first real matching page; never runs an action."""
        if not self.luna or self.search_entry is None:
            return
        query = self.search_entry.get_text().strip()
        if not query:
            return
        matches = luna_search_matches(query)
        self._input_tab_from_search(query)
        if matches:
            self.show_page(matches[0])

    def _luna_key_press(self, _window, event):
        """Control Panel keyboard navigation without a global keyboard grab."""
        if not self.luna or self.search_entry is None:
            return False
        control = event.state & self.Gdk.ModifierType.CONTROL_MASK
        if control and event.keyval in (self.Gdk.KEY_f, self.Gdk.KEY_F):
            self.search_entry.grab_focus()
            self.search_entry.select_region(0, -1)
            return True
        if control and event.keyval in (self.Gdk.KEY_1, self.Gdk.KEY_2):
            self.luna_view = ("categories" if event.keyval == self.Gdk.KEY_1
                              else "classic")
            self.show_home()
            return True
        if event.state & self.Gdk.ModifierType.MOD1_MASK:
            if event.keyval == self.Gdk.KEY_Left:
                self._luna_navigate(-1)
                return True
            if event.keyval == self.Gdk.KEY_Right:
                self._luna_navigate(1)
                return True
        if event.keyval == self.Gdk.KEY_Escape and self.search_entry.get_text():
            self.show_home()
            self.search_entry.grab_focus()
            return True
        if (event.keyval == self.Gdk.KEY_Escape and self._luna_sheet is not None
                and not event.state & (self.Gdk.ModifierType.CONTROL_MASK
                                       | self.Gdk.ModifierType.MOD1_MASK)):
            self._luna_close_sheet()  # Esc = Cancel on a property sheet
            return True
        return False

    def _luna_record_route(self, kind: str, detail: str = "") -> None:
        if not self.luna or self._luna_replaying:
            return
        route = (kind, detail)
        if self.luna_history and self.luna_history[self.luna_history_index] == route:
            return
        # Typing a search query updates the current history entry rather than
        # adding one entry per keystroke; Back returns to the previous screen.
        if (kind == "search" and self.luna_history_index >= 0
                and self.luna_history[self.luna_history_index][0] == "search"):
            self.luna_history[self.luna_history_index] = route
        else:
            del self.luna_history[self.luna_history_index + 1:]
            self.luna_history.append(route)
            if len(self.luna_history) > 32:
                del self.luna_history[0]
            self.luna_history_index = len(self.luna_history) - 1
        self._luna_update_history_buttons()

    def _luna_update_history_buttons(self):
        if self.luna_back is not None:
            self.luna_back.set_sensitive(self.luna_history_index > 0)
        if self.luna_forward is not None:
            self.luna_forward.set_sensitive(
                self.luna_history_index + 1 < len(self.luna_history))

    def _luna_navigate(self, delta: int) -> None:
        """Replay exactly a validated local view without applying settings."""
        destination = self.luna_history_index + delta
        if not self.luna or destination < 0 or destination >= len(self.luna_history):
            return
        kind, detail = self.luna_history[destination]
        self._luna_replaying = True
        try:
            if kind == "home":
                self.luna_view = detail
                self.show_home()
            elif kind == "category":
                self.show_category(detail)
            elif kind == "search":
                self._suppress_luna_search = True
                try:
                    self.search_entry.set_text(detail)
                finally:
                    self._suppress_luna_search = False
                self._luna_filter_sidebar(detail)
                self.show_search_results(detail)
            elif kind in self.nav_buttons:
                self.show_page(kind)
            else:
                return
            self.luna_history_index = destination
        finally:
            self._luna_replaying = False
            self._luna_update_history_buttons()

    def _luna_wrap_view_switch(self) -> None:
        """Wrap the view-switch caption so the task pane has one width in every language.

        ``Gtk.Button.set_label`` (also used by the German translation pass)
        rebuilds the child label, so this runs after each of those.
        """
        label = self.luna_view_switch.get_child() if self.luna_view_switch else None
        if isinstance(label, self.Gtk.Label):
            label.set_line_wrap(True)
            label.set_max_width_chars(18)
            label.set_xalign(0)

    def _luna_apply_mnemonics(self) -> None:
        """Alt+letter for the property sheet's buttons and tabs (after translation).

        The letters are planned together (``cpl.with_mnemonics``) from the labels
        as they read in the current language, so no letter reaches two controls.
        Idempotent: it starts from the label text without any underline, so a
        page that renders several times keeps the same letters.
        """
        sheet = self._luna_sheet
        if sheet is None:
            return
        Gtk = self.Gtk
        targets = []  # (kind, widget, plain label text)
        for widget in self._luna_walk(sheet["footer"]):
            label = widget.get_child() if isinstance(widget, Gtk.Button) else None
            if isinstance(label, Gtk.Label):
                targets.append(("button", widget, label.get_text()))
        notebook = sheet["notebook"]
        for index in range(notebook.get_n_pages()):
            label = notebook.get_tab_label(notebook.get_nth_page(index))
            if isinstance(label, Gtk.Label):
                targets.append(("tab", label, label.get_text()))
        marked = cpl.with_mnemonics([text for _kind, _widget, text in targets])
        for (kind, widget, plain), text in zip(targets, marked):
            if text == plain:
                continue  # no free letter (or already plain): leave it alone
            if kind == "tab":
                if widget.get_label() != text:
                    widget.set_text_with_mnemonic(text)
            else:
                # The mnemonic lives in the button's own label: ``Gtk.Button.get_label()``
                # keeps returning the plain text, so nothing that finds a button by its
                # label (tests, drivers, assistive technology) is affected.
                label = widget.get_child()
                if label.get_label() != text or label.get_mnemonic_widget() is not widget:
                    label.set_text_with_mnemonic(text)
                    label.set_mnemonic_widget(widget)

    def _luna_walk(self, widget):
        yield widget
        if isinstance(widget, self.Gtk.Container):
            for child in widget.get_children():
                yield from self._luna_walk(child)

    def _luna_wrap_sheet_commit(self) -> None:
        """The page's own commit label can be long (German): wrap it, never clip it."""
        sheet = self._luna_sheet
        commit = None if sheet is None else sheet["commit"]
        label = commit.get_child() if commit is not None else None
        if isinstance(label, self.Gtk.Label):
            label.set_line_wrap(True)
            label.set_max_width_chars(cpl.COMMIT_WRAP_CHARS)
            label.set_justify(self.Gtk.Justification.CENTER)

    def _luna_switch_view(self, _button):
        self.luna_view = "classic" if self.luna_view == "categories" else "categories"
        self.show_home()

    def _luna_size_allocate(self, _window, allocation):
        # Changing a FlowBox column count is cheap and prevents truncated XP
        # captions at 1024x768, fractional scaling and narrow window sizes.
        if self.luna_flow is not None:
            columns = 1 if allocation.width < 880 else 2
            # Avoid queueing a fresh FlowBox resize from *every* size-allocate
            # emission. This can starve rendering under headless labwc.
            if self.luna_flow.get_max_children_per_line() != columns:
                self.luna_flow.set_max_children_per_line(columns)

    def _luna_new_flow(self):
        flow = self.Gtk.FlowBox()
        flow.set_selection_mode(self.Gtk.SelectionMode.NONE)
        flow.set_min_children_per_line(1)
        flow.set_max_children_per_line(1 if self.window.get_allocated_width() < 880 else 2)
        flow.set_row_spacing(5)
        flow.set_column_spacing(10)
        self.luna_flow = flow
        return flow

    def _luna_taskbox(self, navigation, title: str):
        """XP task-pane box: full-width white header with a chevron that
        collapses the light blue body. The header is a toggle button, so
        Tab/Space/Enter work and AT-SPI reports pressed = expanded."""
        Gtk = self.Gtk
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.get_style_context().add_class("luna-taskbox")
        header = Gtk.ToggleButton()
        header.set_active(True)
        header.get_style_context().add_class("luna-taskbox-header")
        header.get_accessible().set_name(_(title))
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        heading = Gtk.Label(label=_(title), xalign=0)
        heading.set_line_wrap(True)
        heading.set_max_width_chars(18)  # wraps instead of widening the pane
        heading.get_style_context().add_class("luna-taskbox-title")
        row.pack_start(heading, True, True, 0)
        chevron = Gtk.Image.new_from_icon_name("pan-up-symbolic", Gtk.IconSize.MENU)
        chevron.get_style_context().add_class("luna-taskbox-chevron")
        row.pack_end(chevron, False, False, 0)
        header.add(row)
        revealer = Gtk.Revealer()
        revealer.set_reveal_child(True)
        revealer.set_transition_duration(120)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        body.get_style_context().add_class("luna-taskbox-body")
        revealer.add(body)

        def toggled(button):
            expanded = button.get_active()
            revealer.set_reveal_child(expanded)
            chevron.set_from_icon_name("pan-up-symbolic" if expanded else "pan-down-symbolic",
                                       Gtk.IconSize.MENU)
        header.connect("toggled", toggled)
        outer.pack_start(header, False, False, 0)
        outer.pack_start(revealer, False, False, 0)
        navigation.pack_start(outer, False, False, 0)
        self.luna_taskboxes[title] = header
        self._luna_taskbox_frames[title] = outer
        return body

    def _luna_sheet_begin(self, name: str) -> None:
        """Property sheet (tabs, group boxes, OK/Cancel/Apply) for Luna pages."""
        sheet = cpl.sheet_for(name) if self.luna else None
        if sheet is None:
            return
        Gtk = self.Gtk
        above = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        notebook = Gtk.Notebook()
        notebook.set_scrollable(True)
        notebook.get_style_context().add_class("luna-property-sheet")
        notebook.get_accessible().set_name(_(sheet["title"]))
        pages = {}
        for key, label in sheet["tabs"]:
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.get_style_context().add_class("luna-sheet-page")
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.set_min_content_height(cpl.SHEET_MIN_HEIGHT)
            scroller.add(page)
            # Tab moves the scroll position with keyboard focus.
            page.set_focus_vadjustment(scroller.get_vadjustment())
            notebook.append_page(scroller, Gtk.Label(label=_(label)))
            pages[key] = page
        # XP button row: OK and Cancel always close the sheet; the third
        # button is the page's real commit (registered by the page through
        # ``_luna_sheet_commit``) or a disabled "Apply" that says why.
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.get_style_context().add_class("luna-sheet-footer")
        footer.set_halign(Gtk.Align.END)
        buttons = {}
        for key, label, tip, handler in (
                ("ok", "OK", cpl.OK_TIP, self._luna_sheet_ok),
                ("cancel", "Cancel", cpl.CANCEL_TIP, self._luna_close_sheet)):
            button = Gtk.Button(label=_(label))
            button.get_style_context().add_class("luna-sheet-button")
            button.get_accessible().set_name(_(label))
            button.set_tooltip_text(tip)
            button.connect("clicked", lambda _button, run=handler: run())
            footer.pack_start(button, False, False, 0)
            buttons[key] = button
        stub = Gtk.Button(label=_("Apply"))
        stub.get_style_context().add_class("luna-sheet-button")
        stub.get_accessible().set_name(_("Apply"))
        stub.set_tooltip_text(cpl.APPLY_NONE_TIP)
        stub.set_sensitive(False)
        footer.pack_start(stub, False, False, 0)
        buttons["apply"] = stub
        anchor = Gtk.Box()  # marks where regrouping continues; never visible
        # The sheet fills the space between the page header and its button row
        # (XP property sheets have a fixed size); each tab scrolls inside the
        # sheet, so OK / Cancel / Apply never sit below the fold.
        notebook.set_vexpand(True)
        self.content.pack_start(above, False, False, 0)
        self.content.pack_start(notebook, True, True, 0)
        self.content.pack_start(footer, False, False, 0)
        self.content.pack_start(anchor, False, False, 0)
        # Remember the user's tab across re-renders (only real user switches:
        # a notebook being built or destroyed is not mapped).
        notebook.connect("switch-page", lambda nb, _page, index:
                         self._luna_sheet_tabs.__setitem__(name, index)
                         if nb.get_mapped() else None)
        self._luna_sheet = {"page": name, "above": above, "notebook": notebook,
                            "tabs": pages, "footer": footer, "anchor": anchor, "buttons": buttons,
                            "commit": None, "dirty": False, "group": {},
                            "restore": self._luna_sheet_tabs.get(name, 0)}

    def _luna_sheet_commit(self, button, watch=()) -> None:
        """Register ``button`` (the page's own commit) as the sheet's Apply.

        Like XP, it stays disabled until a control of the page changed, and OK
        commits only a changed page. Nothing is committed implicitly.
        """
        sheet = self._luna_sheet
        if sheet is None:
            return
        sheet["commit"] = button
        sheet["dirty"] = False
        stub = sheet["buttons"].pop("apply", None)
        if stub is not None:
            stub.destroy()  # the page's own commit takes the Apply place
        button.get_style_context().add_class("luna-sheet-button")
        button.set_sensitive(False)
        button.set_tooltip_text(cpl.APPLY_IDLE_TIP)

        def changed(*_args):
            sheet["dirty"] = True
            button.set_sensitive(True)
            button.set_tooltip_text(None)

        for widget in watch:
            widget.connect("toggled" if isinstance(widget, self.Gtk.CheckButton)
                           else "changed", changed)

    def _luna_close_sheet(self) -> None:
        """Leave the sheet for the view behind it. Pending (unapplied) edits are dropped."""
        if self.luna_history_index > 0:
            self._luna_navigate(-1)
        else:
            self.show_home()

    def _luna_sheet_ok(self) -> None:
        sheet = self._luna_sheet
        commit = None if sheet is None else sheet["commit"]
        if commit is None or not sheet["dirty"]:
            self._luna_close_sheet()
            return
        self._luna_close_after = self.generation
        commit.clicked()
        if not self.busy:
            # Refused (validation or a request in flight): stay on the sheet.
            self._luna_close_after = None

    def _luna_fit_control(self, widget) -> None:
        """XP controls take their natural width; they never stretch across the pane."""
        Gtk = self.Gtk
        if isinstance(widget, Gtk.ComboBox):
            widget.set_halign(Gtk.Align.START)
            widget.set_size_request(cpl.COMBO_MIN_WIDTH, -1)

    def _luna_sheet_place(self, child, target: str) -> None:
        """Pack one regrouped widget: section headings become XP group boxes."""
        Gtk = self.Gtk
        sheet = self._luna_sheet
        if target in ("above", "footer"):
            box = sheet[target]
        else:
            box = sheet["tabs"][target]
            if child in self._luna_sheet_sections:
                frame = Gtk.Frame()
                frame.get_style_context().add_class("luna-groupbox")
                frame.set_label_widget(child)
                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                inner.get_style_context().add_class("luna-groupbox-body")
                frame.add(inner)
                box.pack_start(frame, False, False, 0)
                sheet["group"][target] = inner
                # A group box lives and dies with its heading: a page that replaces
                # part of itself (the notification inbox) must not leave empty frames.
                child.connect("destroy", lambda _heading: self._luna_drop_group(
                    sheet, target, inner, frame))
                return
            if isinstance(child, Gtk.Separator):
                # The group box frame replaces the rule above a heading.
                sheet["group"].pop(target, None)
                child.destroy()
                return
            box = sheet["group"].get(target) or box
            if self._luna_merge_button_row(box, child):
                return
        self._luna_fit_control(child)
        box.pack_start(child, False, False, 0)

    def _luna_drop_group(self, sheet, target, inner, frame) -> None:
        if sheet["group"].get(target) is inner:
            sheet["group"].pop(target, None)
        if not self.closed:
            frame.destroy()

    def _luna_is_button_row(self, widget) -> bool:
        return (isinstance(widget, self.Gtk.Box)
                and widget.get_style_context().has_class("luna-button-row")
                and all(isinstance(item, self.Gtk.Button) for item in widget.get_children()))

    def _luna_merge_button_row(self, box, row) -> bool:
        """Side-by-side commands (wrapping when narrow) instead of one bar per row."""
        Gtk = self.Gtk
        if not self._luna_is_button_row(row):
            return False
        last = (box.get_children() or [None])[-1]
        if last is not None and last.get_style_context().has_class("luna-button-flow"):
            flow = last
        elif last is not None and self._luna_is_button_row(last):
            flow = Gtk.FlowBox()
            flow.get_style_context().add_class("luna-button-flow")
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_homogeneous(False)
            flow.set_column_spacing(8)
            flow.set_row_spacing(6)
            flow.set_max_children_per_line(8)
            for button in last.get_children():
                last.remove(button)
                flow.add(button)
                button.get_parent().set_can_focus(False)
            box.remove(last)
            last.destroy()
            box.pack_start(flow, False, False, 0)
        else:
            return False
        for button in row.get_children():
            row.remove(button)
            flow.add(button)
            button.get_parent().set_can_focus(False)
        row.destroy()
        return True

    def _luna_sheet_regroup(self) -> None:
        """Move widgets packed since the last pass onto their tab (same widgets)."""
        sheet = self._luna_sheet
        if sheet is None:
            return
        children = self.content.get_children()
        fresh = children[children.index(sheet["anchor"]) + 1:]
        if not fresh:
            return
        items = []
        for child in fresh:
            if child in self._luna_sheet_marks:
                items.append((self._luna_sheet_marks[child], None))
            elif child in self._luna_sheet_sections:
                items.append(("section", self._luna_sheet_sections[child]))
            elif isinstance(child, self.Gtk.Separator):
                items.append(("divider", None))
            else:
                items.append(("item", None))
        for child, target in zip(fresh, cpl.assign_sheet_tabs(sheet["page"], items)):
            self.content.remove(child)
            self._luna_sheet_place(child, target)
        notebook = sheet["notebook"]
        if sheet["restore"] is not None:
            notebook.show_all()
            if 0 <= sheet["restore"] < notebook.get_n_pages():
                notebook.set_current_page(sheet["restore"])
            sheet["restore"] = None

    def _luna_icon_surface(self, key: str, pixels: int, scale: int):
        """Render a Luna Control Panel icon sharply at `pixels * scale` into a Cairo surface (P2-7)."""
        from gi.repository import Gdk, GdkPixbuf
        scale = max(1, int(scale))
        cache_key = (key, pixels, scale)
        surface = self._luna_icon_cache.get(cache_key)
        if surface is not None:
            return surface
        filename = LUNA_ICON_FILES[key]
        asset = LUNA_ICON_DIR / filename
        target = pixels * scale
        pixbuf = None
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(asset), target, target, True)
        except (OSError, self.GLib.Error):
            # Fallback to bundled fixed-size PNG renditions when librsvg pixbuf loader is absent.
            theme_root = LUNA_ICON_DIR.parent.parent
            stem = Path(filename).stem
            sizes = (16, 24, 32, 48)
            ordered = [s for s in sizes if s >= target] + [s for s in reversed(sizes) if s < target]
            for edge in ordered:
                candidate = theme_root / f"{edge}x{edge}" / "apps" / f"{stem}.png"
                if candidate.is_file():
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        str(candidate), target, target, True)
                    break
        if pixbuf is None:
            raise OSError(f"Unable to load Luna icon {filename}")
        try:
            surface = Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None)
            self._luna_icon_cache[cache_key] = ("surface", surface)
            return ("surface", surface)
        except TypeError:
            # Host lacks python3-gi-cairo: fall back to logical-size pixbuf.
            if scale > 1:
                pixbuf = pixbuf.scale_simple(pixels, pixels, GdkPixbuf.InterpType.BILINEAR) or pixbuf
            self._luna_icon_cache[cache_key] = ("pixbuf", pixbuf)
            return ("pixbuf", pixbuf)

    def _luna_icon(self, key: str, pixels: int):
        """Load bundled XP-style icons at native display scale; fall back safely if incomplete."""
        try:
            scale = max(1, int(self.window.get_scale_factor()))
            kind, value = self._luna_icon_surface(key, pixels, scale)
            image = (
                self.Gtk.Image.new_from_surface(value)
                if kind == "surface"
                else self.Gtk.Image.new_from_pixbuf(value)
            )

            def _refresh_scale(widget, _param):
                new_scale = max(1, int(widget.get_scale_factor()))
                try:
                    k, v = self._luna_icon_surface(key, pixels, new_scale)
                    if k == "surface":
                        widget.set_from_surface(v)
                    else:
                        widget.set_from_pixbuf(v)
                except (KeyError, OSError, ImportError, self.GLib.Error):
                    pass

            image.connect("notify::scale-factor", _refresh_scale)
            return image
        except (KeyError, OSError, ImportError, self.GLib.Error):
            # An unavailable loader cannot block access to system settings.
            return self.Gtk.Image.new_from_icon_name(
                LUNA_ICONS[key], self.Gtk.IconSize.DIALOG if pixels > 24
                else self.Gtk.IconSize.MENU)

    def _luna_category_button(self, key: str):
        """An accessible XP category row, never a fake setting control."""
        Gtk = self.Gtk
        _name, title, description = next(item for item in LUNA_SECTIONS
                                         if item[0] == key)
        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.get_style_context().add_class("luna-category-row")
        button.get_accessible().set_name(title + ". " + description)
        button.set_tooltip_text(description)
        button.connect("clicked", lambda _button: self.show_page(key))
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        image = self._luna_icon(key, 40)
        image.set_valign(Gtk.Align.START)
        row.pack_start(image, False, False, 0)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        name = Gtk.Label(label=title, xalign=0)
        name.set_line_wrap(True)
        name.get_style_context().add_class("luna-category-title")
        labels.pack_start(name, False, False, 0)
        detail = Gtk.Label(label=description, xalign=0)
        detail.set_line_wrap(True)
        detail.get_style_context().add_class("luna-category-detail")
        labels.pack_start(detail, False, False, 0)
        row.pack_start(labels, True, True, 0)
        button.add(row)
        return button

    def _luna_group_button(self, category: tuple):
        """XP-style category opens tasks first, not an unrelated system tool."""
        key, title, icon, description, _pages = category
        Gtk = self.Gtk
        button = Gtk.Button()
        button.get_style_context().add_class("luna-control-group")
        button.get_accessible().set_name("Browse " + title)
        button.set_tooltip_text(description)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
        row.pack_start(self._luna_icon(icon, 40), False, False, 0)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        heading = Gtk.Label(label=title, xalign=0)
        heading.set_line_wrap(True)
        heading.get_style_context().add_class("luna-category-title")
        labels.pack_start(heading, False, False, 0)
        detail = Gtk.Label(label=description, xalign=0)
        detail.set_line_wrap(True)
        detail.get_style_context().add_class("luna-category-detail")
        labels.pack_start(detail, False, False, 0)
        row.pack_start(labels, True, True, 0)
        button.add(row)
        button.connect("clicked", lambda _button: self.show_category(key))
        return button

    def show_category(self, category: str):
        if not self.luna:
            return
        match = next((entry for entry in LUNA_CONTROL_CATEGORIES
                      if entry[0] == category), None)
        if match is None:
            return
        self._luna_clear_search()
        self._luna_record_route("category", category)
        self._begin_view("category")
        _key, title, _icon, description, pages = match
        self.breadcrumb.set_text(_("Control Panel") + "  /  " + _(title))
        self._text(title, css="ricespice-title")
        self._text(description, css="ricespice-desc")
        self._button("‹  Back to categories", self.show_home)
        self._text("or pick a Control Panel icon", css="ricespice-section")
        flow = self._luna_new_flow()
        for key in pages:
            flow.add(self._luna_category_button(key))
        self.content.pack_start(flow, False, False, 0)
        self._show_content()

    def show_home(self):
        if self.meridian:
            self._meridian_home()
            return
        if self.win10:
            self._win10_home()
            return
        if not self.luna:
            return
        self._luna_clear_search()
        self._luna_focus_page = None
        self._luna_filter_sidebar("")
        self._luna_record_route("home", self.luna_view)
        self.window.set_title(_("Control Panel"))
        self._begin_view("home")
        classic = self.luna_view == "classic"
        self.luna_view_switch.set_label(
            "Switch to Category View" if classic else "Switch to Classic View")
        self.breadcrumb.set_text(_("Control Panel") + ("  /  " + _("Classic View") if classic else ""))
        self._text("Classic View" if classic else "Pick a category",
                   css="ricespice-title")
        self._text("Open an individual settings applet." if classic else
                   "Pick a category to configure your computer.",
                   css="ricespice-desc")
        flow = self._luna_new_flow()
        if classic:
            for key, _title, _description in sorted(
                    LUNA_SECTIONS, key=lambda entry: _(entry[1]).casefold()):
                button = self._luna_category_button(key)
                button.get_style_context().add_class("luna-classic-row")
                flow.add(button)
        else:
            for category in LUNA_CONTROL_CATEGORIES:
                flow.add(self._luna_group_button(category))
        self.content.pack_start(flow, False, False, 0)
        self._show_content()

    def show_search_results(self, query: str):
        if not self.luna:
            return
        self._luna_record_route("search", query)
        self._begin_view("search")
        matches = luna_search_matches(query)
        self._input_tab_from_search(query)
        self._text("Search settings", css="ricespice-title")
        self._text(f"{len(matches)} matching settings for “{query}”",
                   css="ricespice-desc")
        if matches:
            flow = self._luna_new_flow()
            for key in matches:
                flow.add(self._luna_category_button(key))
            self.content.pack_start(flow, False, False, 0)
        else:
            self._text("No matching settings. Try Network, Sound, Display or Power.",
                       css="ricespice-note")
        self._show_content()

    def show_page(self, name: str, *, rescan: bool = False):
        name = self._input_target(name)
        if self.phantom:
            name = PHANTOM_ALIASES.get(name, name)
        if name not in self.nav_buttons:
            return
        if (self.luna and self._luna_close_after is not None
                and self._luna_close_after == self.generation and name == self.page):
            # OK on a property sheet: the commit succeeded and re-rendered its
            # page, so close the sheet like XP does (show what was behind it).
            self._luna_close_after = None
            notice, self._input_notice = getattr(self, "_input_notice", None), None
            self._luna_close_sheet()
            if notice:
                self._state(notice)
            return
        if self.luna:
            self._luna_clear_search()
            self._luna_focus_page = name
            self._luna_filter_sidebar("")
            self._luna_record_route(name)
        self._begin_view(name)
        if self.meridian:
            self._meridian_sync_toolbar(name)
        _key, title, description = next(section for section in self.sections
                                        if section[0] == name)
        if self.luna:
            sheet = cpl.sheet_for(name)
            self.window.set_title(_(sheet["title"] if sheet else title))
        if self.meridian:
            self._meridian_pane_header(name, title, description)
        elif self.win10:
            self._win10_page_header(name, title)
        elif self.phantom:
            self._phantom_sync_category(name)
            self.content.pack_start(self._phantom_make_page_banner(_(title), _(description)), False, False, 4)
        else:
            self._text(title, css="ricespice-title")
            self._text(description, css="ricespice-desc")
        self._luna_sheet_begin(name)
        if self.win10 and name in ten_settings.WIN10_OWN_PAGES:
            self._win10_own_page(name)
        elif name == input_tabs.PAGE or (self.win10 and name in input_tabs.WIN10_PAGES):
            self._input_page()
        elif name in ("network", "wifi"):
            self._network(rescan=rescan)
        elif name in ("audio", "sound"):
            self._audio()
        elif name == "notifications":
            self._notifications()
        elif name == "focus":
            self._meridian_focus()
        elif name == "bluetooth" and self.cards:
            self._meridian_bluetooth()
        elif name == "bluetooth":
            self._bluetooth()
        elif name == "battery" and self.cards:
            self._meridian_battery()
        elif name in ("power", "battery"):
            self._power()
        elif name == "lockscreen":
            self._meridian_lockscreen()
        elif name == "wallpaper":
            self._meridian_wallpaper()
        elif name == "widgets":
            self._page_widgets()
        elif name == "dock":
            self._meridian_dock_menubar()
        elif name == "about":
            self._meridian_about()
        elif name == "timezone":
            self._timezone()
        elif name == "region":
            if self.meridian:
                self._meridian_clock_format()
            self._region()
        elif name == "fingerprint" and (self.cards or self.phantom):
            self._meridian_fingerprint()
        elif name == "users" and self.cards:
            self._meridian_users()
        elif name == "users":
            self._users()
        elif name == "updates":
            self._updates()
        elif name == "printers" and self.cards:
            self._meridian_printers()
        elif name == "printers":
            self._printers()
        elif name == "defaults":
            if self.cards:
                self._meridian_defaults()
            else:
                self._defaults()
        elif name == "keybinds":
            self._keybinds()
        elif name == "help":
            self._help()
        elif name == "appearance":
            self._appearance()
        elif name == "taskbar":
            self._taskbar()
        elif name == "accessibility":
            self._preferences(name)
        elif name == "displays":
            self._displays()
        else:
            self._external(name)
        self._show_content()

    def _notifications(self):
        if getattr(self, "luna", False):  # (mock pages in unit tests have no such field)
            self._text("Notification service", css="ricespice-section")
        self._text(ricepop_i18n.text("intro"), css="ricespice-note")
        self._text(ricepop_i18n.text("owner_info"), css="ricespice-note")
        self._button(ricepop_i18n.text("refresh_state"), lambda: self.show_page("notifications"))
        # Notification text is private: load it only after an explicit click,
        # never on opening RiceSpice or while browsing an unrelated XFCE bus.
        self._button(ricepop_i18n.text("show_inbox"), self._open_ricepop_inbox)

        def present(status):
            enabled = status["do_not_disturb"]
            self._state(ricepop_i18n.text("dnd_on" if enabled else "dnd_off"))
            self._button(ricepop_i18n.text("toggle_off" if enabled else "toggle_on"),
                         lambda: self._background(
                             lambda: notifications.set_dnd(not enabled, expected=enabled),
                             lambda _result: self.show_page("notifications")), primary=True)
            self._show_content()

        self._background(notifications.dnd_status, present)
        self._notification_appearance()

    def _render_notification_inbox(self, snapshot):
        """Accessible, ephemeral Mako inbox; replace rather than append rows.

        Notifications are private and only loaded on deliberate activation.
        A manual refresh atomically replaces the on-screen snapshot without a
        resident poller, duplicated buttons or retained stale GTK labels.
        """
        # Live Mako changes replace the whole view. Keep keyboard focus on
        # the exact still-current action; never restore it using only an ID
        # or its visible label after the notification owner/content changes.
        container = getattr(self, "content", None)
        # The 3 s open-inbox readback finds an unchanged inbox almost always.
        # Replacing every widget then would throw away keyboard focus that sits
        # on a (selectable, focusable) row label -- a keyboard user tabbing
        # through the rows was sent back to the top of the window every few
        # seconds. An identical verified snapshot keeps the live widgets. Only
        # a digest is kept, never the private text, and it dies with the view.
        digest = hashlib.sha256(json.dumps(
            snapshot, sort_keys=True, default=repr).encode("utf-8", "replace")).digest()
        if (container is not None and getattr(self, "_ricepop_signals", None) is not None
                and getattr(self, "_ricepop_inbox_widgets", ())
                and digest == getattr(self, "_ricepop_rendered_digest", None)):
            return
        self._ricepop_rendered_digest = digest
        previous_focus = None
        for key, button in getattr(self, "_ricepop_focus_buttons", {}).items():
            is_focus = getattr(button, "is_focus", None)
            if callable(is_focus) and is_focus():
                previous_focus = key
                break
        self._ricepop_focus_buttons = {}
        if container is not None:
            for widget in getattr(self, "_ricepop_inbox_widgets", ()):
                widget.destroy()
            previous = tuple(container.get_children())
        else:
            previous = ()  # Pure widget-mock contract tests.
        self._text(ricepop_i18n.text("inbox_title"), css="ricespice-section")
        refresh_button = self._button(ricepop_i18n.text("refresh_inbox"), self._open_ricepop_inbox)
        if refresh_button is not None:
            self._ricepop_focus_buttons[("refresh",)] = refresh_button
        self._text(ricepop_i18n.text("verified_info"), css="ricespice-note")
        if snapshot["truncated"]:
            self._text(ricepop_i18n.text("truncated"), css="ricespice-note")
        if snapshot.get("unavailable") is True:
            # Owner loss is not an empty inbox. Avoid claiming there are no
            # notifications while the trusted host is disconnected.
            self._text(ricepop_i18n.text("host_unavailable"), css="ricespice-note")
        for source, heading, empty in (
            ("active", ricepop_i18n.text("active"), ricepop_i18n.text("empty_active")),
            ("history", ricepop_i18n.text("history"), ricepop_i18n.text("empty_history")),
        ):
            rows = snapshot[source]
            self._text(f"{heading} ({len(rows)})", css="ricespice-section")
            if not rows:
                if snapshot.get("unavailable") is not True:
                    self._text(empty, css="ricespice-note")
                continue
            for record in rows:
                app = record["app_name"] or ricepop_i18n.text("unknown_app")
                summary = record["summary"] or ricepop_i18n.text("untitled")
                identifier = record["id"]
                # Bind this button to the exact private on-screen snapshot,
                # not merely an ID which Mako may later reuse.
                selected = dict(record)
                owner_pid = snapshot.get("owner_pid")
                identity = (owner_pid, identifier, record["app_name"],
                            record["summary"], record["body"], record.get("urgency", "unknown"))
                self._text(f"{app} · {summary}")
                if record["body"]:
                    preview = record["body"][:360]
                    if len(record["body"]) > 360:
                        preview += "…"
                    self._text(preview, css="ricespice-note")
                if source != "active":
                    continue  # History is strictly read-only.
                dismiss_label = ricepop_i18n.text("dismiss")
                dismiss_button = self._button(f"{dismiss_label} · {app} · #{identifier}",
                             lambda nid=identifier, row=selected, host=owner_pid: self._background(
                                 lambda: notifications.dismiss(
                                     nid, expected=row, expected_owner_pid=host),
                                 lambda _result: self._request_ricepop_inbox()))
                if dismiss_button is not None:
                    _ricepop_set_accessible_name(dismiss_button, dismiss_label, app, summary)
                    self._ricepop_focus_buttons[("dismiss", *identity)] = dismiss_button
                for action in record.get("actions", []):
                    key = action["key"]
                    action_button = self._button(f"{action['label']} · {app} · #{identifier}",
                                 lambda nid=identifier, action_key=key,
                                        row=selected, host=owner_pid: self._background(
                                     lambda: notifications.invoke(
                                         nid, action_key, expected=row, expected_owner_pid=host),
                                     lambda _result: self._request_ricepop_inbox()))
                    if action_button is not None:
                        _ricepop_set_accessible_name(
                            action_button, action["label"], app, summary)
                        self._ricepop_focus_buttons[("action", *identity, key, action["label"])] = action_button
        if container is not None:
            self._ricepop_inbox_widgets = tuple(
                widget for widget in container.get_children() if widget not in previous)
        self._show_content()
        if previous_focus is not None:
            # If the message vanished or the Mako owner changed, focus the
            # safe refresh control instead of a potentially recycled action.
            button = (self._ricepop_focus_buttons.get(previous_focus)
                      or self._ricepop_focus_buttons.get(("refresh",)))
            if button is not None and callable(getattr(button, "grab_focus", None)):
                button.grab_focus()
        # Older Mako emits standard close events; Mako 1.11+ additionally
        # emits PropertiesChanged for additions/replacements. Never poll.
        if (type(snapshot.get("owner_pid")) is int
                and getattr(self, "page", None) == "notifications"
                and hasattr(self, "_start_ricepop_signals")):
            self._start_ricepop_signals()

    def _notification_appearance(self):
        """Change only the next full Wayland login's RicePop Mako styling."""
        from . import notification_prefs
        self._text(ricepop_i18n.text("appearance_title"), css="ricespice-section")
        self._text(ricepop_i18n.text("appearance_info"), css="ricespice-note")
        try:
            current = notification_prefs.load()
        except (OSError, ValueError) as exc:
            self._text(ricepop_i18n.text("appearance_unavailable", error=str(exc)),
                       css="ricespice-note")
            return

        def choice(title, choices, selected):
            self._text(title)
            combo = self.Gtk.ComboBoxText()
            combo.get_accessible().set_name(title)
            for value, label in choices:
                combo.append(str(value), label)
            combo.set_active_id(str(selected))
            self.content.pack_start(combo, False, False, 0)
            return combo

        family = choice(ricepop_i18n.text("font"), [(name, name) for name in
                        dict.fromkeys(("Sans", "Serif", "Monospace",
                                       current["font_family"]))], current["font_family"])
        size = choice(ricepop_i18n.text("font_size"), [(n, f"{n} pt") for n in notification_prefs._SIZES],
                      current["font_size"])
        timeout = choice(ricepop_i18n.text("duration"), [
            (0, ricepop_i18n.text("app_timeout")),
            (4000, ricepop_i18n.text("seconds", count=4)),
            (7000, ricepop_i18n.text("seconds", count=7)),
            (12000, ricepop_i18n.text("seconds", count=12))],
            current["default_timeout"])
        visible = choice(ricepop_i18n.text("max_visible"), [(n, str(n))
                          for n in notification_prefs._COUNTS], current["max_visible"])

        def installed():
            from . import fonts
            return sorted({face.family for face in fonts.installed_fonts()
                           if notification_prefs._FAMILY.fullmatch(face.family)})[:128]

        def show_installed(names):
            current_name = family.get_active_id()
            family.remove_all()
            for name in dict.fromkeys(("Sans", "Serif", "Monospace", current_name, *names)):
                if name:
                    family.append(name, name)
            family.set_active_id(current_name)
            self._state(ricepop_i18n.text("found_fonts", count=len(names)))

        self._button(ricepop_i18n.text("find_fonts"), lambda: self._background(
            installed, show_installed))

        def apply():
            values = {"font_family": family.get_active_id(),
                      "font_size": int(size.get_active_id()),
                      "default_timeout": int(timeout.get_active_id()),
                      "max_visible": int(visible.get_active_id())}
            self._background(lambda: notification_prefs.save(values, expected=current),
                             lambda _result: self.show_page("notifications"))

        commit = self._button(ricepop_i18n.text("save_appearance"), apply,
                              primary=True, sheet="footer")
        self._luna_sheet_commit(commit, [family, size, timeout, visible])
        self._button("Restore RicePop appearance defaults", lambda: self._background(
            lambda: notification_prefs.save(notification_prefs.DEFAULTS,
                                            expected=current),
            lambda _result: self.show_page("notifications")))

    def _meridian_share_nearby(self) -> None:
        """Share nearby: the state of LocalSend and a way to open it (never installs it)."""
        from . import share_nearby
        card = self._meridian_card("Share nearby")
        state = share_nearby.status()
        if not state["available"]:
            self._meridian_row(card, "LocalSend is not installed", None, subtitle=state["hint"])
            return
        button = self.Gtk.Button(label=_("Open LocalSend"))
        button.connect("clicked", lambda _b: self._background(
            share_nearby.open_app,
            lambda result: self._state(str(result) if isinstance(result, Exception)
                                       else "LocalSend opened")))
        self._meridian_row(
            card, "Share with nearby devices", button,
            subtitle="Uses LocalSend, an open tool: RiceBowl adds no network protocol. The other device "
                     "shows its own accept prompt before anything arrives, unless its owner turned on "
                     "quick save there.")

    def _network(self, *, rescan: bool = False):
        if self.luna:
            self._text("Wi-Fi radio", css="ricespice-section")
        if not self.cards:
            self._text("Turning Wi-Fi off can disconnect an active network session.",
                       css="ricespice-note")
        self._button("Refresh visible networks", lambda: self.show_page(self.page or ("wifi" if self.meridian else "network"), rescan=True),
                     sheet="above")

        def present(results):
            snapshot, profiles, wired, guard = results
            if isinstance(snapshot, Exception):
                self._text("Wi-Fi radio/scan unavailable: " + str(snapshot),
                           css="ricespice-note")
                enabled = False
                networks = []
            else:
                enabled = snapshot["enabled"]
                self._state("Wi-Fi radio: enabled" if enabled else "Wi-Fi radio: disabled")
                if self.cards:
                    radio_card = self._meridian_card()
                    radio_switch = self.Gtk.Switch()
                    radio_switch.set_active(enabled)
                    radio_switch.get_accessible().set_name("Wi-Fi")

                    def radio_changed(_switch, state, before=enabled):
                        if state != before:
                            self._background(
                                lambda: backend.set_wifi(state, expected=before),
                                lambda _result: self.show_page(self.page or ("wifi" if self.meridian else "network")))
                        return False

                    radio_switch.connect("state-set", radio_changed)
                    self._meridian_row(
                        radio_card, "Wi-Fi", radio_switch,
                        subtitle="Turning Wi-Fi off can disconnect an active network session.")
                else:
                    self._button("Disable Wi-Fi" if enabled else "Enable Wi-Fi",
                                 lambda: self._background(
                                     lambda: backend.set_wifi(not enabled, expected=enabled),
                                     lambda _result: self.show_page(self.page or ("wifi" if self.meridian else "network"))), primary=True)
                networks = snapshot["networks"]
            net_card = None
            if isinstance(snapshot, Exception):
                pass  # The reason stands above; an empty list would add nothing.
            elif self.cards:
                net_card = self._meridian_card("Visible networks")
            else:
                self._text("Visible networks", css="ricespice-section")
            if isinstance(snapshot, Exception):
                pass
            elif not enabled or not networks:
                note = ("Enable Wi-Fi to look for networks." if not enabled else
                        "No networks reported. Try Refresh; scanning may be unavailable.")
                if net_card is not None:
                    self._meridian_row(net_card, note, None)
                else:
                    self._text(note, css="ricespice-note")
            for network in networks:
                ssid = network["ssid"]
                description = (f"{ssid} · {network['signal']}% {_('signal')} · "
                               f"{network['security'] or _('Open (no password)')}")
                if network["connected"]:
                    description += " · " + _("Connected")
                ctl = None
                if net_card is not None:
                    ctl = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
                    detail = f"{network['signal']}% {_('signal')} · " + (
                        network["security"] or _("Open (no password)"))
                    if network["connected"]:
                        detail += " · " + _("Connected")
                    self._meridian_row(net_card, ssid, ctl, subtitle=detail)
                elif self.luna:
                    # XP list row: the network on the left, short commands on the right.
                    row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
                    label = self.Gtk.Label(label=description, xalign=0)
                    label.set_line_wrap(True)
                    row.pack_start(label, True, True, 0)
                    ctl = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
                    row.pack_end(ctl, False, False, 0)
                    self.content.pack_start(row, False, False, 0)
                else:
                    self._text(description)
                if network["connected"]:
                    continue

                def confirm_switch(target):
                    active = next((entry["ssid"] for entry in networks
                                   if entry["connected"]), None)
                    if active is not None:
                        dialog = self.Gtk.MessageDialog(
                            transient_for=self.window, modal=True,
                            message_type=self.Gtk.MessageType.QUESTION,
                            buttons=self.Gtk.ButtonsType.YES_NO,
                            text=f"Switch Wi-Fi from {active} to {target}?")
                        approved = dialog.run() == self.Gtk.ResponseType.YES
                        dialog.destroy()
                        if not approved:
                            return False
                    return True

                def connect(target=ssid):
                    if not confirm_switch(target):
                        return
                    self._background(lambda: backend.connect_visible_wifi(target),
                                     lambda _result: self.show_page(self.page or ("wifi" if self.meridian else "network")))

                connect_button = self._button(f"Connect to {ssid}", connect, parent=ctl)
                if ctl is not None:
                    connect_button.set_label(_("Connect"))
                security = network["security"].upper()
                if "WPA" in security and "802.1X" not in security and "EAP" not in security:
                    def connect_password(target=ssid):
                        if not confirm_switch(target):
                            return
                        dialog = self._dialog(title="Wi-Fi password",
                                                 transient_for=self.window,
                                                 flags=self.Gtk.DialogFlags.MODAL)
                        dialog.add_buttons("Cancel", self.Gtk.ResponseType.CANCEL,
                                           "Connect", self.Gtk.ResponseType.OK)
                        dialog.get_content_area().add(self._label(f"Password for {target}"))
                        entry = self.Gtk.Entry()
                        entry.set_visibility(False)
                        entry.set_input_purpose(self.Gtk.InputPurpose.PASSWORD)
                        entry.set_max_length(63)
                        entry.set_activates_default(True)
                        entry.get_accessible().set_name("Wi-Fi password")
                        dialog.get_content_area().add(entry)
                        dialog.set_default_response(self.Gtk.ResponseType.OK)
                        dialog.show_all()
                        password = entry.get_text() if dialog.run() == self.Gtk.ResponseType.OK else None
                        entry.set_text("")
                        dialog.destroy()
                        if password is None:
                            return
                        if not 8 <= len(password) <= 63:
                            self._state("WPA password must contain 8–63 characters")
                            return
                        self._background(
                            lambda: backend.connect_secure_visible_wifi(target, password),
                            lambda _result: self.show_page("network"))

                    password_button = self._button(f"Enter password for {ssid}",
                                                   connect_password, parent=ctl)
                    if ctl is not None:
                        password_button.set_label(_("Password…"))

            if enabled:
                hidden = self._button("Connect to a hidden network…", self._hidden_wifi,
                                      parent=net_card)
                if net_card is not None:
                    net_card.remove(hidden)
                    self._meridian_row(net_card, "Hidden network", hidden)

            if self.cards:
                enterprise = self._meridian_card("Enterprise Wi-Fi and VPN enrollment")
                add_button = self._button("Add enterprise Wi-Fi profile…",
                                          self._new_enterprise_wifi, parent=enterprise)
                enterprise.remove(add_button)
                self._meridian_row(
                    enterprise, "Enterprise Wi-Fi", add_button,
                    subtitle="Add PEAP/TTLS Wi-Fi only with the server domain supplied by your "
                             "administrator. The system CA store or a chosen CA file must "
                             "verify the server. Passwords are not saved by RiceSpice.")
                self._meridian_share_nearby()
            else:
                self._text("Enterprise Wi-Fi and VPN enrollment", css="ricespice-section")
                self._text("Add PEAP/TTLS Wi-Fi only with the server domain supplied by your "
                           "administrator. The system CA store or a chosen CA file must "
                           "verify the server. Passwords are not saved by RiceSpice.",
                           css="ricespice-note")
                self._button("Add enterprise Wi-Fi profile…", self._new_enterprise_wifi)
            def profile_row(profile):
                summary = (f"{profile['name']} · {_profile_kind(profile['kind'])} · "
                           + _("Connected" if profile["active"] else "Disconnected"))
                ctl = None
                if self.luna:
                    row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
                    label = self.Gtk.Label(label=summary, xalign=0)
                    label.set_line_wrap(True)
                    row.pack_start(label, True, True, 0)
                    ctl = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
                    row.pack_end(ctl, False, False, 0)
                    self.content.pack_start(row, False, False, 0)
                else:
                    self._text(summary)

                def confirm_profile(item=profile):
                    verb = "Disconnect" if item["active"] else "Connect"
                    dialog = self.Gtk.MessageDialog(
                        transient_for=self.window, modal=True,
                        message_type=self.Gtk.MessageType.QUESTION,
                        buttons=self.Gtk.ButtonsType.YES_NO,
                        text=f"{verb} saved profile {item['name']}? "
                             "This can interrupt your current network or VPN connection.")
                    approved = dialog.run() == self.Gtk.ResponseType.YES
                    dialog.destroy()
                    if approved:
                        self._background(lambda: backend.set_connection_profile(
                            item["uuid"], not item["active"], expected=item["active"]),
                            lambda _result: self.show_page("network"))

                toggle = self._button(("Disconnect " if profile["active"] else "Connect ")
                                      + profile["name"], confirm_profile, parent=ctl)
                if ctl is not None:
                    toggle.set_label(_("Disconnect" if profile["active"] else "Connect"))
                if profile["kind"] in ("802-11-wireless", "wifi") and not profile["active"]:
                    secure = self._button("Connect with 802.1X password: " + profile["name"],
                                          lambda item=profile: self._enterprise_password(item),
                                          parent=ctl)
                    if ctl is not None:
                        secure.set_label(_("802.1X…"))
                extra = ctl
                if extra is None:
                    extra = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
                    self.content.pack_start(extra, False, False, 0)
                if profile["kind"] not in VPN_PROFILE_KINDS:
                    info = self._button("Address and DNS…",
                                        lambda item=profile: self._network_details(item),
                                        parent=extra)
                    info.get_accessible().set_name(f"{info.get_label()} {profile['name']}")
                drop = self._button("Forget…", lambda item=profile: self._forget_network(item),
                                    parent=extra)
                drop.get_accessible().set_name(f"{drop.get_label()} {profile['name']}")

            # VPN gets a section of its own (owner, 19.12.): NetworkManager VPN and
            # WireGuard profiles, their real state, connect/disconnect and import.
            vpns = [] if isinstance(profiles, Exception) else [
                item for item in profiles if item["kind"] in VPN_PROFILE_KINDS]
            if not isinstance(profiles, Exception):
                profiles = [item for item in profiles if item["kind"] not in VPN_PROFILE_KINDS]
            self._text("VPN", css="ricespice-section")
            for profile in vpns:
                profile_row(profile)
            if not vpns:
                self._text("No VPN connection is set up. Import an OpenVPN (.ovpn) or "
                           "WireGuard (.conf) file to add one.", css="ricespice-note")
            self._button("Import OpenVPN / WireGuard profile…", self._import_vpn)
            self._text("Saved Ethernet and Wi-Fi profiles", css="ricespice-section")
            if not isinstance(wired, Exception):
                for device, state in wired:
                    self._text(_("Ethernet {}: {}").format(device, _(state)))
            self._text("Connecting may interrupt an active network or tunnel. "
                       "An imported profile is not activated automatically.",
                       css="ricespice-note")
            if isinstance(profiles, Exception):
                self._text(f"Network profiles unavailable: {profiles}", css="ricespice-note")
            elif not profiles and not vpns:
                self._text("No supported saved profiles were reported.", css="ricespice-note")
            else:
                for profile in profiles:
                    profile_row(profile)
            if self.page != "wifi":
                switches.firewall_section(self, guard)
            if self.luna or self.page != "wifi":
                self._text("Advanced network tools", css="ricespice-section")
            if backend.external_tool("connections") is not None:
                self._button("Advanced certificate/VPN settings (NetworkManager)…",
                             lambda: self._background(
                                 lambda: backend.open_external("connections"),
                                 lambda _result: self._state("NetworkManager editor launched")))
            else:
                self._text("For EAP-TLS/client certificates and advanced VPN protocols, "
                           "install NetworkManager's connection editor.",
                           css="ricespice-note")
            self._show_content()

        def collect():
            def safe(work):
                try:
                    return work()
                except Exception as exc:
                    return exc

            return (safe(lambda: backend.wifi_snapshot(rescan=rescan)),
                    safe(backend.connection_profiles),
                    safe(network_details.wired_devices), switches.read_firewall())

        self._background(collect, present)

    def _hidden_wifi(self):
        Gtk = self.Gtk
        dialog = self._dialog(title=_("Connect to a hidden network"), transient_for=self.window,
                            modal=True)
        dialog.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL,
                           _("Connect"), Gtk.ResponseType.OK)
        grid = Gtk.Grid(column_spacing=12, row_spacing=10, margin=14)
        dialog.get_content_area().add(grid)
        entries = []
        for row, (label, limit) in enumerate(((_("Network name"), 32),
                                              (_("Password (empty for an open network)"), 63))):
            entry = Gtk.Entry(hexpand=True)
            entry.set_max_length(limit)
            entry.set_activates_default(True)
            entry.get_accessible().set_name(label)
            grid.attach(self._label(label), 0, row, 1, 1)
            grid.attach(entry, 1, row, 1, 1)
            entries.append(entry)
        entries[1].set_visibility(False)
        entries[1].set_input_purpose(Gtk.InputPurpose.PASSWORD)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        approved = dialog.run() == Gtk.ResponseType.OK
        name, password = (entry.get_text() for entry in entries)
        entries[1].set_text("")
        dialog.destroy()
        if approved:
            self._background(lambda: network_details.connect_hidden(name, password),
                             lambda _result: self.show_page("network"))

    def _forget_network(self, profile):
        dialog = self.Gtk.MessageDialog(
            transient_for=self.window, modal=True, message_type=self.Gtk.MessageType.QUESTION,
            buttons=self.Gtk.ButtonsType.YES_NO,
            text=_("Forget {}? The saved password and settings are removed.").format(
                profile["name"])
            + (" " + _("You will be disconnected.") if profile["active"] else ""))
        approved = dialog.run() == self.Gtk.ResponseType.YES
        dialog.destroy()
        if approved:
            self._background(
                lambda: network_details.forget(profile["uuid"], name=profile["name"]),
                lambda _result: self.show_page("network"))

    def _network_details(self, profile):
        self._background(lambda: network_details.details(profile["uuid"]),
                         self._show_network_details)

    def _show_network_details(self, found):
        Gtk = self.Gtk
        dialog = self._dialog(title=_("Address and DNS: {}").format(found.name),
                            transient_for=self.window, modal=True)
        dialog.add_button(_("Cancel" if found.editable else "Close"), Gtk.ResponseType.CANCEL)
        if found.editable:
            dialog.add_button(_("Apply"), Gtk.ResponseType.OK)
            dialog.set_default_response(Gtk.ResponseType.OK)
        grid = Gtk.Grid(column_spacing=12, row_spacing=8, margin=14)
        dialog.get_content_area().add(grid)
        row = 0
        for label, value in found.current:
            shown = self._label(value)
            shown.set_selectable(True)
            grid.attach(self._label(label), 0, row, 1, 1)
            grid.attach(shown, 1, row, 1, 1)
            row += 1
        if not found.active:
            grid.attach(self._label("Not connected; no address in use."), 0, row, 2, 1)
            row += 1
        if not found.editable:
            grid.attach(self._label("This connection uses settings that only the network "
                                    "editor can change."), 0, row, 2, 1)
            dialog.show_all()
            dialog.run()
            dialog.destroy()
            return
        now = found.settings
        automatic = Gtk.RadioButton.new_with_label_from_widget(None, _("Address automatic (DHCP)"))
        manual = Gtk.RadioButton.new_with_label_from_widget(automatic, _("Fixed address"))
        manual.set_active(now.manual)
        grid.attach(automatic, 0, row, 2, 1)
        grid.attach(manual, 0, row + 1, 2, 1)
        row += 2
        entries = {}
        for key, label, value, hint in (
                ("address", "Address with prefix", now.address, "192.168.1.20/24"),
                ("gateway", "Gateway", now.gateway, "192.168.1.1"),
                ("dns", "DNS servers", ", ".join(now.dns), _("automatic"))):
            entry = Gtk.Entry(hexpand=True)
            entry.set_max_length(300)
            entry.set_text(value)
            entry.set_placeholder_text(hint)
            entry.set_activates_default(True)
            entry.get_accessible().set_name(_(label))
            grid.attach(self._label(label), 0, row, 1, 1)
            grid.attach(entry, 1, row, 1, 1)
            entries[key] = entry
            row += 1

        def follow(_widget=None):
            for key in ("address", "gateway"):
                entries[key].set_sensitive(manual.get_active())

        manual.connect("toggled", follow)
        follow()
        problem = self._label("")
        grid.attach(problem, 0, row, 2, 1)
        dialog.show_all()
        (manual if now.manual else automatic).grab_focus()
        wanted = None
        while wanted is None and dialog.run() == Gtk.ResponseType.OK:
            try:
                wanted = network_details.parse_settings(
                    manual=manual.get_active(),
                    **{key: entry.get_text() for key, entry in entries.items()})
            except backend.SettingsError as exc:
                problem.set_text(_(str(exc)))
        dialog.destroy()
        if wanted is not None and wanted != now:
            self._background(lambda: network_details.apply(found.uuid, wanted, expected=now),
                             lambda _result: self.show_page("network"))

    def _new_enterprise_wifi(self):
        Gtk = self.Gtk
        dialog = self._dialog(title="Add enterprise Wi-Fi", transient_for=self.window,
                            modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                           "Save profile", Gtk.ResponseType.OK)
        grid = Gtk.Grid(column_spacing=12, row_spacing=10, margin=14)
        dialog.get_content_area().add(grid)

        def field(row, label, placeholder=""):
            entry = Gtk.Entry()
            entry.set_max_length(253)
            entry.set_placeholder_text(placeholder)
            entry.get_accessible().set_name(label)
            grid.attach(self._label(label), 0, row, 1, 1)
            grid.attach(entry, 1, row, 1, 1)
            return entry

        ssid = field(0, "Wi-Fi SSID", "Campus-WiFi")
        username = field(1, "Network username", "username@institution.edu")
        domain = field(2, "RADIUS server domain", "radius.institution.edu")
        ca = field(3, "CA certificate (optional)", "Absolute path, otherwise system CAs")
        grid.attach(self._label("Authentication"), 0, 4, 1, 1)
        method = Gtk.ComboBoxText()
        for identifier, label in (("peap-mschapv2", "PEAP / MSCHAPv2"),
                                  ("ttls-pap", "TTLS / PAP"),
                                  ("ttls-mschapv2", "TTLS / MSCHAPv2")):
            method.append(identifier, label)
        method.set_active_id("peap-mschapv2")
        method.get_accessible().set_name("Enterprise EAP authentication method")
        grid.attach(method, 1, 4, 1, 1)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        confirmed = dialog.run() == Gtk.ResponseType.OK
        values = (ssid.get_text(), username.get_text(), domain.get_text(),
                  ca.get_text().strip(), method.get_active_id()) if confirmed else None
        dialog.destroy()
        if values is None:
            return
        network, identity, server_domain, cert, selection = values
        choices = {"peap-mschapv2": ("peap", "mschapv2"),
                   "ttls-pap": ("ttls", "pap"),
                   "ttls-mschapv2": ("ttls", "mschapv2")}
        if selection not in choices:
            self._state("Choose an enterprise authentication method")
            return
        eap, inner = choices[selection]
        self._background(lambda: network_enrollment.create_enterprise_wifi(
            ssid=network, identity=identity, domain=server_domain,
            ca_certificate=cert, eap=eap, inner=inner),
            lambda _result: self.show_page("network"))

    def _enterprise_password(self, profile):
        self._background(lambda: network_enrollment.enterprise_password_ready(profile["uuid"]),
                         lambda _result: self._prompt_enterprise_password(profile))

    def _prompt_enterprise_password(self, profile):
        Gtk = self.Gtk
        dialog = self._dialog(title="Enterprise Wi-Fi password", transient_for=self.window,
                            modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                           "Connect", Gtk.ResponseType.OK)
        dialog.get_content_area().add(self._label("Password for " + profile["name"] +
                                                  " (not saved)"))
        password_entry = Gtk.Entry()
        password_entry.set_visibility(False)
        password_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        password_entry.set_max_length(512)
        password_entry.set_activates_default(True)
        password_entry.get_accessible().set_name("Enterprise network password")
        dialog.get_content_area().add(password_entry)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        approved = dialog.run() == Gtk.ResponseType.OK
        secret = password_entry.get_text() if approved else None
        password_entry.set_text("")
        dialog.destroy()
        if secret is None:
            return
        self._background(lambda: network_enrollment.connect_enterprise_wifi(
            profile["uuid"], secret, expected_active=profile["active"]),
            lambda _result: self.show_page("network"))

    def _import_vpn(self):
        Gtk = self.Gtk
        chooser = Gtk.FileChooserDialog(
            title="Import VPN configuration", transient_for=self.window,
            action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                            "Import profile", Gtk.ResponseType.OK)
        chooser.set_local_only(True)
        selection = Gtk.FileFilter()
        selection.set_name("OpenVPN (*.ovpn) / WireGuard (*.conf)")
        selection.add_pattern("*.ovpn")
        selection.add_pattern("*.conf")
        chooser.add_filter(selection)
        chosen = chooser.get_filename() if chooser.run() == Gtk.ResponseType.OK else None
        chooser.destroy()
        if chosen:
            self._background(lambda: network_enrollment.import_vpn_profile(chosen),
                             lambda _result: self.show_page("network"))

    def _audio(self):
        self._button("Refresh devices and players", lambda: self.show_page("sound" if self.meridian else "audio"), sheet="above")

        def collect():
            # Both services are optional; failure of one must not hide the other.
            def read(reader):
                try:
                    return reader()
                except Exception as exc:
                    return exc

            return (read(audio_devices.inspect), read(media.read_media_players),
                    read(audio_devices.playback_streams), read(audio_devices.default_levels))

        def present(snapshot):
            inventory, players, stream_state, levels = snapshot
            self._state("Current audio and media state")
            tabs: dict[str, object] = {}
            page_box = self.content
            if self.cards:
                tabs = self._audio_tabs()
            else:
                self._text("Playback and recording devices", css="ricespice-section")

            def into(kind):
                if tabs:
                    self.content = tabs[kind]

            into("sink")
            if isinstance(inventory, Exception):
                self._text(f"Audio devices unavailable: {inventory}", css="ricespice-note")
            else:
                for kind, key, title in (("sink", "outputs", "Output"),
                                         ("source", "inputs", "Microphone")):
                    into(kind)
                    if not tabs:
                        self._text(title, css="ricespice-section")
                    options = inventory[key]
                    if not options:
                        self._text("No devices available", css="ricespice-note")
                        continue
                    combo = self.Gtk.ComboBoxText()
                    for option in options:
                        combo.append(option["name"], option["description"] or option["name"])
                    current = next((item["name"] for item in options if item["default"]), None)
                    if current:
                        combo.set_active_id(current)
                    self.content.pack_start(combo, False, False, 0)

                    def apply(kind=kind, widget=combo, before=current):
                        name = widget.get_active_id()
                        if name is None:
                            self._state("Select an available device first")
                            return
                        self._background(
                            lambda: audio_devices.set_default(kind, name, expected_current=before),
                            lambda _result: self.show_page("sound" if self.meridian else "audio"))

                    if self.cards:
                        # Big Sur: choosing a device makes it the default at once.
                        combo.connect("changed", lambda _c, run=apply: run())
                    else:
                        self._button(f"Set default {title.lower()}", apply, primary=True)

            if not tabs:
                self._text("Master volume", css="ricespice-section")
            if isinstance(levels, Exception):
                self._text(f"Volume unavailable: {levels}", css="ricespice-note")
            else:
                for kind, key, title in (("sink", "output", "Output volume"),
                                         ("source", "input", "Microphone volume")):
                    into(kind)
                    level = levels[key]
                    self._text(f"{title}: {level['volume']}%"
                               + (" · Muted" if level["mute"] else ""), css="ricespice-note")
                    scale = self.Gtk.Scale.new_with_range(
                        self.Gtk.Orientation.HORIZONTAL, 0, 100, 5)
                    scale.set_value(min(level["volume"], 100))
                    scale.get_accessible().set_name(title)
                    self.content.pack_start(scale, False, False, 0)

                    def apply_level(kind=kind, scale=scale, before=level["volume"]):
                        def change():
                            result = audio_devices.set_default_level(
                                kind, int(scale.get_value()), expected=before)
                            if kind == "sink":
                                system_sounds.play("volume")  # no-op unless the switch is on
                            return result

                        self._background(change, lambda _result: self.show_page("sound" if self.meridian else "audio"))

                    def toggle_mute(kind=kind, before=level["mute"]):
                        self._background(
                            lambda: audio_devices.set_default_mute(
                                kind, not before, expected=before),
                            lambda _result: self.show_page("sound" if self.meridian else "audio"))

                    if self.cards:
                        # Big Sur: the slider applies when it is let go (or a key is released).
                        scale.connect("button-release-event",
                                      lambda *_a, run=apply_level: run() or False)
                        scale.connect("key-release-event",
                                      lambda *_a, run=apply_level: run() or False)
                    else:
                        self._button("Apply " + title.lower(), apply_level)
                    self._button(("Unmute " if level["mute"] else "Mute ")
                                 + title.split()[0].lower(), toggle_mute)
                    if tabs and kind == "sink":
                        self._audio_balance()
                if tabs:
                    self._audio_meter_row(levels)

            into("sink")
            self._text("Volume and output per application", css="ricespice-section")
            if isinstance(stream_state, Exception):
                self._text(f"Application playback controls unavailable: {stream_state}",
                           css="ricespice-note")
            elif not stream_state["streams"]:
                self._text("No active playback streams. Start audio in an application "
                           "and refresh this page.", css="ricespice-note")
            else:
                for stream in stream_state["streams"]:
                    self._text(f"{stream['label']} · {stream['volume']}%"
                               + (" · Muted" if stream["mute"] else ""),
                               css="ricespice-section")
                    # A stream index alone can be recycled after a client exits.
                    # Do not present mutable controls without an independently
                    # verified PulseAudio/PipeWire client from the live inventory.
                    if type(stream.get("client")) is not int:
                        self._text("This stream has no verifiable audio client. "
                                   "Controls are unavailable; refresh after reconnecting.",
                                   css="ricespice-note")
                        continue
                    choices = self.Gtk.ComboBoxText()
                    choices.get_accessible().set_name(stream["label"] + " output device")
                    for sink in stream_state["outputs"]:
                        choices.append(sink["name"], sink["description"] or sink["name"])
                        if sink["index"] == stream["sink"]:
                            choices.set_active_id(sink["name"])
                    self.content.pack_start(choices, False, False, 0)
                    def apply_output(entry=stream, combo=choices):
                        # GTK widgets must only be read on the UI thread.
                        selected = combo.get_active_id()
                        if selected is None:
                            self._state("Choose an output device for " + entry["label"])
                            return
                        self._background(
                            lambda: audio_devices.set_stream_output(
                                entry["index"], selected, expected_sink=entry["sink"],
                                expected_client=entry["client"]),
                            lambda _result: self.show_page("sound" if self.meridian else "audio"))

                    self._button("Move " + stream["label"] + " to selected output",
                                 apply_output)
                    levels = self.Gtk.ComboBoxText()
                    levels.get_accessible().set_name(stream["label"] + " stream volume")
                    for percent in range(0, 151, 10):
                        levels.append(str(percent), f"{percent}%")
                    if stream["volume"] in range(0, 151, 10):
                        levels.set_active_id(str(stream["volume"]))
                    self.content.pack_start(levels, False, False, 0)

                    def apply_volume(entry=stream, widget=levels):
                        value = widget.get_active_id()
                        if value is None:
                            self._state("Choose a volume level (0–150%)")
                            return
                        self._background(lambda: audio_devices.set_stream_volume(
                            entry["index"], int(value), expected=entry["volume"],
                            expected_client=entry["client"]),
                            lambda _result: self.show_page("sound" if self.meridian else "audio"))

                    self._button("Set " + stream["label"] + " volume", apply_volume)
                    self._button(("Unmute " if stream["mute"] else "Mute ") + stream["label"],
                                 lambda entry=stream: self._background(
                                     lambda: audio_devices.set_stream_mute(
                                         entry["index"], not entry["mute"],
                                         expected=entry["mute"],
                                         expected_client=entry["client"]),
                                     lambda _result: self.show_page("sound" if self.meridian else "audio")))
            if getattr(self, "luna", False):
                self._rice_sound_controls()
            self._text("Now playing", css="ricespice-section")
            if isinstance(players, Exception):
                self._text("Media session unavailable: " + str(players), css="ricespice-note")
            elif not players:
                self._text("No MPRIS-compatible media player is running.",
                           css="ricespice-note")
            else:
                for player in players:
                    description = f"{player.label} · {player.title}"
                    if player.artist:
                        description += f" — {player.artist}"
                    self._text(description + f" · {player.status}")
                    controls = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL,
                                            spacing=8)
                    self.content.pack_start(controls, False, False, 0)
                    for title, command, enabled in (
                        ("Previous", "Previous", player.can_previous),
                        ("Pause" if player.status == "Playing" else "Play",
                         "PlayPause", player.can_play_pause),
                        ("Next", "Next", player.can_next),
                    ):
                        button = self._button(
                            f"{title} · {player.label}",
                            lambda bus=player.bus_name, action=command: self._background(
                                lambda: media.media_action(bus, action),
                                lambda _result: self.show_page("sound" if self.meridian else "audio")),
                            parent=controls)
                        button.set_sensitive(enabled)
            self.content = page_box
            self._show_content()

        self._background(collect, present)

    def _audio_tabs(self):
        """Big Sur Sound pane: Output / Input / Sound Effects tabs (Meridian)."""
        Gtk = self.Gtk
        notebook = Gtk.Notebook()
        notebook.set_name("meridian-sound-tabs")
        boxes = {}
        for kind, label in (("sink", "Output"), ("source", "Input"), ("effects", "Sound Effects")):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            box.set_border_width(12)
            boxes[kind] = box
            notebook.append_page(box, Gtk.Label(label=_(label)))
        self.content.pack_start(notebook, True, True, 0)
        self.content = boxes["effects"]
        self._sound_effects()
        self._mic_meter_stop()
        notebook.connect("switch-page", lambda _nb, _page, index: self._audio_tab_changed(index))
        boxes["sink"].connect("destroy", lambda *_a: self._mic_meter_stop())
        self._audio_notebook = notebook
        return boxes

    def _rice_look(self):
        return "luna" if self.luna else "meridian" if self.meridian else "win10" if self.win10 else None

    def _rice_sound_controls(self):
        """On/off, volume and a sample for this rice's own system sounds (rice_sounds)."""
        Gtk = self.Gtk
        look = self._rice_look()
        if look is None:
            return
        try:
            current = rice_sounds.load(look)
        except Exception as exc:  # noqa: BLE001 - shown as an honest state
            self._text(f"System sounds unavailable: {exc}", css="ricespice-note")
            return
        # The Luna property sheet files this section under its Sounds tab by title.
        self._text("Sound effects" if self.luna else "System sounds", css="ricespice-section")
        self._text("Login, logout, error, notification, emptying the Recycle Bin and "
                   "plugging or removing a drive each have their own sound in this rice."
                   if (self.win10 or self.luna) else
                   "Login, logout, error, notification, emptying the Trash and "
                   "plugging or removing a drive each have their own sound in this rice.",
                   css="ricespice-note")
        if rice_sounds.player() is None:
            self._text("No sound player found (install pipewire-bin or pulseaudio-utils). "
                       "Settings are saved but nothing can be played.", css="ricespice-note")
        check = Gtk.CheckButton.new_with_label(_("Play system sounds"))
        check.set_active(bool(current["enabled"]))
        check.get_accessible().set_name("Play system sounds")
        check.connect("toggled", lambda widget: self._background(
            lambda: rice_sounds.save(look, enabled=widget.get_active()),
            lambda result: self._state(str(result) if isinstance(result, Exception)
                                       else "System sounds saved")))
        self.content.pack_start(check, False, False, 0)
        self._text("System sound volume", css="ricespice-section")
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        scale.set_value(current["volume"])
        scale.get_accessible().set_name("System sound volume")
        self.content.pack_start(scale, False, False, 0)

        def save_volume(widget=scale):
            value = int(widget.get_value())
            self._background(lambda: rice_sounds.save(look, volume=value),
                             lambda result: self._state(
                                 f"{_('System sound volume')}: {result['volume']}%"
                                 if not isinstance(result, Exception) else str(result)))

        scale.connect("button-release-event", lambda *_a: save_volume() or False)
        scale.connect("key-release-event", lambda *_a: save_volume() or False)

        def play_sample(_widget=None):
            value = int(scale.get_value())
            ok = rice_sounds.play("login", look, force=True,
                                  settings=lambda _look: {"enabled": True, "volume": value})
            self._state("Playing the sample sound" if ok else
                        ("System sound volume is 0" if value == 0 else
                         "No sound player or sound file found"))

        self._button("Play sample", play_sample)

    def _sound_effects(self):
        """Sound Effects tab: alert volume, play test, switches for the sounds that are wired."""
        Gtk = self.Gtk
        self._rice_sound_controls()
        try:
            current = system_sounds.load()
        except Exception as exc:  # noqa: BLE001 - shown as an honest state
            self._text(f"Sound effects unavailable: {exc}", css="ricespice-note")
            return
        player = system_sounds.player()
        self._text("Alert sound and alert volume", css="ricespice-section")
        if player is None:
            self._text("No sound player found (install pipewire-bin or pulseaudio-utils). "
                       "Settings are saved but nothing can be played.", css="ricespice-note")
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        scale.set_value(current["alert_volume"])
        scale.get_accessible().set_name("Alert volume")
        self.content.pack_start(scale, False, False, 0)

        def save_volume(widget=scale):
            value = int(widget.get_value())
            self._background(lambda: system_sounds.save({"alert_volume": value}),
                             lambda result: self._state(
                                 f"{_('Alert volume')}: {result['alert_volume']}%"
                                 if not isinstance(result, Exception) else str(result)))

        scale.connect("button-release-event", lambda *_a: save_volume() or False)
        scale.connect("key-release-event", lambda *_a: save_volume() or False)

        def play_test(_widget=None):
            value = int(scale.get_value())
            ok = system_sounds.play("alert", force=True,
                                    settings=lambda: {**current, "alert_volume": value})
            self._state("Playing the alert sound" if ok else
                        ("Alert volume is 0" if value == 0 else "No sound player or sound file found"))

        self._button("Play alert sound", play_test)
        self._text("Sound effects", css="ricespice-section")
        look = self._rice_look()
        if look is not None:
            wired_events = (
                ("login", "Play sound on login"),
                ("logout", "Play sound on logout"),
                ("notification", "Play sound for notifications"),
                ("empty-trash", "Play sound when emptying Trash"),
                ("error", "Play sound for errors"),
                ("device-in", "Play sound when connecting a device"),
                ("device-out", "Play sound when removing a device"),
                ("screenshot", "Play a sound when a screenshot is taken"),
                ("volume", "Play feedback when the output volume is changed"),
            )
            for event_name, label in wired_events:
                check = Gtk.CheckButton.new_with_label(_(label))
                check.set_active(rice_sounds.event_enabled(look, event_name))
                check.get_accessible().set_name(label)
                check.connect("toggled", lambda widget, ev=event_name: self._background(
                    lambda: rice_sounds.save_event(look, ev, widget.get_active()),
                    lambda result: self._state(str(result) if isinstance(result, Exception)
                                               else "Sound effects saved")))
                self.content.pack_start(check, False, False, 0)
        else:
            for key, label in (("screenshot", "Play a sound when a screenshot is taken"),
                               ("volume_feedback", "Play feedback when the output volume is changed")):
                check = Gtk.CheckButton.new_with_label(_(label))
                check.set_active(bool(current[key]))
                check.get_accessible().set_name(label)
                check.connect("toggled", lambda widget, key=key: self._background(
                    lambda: system_sounds.save({key: widget.get_active()}),
                    lambda result: self._state(str(result) if isinstance(result, Exception)
                                               else "Sound effects saved")))
                self.content.pack_start(check, False, False, 0)

    def _audio_tab_changed(self, index):
        if index != 1:
            self._mic_meter_stop()
        elif getattr(self, "_mic_bar", None) is not None:
            self._mic_meter_start()

    def _audio_balance(self):
        """Left/right balance for a stereo default output (real pactl, honest otherwise)."""
        def present_balance(info):
            if isinstance(info, Exception) or not info["available"]:
                reason = str(info) if isinstance(info, Exception) else info["reason"]
                self._text(f"Balance unavailable: {reason}", css="ricespice-note")
                return
            self._text("Balance", css="ricespice-note")
            scale = self.Gtk.Scale.new_with_range(self.Gtk.Orientation.HORIZONTAL, -100, 100, 5)
            scale.set_value(info["balance"])
            scale.add_mark(0, self.Gtk.PositionType.BOTTOM, None)
            scale.get_accessible().set_name("Balance (left to right)")
            self.content.pack_start(scale, False, False, 0)
            def apply_balance(before=info["balance"], widget=scale):
                self._background(
                    lambda: audio_devices.set_default_balance(int(widget.get_value()),
                                                              expected=before),
                    lambda _result: self.show_page("sound" if self.meridian else "audio"))

            if self.cards:
                scale.connect("button-release-event", lambda *_a: apply_balance() or False)
                scale.connect("key-release-event", lambda *_a: apply_balance() or False)
            else:
                self._button("Apply balance", apply_balance)

        # A holder keeps the row where it belongs although the read is asynchronous.
        holder = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=8)
        self.content.pack_start(holder, False, False, 0)

        def read():
            try:
                return audio_devices.default_balance()
            except Exception as exc:  # noqa: BLE001 - shown as an honest state
                return exc

        def deliver(info):
            previous, self.content = self.content, holder
            try:
                present_balance(info)
            finally:
                self.content = previous
            if self.cards:
                self._meridian_rowify(holder)
            holder.show_all()

        self._background(read, deliver)

    def _audio_meter_row(self, levels):
        """Live microphone level (real capture while the Input tab is open)."""
        self.content = self._audio_notebook.get_nth_page(1)
        self._text("Input level", css="ricespice-section")
        if isinstance(levels, Exception) or shutil.which("parec") is None:
            self._text("Level meter unavailable: "
                       + ("no audio server" if isinstance(levels, Exception) else "parec is not installed"),
                       css="ricespice-note")
            self._mic_bar = None
            return
        bar = self.Gtk.LevelBar()
        bar.set_min_value(0.0)
        bar.set_max_value(1.0)
        bar.get_accessible().set_name("Microphone input level")
        self.content.pack_start(bar, False, False, 0)
        self._mic_bar = bar
        self._text("The microphone is only listened to while this tab is open and the meter runs. "
                   "Nothing is recorded or saved.", css="ricespice-note")

    def _mic_meter_start(self):
        import subprocess as sp
        if getattr(self, "_mic_proc", None) is not None or getattr(self, "_mic_bar", None) is None:
            return
        try:
            proc = sp.Popen(
                ["parec", "--device=@DEFAULT_SOURCE@", "--format=s16le", "--rate=8000",
                 "--channels=1", "--latency-msec=40"],
                stdout=sp.PIPE, stderr=sp.DEVNULL)
        except OSError as exc:
            self._state(f"Level meter unavailable: {exc}")
            return
        self._mic_proc = proc
        GLib = self.GLib

        def on_data(fd, _cond):
            if getattr(self, "_mic_proc", None) is not proc:
                return False
            try:
                chunk = os.read(fd, 1600)
            except OSError:
                chunk = b""
            if not chunk:
                self._mic_meter_stop()
                return False
            peak = audio_devices.peak_fraction(chunk)
            bar = getattr(self, "_mic_bar", None)
            if bar is not None:
                bar.set_value(max(peak, bar.get_value() * 0.8))
            return True

        os.set_blocking(proc.stdout.fileno(), False)
        self._mic_watch = GLib.io_add_watch(proc.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                                            GLib.IOCondition.IN | GLib.IOCondition.HUP, on_data)

    def _mic_meter_stop(self):
        proc = getattr(self, "_mic_proc", None)
        self._mic_proc = None
        watch = getattr(self, "_mic_watch", None)
        self._mic_watch = None
        if watch:
            try:
                self.GLib.source_remove(watch)
            except Exception:  # noqa: BLE001 - already gone
                pass
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=1)
            except Exception:  # noqa: BLE001
                proc.kill()
            if proc.stdout:
                proc.stdout.close()
        bar = getattr(self, "_mic_bar", None)
        if bar is not None:
            bar.set_value(0.0)

    def _pair_bluetooth(self, device, adapter):
        prompt = _PairingPrompt(self, device["label"])
        self._background(
            lambda: backend.pair_bluetooth(device["address"], prompt, adapter=adapter),
            lambda _result: self.show_page("bluetooth"))

    def _bluetooth(self):
        self._button("Refresh Bluetooth devices", lambda: self.show_page("bluetooth"),
                     sheet="above")

        def present(inventory):
            if isinstance(inventory, Exception):
                self._text("Bluetooth adapter", css="ricespice-section")
                self._text(denial_or_error_text(inventory), css="ricespice-note")
                self._show_content()
                return
            powered = inventory["powered"]
            self._state("Bluetooth adapter: on" if powered else "Bluetooth adapter: off")
            if getattr(self, "luna", False):  # (unit tests drive this with a stand-in page)
                self._text("Bluetooth adapter", css="ricespice-section")
            self._button("Turn Bluetooth off" if powered else "Turn Bluetooth on",
                         lambda: self._background(
                             lambda: backend.set_bluetooth_power(
                                 not powered, expected=powered,
                                 expected_adapter=inventory["adapter"]),
                             lambda _result: self.show_page("bluetooth")), primary=True)
            if powered:
                self._button("Scan for nearby devices (6 s)",
                             lambda: self._background(
                                 lambda: backend.scan_bluetooth(6),
                                 lambda _result: self.show_page("bluetooth")))
            self._text("Known devices", css="ricespice-section")
            if not inventory["devices"]:
                self._text("No known devices. Click Scan to discover nearby Bluetooth devices.",
                           css="ricespice-note")
            for device in inventory["devices"]:
                if device["connected"]:
                    state = _("connected")
                elif device["paired"]:
                    state = _("disconnected")
                else:
                    state = _("not paired")
                self._text(f"{device['label']} · {state}")
                if powered:
                    row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
                    if device["paired"]:
                        conn_btn = self.Gtk.Button(
                            label=_("Disconnect" if device["connected"] else "Connect"))
                        conn_btn.connect(
                            "clicked",
                            lambda _w, d=device: self._background(
                                lambda: backend.set_bluetooth_connection(
                                    d["address"], not d["connected"],
                                    expected=d["connected"],
                                    expected_adapter=inventory["adapter"]),
                                lambda _result: self.show_page("bluetooth")))
                        rem_btn = self.Gtk.Button(label=_("Remove"))
                        rem_btn.connect(
                            "clicked",
                            lambda _w, d=device: self._background(
                                lambda: backend.remove_bluetooth(d["address"]),
                                lambda _result: self.show_page("bluetooth")))
                        row.pack_start(conn_btn, False, False, 0)
                        row.pack_start(rem_btn, False, False, 0)
                    else:
                        pair_btn = self.Gtk.Button(label=_("Pair and connect"))
                        pair_btn.connect(
                            "clicked",
                            lambda _w, d=device: self._pair_bluetooth(d, inventory["adapter"]))
                        row.pack_start(pair_btn, False, False, 0)
                    self.content.pack_start(row, False, False, 0)
            self._show_content()

        self._background(_or_error(backend.bluetooth_snapshot), present)

    def _meridian_bluetooth(self) -> None:
        """Bluetooth: power switch, known and nearby devices, battery level where BlueZ has it."""
        self._button("Refresh Bluetooth devices", lambda: self.show_page("bluetooth"),
                     sheet="above")
        power_card = self._meridian_card("Bluetooth")
        devices_card = self._meridian_card("Devices")

        def present(inventory):
            if isinstance(inventory, Exception):
                power_card.pack_start(self._label(denial_or_error_text(inventory),
                                                  css="ricespice-note"), False, False, 0)
                devices_card.hide()
                self._show_content()
                return
            powered = inventory["powered"]
            switch = self.Gtk.Switch()
            switch.set_active(powered)
            switch.get_accessible().set_name(_("Bluetooth"))
            switch.connect("notify::active", lambda sw, _p: self._background(
                lambda: backend.set_bluetooth_power(
                    sw.get_active(), expected=powered, expected_adapter=inventory["adapter"]),
                lambda _r: self.show_page("bluetooth")))
            self._meridian_row(
                power_card, "Bluetooth", switch,
                subtitle=_("On: this computer can be found and connect to devices")
                if powered else _("Off"))
            if not powered:
                self._meridian_row(devices_card, "Bluetooth is off", self.Gtk.Label(label=""),
                                   subtitle="Turn Bluetooth on to see and connect devices.")
            else:
                scan = self.Gtk.Button(label=_("Scan (6 s)"))
                scan.connect("clicked", lambda _b: self._background(
                    lambda: backend.scan_bluetooth(6), lambda _r: self.show_page("bluetooth")))
                self._meridian_row(devices_card, "Nearby devices", scan,
                                   subtitle="Searches for devices that are in pairing mode.")
                if not inventory["devices"]:
                    self._meridian_row(devices_card, "No devices", self.Gtk.Label(label=""),
                                       subtitle="Put a device in pairing mode, then scan.")
            for device in inventory["devices"] if powered else ():
                if device["connected"]:
                    state = _("Connected")
                elif device["paired"]:
                    state = _("Not connected")
                else:
                    state = _("Not paired")
                if device.get("battery") is not None:
                    state += f"  ·  {_('Battery')} {device['battery']}%"
                controls = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
                if device["paired"]:
                    connect = self.Gtk.Button(
                        label=_("Disconnect" if device["connected"] else "Connect"))
                    connect.connect("clicked", lambda _w, d=device: self._background(
                        lambda: backend.set_bluetooth_connection(
                            d["address"], not d["connected"], expected=d["connected"],
                            expected_adapter=inventory["adapter"]),
                        lambda _r: self.show_page("bluetooth")))
                    forget = self.Gtk.Button(label=_("Remove"))
                    forget.connect("clicked", lambda _w, d=device: self._background(
                        lambda: backend.remove_bluetooth(d["address"]),
                        lambda _r: self.show_page("bluetooth")))
                    controls.pack_start(connect, False, False, 0)
                    controls.pack_start(forget, False, False, 0)
                else:
                    pair = self.Gtk.Button(label=_("Pair and connect"))
                    pair.connect("clicked", lambda _w, d=device: self._pair_bluetooth(
                        d, inventory["adapter"]))
                    controls.pack_start(pair, False, False, 0)
                self._meridian_row(devices_card, device["label"], controls, subtitle=state)
            self._show_content()

        self._background(_or_error(backend.bluetooth_snapshot), present)

    def _energy_policy(self):
        """Lock, screen off, idle suspend, lid and power button (owner-private file)."""
        policy, problem = energy_policy.load()
        wlopm = shutil.which("wlopm")
        if not self.luna:
            self._text("When the computer is idle", css="ricespice-section")
        if problem:
            self._text(problem, css="ricespice-note")
        minutes = ((0, "Never"), (300, "5 minutes"), (600, "10 minutes"), (900, "15 minutes"),
                   (1800, "30 minutes"))
        standby = ((0, "Never"), (900, "15 minutes"), (1800, "30 minutes"), (3600, "1 hour"))
        choices = (
            (None, "Lock the computer after", "lock_s", minutes),
            ("Plugged in", "Turn off the screen after", "screen_off_s", minutes),
            (None, "Stand by after", "suspend_idle_s", standby),
            ("On battery", "Turn off the screen after", "battery_screen_off_s", minutes),
            (None, "Stand by after", "battery_suspend_idle_s", standby),
            ("When the lid or power button is used", "When the lid is closed", "lid",
             (("suspend", "Stand by"), ("nothing", "Do nothing"))),
            (None, "When the power button is pressed", "power_button",
             (("ask", "Ask what to do"), ("suspend", "Stand by"), ("nothing", "Do nothing"))))
        combos = {}

        def make_combo(key, options, label):
            combo = self.Gtk.ComboBoxText()
            combo.get_accessible().set_name(_(label))
            for value, text in options:
                combo.append(str(value), _(text))
            if str(policy[key]) not in {str(v) for v, _l in options}:
                combo.append(str(policy[key]), _("{} (custom)").format(policy[key]))
            combo.set_active_id(str(policy[key]))
            if "screen_off" in key and not wlopm:
                combo.set_sensitive(False)
            else:
                combos[key] = (combo, options)
            return combo

        if self.luna:
            # XP Power Options: one row per timeout, columns "Netzbetrieb" and
            # "Akku" (real energy_policy fields; battery values apply when the
            # session starts on battery).
            Gtk = self.Gtk
            grid_keys = set()
            self._text("Settings for this power scheme", css="ricespice-section")
            grid = Gtk.Grid(column_spacing=14, row_spacing=7)
            grid.get_style_context().add_class("luna-power-grid")
            for column, head in enumerate(cpl.POWER_COLUMNS, start=1):
                header = self._label(head, css="luna-power-column")
                header.set_selectable(False)
                grid.attach(header, column, 0, 1, 1)
            prefixes = ("Plugged in: ", "On battery: ")
            for row, (title, ac_key, battery_key) in enumerate(cpl.POWER_GRID, start=1):
                grid.attach(self._label(title), 0, row, 1, 1)
                for column, key in enumerate((ac_key, battery_key), start=1):
                    grid_keys.add(key)
                    options = standby if "suspend" in key else minutes
                    grid.attach(make_combo(key, options, prefixes[column - 1] + title),
                                column, row, 1, 1)
            self.content.pack_start(grid, False, False, 0)
            if not wlopm:
                self._text("Unavailable: wlopm (screen power control) is not installed, "
                           "so the screen is never turned off.", css="ricespice-note")
            choices = tuple(entry for entry in choices if entry[2] not in grid_keys)
            choices = (("When the computer is idle",) + choices[0][1:],) + choices[1:]
        for heading, title, key, options in choices:
            if heading:
                self._text(heading, css="ricespice-section")
            label = (("Plugged in: " if key == "suspend_idle_s" else
                      "On battery: " if key.startswith("battery_") else "") + title)
            self._text(title, css="ricespice-section" if not heading else "ricespice-note")
            combo = self.Gtk.ComboBoxText()
            combo.get_accessible().set_name(label)
            for value, text in options:
                combo.append(str(value), _(text))
            if str(policy[key]) not in {str(v) for v, _l in options}:
                combo.append(str(policy[key]), _("{} (custom)").format(policy[key]))
            combo.set_active_id(str(policy[key]))
            if "screen_off" in key and not wlopm:
                # Never offer a setting the session cannot honor.
                combo.set_sensitive(False)
                self._text("Unavailable: wlopm (screen power control) is not installed, "
                           "so the screen is never turned off.", css="ricespice-note")
            else:
                combos[key] = (combo, options)
            self.content.pack_start(combo, False, False, 0)
        self._text("Idle timeouts apply immediately in the live session. Lid and power-button "
                   "inhibitors apply from the next RiceBowl login. Locking is also done before every stand by.",
                   css="ricespice-note")

        def apply():
            changes = {}
            for key, (combo, options) in combos.items():
                chosen = combo.get_active_id()
                changes[key] = int(chosen) if key.endswith("_s") else chosen

            def save_and_reload():
                saved = energy_policy.save(changes)
                try:
                    live.request("reload-energy")
                except Exception:
                    pass
                shell_keys.refresh_live()  # the power button follows the choice at once
                return saved

            self._background(save_and_reload,
                             lambda _saved: self.show_page("battery" if self.cards else "power"))

        commit = self._button("Save & apply power options", apply, primary=True,
                              sheet="footer")
        self._luna_sheet_commit(commit, [combo for combo, _options in combos.values()])

    def _launch_action(self, label: str, action: Callable[[], str], done_text: str):
        self._button(label, lambda: self._background(
            action, lambda used: self._state(done_text.format(used))))

    def _region(self):
        self._button("Refresh", lambda: self.show_page("region"))

        def present(snapshot):
            info, layouts = snapshot
            self._text("Language and locale", css="ricespice-section")
            self._text("System locale: " + info["system_locale"], css="ricespice-note")
            if info["session_locale"]:
                self._text("This session: " + info["session_locale"], css="ricespice-note")
            self._text("The locale is shown from systemd-localed. Changing the interface "
                       "language needs installed language packs and is not done here.",
                       css="ricespice-note")
            self._text("Session interface language", css="ricespice-section")
            lang_combo = self.Gtk.ComboBoxText()
            lang_combo.get_accessible().set_name("Session interface language")
            for code in language_prefs.SUPPORTED:
                name = _(language_prefs.LANGUAGE_LABELS[code])
                if code in ui_catalog.PARTIAL_LANGUAGES:
                    name += " ({})".format(_("partly English"))
                lang_combo.append(code, name)
            lang_combo.set_active_id(language_prefs.load())
            self.content.pack_start(lang_combo, False, False, 0)

            def save_lang():
                chosen = lang_combo.get_active_id()
                if chosen is None:
                    return
                language_prefs.save(chosen)
                self._state("Session language saved; applies at next login")

            self._button("Save session language", save_lang)
            self._text("Applies at the next login for this RiceBowl session only; system locale files stay unchanged.",
                       css="ricespice-note")
            self._session_layout(layouts)
            self._input_method()
            self._text("System-wide keyboard layout (all sessions)", css="ricespice-section")
            self._text(f"Current layout: {_(info['layout'])}"
                       + (f" ({info['variant']})" if info["variant"] else "")
                       + f" · {_('console keymap')}: {_(info['console_keymap'])}",
                       css="ricespice-note")
            if layouts is None:
                self._text("No layout list is available from this system.", css="ricespice-note")
            else:
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name("Keyboard layout")
                for layout in layouts:
                    combo.append(layout, layout)
                combo.set_active_id(info["layout"].split(",")[0])
                self.content.pack_start(combo, False, False, 0)

                def apply():
                    chosen = combo.get_active_id()
                    if chosen is None:
                        self._state("Select a keyboard layout first")
                        return
                    self._background(
                        lambda: daily_settings.set_keyboard_layout(
                            chosen, expected=info["layout"]),
                        lambda layout: self._state(
                            f"Keyboard layout set to {layout}; applies at next login"))

                self._button("Apply as system-wide layout", apply, primary=True)
                self._text("Optional. Changes the layout for every session and login, "
                           "including XFCE, and needs administrator authorization. The "
                           "running session keeps its layout until you log in again.",
                           css="ricespice-note")
            self._text("Time zone and clock are on the Date and Time page.", css="ricespice-note")
            self._show_content()

        def collect():
            info = daily_settings.region_snapshot()
            try:
                layouts = daily_settings.keyboard_layouts()
            except backend.SettingsError:
                layouts = None
            return info, layouts

        self._background(collect, present)

    def _session_layout(self, layouts):
        """P1-5: switch the layout of this RiceBowl session only (O-4 default)."""
        self._text("Keyboard layout for this session", css="ricespice-section")
        state = keyboard_layout.status()
        if not state["available"]:
            self._text(state["reason"], css="ricespice-note")
            self._text("Open the Control Panel inside the RiceBowl labwc session to "
                       "switch the layout without logging out.", css="ricespice-note")
            return
        self._text("Current layout: {}".format(state["active"]), css="ricespice-note")
        combo = self.Gtk.ComboBoxText()
        combo.get_accessible().set_name("Keyboard layout for this session")
        choices = list(dict.fromkeys([*state["layouts"], *(layouts or ())]))
        eu_names = {
            "de": "de (Deutsch)", "us": "us (English US)", "gb": "gb (English UK)",
            "fr": "fr (Français)", "es": "es (Español)", "it": "it (Italiano)",
            "pt": "pt (Português)", "nl": "nl (Nederlands)", "pl": "pl (Polski)",
            "ch": "ch (Schweiz)", "at": "at (Österreich)", "be": "be (Belgique/België)",
            "se": "se (Svenska)", "no": "no (Norsk)", "dk": "dk (Dansk)",
            "fi": "fi (Suomi)", "cz": "cz (Čeština)", "ro": "ro (Română)",
        }
        for code in choices:
            combo.append(code, eu_names.get(code, code))
        combo.set_active_id(state["active"])
        self.content.pack_start(combo, False, False, 0)

        def apply():
            chosen = combo.get_active_id()
            if chosen is None:
                self._state("Select a keyboard layout first")
                return
            self._background(
                lambda: keyboard_layout.switch(chosen, available=layouts or None),
                lambda result: (self.show_page("region"), self._state(
                    "Keyboard layout of this session set to {}".format(result["active"]))))

        self._button("Switch layout for this session", apply, primary=True)
        self._text("Applies now and ends with this session; nothing else is changed. "
                   "The taskbar indicator shows the active layout.", css="ricespice-note")
        self._text("Switch key: Ctrl+Alt+K cycles {}".format(", ".join(state["layouts"])),
                   css="ricespice-note")

    def _input_method(self):
        """Audit item 11: pick the input-method framework apps are told about."""
        self._text("Input method for typing other scripts", css="ricespice-section")
        facts = input_method.snapshot()
        have = facts["installed"]
        if not any(have.values()):
            self._text("No input-method program (fcitx5 or IBus) is installed, so "
                       "programs are not told about one. Install fcitx5 or ibus to "
                       "type Chinese, Japanese or Korean.", css="ricespice-note")
        combo = self.Gtk.ComboBoxText()
        combo.get_accessible().set_name("Input method")
        names = {"auto": "Automatic (only what you start at login)", "none": "None",
                 "fcitx5": "fcitx5", "ibus": "IBus"}
        for key, name in names.items():
            suffix = "" if key in ("auto", "none") or have[key] else " (not installed)"
            combo.append(key, _(name) + _(suffix) if suffix else _(name))
        combo.set_active_id(facts["choice"])
        self.content.pack_start(combo, False, False, 0)

        def apply():
            chosen = combo.get_active_id()
            if chosen is None:
                self._state("Select an input method first")
                return
            try:
                input_method.save_choice(chosen)
            except (OSError, ValueError) as error:
                self._state(str(error))
                return
            self._state("Input method saved; applies at next login")

        self._button("Save input method", apply, primary=True)
        if facts["active"]:
            self._text("This session: programs are told to use {}.".format(facts["active"]),
                       css="ricespice-note")
        else:
            self._text("This session: programs are not told about an input method.",
                       css="ricespice-note")
        if facts["notice"]:
            self._text(facts["notice"], css="ricespice-note")
        self._text("Applies at the next login. The chosen program is started with the "
                   "session unless you already start it from Startup applications.",
                   css="ricespice-note")

    def _startup_programs(self):
        """The user's real autostart entries, one check box each (Luna and Phantom)."""
        env = dict(os.environ)
        self._text("Programs that start at login", css="ricespice-section")
        try:
            items = login_items.list_items(env)
        except OSError as exc:
            self._text(f"Startup programs unavailable: {exc}", css="ricespice-note")
            return
        # Entries of other desktops are switched on but can never start here: only counted.
        foreign = [item for item in items if item.note is not None and not item.removable]
        items = [item for item in items if item not in foreign]
        if not items:
            self._text("Nothing starts automatically when you log in.", css="ricespice-note")
        for item in items:
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
            check = self.Gtk.CheckButton(label=item.name)
            check.get_child().set_property("ellipsize", 3)  # Pango: at the end
            check.set_tooltip_text(item.command)
            check.set_active(item.enabled)
            check.connect("toggled", lambda box, file=item.file: self._background(
                lambda: login_items.set_enabled(env, file, box.get_active()),
                lambda _r: self._state("Startup program saved")))
            row.pack_start(check, True, True, 0)
            if item.removable:
                drop = self._button("Remove", lambda file=item.file: self._background(
                    lambda: login_items.remove_item(env, file),
                    lambda _r: self.show_page("defaults")), parent=row)
                drop.get_accessible().set_name(f"{drop.get_label()} {item.name}")
            self.content.pack_start(row, False, False, 0)
            if item.enabled and item.note is not None:
                self._text(f"{_('Will not start')}: {_(item.note)}", css="ricespice-note")
        if foreign:
            self._text(_("{} more entries belong to other desktops or are already part of "
                         "RiceBowl; they do not start here.").format(len(foreign)),
                       css="ricespice-note")
        row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        name = self.Gtk.Entry(placeholder_text=_("Name"), width_chars=14)
        name.get_accessible().set_name(_("Startup program name"))
        command = self.Gtk.Entry(placeholder_text=_("Command, e.g. foot"))
        command.get_accessible().set_name(_("Startup program command"))
        row.pack_start(name, False, False, 0)
        row.pack_start(command, True, True, 0)
        self._button("Add", lambda: self._background(
            lambda: login_items.add_item(env, name.get_text(), command.get_text()),
            lambda _r: self.show_page("defaults")), parent=row)
        self.content.pack_start(row, False, False, 0)

    def _defaults(self):
        self._button("Refresh", lambda: self.show_page("defaults"), sheet="above")
        self._text("Choose which installed program opens web links, e-mail, folders and "
                   "the terminal. Recommended programs appear first, followed by all other "
                   "installed applications. Saved to ~/.config/mimeapps.list; other entries stay.",
                   css="ricespice-note", sheet="above")

        search = self.Gtk.Entry()
        search.set_placeholder_text("Filter programs...")
        search.get_accessible().set_name("Filter programs")
        self.content.pack_start(search, False, False, 0)
        if self._luna_sheet is not None:
            self._luna_sheet_marks[search] = "above"  # the filter applies to every tab

        def present(info):
            role_combos = []

            def populate(combo, candidates, current, query):
                selected = combo.get_active_id() or current
                combo.remove_all()
                needle = query.strip().casefold()
                for candidate in candidates:
                    if needle and needle not in candidate["name"].casefold() \
                            and needle not in candidate["id"].casefold():
                        continue
                    prefix = "★ " if candidate.get("recommended") else ""
                    combo.append(candidate["id"], f"{prefix}{candidate['name']}")
                if selected:
                    combo.set_active_id(selected)

            for row in info["roles"]:
                self._text(row["label"], css="ricespice-section")
                if not row["candidates"]:
                    self._state(f"No {row['label'].lower()} is installed.")
                    continue
                self._text("Current: " + (row["current_name"] or "not set"),
                           css="ricespice-note")
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name(row["label"])
                populate(combo, row["candidates"], row["current"], search.get_text())
                role_combos.append((combo, row["candidates"], row["current"]))
                self.content.pack_start(combo, False, False, 0)

                def apply(row=row, combo=combo):
                    chosen = combo.get_active_id()
                    if chosen is None:
                        self._state("Select a program first")
                        return
                    self._background(
                        lambda: default_apps.set_default(
                            row["role"], chosen, expected=row["current"]),
                        lambda name: (self._state(f"{row['label']} set to {name}"),
                                      self.show_page("defaults")))

                self._button("Set " + row["label"].lower(), apply, primary=True)

            search.connect(
                "changed",
                lambda entry: [
                    populate(combo, candidates, current, entry.get_text())
                    for combo, candidates, current in role_combos
                ],
            )
            self._startup_programs()
            self._show_content()

        self._background(default_apps.snapshot, present)

    def _keybinds(self):
        if self.phantom:
            self._phantom_keybinds()
            return
        self._button("Refresh", lambda: self.show_page("keybinds"), sheet="above")
        if self.luna:
            self._text("About shortcut syntax", css="ricespice-section")
        self._text(
            "Customize session keyboard shortcuts using labwc key syntax "
            "(modifiers C=Ctrl, A=Alt, S=Shift, W=Super, e.g. W-e or Super_L; "
            "leave empty to disable). Saved to ~/.config/ricebowl/hotkeys.json "
            "and applied live without touching ~/.config/labwc.",
            css="ricespice-note",
        )
        self._text(window_tiles.HINT, css="ricespice-note")
        rows = luna_hotkeys.snapshot()
        if self.luna:
            self._text("Session shortcuts", css="ricespice-section")
        entries: dict[str, object] = {}
        for row in rows:
            box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            label_text = _(row["label"])
            if not row["available"]:
                label_text += " " + _("(not installed)")
            label = self.Gtk.Label(label=f"{label_text}  [{_('default')}: {row['default']}]")
            label.set_xalign(0.0)
            label.set_hexpand(True)
            box.pack_start(label, True, True, 0)

            entry = self.Gtk.Entry()
            entry.set_text(row["key"])
            entry.set_width_chars(18)
            entry.get_accessible().set_name(label_text)
            entries[row["id"]] = entry
            box.pack_start(entry, False, False, 0)

            reset_btn = self.Gtk.Button.new_with_label("Reset")
            reset_btn.connect("clicked", lambda _b, e=entry, d=row["default"]: e.set_text(d))
            box.pack_start(reset_btn, False, False, 0)

            disable_btn = self.Gtk.Button.new_with_label("Disable")
            disable_btn.connect("clicked", lambda _b, e=entry: e.set_text(""))
            box.pack_start(disable_btn, False, False, 0)

            self.content.pack_start(box, False, False, 0)

        def save_and_apply():
            overrides = {hid: widget.get_text() for hid, widget in entries.items()}
            try:
                reconfigured = luna_hotkeys.apply_overrides(overrides)
            except ValueError as error:
                self._state(str(error))
                return
            self._input_notice = ("Keyboard shortcuts saved and applied to running labwc."
                                  if reconfigured else
                                  "Keyboard shortcuts saved to ~/.config/ricebowl/hotkeys.json.")
            if self._luna_sheet is not None:
                # Re-render from the saved file (the sheet's OK closes after this).
                self.show_page("keybinds")
            else:
                self._state(self._input_notice)
                self._input_notice = None

        def reset_all():
            for row in rows:
                entries[row["id"]].set_text(row["default"])
            save_and_apply()

        commit = self._button("Save and apply shortcuts", save_and_apply, primary=True,
                              sheet="footer")
        self._luna_sheet_commit(commit, list(entries.values()))
        self._button("Reset all to defaults", reset_all)
        notice, self._input_notice = getattr(self, "_input_notice", None), None
        if notice:
            self._state(notice)

    def _users(self):
        self._button("Refresh", lambda: self.show_page("users"), sheet="above")

        def collect():
            info = daily_settings.users_snapshot()
            fp = None
            if self.luna:
                from . import fingerprint
                fp = fingerprint.status(user=info.get("user"))
            return info, fp

        def present(snapshot):
            info, fp = snapshot
            self._text(f"{info['name']} ({info['user']})", css="ricespice-section")
            self._text(f"User ID {info['uid']} · home {info['home']} · shell {info['shell']}",
                       css="ricespice-note")
            self._text("Groups: " + (", ".join(info["groups"]) or "none"), css="ricespice-note")
            if self.luna:
                self._text("Account picture", css="ricespice-section")
                env = dict(os.environ)
                found_pic = lock_scene.find_avatar(env, info["user"])
                pic_box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=10)
                pic_img = self.Gtk.Image()
                pic_img.set_size_request(64, 64)
                if found_pic is not None:
                    try:
                        from gi.repository import GdkPixbuf
                        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(found_pic[0]), 64, 64, True)
                        pic_img.set_from_pixbuf(pb)
                    except Exception:
                        pic_img.set_from_icon_name("avatar-default", self.Gtk.IconSize.DIALOG)
                else:
                    pic_img.set_from_icon_name("avatar-default", self.Gtk.IconSize.DIALOG)
                pic_btns = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=4)
                choose_pic = self.Gtk.Button(label=_("Change Picture…"))
                remove_pic = self.Gtk.Button(label=_("Remove Picture"))
                remove_pic.set_sensitive(found_pic is not None)
                pic_btns.pack_start(choose_pic, False, False, 0)
                pic_btns.pack_start(remove_pic, False, False, 0)
                pic_box.pack_start(pic_img, False, False, 0)
                pic_box.pack_start(pic_btns, False, False, 0)
                self.content.pack_start(pic_box, False, False, 0)

                def pick_luna_pic(_b):
                    dialog = self.Gtk.FileChooserDialog(
                        title=_("Choose a picture"), transient_for=self.window,
                        action=self.Gtk.FileChooserAction.OPEN)
                    dialog.add_buttons(_("Cancel"), self.Gtk.ResponseType.CANCEL,
                                       _("Open"), self.Gtk.ResponseType.OK)
                    flt = self.Gtk.FileFilter()
                    flt.set_name(_("Images (PNG, JPEG, WebP)"))
                    for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
                        flt.add_pattern(pat)
                        flt.add_pattern(pat.upper())
                    dialog.add_filter(flt)
                    chosen = dialog.get_filename() if dialog.run() == self.Gtk.ResponseType.OK else None
                    dialog.destroy()
                    if chosen:
                        self._background(lambda: profile_picture.set_picture(env, chosen),
                                         lambda _t: self.show_page("users"))

                choose_pic.connect("clicked", pick_luna_pic)
                remove_pic.connect("clicked", lambda _b: self._background(
                    lambda: profile_picture.remove_picture(env),
                    lambda _r: self.show_page("users")))
                presets = profile_picture.list_presets()
                if presets:
                    from gi.repository import GdkPixbuf
                    pgrid = self.Gtk.Grid()
                    pgrid.set_column_spacing(6)
                    pgrid.set_row_spacing(6)
                    for idx, preset in enumerate(presets):
                        th = self.Gtk.Image()
                        th.set_size_request(48, 48)
                        try:
                            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(preset["path"], 48, 48, True)
                            th.set_from_pixbuf(pb)
                        except Exception:
                            th.set_from_icon_name("avatar-default", self.Gtk.IconSize.LARGE_TOOLBAR)
                        pbtn = self.Gtk.Button()
                        pbtn.set_image(th)
                        pbtn.set_tooltip_text(preset["label"])
                        pbtn.get_accessible().set_name(preset["label"])
                        pbtn.connect("clicked", lambda _b, pid=preset["id"]: self._background(
                            lambda: profile_picture.set_preset(env, pid),
                            lambda _t: self.show_page("users")))
                        pgrid.attach(pbtn, idx % 4, idx // 4, 1, 1)
                    self.content.pack_start(pgrid, False, False, 0)
                self.content.pack_start(self._profile_galleries_widget(env), False, False, 0)

                self._text("Password", css="ricespice-section")
            if info["password_tool"] is None:
                self._state("Password change unavailable: no terminal with passwd is "
                            "installed. Run passwd in a terminal.")
            else:
                self._text("Opens " + info["password_tool"] + " running passwd. Type the "
                           "password into that prompt; RiceBowl never sees it.",
                           css="ricespice-note")
                self._launch_action("Change my password…", daily_settings.change_password,
                                    "Password prompt opened in {}")
            if self.luna:
                self._text("Fingerprint", css="ricespice-section")
                from . import fingerprint
                if not fp or fp["state"] != "ready":
                    self._text(
                        (fp or {}).get("message") or "fprintd did not answer.",
                        css="ricespice-note",
                    )
                else:
                    self._text(
                        _("Fingerprint reader") + ": " + (fp.get("device") or "fprintd"),
                        css="ricespice-note",
                    )
                    names = (
                        ", ".join(_(f.replace("-", " ")) for f in fp["fingers"])
                        if fp.get("fingers")
                        else _("None added yet")
                    )
                    self._text(_("Enrolled fingers") + ": " + names, css="ricespice-note")
                    chooser = self.Gtk.ComboBoxText()
                    for finger in fingerprint.FINGERS:
                        chooser.append(finger, _(finger.replace("-", " ")))
                    chooser.set_active_id("right-index-finger")
                    self.content.pack_start(chooser, False, False, 0)
                    self._button(
                        "Add fingerprint",
                        lambda: self._background(
                            lambda: fingerprint.enroll(chooser.get_active_id() or "right-index-finger"),
                            lambda _r: (self._state("Fingerprint added."), self.show_page("users")),
                        ),
                    )
                    if fp.get("fingers"):
                        self._button(
                            "Remove enrolled fingerprints",
                            lambda: self._background(
                                lambda: fingerprint.remove_all(user=info.get("user")),
                                lambda _r: (self._state("Fingerprints removed"), self.show_page("users")),
                            ),
                        )
            self._show_content()

        self._background(collect, present)

    def _meridian_fingerprint(self) -> None:
        """Fingerprint: real fprintd state, enrolment and removal. PAM is never touched here."""
        from . import fingerprint

        self._button("Refresh", lambda: self.show_page("fingerprint"), sheet="above")
        card = self._meridian_card("Fingerprint")

        def present(info):
            if info["state"] != "ready":
                hints = {
                    "not_installed": "Install fprintd using your system package manager (e.g. apt, pacman, or dnf) to use a fingerprint reader.",
                    "no_device": "This computer has no fingerprint reader that fprintd supports, or its driver "
                                 "is missing. Signing in with your password is unchanged.",
                    "unavailable": "The fingerprint service did not answer. Signing in with your password is unchanged.",
                }
                self._meridian_row(card, info["message"], None, subtitle=hints[info["state"]])
                self._show_content()
                return
            self._meridian_row(card, "Fingerprint reader", self.Gtk.Label(label=info["device"] or "fprintd"),
                               subtitle="Detected through fprintd.")
            names = ", ".join(_(finger.replace("-", " ")) for finger in info["fingers"]) \
                if info["fingers"] else _("None added yet")
            self._meridian_row(card, "Enrolled fingers", self.Gtk.Label(label=names))
            chooser = self.Gtk.ComboBoxText()
            for finger in fingerprint.FINGERS:
                chooser.append(finger, _(finger.replace("-", " ")))
            chooser.set_active_id("right-index-finger")
            add = self.Gtk.Button(label=_("Add fingerprint"))

            def enrol(_button):
                finger = chooser.get_active_id()

                def progress(_final, _ok, message):
                    self.GLib.idle_add(self._state, message)

                self._background(
                    lambda: fingerprint.enroll(finger, progress),
                    lambda result: (self._state("Fingerprint added.") if result is True
                                    else self._state(str(result)),
                                    self.show_page("fingerprint")))

            add.connect("clicked", enrol)
            box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            box.pack_start(chooser, False, False, 0)
            box.pack_start(add, False, False, 0)
            self._meridian_row(card, "Add a fingerprint", box,
                               subtitle="Touch the reader repeatedly when asked. Nothing is stored by RiceBowl: "
                                        "fprintd keeps the data.")
            if info["fingers"]:
                remove = self.Gtk.Button(label=_("Remove all fingerprints"))
                remove.connect("clicked", lambda _b: self._confirm_fingerprint_removal(fingerprint))
                self._meridian_row(card, "Remove fingerprints", remove)
            self._show_content()

        self._background(fingerprint.status, present)
        use = self._meridian_card("Use for unlocking")
        self._meridian_row(
            use, "Unlocking with a fingerprint is a separate, opt-in system step", None,
            subtitle="Enrolling does not change how you sign in. To let the lock screen and login accept a "
                     "fingerprint as well, an administrator runs: sudo /usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam enable "
                     "(undo with: sudo /usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam disable). Your password always keeps working.")

    def _confirm_fingerprint_removal(self, fingerprint) -> None:
        dialog = self.Gtk.MessageDialog(
            transient_for=self.window, modal=True, message_type=self.Gtk.MessageType.WARNING,
            buttons=self.Gtk.ButtonsType.NONE, text=_("Remove all fingerprints?"))
        dialog.format_secondary_text(_("This deletes every fingerprint saved for your account on this "
                                       "computer. You can add them again later."))
        dialog.add_button(_("Cancel"), self.Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Remove"), self.Gtk.ResponseType.OK)
        answer = dialog.run()
        dialog.destroy()
        if answer == self.Gtk.ResponseType.OK:
            self._background(
                fingerprint.remove_all,
                lambda _r: (self._state("Fingerprints removed."), self.show_page("fingerprint")))

    def _meridian_refresh_avatar(self) -> None:
        """Swap the sidebar avatar after the picture was changed or removed."""
        old = getattr(self, "_meridian_avatar", None)
        if old is None or old.get_parent() is None:
            return
        import getpass
        user_name = getpass.getuser() or "User"
        pixbuf = profile_picture.pixbuf(dict(os.environ), user_name, 38)
        if pixbuf is not None:
            new = self.Gtk.Image.new_from_pixbuf(pixbuf)
            new.set_size_request(38, 38)
        else:
            new = self.Gtk.Label(label=user_name[:1].upper())
            new.get_style_context().add_class("meridian-avatar")
        parent = old.get_parent()
        parent.remove(old)
        parent.pack_start(new, False, False, 0)
        parent.reorder_child(new, 0)
        new.show()
        self._meridian_avatar = new

    def _meridian_users(self) -> None:
        """Users & Groups: picture, account facts, password prompt and real Login Items."""
        self._meridian_refresh_avatar()
        from gi.repository import GdkPixbuf

        env = dict(os.environ)
        self._button("Refresh", lambda: self.show_page("users"), sheet="above")
        profile = self._meridian_card("Profile")
        is_win10 = getattr(self, "win10", False)
        login = self._meridian_card("Startup apps" if is_win10 else "Login Items")
        self._text("These programs start when you log in to the RiceBowl desktop. Switching "
                   "one off writes a private override; system files are never edited.",
                   css="ricespice-note")

        def present(info):
            name = info["name"] or info["user"]
            picture = self.Gtk.Image()
            picture.set_size_request(64, 64)
            found = profile_picture.current_picture(env, info["user"])
            face_pixbuf = profile_picture.pixbuf(env, info["user"], 64)
            if face_pixbuf is not None:
                picture.set_from_pixbuf(face_pixbuf)
            else:
                picture.set_from_icon_name("avatar-default", self.Gtk.IconSize.DIALOG)
            buttons = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=4)
            choose = self.Gtk.Button(label=_("Change Picture…"))
            remove = self.Gtk.Button(label=_("Remove Picture"))
            remove.set_sensitive(found is not None)
            buttons.pack_start(choose, False, False, 0)
            buttons.pack_start(remove, False, False, 0)
            holder = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=10)
            holder.pack_start(picture, False, False, 0)
            holder.pack_start(buttons, False, False, 0)
            self._meridian_row(
                profile, name, holder,
                subtitle="Shown on both the login screen and lock screen.")
            presets = profile_picture.list_presets()
            if presets:
                preset_box = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=8)
                preset_lbl = self.Gtk.Label(label=_("Preset avatars"))
                preset_lbl.set_xalign(0)
                preset_lbl.get_style_context().add_class("meridian-row-label")
                preset_box.pack_start(preset_lbl, False, False, 0)
                preset_grid = self.Gtk.Grid()
                preset_grid.set_column_spacing(8)
                preset_grid.set_row_spacing(8)
                preset_grid.set_column_homogeneous(True)
                for idx, preset in enumerate(presets):
                    thumb = self.Gtk.Image()
                    thumb.set_size_request(48, 48)
                    try:
                        import io
                        from PIL import Image, ImageDraw
                        im = Image.open(preset["path"]).convert("RGBA").resize((48, 48), Image.LANCZOS)
                        mask = Image.new("L", (48, 48), 0)
                        ImageDraw.Draw(mask).ellipse((0, 0, 47, 47), fill=255)
                        im.putalpha(mask)
                        buf = io.BytesIO()
                        im.save(buf, "PNG")
                        loader = GdkPixbuf.PixbufLoader()
                        loader.write(buf.getvalue())
                        loader.close()
                        thumb.set_from_pixbuf(loader.get_pixbuf())
                    except Exception:
                        thumb.set_from_icon_name("avatar-default", self.Gtk.IconSize.LARGE_TOOLBAR)
                    pbtn = self.Gtk.Button()
                    pbtn.set_relief(self.Gtk.ReliefStyle.NONE)
                    pbtn.set_image(thumb)
                    pbtn.set_tooltip_text(preset["label"])
                    pbtn.get_accessible().set_name(preset["label"])
                    pbtn.connect(
                        "clicked",
                        lambda _b, pid=preset["id"]: self._background(
                            lambda: profile_picture.set_preset(env, pid),
                            lambda _t: self.show_page("users"),
                        ),
                    )
                    preset_grid.attach(pbtn, idx % 4, idx // 4, 1, 1)
                preset_box.pack_start(preset_grid, False, False, 0)
                profile.pack_start(preset_box, False, False, 4)
            profile.pack_start(self._profile_galleries_widget(env), False, False, 4)

            def pick(_b):
                dialog = self.Gtk.FileChooserDialog(
                    title=_("Choose a picture"), transient_for=self.window,
                    action=self.Gtk.FileChooserAction.OPEN)
                dialog.add_buttons(_("Cancel"), self.Gtk.ResponseType.CANCEL,
                                   _("Open"), self.Gtk.ResponseType.OK)
                flt = self.Gtk.FileFilter()
                flt.set_name(_("Images (PNG, JPEG, WebP)"))
                for pattern in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
                    flt.add_pattern(pattern)
                    flt.add_pattern(pattern.upper())
                dialog.add_filter(flt)
                chosen = dialog.get_filename() if dialog.run() == self.Gtk.ResponseType.OK else None
                dialog.destroy()
                if chosen:
                    self._background(lambda: profile_picture.set_picture(env, chosen),
                                     lambda _t: self.show_page("users"))

            choose.connect("clicked", pick)
            remove.connect("clicked", lambda _b: self._background(
                lambda: profile_picture.remove_picture(env),
                lambda _r: self.show_page("users")))

            def fact(label, value):
                text = self.Gtk.Label(label=str(value))
                text.set_selectable(True)
                text.get_style_context().add_class("meridian-row-value")
                self._meridian_row(profile, label, text)

            fact("User name", info["user"])
            fact("Groups", ", ".join(info["groups"]) or "none")
            if info["password_tool"] is None:
                self._meridian_row(
                    profile, "Password", self.Gtk.Label(label=""),
                    subtitle="Password change unavailable: no terminal with passwd is "
                             "installed. Run passwd in a terminal.")
            else:
                change = self.Gtk.Button(label=_("Change Password…"))
                change.connect("clicked", lambda _b: self._background(
                    daily_settings.change_password,
                    lambda used: self._state(f"Password prompt opened in {used}")))
                self._meridian_row(
                    profile, "Password", change,
                    subtitle="Opens a terminal running passwd. RiceBowl never sees the password.")
            self._show_content()

        self._background(daily_settings.users_snapshot, present)
        self._meridian_login_items(login, env)

    def _meridian_login_items(self, card, env) -> None:
        try:
            items = login_items.list_items(env)
        except OSError as exc:
            self._state(f"Login Items unavailable: {exc}")
            return
        if not items:
            self._meridian_row(card, "No login items", self.Gtk.Label(label=""),
                               subtitle="Nothing starts automatically when you log in.")
        for item in items:
            switch = self.Gtk.Switch()
            switch.set_active(item.enabled)
            switch.get_accessible().set_name(item.name)
            switch.connect("notify::active", lambda sw, _p, f=item.file: self._background(
                lambda: login_items.set_enabled(env, f, sw.get_active()),
                lambda _r: self._state("Login item saved")))
            control = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            if item.removable:
                gone = self.Gtk.Button(label=_("Remove"))
                gone.connect("clicked", lambda _b, f=item.file: self._background(
                    lambda: login_items.remove_item(env, f),
                    lambda _r: self.show_page("users")))
                control.pack_start(gone, False, False, 0)
            control.pack_start(switch, False, False, 0)
            note = item.command if item.note is None or not item.enabled else (
                f"{item.command}  ·  {_('Will not start')}: {_(item.note)}")
            self._meridian_row(card, item.name, control, subtitle=note)
        name_entry = self.Gtk.Entry()
        name_entry.set_placeholder_text(_("Name"))
        name_entry.get_accessible().set_name(_("Login item name"))
        command_entry = self.Gtk.Entry()
        command_entry.set_placeholder_text(_("Command, e.g. foot"))
        command_entry.set_hexpand(True)
        command_entry.get_accessible().set_name(_("Login item command"))
        add = self.Gtk.Button(label=_("Add"))
        row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
        row.get_style_context().add_class("meridian-row")
        for widget, expand in ((name_entry, False), (command_entry, True), (add, False)):
            row.pack_start(widget, expand, expand, 0)
        card.pack_start(row, False, False, 0)

        def added(_b):
            self._background(
                lambda: login_items.add_item(env, name_entry.get_text(), command_entry.get_text()),
                lambda _f: self.show_page("users"))

        add.connect("clicked", added)

    def _meridian_printers(self) -> None:
        """Printers: real CUPS queues, the default printer and the system setup tool."""
        self._button("Refresh printers", lambda: self.show_page("printers"), sheet="above")
        card = self._meridian_card("Printers")

        def read():
            try:
                return daily_settings.printers_snapshot()
            except backend.SettingsError as exc:
                return {"error": str(exc)}

        def present(snapshot):
            if "error" in snapshot:
                self._meridian_row(
                    card, "Printing is unavailable", self.Gtk.Label(label=""),
                    subtitle=snapshot["error"] + ". Start the CUPS print service "
                             "(cups.service) to see and add printers.")
                self._show_content()
                return
            printers, default = snapshot["printers"], snapshot["default"]
            if not printers:
                self._meridian_row(
                    card, "No printers", self.Gtk.Label(label=""),
                    subtitle="No print queue is set up yet. Use Add Printer to find one.")
            for printer in printers:
                state = self.Gtk.Label(label=_(printer["status"].capitalize()))
                state.get_style_context().add_class("meridian-row-value")
                self._meridian_row(
                    card, printer["name"], state,
                    subtitle=_("Default printer") if printer["name"] == default else None)
            if printers:
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name(_("Default printer"))
                for printer in printers:
                    combo.append(printer["name"], printer["name"])
                if default in {p["name"] for p in printers}:
                    combo.set_active_id(default)

                def changed(widget):
                    chosen = widget.get_active_id()
                    if chosen is None or chosen == default:
                        return
                    self._background(
                        lambda: daily_settings.set_default_printer(chosen, expected=default),
                        lambda _n: self.show_page("printers"))

                combo.connect("changed", changed)
                self._meridian_row(card, "Default printer", combo)
            tool = snapshot["tool"]
            if tool is None:
                self._meridian_row(
                    card, "Add Printer", self.Gtk.Label(label=""),
                    subtitle="No printer setup tool (system-config-printer) is installed, "
                             "so printers cannot be added from here.")
            else:
                add = self.Gtk.Button(label=_("Add Printer…"))
                add.connect("clicked", lambda _b: self._background(
                    daily_settings.open_printer_tool,
                    lambda used: self._state(f"{used} launch requested")))
                self._meridian_row(card, "Add Printer", add,
                                   subtitle="Opens the system printer setup, which finds "
                                            "network printers and installs drivers.")
            self._show_content()

        self._background(read, present)

    def _updates(self):
        """RiceCooker: distro-agnostic updates & software with rice-native UIs."""
        from . import updates_views
        updates_views.render_updates_page(self)

    def _help(self):
        """Honest, local help: what the Luna desktop does and where to change it."""
        self._text("This is the help that ships with RiceBowl. It is read from this "
                   "computer; no online account or service is needed.", css="ricespice-note")
        self._text("Screenshot tools", css="ricespice-section")
        caps = daily_tools.screenshot_capabilities()
        if not caps["full"]:
            self._text("Install grim (and slurp for regions) to take screenshots.",
                       css="ricespice-note")
        else:
            shot_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
            full_btn = self.Gtk.Button(label=_("Full screenshot (Pictures)"))
            full_btn.connect("clicked", lambda _w: self._background(
                lambda: daily_tools.take_screenshot("full", clipboard=False),
                lambda path: self._state(_("Screenshot saved: {}").format(path))))
            shot_row.pack_start(full_btn, False, False, 0)
            if caps["region"]:
                reg_btn = self.Gtk.Button(label=_("Region screenshot (Pictures)"))
                reg_btn.connect("clicked", lambda _w: self._background(
                    lambda: daily_tools.take_screenshot("region", clipboard=False),
                    lambda path: self._state(_("Screenshot saved: {}").format(path))))
                shot_row.pack_start(reg_btn, False, False, 0)
            if caps["clipboard"]:
                clip_btn = self.Gtk.Button(label=_("Full screenshot to clipboard"))
                clip_btn.connect("clicked", lambda _w: self._background(
                    lambda: daily_tools.take_screenshot("full", clipboard=True),
                    lambda _r: self._state("Screenshot copied to clipboard")))
                shot_row.pack_start(clip_btn, False, False, 0)
            self.content.pack_start(shot_row, False, False, 2)

        self._text("Start menu", css="ricespice-section")
        for line in (
            "Programs: All Programs lists the installed applications, grouped by category.",
            "Documents: My Documents, My Recent Documents (from your recently-used list), "
            "My Pictures and My Music open real folders; a missing folder is greyed out.",
            "Settings: Control Panel, Network Connections, Printers and Faxes (only with a "
            "print service) and Taskbar and Start Menu.",
            "Search covers programs, menu actions and recent documents. It does not index "
            "file contents or the whole disk.",
            "Run starts a typed command without a shell. Log Off and Turn Off Computer "
            "(Stand By, Restart, Turn Off) ask first and use the system's own permissions; "
            "an option that is not allowed here is shown as unavailable.",
        ):
            self._text(line, css="ricespice-note")
        self._text("Open a settings page", css="ricespice-section")
        for key, title in (("network", "Network and Internet Connections"),
                           ("audio", "Sounds and Audio Devices"),
                           ("displays", "Display"),
                           ("taskbar", "Taskbar and Start Menu"),
                           ("printers", "Printers and Faxes")):
            self._button(title, lambda key=key: self.show_page(key))

    def _printers(self):
        self._button("Refresh printers", lambda: self.show_page("printers"), sheet="above")

        def present(info):
            if self.luna or info["printers"]:
                self._text("Installed printers", css="ricespice-section")
            if not info["printers"]:
                self._text("No printers are installed.", css="ricespice-note")
            else:
                for printer in info["printers"]:
                    self._text(f"{printer['name']} · {_(printer['status'])}"
                               + (" · " + _("default") if printer["name"] == info["default"] else ""),
                               css="ricespice-note")
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name("Default printer")
                for printer in info["printers"]:
                    combo.append(printer["name"], printer["name"])
                if info["default"]:
                    combo.set_active_id(info["default"])
                self.content.pack_start(combo, False, False, 0)

                def apply():
                    chosen = combo.get_active_id()
                    if chosen is None:
                        self._state("Select a printer first")
                        return
                    self._background(
                        lambda: daily_settings.set_default_printer(
                            chosen, expected=info["default"]),
                        lambda _name: self.show_page("printers"))

                commit = self._button("Set as default printer", apply, primary=True,
                                      sheet="footer")
                self._luna_sheet_commit(commit, [combo])
            if info["tool"] is None:
                self._text("Adding a printer needs system-config-printer, which is not "
                           "installed.", css="ricespice-note")
            else:
                self._launch_action("Add or change printers…", daily_settings.open_printer_tool,
                                    "{} launch requested")

            self._text("Safely Remove Hardware", css="ricespice-section")
            drives = daily_tools.removable_drives()
            if not drives:
                self._text("No removable USB drives are currently connected.", css="ricespice-note")
            else:
                for drive in drives:
                    mount_note = f" · {drive['mountpoint']}" if drive["mountpoint"] else ""
                    self._text(f"{drive['label']} ({drive['size']}){mount_note}", css="ricespice-note")
                    self._button(
                        _("Safely eject {}").format(drive["label"]),
                        lambda d=drive: self._background(
                            lambda: daily_tools.eject_drive(d["path"]),
                            lambda _msg: self.show_page("printers")))
            self._show_content()

        self._background(daily_settings.printers_snapshot, present)

    def _external(self, page):
        self._text("This setting is not yet implemented directly by RiceSpice.",
                   css="ricespice-note")
        tool = backend.external_tool(page)
        if tool is None:
            self._state("No compatible settings application installed")
        else:
            self._text("Available system editor: " + tool[0])
            self._button("Open system settings…", lambda: self._background(
                lambda: backend.open_external(page),
                lambda _result: self._state("System settings launch requested")), primary=True)

    def _live_input(self) -> bool:
        """True inside a running RiceBowl labwc session, where input applies now."""
        return preferences.live_session_directory() is not None

    def _touch_section(self):
        """P1-8: touch, auto-rotate (opt-in, off by default) and on-screen keyboard."""
        self._text("Touch and rotation", css="ricespice-section")
        self._text("Touch: tap clicks, holding for half a second right-clicks.",
                   css="ricespice-note")
        try:
            enabled = touch_settings.load()
        except touch_settings.TouchSettingsError as exc:
            self._text(str(exc), css="ricespice-note")
            enabled = False
        status = touch_settings.rotation_status()
        rotate = self.Gtk.CheckButton(label="Rotate the screen automatically")
        rotate.get_accessible().set_name("Rotate the screen automatically")
        rotate.set_active(enabled)
        self.content.pack_start(rotate, False, False, 0)
        if not status["available"]:
            self._text(status["reason"], css="ricespice-note")
            if not enabled:
                rotate.set_sensitive(False)
        self._text("Off by default. Uses the built-in display only.",
                   css="ricespice-note")
        apply_rotate = self._button(
            "Apply rotation setting",
            lambda: self._background(
                lambda: touch_settings.save(rotate.get_active()),
                lambda _v: self.show_page("input")))
        apply_rotate.set_sensitive(False)
        rotate.connect("toggled", lambda _w: apply_rotate.set_sensitive(
            rotate.get_active() != enabled))
        keyboard = touch_settings.osk_command()
        launch = self._button(
            "Open on-screen keyboard",
            lambda: self._background(
                touch_settings.launch_osk,
                lambda name: self._state(f"On-screen keyboard started: {name}")))
        if keyboard is None:
            launch.set_sensitive(False)
            self._text("No on-screen keyboard is installed (wvkbd, squeekboard "
                       "or onboard).", css="ricespice-note")
        if wayland_displays._in_session():
            rot_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)

            def _quick_rotate(target_transform: str):
                def work():
                    outs = wayland_displays.inventory()
                    first = outs[0]
                    return wayland_displays.begin_change(
                        first.name, first.current_mode, first.scale,
                        position=first.position, transform=target_transform)

                self._background(work, lambda ch: self._display_confirmation(ch))

            btn90 = self.Gtk.Button(label=_("Rotate screen 90° (tablet)"))
            btn90.connect("clicked", lambda _w: _quick_rotate("90"))
            btn0 = self.Gtk.Button(label=_("Reset screen to 0°"))
            btn0.connect("clicked", lambda _w: _quick_rotate("normal"))
            rot_row.pack_start(btn90, False, False, 0)
            rot_row.pack_start(btn0, False, False, 0)
            self.content.pack_start(rot_row, False, False, 2)

    def _controller_section(self):
        """Game controllers as mouse and keyboard, with what is really connected."""
        self._text("Game controller", css="ricespice-section")
        toggle = self.Gtk.CheckButton(label=_("Use a game controller as mouse and keyboard"))
        toggle.get_accessible().set_name(_("Use a game controller as mouse and keyboard"))
        toggle.set_active(controller_settings.load())
        self.content.pack_start(toggle, False, False, 0)
        if controller_settings.command() is None:
            toggle.set_sensitive(False)
            self._text("This needs riceplate-native, which is not installed.",
                       css="ricespice-note")
        pads = controller_settings.connected()
        for pad in pads:
            status = "Connected: {}" if pad.readable else "No permission to read {}"
            self.content.pack_start(
                self._label(_(status).format(pad.name), css="ricespice-note"), False, False, 0)
        if not pads:
            self._text("No game controller is connected.", css="ricespice-note")
        self._text("Left stick: pointer. Right stick: scroll. Bottom button (A): click and drag. "
                   "Left button (X): right click. Top button (Y): Enter. Right button (B): Escape.",
                   css="ricespice-note")
        self._text("D-pad: arrow keys. Shoulder buttons: previous and next field. Start: start menu. "
                   "Select: last window. Triggers: slower and faster pointer.",
                   css="ricespice-note")
        self._text("While a game, Steam or a browser uses the controller, "
                   "it does not move the desktop.", css="ricespice-note")

        def changed(_widget):
            enabled = toggle.get_active()
            self._background(
                lambda: controller_settings.apply(enabled),
                lambda _value: self._state("Game controller switched on" if enabled
                                           else "Game controller switched off"))

        toggle.connect("toggled", changed)

    def _preferences(self, page: str):
        live = page == "input" and self._live_input()
        if live:
            self._text("Input changes apply to this RiceBowl session as soon as you "
                       "press Apply and are kept for future logins. Other "
                       "desktop sessions are not modified.",
                       css="ricespice-note")
        else:
            self._text("These preferences affect only the next RiceBowl Wayland login. "
                       "Other desktop sessions are not modified.",
                       css="ricespice-note")
        try:
            current = preferences.load()
        except (OSError, preferences.PreferenceError) as error:
            self._state(f"Private RiceSpice preferences unavailable: {error}")
            return
        devices = preferences.input_devices() if page == "input" else {}
        speeds = (-1.0, -0.5, 0.0, 0.5, 1.0)
        options = (
            (("touchpad_speed", "Touchpad pointer speed", speeds),
             ("tap_to_click", "Touchpad tap to click", (False, True)),
             ("disable_while_typing", "Disable touchpad while typing", (False, True)),
             ("pointer_speed", "Mouse pointer speed", speeds),
             ("natural_scroll", "Natural scrolling (mouse and touchpad)", (False, True)),
             ("trackpoint_speed", "TrackPoint pointer speed", speeds),
             ("repeat_rate", "Keyboard repeats per second", (15, 25, 35, 50)),
             ("repeat_delay", "Keyboard repeat delay (ms)", (300, 450, 600, 800, 1000)))
            if page == "input" else
            (("cursor_size", "Cursor size (theme dependent)", (24, 32, 48, 64)),
             ("gtk_text_scale", "GTK text scale (GTK apps only)", (1.0, 1.25, 1.5)),
             ("high_contrast", "Request high-contrast GTK theme", (False, True)),
             ("screen_reader_enabled", "Start Orca on full RiceBowl login", (False, True)))
        )
        if page == "input" and self.luna:
            self._touch_section()
            self._controller_section()
            switches.gestures_section(self)
        elif page == "input":
            shown = input_tabs.OPTIONS[self._input_tab]
            options = tuple(option for option in options if option[0] in shown)
        def pointer_note():
            found = ", ".join(devices.get("touchpads", ())) or "none detected"
            self._text("Pointer settings depend on connected device support "
                       f"(touchpad: {found}). Keyboard repeat uses labwc's "
                       "compositor settings.", css="ricespice-note")

        combos = {}
        dials = page == "input" and self.cards
        if dials:
            self._input_dials_begin()
        section_flag = "input_enabled" if page == "input" else "accessibility_enabled"
        for key, description, choices in options:
            if dials:
                combos[key] = (self._input_dial(
                    key, description, choices, current[key],
                    missing=key == "trackpoint_speed" and not devices.get("trackpoints")), choices)
                continue
            if self.luna and key == "repeat_rate":
                pointer_note()  # still on the Mouse tab, before the Keyboard one
            if self.luna and key == "screen_reader_enabled":
                # Tab "Screen reader": the text-scale note belongs to the tab before it.
                self._text("Cursor themes can ignore requested sizes. Text scaling uses "
                           "GDK_DPI_SCALE and does not scale Qt, Electron or the native "
                           "RicePlate panel. Screen readers and magnification still require "
                           "dedicated assistive tools.", css="ricespice-note")
                self._text("Screen reader", css="ricespice-section")
            if self.luna and choices == (False, True):
                # XP-era checkboxes for Boolean options, still backed by
                # the same validated owner-private preferences and readback.
                check = self.Gtk.CheckButton(label=description)
                check.get_accessible().set_name(description)
                check.set_active(bool(current[key]))
                combos[key] = (check, choices)
                self.content.pack_start(check, False, False, 0)
            else:
                self._text(description, css="ricespice-section")
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name(description)
                for choice in choices:
                    title = ("On" if choice else "Off") if type(choice) is bool else str(choice)
                    combo.append(str(choice), _(title))
                combo.set_active_id(str(current[key]))
                combos[key] = (combo, choices)
                self.content.pack_start(combo, False, False, 0)
                if key == "trackpoint_speed" and not devices.get("trackpoints"):
                    # labwc addresses a TrackPoint by its exact device name, so
                    # without a detected one there is nothing real to configure.
                    combo.set_sensitive(False)
                    self._text("No TrackPoint is connected right now; this speed "
                               "cannot be applied.", css="ricespice-note")
        if page == "accessibility":
            if not self.luna:
                self._text("Cursor themes can ignore requested sizes. Text scaling uses "
                           "GDK_DPI_SCALE and does not scale Qt, Electron or the native "
                           "RicePlate panel. Screen readers and magnification still require "
                           "dedicated assistive tools.", css="ricespice-note")
            self._text("Orca is " + ("installed" if shutil.which("orca") else "not installed")
                       + ". When enabled, RiceBowl starts it only in a full, non-nested "
                       "login session. Native RicePlate still needs an accessibility "
                       "bridge and physical AT testing.", css="ricespice-note")
        else:
            if not self.luna and self._input_tab != "keyboard":
                pointer_note()
            if current[section_flag]:
                self._text("Restoring the inherited settings covers keyboard, mouse "
                           "and touchpad together.", css="ricespice-note")

        def apply():
            requested = dict(current)
            requested[section_flag] = True
            for key, (combo, choices) in combos.items():
                if dials:
                    requested[key] = combo.input_value()
                elif isinstance(combo, self.Gtk.CheckButton):
                    requested[key] = combo.get_active()
                else:
                    requested[key] = next((choice for choice in choices
                                           if str(choice) == combo.get_active_id()), None)
                if requested[key] is None:
                    self._state("Choose a supported value for each option")
                    return
            self._save_preferences(page, requested, current)

        commit = self._button("Apply" if live else "Save for next RiceBowl login", apply,
                              primary=True, sheet="footer")
        self._luna_sheet_commit(commit, [widget for widget, _choices in combos.values()])
        if current[section_flag]:
            self._button("Restore inherited settings" if live
                         else "Restore inherited settings for next login",
                         lambda: self._save_preferences(
                             page, {**current, section_flag: False}, current))
        notice, self._input_notice = getattr(self, "_input_notice", None), None
        self._state(notice or ("RiceBowl overrides enabled" if current[section_flag]
                               else "Currently using inherited settings"))

    def _save_preferences(self, page: str, requested: dict, current: dict) -> None:
        """Save, then (input page, inside a session) apply to the running labwc."""
        def work():
            saved = preferences.save(requested, expected=current)
            if page != "input":
                return None
            try:
                applied = preferences.apply_live(saved)
            except preferences.PreferenceError as error:
                return f"Saved, but not applied to this session: {error}"
            # Outside a session nothing is running to change; the page's usual
            # "next login" status already says so.
            return "Applied to this session" if applied else None

        def done(message):
            self._input_notice = message
            self.show_page(page)
        self._background(work, done)

    def _displays(self):
        self._text("Active monitors only. A trial resolution or scale is automatically "
                   "reverted after 18 seconds unless you confirm it. Changes apply "
                   "only to the current RiceBowl session.", css="ricespice-note")
        self._button("Refresh monitors", lambda: self.show_page("displays"), sheet="above")
        if not wayland_displays._in_session():
            self._text("Open RiceSpice inside the opt-in RiceBowl labwc session "
                       "to inspect or edit monitors.", css="ricespice-note")
            tool = backend.external_tool("displays")
            if tool is not None:
                self._button("Open external display editor…", lambda: self._background(
                    lambda: backend.open_external("displays"),
                    lambda _result: self._state("External editor launched")))
            return

        def load():
            outputs = wayland_displays.inventory()
            try:
                return outputs, display_power.connectors()
            except (OSError, RuntimeError, ValueError):
                return outputs, ()

        def present(found):
            outputs, connectors = found
            try:
                saved = display_presets.load()
            except (OSError, ValueError) as exc:
                self._text(f"Saved monitor layout unavailable: {exc}", css="ricespice-note")
                saved = None
            hint = display_presets.scale_hint(outputs)
            if hint is not None:
                name, factor = hint
                density = wayland_displays.ppi(next(o for o in outputs if o.name == name))
                self._text(f"{name} is a dense panel (about {density:.0f} pixels per inch) "
                           f"at scale 1. Text and the taskbar will look small. Try "
                           f"{factor:g}× below; it is reverted unless you confirm.",
                           css="ricespice-note")
                self._button("Keep scale 1 and do not suggest again", lambda: self._background(
                    lambda: display_presets.set_hint_state("declined"),
                    lambda _result: self.show_page("displays")))
            controls: list[dict] = []
            preview = self.Gtk.DrawingArea()
            preview.set_size_request(-1, 120)

            def _preview_state():
                items = []
                for item in controls:
                    out = item["output"]
                    m = item["mode"].get_active_id() or out.current_mode
                    sc_id = item["scale"].get_active_id()
                    sc = out.scale if sc_id in (None, "current") else float(sc_id)
                    tr = item["transform"].get_active_id() or out.transform
                    if tr == "current":
                        tr = out.transform
                    lw, lh = wayland_displays.logical_size(m, sc, tr) or (1280, 720)
                    px = item["coords"][0].get_value_as_int()
                    py = item["coords"][1].get_value_as_int()
                    items.append((out.name, px, py, lw, lh, sc, tr))
                return items

            def _draw_preview(widget, cr):
                alloc = widget.get_allocation()
                w, h = max(1, alloc.width), max(1, alloc.height)
                m_dark = False
                if getattr(self, "meridian", False):
                    try:
                        m_dark = meridian_appearance.prefers_dark(recipes.load("meridian"))
                    except Exception:  # noqa: BLE001
                        m_dark = False
                    # Sonoma: neutral well matching active light/dark mode.
                    cr.set_source_rgb(*((0.15, 0.16, 0.19) if m_dark else (0.90, 0.91, 0.94)))
                    cr.rectangle(0, 0, w, h)
                    cr.fill()
                else:
                    # XP-inspired teal/blue backdrop frame
                    cr.set_source_rgb(0.23, 0.43, 0.65)
                    cr.rectangle(0, 0, w, h)
                    cr.fill()
                    cr.set_source_rgb(0.14, 0.27, 0.45)
                    cr.set_line_width(1.0)
                    cr.rectangle(0.5, 0.5, w - 1, h - 1)
                    cr.stroke()
                items = _preview_state()
                if not items:
                    return False
                min_x = min(it[1] for it in items)
                min_y = min(it[2] for it in items)
                max_x = max(it[1] + it[3] for it in items)
                max_y = max(it[2] + it[4] for it in items)
                span_x = max(1, max_x - min_x)
                span_y = max(1, max_y - min_y)
                pad = 14
                ratio = min((w - 2 * pad) / span_x, (h - 2 * pad) / span_y)
                ox = (w - span_x * ratio) / 2.0 - min_x * ratio
                oy = (h - span_y * ratio) / 2.0 - min_y * ratio
                for name, px, py, lw, lh, sc, tr in items:
                    rx, ry = ox + px * ratio, oy + py * ratio
                    rw, rh = max(44.0, lw * ratio), max(28.0, lh * ratio)
                    if getattr(self, "meridian", False):
                        r = 8.0
                        cr.new_sub_path()
                        cr.arc(rx + rw - r, ry + r, r, -1.5708, 0)
                        cr.arc(rx + rw - r, ry + rh - r, r, 0, 1.5708)
                        cr.arc(rx + r, ry + rh - r, r, 1.5708, 3.1416)
                        cr.arc(rx + r, ry + r, r, 3.1416, 4.7124)
                        cr.close_path()
                        cr.set_source_rgb(*((0.22, 0.24, 0.29) if m_dark else (1.0, 1.0, 1.0)))
                        cr.fill_preserve()
                        cr.set_source_rgb(0.17, 0.43, 0.95)
                        cr.set_line_width(2.0)
                        cr.stroke()
                    else:
                        cr.set_source_rgb(0.95, 0.96, 0.99)
                        cr.rectangle(rx, ry, rw, rh)
                        cr.fill()
                        cr.set_source_rgb(0.0, 0.33, 0.90)
                        cr.set_line_width(2.0)
                        cr.rectangle(rx + 1, ry + 1, rw - 2, rh - 2)
                        cr.stroke()
                    cr.set_source_rgb(*((0.92, 0.94, 0.97) if m_dark else (0.08, 0.14, 0.24)))
                    cr.select_font_face("Sans", 0, 1)
                    cr.set_font_size(11.0)
                    cr.move_to(rx + 6, ry + 16)
                    cr.show_text(name)
                    cr.select_font_face("Sans", 0, 0)
                    cr.set_font_size(10.0)
                    cr.move_to(rx + 6, ry + 30)
                    rot_note = f" · {tr}°" if tr not in ("normal", "") else ""
                    cr.show_text(f"{lw}×{lh} ({sc:g}×{rot_note})")
                return False

            mirrored = display_mirror.find(outputs, display_power.primary())
            if not mirrored:
                preview.connect("draw", _draw_preview)
                self.content.pack_start(preview, False, False, 4)

            if len(outputs) >= 2 and not mirrored:
                arrange = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)

                def _arrange(horizontal: bool):
                    offset = 0
                    for item in controls:
                        out = item["output"]
                        m = item["mode"].get_active_id() or out.current_mode
                        sc_id = item["scale"].get_active_id()
                        sc = out.scale if sc_id in (None, "current") else float(sc_id)
                        tr = item["transform"].get_active_id() or out.transform
                        if tr == "current":
                            tr = out.transform
                        lw, lh = wayland_displays.logical_size(m, sc, tr) or (1280, 720)
                        if horizontal:
                            item["coords"][0].set_value(offset)
                            item["coords"][1].set_value(0)
                            offset += lw
                        else:
                            item["coords"][0].set_value(0)
                            item["coords"][1].set_value(offset)
                            offset += lh
                    preview.queue_draw()

                side_btn = self.Gtk.Button(label=_("Arrange side by side"))
                side_btn.connect("clicked", lambda _w: _arrange(True))
                stack_btn = self.Gtk.Button(label=_("Arrange stacked"))
                stack_btn.connect("clicked", lambda _w: _arrange(False))
                arrange.pack_start(side_btn, False, False, 0)
                arrange.pack_start(stack_btn, False, False, 0)
                self.content.pack_start(arrange, False, False, 2)

            if len(connectors) >= 2:
                self._monitor_mirror(outputs, mirrored)
                self._monitor_use(connectors)

            rot_labels = (
                ("normal", _("Landscape (0°)")),
                ("90", _("Rotated 90°")),
                ("180", _("Rotated 180°")),
                ("270", _("Rotated 270°")),
            )

            # A copy takes its size from the original: nothing to choose there.
            for output in () if mirrored else outputs:
                self._text(output.name, css="ricespice-section")
                density = wayland_displays.ppi(output)
                eff = wayland_displays.logical_size(output.current_mode, output.scale, output.transform)
                eff_text = f" ({eff[0]}×{eff[1]})" if eff else ""
                rot_text = f", {output.transform}°" if output.transform != "normal" else ""
                self._text(f"Current: {output.current_mode}, scale {output.scale:g}{eff_text}"
                           f"{rot_text}, position {output.position[0]},{output.position[1]}"
                           + (f", about {density:.0f} ppi" if density else ""),
                           css="ricespice-note")

                self._text("Effective resolution and display scale", css="ricespice-note")
                scale = self.Gtk.ComboBoxText()
                scale.get_accessible().set_name(output.name + " display scale")

                def _populate_scales(combo, cur_mode, cur_tr, cur_scale, keep_id=None):
                    selected = keep_id if keep_id is not None else combo.get_active_id()
                    combo.remove_all()
                    for factor in wayland_displays.SCALES:
                        size = wayland_displays.logical_size(cur_mode, factor, cur_tr)
                        label = (f"{size[0]} × {size[1]} ({factor:g}×)"
                                 if size else f"{factor:g}×")
                        combo.append(str(factor), label)
                    # 1.6 is reported back as 1.601562 (wl_fixed): show it as 1.6.
                    preset = next((factor for factor in wayland_displays.SCALES
                                   if abs(factor - cur_scale) <= 0.005), None)
                    if preset is None:
                        size = wayland_displays.logical_size(cur_mode, cur_scale, cur_tr)
                        cur_lbl = (f"{size[0]} × {size[1]} ({cur_scale:g}×)"
                                   if size else _("Keep current ({}×)").format(f"{cur_scale:g}"))
                        combo.append("current", cur_lbl)
                    if selected is not None:
                        combo.set_active_id(selected)
                    elif preset is not None:
                        combo.set_active_id(str(preset))
                    else:
                        combo.set_active_id("current")

                _populate_scales(scale, output.current_mode, output.transform, output.scale)
                self.content.pack_start(scale, False, False, 0)

                self._text("Hardware mode and refresh rate", css="ricespice-note")
                mode = self.Gtk.ComboBoxText()
                mode.get_accessible().set_name(output.name + " resolution and refresh rate")
                for choice in output.modes:
                    mode.append(choice, wayland_displays.format_mode(choice))
                mode.set_active_id(output.current_mode)
                self.content.pack_start(mode, False, False, 0)
                if len(output.modes) == 1:
                    self._text(
                        "This panel advertises one native hardware mode. Choose the "
                        "effective desktop resolution via scaling above for sharp text.",
                        css="ricespice-note")

                self._text("Orientation", css="ricespice-note")
                transform = self.Gtk.ComboBoxText()
                transform.get_accessible().set_name(output.name + " orientation")
                for tid, tlabel in rot_labels:
                    transform.append(tid, tlabel)
                if output.transform in wayland_displays.TRANSFORMS:
                    transform.set_active_id(output.transform)
                else:
                    transform.append("current", _("Keep current ({})").format(output.transform))
                    transform.set_active_id("current")
                self.content.pack_start(transform, False, False, 0)

                coordinates = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
                positions = []
                for label, value in zip(("X", "Y"), output.position):
                    coordinates.pack_start(self._label(label), False, False, 0)
                    spin = self.Gtk.SpinButton.new_with_range(-16384, 16384, 1)
                    spin.set_value(value)
                    spin.get_accessible().set_name(output.name + " position " + label)
                    spin.connect("value-changed", lambda _w: preview.queue_draw())
                    coordinates.pack_start(spin, False, False, 0)
                    positions.append(spin)
                self.content.pack_start(coordinates, False, False, 0)

                def _refresh_scale_labels(_w, out=output, m_cb=mode, s_cb=scale, t_cb=transform):
                    cur_m = m_cb.get_active_id() or out.current_mode
                    cur_t = t_cb.get_active_id() or out.transform
                    if cur_t == "current":
                        cur_t = out.transform
                    _populate_scales(s_cb, cur_m, cur_t, out.scale, keep_id=s_cb.get_active_id())
                    preview.queue_draw()

                mode.connect("changed", _refresh_scale_labels)
                transform.connect("changed", _refresh_scale_labels)
                scale.connect("changed", lambda _w: preview.queue_draw())

                controls.append({
                    "output": output, "mode": mode, "scale": scale,
                    "transform": transform, "coords": positions,
                })

                def try_change(current=output, modes=mode, factors=scale,
                               rotations=transform, coords=positions):
                    chosen_mode = modes.get_active_id()
                    chosen_scale = factors.get_active_id()
                    chosen_rot = rotations.get_active_id()
                    if chosen_mode is None or chosen_scale is None:
                        self._state("Choose a supported mode and scale")
                        return
                    factor = (current.scale if chosen_scale == "current"
                              else float(chosen_scale))
                    target_position = (coords[0].get_value_as_int(),
                                       coords[1].get_value_as_int())
                    target_rot = (None if chosen_rot in (None, "current", current.transform)
                                  else chosen_rot)
                    self._background(
                        lambda: wayland_displays.begin_change(
                            current.name, chosen_mode, factor,
                            position=target_position, transform=target_rot),
                        lambda change: self._display_confirmation(change))

                self._button("Try settings on " + output.name, try_change, primary=True)

            if self.cards:
                self._meridian_night_shift()
            else:
                self._text("Night Light", css="ricespice-section")
            nl = daily_tools.night_light_status()
            if self.cards:
                pass
            elif not nl["available"]:
                self._text("Install wlsunset or gammastep to enable Night Light.",
                           css="ricespice-note")
            else:
                nl_temp = self.Gtk.ComboBoxText()
                nl_temp.get_accessible().set_name(_("Night Light color temperature"))
                for kelvin in daily_tools.NIGHT_LIGHT_TEMPS:
                    nl_temp.append(str(kelvin), f"{kelvin} K")
                nl_temp.set_active_id(str(nl["temp_k"]))
                self.content.pack_start(nl_temp, False, False, 0)
                nl_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
                nl_on = self.Gtk.Button(label=_("Turn Night Light on"))
                nl_on.connect("clicked", lambda _w: self._background(
                    lambda: daily_tools.set_night_light(
                        True, int(nl_temp.get_active_id() or 4200)),
                    lambda _st: self.show_page("displays")))
                nl_off = self.Gtk.Button(label=_("Turn Night Light off"))
                nl_off.set_sensitive(bool(nl["active"]))
                nl_off.connect("clicked", lambda _w: self._background(
                    lambda: daily_tools.set_night_light(False),
                    lambda _st: self.show_page("displays")))
                nl_row.pack_start(nl_on, False, False, 0)
                nl_row.pack_start(nl_off, False, False, 0)
                self.content.pack_start(nl_row, False, False, 2)

            self._text("Desktop wallpaper", css="ricespice-section")
            self._text("Choose a bundled original wallpaper or your own image file. "
                       "Changes apply immediately to this RiceBowl session and are remembered "
                       "for future logins.", css="ricespice-note")
            self._text(LIVE_WALLPAPER_NOTE, css="ricespice-note")
            wp_override = wallpaper_prefs.load()
            bundled = wallpaper_prefs.bundled_wallpapers()
            wp_state = {
                "path": wp_override["path"] if wp_override else _rice_wallpaper(),
                "mode": wp_override["mode"] if wp_override else "fill",
            }
            wp_thumb = self.Gtk.Image()
            wp_thumb.set_halign(self.Gtk.Align.START)
            wp_path_label = self._label(
                _(wallpaper_prefs.label_for(wp_state["path"])) if wp_state["path"]
                else _("Rice default"),
                css="ricespice-note")

            def _update_wp_thumb(chosen: str):
                # A slow video still must not replace a newer choice.
                self._wallpaper_still(chosen, lambda still: _show_wp_thumb(still)
                                      if chosen == wp_state["path"] else None)

            def _show_wp_thumb(img_path: str):
                if not img_path or not Path(img_path).is_file():
                    wp_thumb.clear()
                    return
                try:
                    from gi.repository import GdkPixbuf
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(img_path, 240, 135, True)
                    wp_thumb.set_from_pixbuf(pix)
                except Exception:
                    wp_thumb.clear()

            _update_wp_thumb(wp_state["path"])
            self.content.pack_start(wp_thumb, False, False, 4)
            self.content.pack_start(wp_path_label, False, False, 0)

            wp_combo = self.Gtk.ComboBoxText()
            wp_combo.get_accessible().set_name(_("Desktop wallpaper"))
            for _stem, label, path in bundled:
                wp_combo.append(str(path), _(label))
            if wp_state["path"] and not any(str(p) == wp_state["path"] for _, _, p in bundled):
                wp_combo.append(wp_state["path"], Path(wp_state["path"]).name)
            if wp_state["path"]:
                wp_combo.set_active_id(wp_state["path"])
            self.content.pack_start(wp_combo, False, False, 0)

            def _on_wp_combo_changed(combo):
                chosen = combo.get_active_id()
                if chosen:
                    wp_state["path"] = chosen
                    wp_path_label.set_text(_(wallpaper_prefs.label_for(chosen)))
                    _update_wp_thumb(chosen)

            wp_combo.connect("changed", _on_wp_combo_changed)

            wp_mode_combo = self.Gtk.ComboBoxText()
            wp_mode_combo.get_accessible().set_name(_("Wallpaper position"))
            wp_mode_labels = (
                ("fill", _("Fill screen")),
                ("fit", _("Fit inside screen")),
                ("stretch", _("Stretch")),
                ("center", _("Center")),
                ("tile", _("Tile")),
            )
            for mid, mlabel in wp_mode_labels:
                wp_mode_combo.append(mid, mlabel)
            wp_mode_combo.set_active_id(wp_state["mode"])
            self.content.pack_start(wp_mode_combo, False, False, 0)

            def _browse_wallpaper():
                dialog = self.Gtk.FileChooserDialog(
                    title=_("Choose wallpaper"),
                    transient_for=self.window,
                    action=self.Gtk.FileChooserAction.OPEN,
                )
                dialog.add_buttons(
                    _("Cancel"), self.Gtk.ResponseType.CANCEL,
                    _("Open"), self.Gtk.ResponseType.OK,
                )
                dialog.add_filter(self._wallpaper_filter())
                chosen = dialog.get_filename() if dialog.run() == self.Gtk.ResponseType.OK else None
                dialog.destroy()
                if chosen:
                    _pick_wallpaper(chosen)

            def _pick_wallpaper(chosen: str):
                wp_state["path"] = chosen
                if not wp_combo.set_active_id(chosen):
                    wp_combo.append(chosen, Path(chosen).name)
                    wp_combo.set_active_id(chosen)

            def _apply_wallpaper(reset: bool = False):
                chosen_path = None if reset else (wp_state["path"] or None)
                chosen_mode = wp_mode_combo.get_active_id() or "fill"

                def work():
                    wallpaper_prefs.save(chosen_path, chosen_mode)
                    if os.environ.get("RICEBOWL_DE_LIVE") == "1":
                        try:
                            resp = live.request("reload-wallpaper")
                            if not resp.get("ok"):
                                return "saved-next-login"
                            return "applied-live"
                        except (OSError, ValueError, live.LiveError):
                            return "saved-next-login"
                    return "saved-next-login"

                def done(status):
                    if status == "applied-live":
                        self._state("Wallpaper applied immediately")
                    else:
                        self._state("Wallpaper saved for the next RiceBowl login")

                self._background(work, done)

            wp_actions = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
            browse_btn = self.Gtk.Button(label=_("Browse image…"))
            browse_btn.connect("clicked", lambda _w: _browse_wallpaper())
            apply_wp_btn = self.Gtk.Button(label=_("Apply wallpaper now"))
            apply_wp_btn.get_style_context().add_class("suggested-action")
            apply_wp_btn.connect("clicked", lambda _w: _apply_wallpaper(False))
            reset_wp_btn = self.Gtk.Button(label=_("Use rice default"))
            reset_wp_btn.connect("clicked", lambda _w: _apply_wallpaper(True))
            wp_actions.pack_start(browse_btn, False, False, 0)
            wp_actions.pack_start(apply_wp_btn, False, False, 0)
            wp_actions.pack_start(reset_wp_btn, False, False, 0)
            self.content.pack_start(wp_actions, False, False, 0)
            per_screen = screen_wallpapers.build(self.Gtk, _, self._state)
            if per_screen is not None:
                self._text("Wallpaper per screen", css="ricespice-section")
                self.content.pack_start(per_screen, False, False, 0)
            self._text("Own galleries", css="ricespice-section")
            self._wallpaper_galleries(self.content, _pick_wallpaper, lambda: wp_state["path"])

            self._text("Saved monitor layout", css="ricespice-section")
            self._text("Save the current arrangement as a private preset. At every "
                       "RiceBowl login it is re-applied before the panel starts when "
                       "exactly the same monitors are connected; a different set of "
                       "monitors is left untouched. Trying a layout yourself always "
                       "needs a guarded trial and confirmation.",
                       css="ricespice-note")
            if saved is not None:
                self._button("Save current layout as preset", lambda: self._background(
                    lambda: display_power.save_layout(expected=saved),
                    lambda _result: self.show_page("displays")))
                if saved:
                    auto_trial = display_presets.auto_trial_enabled()
                    self._text("Optional fallback: if the saved layout cannot be re-applied "
                               "at login, offer it as a trial to confirm within 18 seconds. "
                               "Otherwise the original arrangement returns.",
                               css="ricespice-note")
                    self._button("Disable next-login monitor trial" if auto_trial else
                                 "Enable next-login monitor trial", lambda: self._background(
                                     lambda: display_presets.set_auto_trial(
                                         not auto_trial, expected=auto_trial),
                                     lambda _result: self.show_page("displays")))
                    try:
                        display_restore.plan(saved, outputs)
                    except ValueError as exc:
                        self._text("Full restore unavailable: " + str(exc),
                                   css="ricespice-note")
                    else:
                        self._button("Try entire saved monitor layout", lambda: self._background(
                            lambda: display_restore.begin(saved),
                            lambda change: self._display_confirmation(change)), primary=True)
                    for entry in saved:
                        self._text(f"{entry['name']} · {entry['mode']} · "
                                   f"{entry['scale']:g}× · {entry['x']},{entry['y']}")
                        if entry["name"] in {out.name for out in outputs}:
                            self._button("Try saved layout on " + entry["name"],
                                         lambda choice=entry: self._background(
                                             lambda: wayland_displays.begin_change(
                                                 choice["name"], choice["mode"], choice["scale"],
                                                 position=(choice["x"], choice["y"])),
                                             lambda change: self._display_confirmation(change)))
                    self._button("Forget saved monitor layout", lambda: self._background(
                        lambda: display_power.forget_layout(expected=saved),
                        lambda _result: self.show_page("displays")))
                else:
                    self._text("No monitor layout has been saved.", css="ricespice-note")
            self._state(f"{len(outputs)} active monitor(s) detected")
            self._show_content()

        self._background(load, present)

    def _monitor_mirror(self, outputs, mirrored):
        """Show the same picture on every monitor, or give each its own again."""
        self._text("Mirror screens", css="ricespice-section")
        active = {out.name for out in outputs}

        def attempt(source):
            self._background(lambda: display_power.begin(active, source),
                             self._display_confirmation)

        if mirrored:
            self._text(_("{} repeats the picture of {}. Size and position are chosen "
                         "automatically; end the mirroring to change them yourself.").format(
                             ", ".join(mirrored[1]), mirrored[0]), css="ricespice-note")
            self._button("Stop mirroring", lambda: attempt(""))
        elif len(outputs) < 2:
            self._text("Turn on a second monitor first.", css="ricespice-note")
        else:
            source = display_mirror.original(outputs, display_power.primary())
            self._text(_("Every monitor shows what {} shows, for example on a projector. "
                         "Black bars appear where the shapes differ.").format(source),
                       css="ricespice-note")
            self._button("Show the same picture on all monitors", lambda: attempt(source))

    def _monitor_use(self, connectors):
        """Which connected monitors are on, and which one carries the panel."""
        active = {item.name for item in connectors if item.enabled}
        self._text("Monitors in use", css="ricespice-section")
        self._text("One monitor always stays on. A change is undone after 18 seconds "
                   "unless you confirm it.", css="ricespice-note")

        def attempt(wanted):
            self._background(lambda: display_power.begin(wanted), self._display_confirmation)

        for item in connectors:
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            title = f"{item.name} · {item.description}" if item.description else item.name
            label = self._label(title + " · " + (_("On") if item.enabled else _("Off")))
            row.pack_start(label, True, True, 0)
            others = active - {item.name}
            switch = self.Gtk.Button(label=_("Turn off") if item.enabled else _("Turn on"))
            switch.get_accessible().set_name(f"{switch.get_label()}: {item.name}")
            switch.set_sensitive(bool(others) or not item.enabled)
            switch.connect("clicked", lambda _w, name=item.name, on=item.enabled:
                           attempt(active - {name} if on else active | {name}))
            only = self.Gtk.Button(label=_("Use only this one"))
            only.get_accessible().set_name(f"{only.get_label()}: {item.name}")
            only.set_sensitive(active != {item.name})
            only.connect("clicked", lambda _w, name=item.name: attempt({name}))
            row.pack_end(only, False, False, 0)
            row.pack_end(switch, False, False, 0)
            self.content.pack_start(row, False, False, 2)

        self._text("Main monitor", css="ricespice-section")
        self._text("The taskbar menu, the desktop icons and new notifications appear there "
                   "while it is connected.", css="ricespice-note")
        chosen = display_power.primary()
        combo = self.Gtk.ComboBoxText()
        combo.get_accessible().set_name(_("Main monitor"))
        combo.append("", _("Decide automatically"))
        for item in connectors:
            combo.append(item.name, item.name)
        if chosen and chosen not in {item.name for item in connectors}:
            combo.append(chosen, _("{} (not connected)").format(chosen))
        combo.set_active_id(chosen or "")
        combo.connect("changed", lambda widget: self._background(
            lambda name=widget.get_active_id() or None: display_power.set_primary(name),
            lambda _result: self._state("Main monitor changed")))
        self.content.pack_start(combo, False, False, 0)

    def _display_confirmation(self, change):
        self._state("Monitor trial started. Confirm before the 18-second timeout.")
        keep_button = self._button("Keep these display settings",
                                   lambda: self._keep_display(change), primary=True)
        self._show_content()
        serial = self.generation

        def poll():
            if self.closed or serial != self.generation or self.page != "displays":
                return False
            try:
                state, detail = display_guard.read_status(change)
            except (OSError, ValueError, RuntimeError) as exc:
                self._state(f"Display guard unavailable; wait for its automatic rollback: {exc}")
                keep_button.set_sensitive(False)
                return False
            self._state(f"Display trial: {state}. {detail}")
            if state not in ("starting", "pending"):
                keep_button.set_sensitive(False)
            if state == "kept":
                def _persist_layout():
                    try:
                        current_saved = display_presets.load()
                        display_power.save_layout(expected=current_saved)
                        return True
                    except (OSError, ValueError, RuntimeError):
                        return False

                def _on_persisted(ok):
                    if ok:
                        self._state("Monitor settings kept and saved for future logins")

                self._background(_persist_layout, _on_persisted)
            return state in ("starting", "pending")

        self.GLib.timeout_add(240, poll)

    def _keep_display(self, change):
        try:
            display_guard.keep_change(change)
            self._state("Confirmation sent; checking the display guard…")
        except (RuntimeError, ValueError, OSError) as exc:
            self._state(f"Could not confirm; automatic rollback remains active: {exc}")

    def _timezone(self):
        self._button("Refresh timezone", lambda: self.show_page("timezone"))
        self._text("Changes to the system timezone require authorization from the OS.",
                   css="ricespice-note")
        if backend.external_tool("timezone") is not None:
            self._button("Open alternate system date settings…",
                         lambda: self._background(
                             lambda: backend.open_external("timezone"),
                             lambda _result: self._state("System settings launch requested")))

        def present(snapshot):
            current, zones = snapshot["current"], snapshot["zones"]
            # One-shot notice carrying a backend-verified result across the re-render.
            notice = getattr(self, "_timezone_notice", None)
            self._timezone_notice = None
            self._state((notice + " · " if notice else "") + "System timezone: " + current)
            self._text("Date and time", css="ricespice-section")
            from datetime import datetime
            clock_label = self._label(
                datetime.now().strftime("%d.%m.%Y · %H:%M:%S"), css="ricespice-section")
            self.content.pack_start(clock_label, False, False, 0)
            calendar = self.Gtk.Calendar()
            calendar.set_halign(self.Gtk.Align.START)
            self.content.pack_start(calendar, False, False, 4)
            tick_gen = self.generation

            def _tick_clock():
                if self.generation != tick_gen or self.page != "timezone":
                    return False
                clock_label.set_text(datetime.now().strftime("%d.%m.%Y · %H:%M:%S"))
                return True

            self.GLib.timeout_add_seconds(1, _tick_clock)
            self._text("Automatic clock synchronization", css="ricespice-section")
            ntp = snapshot["ntp"]
            if ntp is None:
                self._text("System time synchronization state is unavailable.",
                           css="ricespice-note")
            elif not ntp["available"]:
                self._text("This system does not offer an automatic time service.",
                           css="ricespice-note")
            else:
                enabled = ntp["enabled"]
                self._text("Current state: " + ("enabled" if enabled else "disabled"),
                           css="ricespice-note")
                self._text("Changing this affects the whole system and may require polkit "
                           "authorization.", css="ricespice-note")

                def change_ntp():
                    if enabled:
                        dialog = self.Gtk.MessageDialog(
                            transient_for=self.window, modal=True,
                            message_type=self.Gtk.MessageType.QUESTION,
                            buttons=self.Gtk.ButtonsType.YES_NO,
                            text="Disable system-wide automatic time synchronization?")
                        choice = dialog.run()
                        dialog.destroy()
                        if choice != self.Gtk.ResponseType.YES:
                            return
                    self._background(lambda: backend.set_ntp(not enabled, expected=enabled),
                                     lambda _result: self.show_page("timezone"))

                self._button("Disable automatic time" if enabled else "Enable automatic time",
                             change_ntp)
            if ntp is not None and not ntp["enabled"]:
                self._text("Set local system date and time", css="ricespice-section")
                self._text("Only when automatic time is disabled. This changes the whole "
                           "computer clock and can affect TLS, logs and running services.",
                           css="ricespice-note")
                clock = self.Gtk.Entry()
                clock.set_max_length(19)
                clock.set_placeholder_text("YYYY-MM-DD HH:MM:SS")
                clock.get_accessible().set_name("Local system date and time")
                self.content.pack_start(clock, False, False, 0)

                def apply_clock():
                    value = clock.get_text().strip()
                    if len(value) != 19:
                        self._state("Enter a complete local date/time: YYYY-MM-DD HH:MM:SS")
                        return
                    dialog = self.Gtk.MessageDialog(
                        transient_for=self.window, modal=True,
                        message_type=self.Gtk.MessageType.QUESTION,
                        buttons=self.Gtk.ButtonsType.YES_NO,
                        text=f"Set the entire computer's local clock to {value}?")
                    approved = dialog.run() == self.Gtk.ResponseType.YES
                    dialog.destroy()
                    if approved:
                        def clock_set(verified):
                            self._timezone_notice = f"System clock set and verified: {verified}"
                            self.show_page("timezone")

                        self._background(lambda: backend.set_system_clock(value, expected_ntp=False),
                                         clock_set)

                self._button("Set system date/time…", apply_clock)
            self._text("Search for a timezone", css="ricespice-section")
            search = self.Gtk.SearchEntry()
            search.set_placeholder_text("e.g. Europe/Berlin")
            search.get_accessible().set_name("Search system timezones")
            self.content.pack_start(search, False, False, 0)
            chosen = {"name": current}
            selected = self._label("Selected: " + current, css="ricespice-note")
            self.content.pack_start(selected, False, False, 0)
            choices = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=3)
            self.content.pack_start(choices, False, False, 0)
            visible = []

            def apply():
                name = chosen["name"]
                if name == current:
                    self._state("System timezone is already " + current)
                    return
                self._background(lambda: backend.set_timezone(name, expected=current),
                                 lambda _result: self.show_page("timezone"))

            apply_button = self._button("Apply system timezone", apply, primary=True)
            apply_button.set_sensitive(False)

            def choose(name):
                chosen["name"] = name
                selected.set_text("Selected: " + name)
                apply_button.set_sensitive(name != current)

            def update(_entry=None):
                for child in tuple(choices.get_children()):
                    child.destroy()
                text = search.get_text().strip().casefold()
                visible[:] = [name for name in zones if text in name.casefold()][:12] if text else []
                if not text:
                    choices.pack_start(self._label("Type to find a timezone; current selection is unchanged.",
                                                   css="ricespice-note"), False, False, 0)
                elif not visible:
                    choices.pack_start(self._label("No matching system timezones.",
                                                   css="ricespice-note"), False, False, 0)
                else:
                    for name in visible:
                        self._button(name, lambda value=name: choose(value), parent=choices)
                    if len([name for name in zones if text in name.casefold()]) > len(visible):
                        choices.pack_start(self._label("More matches exist; refine the search.",
                                                       css="ricespice-note"), False, False, 0)
                choices.show_all()

            # Local filtering is immediate; SearchEntry's search-changed may be delayed.
            search.connect("changed", update)
            search.connect("activate", lambda _entry: choose(visible[0]) if visible else None)
            update()
            self._show_content()

        def time_snapshot():
            result = backend.timezone_snapshot()
            try:
                result["ntp"] = backend.ntp_snapshot()
            except backend.SettingsError:
                result["ntp"] = None
            return result

        self._background(time_snapshot, present)

    def _power(self):
        self._button("Refresh power state", lambda: self.show_page("power"), sheet="above")

        def present(snapshot):
            battery = snapshot["battery"]
            self._text("Battery: " + (f"{battery['percent']}% · {battery['label']}"
                                      if battery is not None else "No battery detected"),
                       css="ricespice-note")
            current, supported = snapshot["current"], snapshot["supported"]
            self._text("Energy profile", css="ricespice-section")
            if current not in supported:
                self._text("No supported power-profile service or active profile available.",
                           css="ricespice-note")
            else:
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name("Energy profile")
                for profile in supported:
                    combo.append(profile, _(profile.replace("-", " ").title()))
                combo.set_active_id(current)
                self.content.pack_start(combo, False, False, 0)

                def apply():
                    selected = combo.get_active_id()
                    if selected is None:
                        self._state("Select a power profile first")
                        return
                    self._background(
                        lambda: backend.set_power_profile(selected, expected=current),
                        lambda _result: self.show_page("power"))

                self._button("Apply energy profile", apply, primary=True)
            self._show_content()

        self._background(backend.power_snapshot, present)
        self._energy_policy()
        switches.game_mode_section(self)
        if self.luna:
            self._text("Lock or stand by now", css="ricespice-section")
        self._text("Lock the current desktop or request a system suspend.",
                   css="ricespice-note")
        self._button("Lock screen", lambda: self._background(
            lambda: backend.power_action("lock"),
            lambda _result: self._state("Lock screen launched")), primary=True)

        def confirm():
            if os.environ.get("RICEBOWL_DE_NESTED") == "1":
                self._state("Suspend is disabled in nested preview")
                return
            dialog = self.Gtk.MessageDialog(
                transient_for=self.window, modal=True, message_type=self.Gtk.MessageType.QUESTION,
                buttons=self.Gtk.ButtonsType.YES_NO,
                text="Suspend this computer now?")
            if self.luna:
                dialog.get_style_context().add_class("luna-owned-dialog")
            response = dialog.run()
            dialog.destroy()
            if response == self.Gtk.ResponseType.YES:
                self._background(lambda: backend.power_action("suspend"),
                                 lambda _result: self._state("Suspend requested"))

        self._button("Suspend computer…", confirm)

    def _meridian_renderer_card(self) -> None:
        from . import renderer_prefs
        card = self._meridian_card("Graphics & Memory Mode")
        current = renderer_prefs.load().get("mode", "auto")
        combo = self.Gtk.ComboBoxText()
        combo.get_accessible().set_name(_("Graphics & Memory Mode"))
        combo.append("auto", _("Auto (GPU — smooth, Nvidia & Gaming)"))
        combo.append("low-ram", _("Low-RAM (CPU pixman — lowest RAM)"))
        combo.set_active_id(current if current in ("auto", "low-ram") else "auto")

        def changed(widget):
            chosen = widget.get_active_id()
            if chosen:
                renderer_prefs.save(chosen)
                self._state("Graphics mode saved (applies on next login)")

        combo.connect("changed", changed)
        self._meridian_row(
            card,
            "Compositor renderer",
            combo,
            subtitle="GPU mode enables smooth animations, Nvidia & Steam/Wine. Low-RAM saves ~40-60 MB RAM. Applies on next login.",
        )

    def _meridian_battery(self) -> None:
        """Big Sur style Battery pane: level card first, then power mode, timers, lock/suspend."""
        self._button("Refresh power state", lambda: self.show_page("battery"), sheet="above")
        status = self._meridian_card("Battery")
        mode = self._meridian_card("Power Mode")

        def present(snapshot):
            battery = snapshot["battery"]
            if battery is None:
                self._meridian_row(status, "No battery detected",
                                   self.Gtk.Label(label=""),
                                   subtitle="This computer runs on mains power only, or the "
                                            "system does not report a battery.")
            else:
                percent = max(0, min(100, int(battery["percent"])))
                big = self.Gtk.Label(label=f"{percent}%")
                big.get_style_context().add_class("meridian-battery-percent")
                self._meridian_row(status, battery["label"], big)
                bar = self.Gtk.LevelBar()
                bar.set_min_value(0)
                bar.set_max_value(100)
                bar.set_value(percent)
                bar.set_margin_start(12)
                bar.set_margin_end(12)
                bar.set_margin_bottom(8)
                bar.get_accessible().set_name(_("Battery level"))
                status.pack_start(bar, False, False, 0)
                note = self.Gtk.Label(
                    label=_("Usage history is not recorded, so no graph is shown."), xalign=0.0)
                note.get_style_context().add_class("meridian-row-sub")
                note.set_margin_start(12)
                note.set_margin_bottom(8)
                status.pack_start(note, False, False, 0)
            current, supported = snapshot["current"], snapshot["supported"]
            if current not in supported:
                self._meridian_row(mode, "Energy profile", self.Gtk.Label(label=""),
                                   subtitle="No supported power-profile service is available.")
            else:
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name(_("Energy profile"))
                for profile in supported:
                    combo.append(profile, _(profile.replace("-", " ").title()))
                combo.set_active_id(current)

                def changed(widget):
                    selected = widget.get_active_id()
                    if selected is None or selected == current:
                        return
                    self._background(
                        lambda: backend.set_power_profile(selected, expected=current),
                        lambda _result: self.show_page("battery"))

                combo.connect("changed", changed)
                self._meridian_row(mode, "Energy profile", combo)
            self._show_content()

        self._background(backend.power_snapshot, present)
        self._meridian_renderer_card()
        self._energy_policy()
        switches.game_mode_section(self)
        actions = self._meridian_card("Lock or stand by now")
        lock_btn = self.Gtk.Button(label=_("Lock Screen"))
        lock_btn.connect("clicked", lambda _b: self._background(
            lambda: backend.power_action("lock"),
            lambda _result: self._state("Lock screen launched")))
        self._meridian_row(actions, "Lock the current desktop", lock_btn)
        suspend_btn = self.Gtk.Button(label=_("Sleep…"))

        def confirm(_b):
            if os.environ.get("RICEBOWL_DE_NESTED") == "1":
                self._state("Suspend is disabled in nested preview")
                return
            dialog = self.Gtk.MessageDialog(
                transient_for=self.window, modal=True, message_type=self.Gtk.MessageType.QUESTION,
                buttons=self.Gtk.ButtonsType.YES_NO, text=_("Suspend this computer now?"))
            response = dialog.run()
            dialog.destroy()
            if response == self.Gtk.ResponseType.YES:
                self._background(lambda: backend.power_action("suspend"),
                                 lambda _result: self._state("Suspend requested"))

        suspend_btn.connect("clicked", confirm)
        self._meridian_row(actions, "Put the computer to sleep", suspend_btn)

    def _phantom_clock_section(self) -> None:
        self._text("Clock", css="ricespice-section")
        try:
            current = luna_panel_settings.load()
        except luna_panel_settings.LunaPanelError as exc:
            self._text(f"Clock preferences unavailable: {exc}", css="ricespice-note")
            self._button("Retry clock preferences", lambda: self.show_page("taskbar"))
        else:
            current_format = current["clock_format"]
            live = self._live_input()
            self._text(
                _("Choose the time format shown in the Phantom topbar clock.")
                + _(" Changes apply immediately." if live else " Applies on next Phantom login."),
                css="ricespice-note",
            )
            formats = self.Gtk.ComboBoxText()
            formats.get_accessible().set_name("Clock format")
            formats.append("24h", _("24-hour  ·  14:05"))
            formats.append("12h", _("12-hour  ·  2:05 PM"))
            formats.set_active_id(current_format)
            self.content.pack_start(formats, False, False, 0)

            def save_clock():
                chosen = formats.get_active_id() or current_format
                self._background(
                    lambda: luna_panel_settings.save(chosen),
                    lambda _v: self.show_page("taskbar"),
                )

            save_btn = self._button("Apply clock format", save_clock, primary=True)
            formats.connect(
                "changed",
                lambda w: save_btn.set_sensitive((w.get_active_id() or current_format) != current_format),
            )
            save_btn.set_sensitive(False)

    def _taskbar(self):
        """Taskbar & panel preferences of Luna."""
        self._text("The native XP taskbar shows your running windows, "
                   "application tray and live system indicators.", css="ricespice-note")
        self._text("Taskbar behavior", css="ricespice-section")
        try:
            saved = luna_taskbar_settings.load()
        except luna_taskbar_settings.TaskbarSettingsError as exc:
            self._text(f"Taskbar preferences unavailable: {exc}", css="ricespice-note")
            self._button("Retry taskbar preferences", lambda: self.show_page("taskbar"))
        else:
            behavior_live = self._live_input()
            self._text("Quick Launch exposes Apps, Terminal and Show Desktop. "
                       "Auto-hide reduces the panel to a 3-pixel edge handle; "
                       "enter the edge to reveal it. "
                       + ("Both change in the running taskbar as soon as you apply them, "
                          "without changing other rices." if behavior_live else
                          "Both apply at the next Luna session, without changing "
                          "other rices."),
                       css="ricespice-note")
            auto_hide = self.Gtk.CheckButton(label="Automatically hide the taskbar")
            quick_launch = self.Gtk.CheckButton(label="Show Quick Launch buttons")
            auto_hide.set_active(saved["auto_hide"])
            quick_launch.set_active(saved["quick_launch"])
            for control in (auto_hide, quick_launch):
                self.content.pack_start(control, False, False, 0)

            def save_behavior():
                desired = {"auto_hide": auto_hide.get_active(),
                           "quick_launch": quick_launch.get_active()}
                self._background(
                    lambda: luna_taskbar_settings.save(desired, expected=saved),
                    lambda _value: self.show_page("taskbar"))

            save_button = self._button("Apply taskbar options" if behavior_live else
                                       "Save taskbar options for next Luna login",
                                       save_behavior, primary=True)

            def sync_button(_widget=None):
                save_button.set_sensitive(
                    auto_hide.get_active() != saved["auto_hide"]
                    or quick_launch.get_active() != saved["quick_launch"])

            auto_hide.connect("toggled", sync_button)
            quick_launch.connect("toggled", sync_button)
            sync_button()
        self._text("Taskbar position is specified by the selected Rice recipe; "
                   "drag-to-reposition and a separate Lock taskbar switch are "
                   "not supported.", css="ricespice-note")

        self._text("Clock", css="ricespice-section")
        try:
            current = luna_panel_settings.load()
        except luna_panel_settings.LunaPanelError as exc:
            self._text(f"Clock preferences unavailable: {exc}", css="ricespice-note")
            self._button("Retry clock preferences", lambda: self.show_page("taskbar"))
        else:
            current_format = current["clock_format"]
            live = self._live_input()
            self._text("Choose the time format shown in the native Luna taskbar. "
                       + ("It changes in the running taskbar as soon as you apply it; "
                          "other rices are not changed." if live else
                          "This applies when Luna is next started; the current "
                          "desktop and other rices are not changed."),
                       css="ricespice-note")
            formats = self.Gtk.ComboBoxText()
            formats.get_accessible().set_name("Luna clock format")
            formats.append("24h", _("24-hour  ·  14:05"))
            formats.append("12h", _("12-hour  ·  2:05 PM"))
            formats.set_active_id(current_format)
            self.content.pack_start(formats, False, False, 0)
            example = self._label("", css="ricespice-note")
            self.content.pack_start(example, False, False, 0)

            def apply():
                chosen = formats.get_active_id()
                if chosen not in luna_panel_settings.FORMATS:
                    self._state("Choose a valid clock format")
                    return
                self._background(
                    lambda: luna_panel_settings.save({"clock_format": chosen},
                                                     expected=current),
                    lambda _saved: self.show_page("taskbar"))

            save = self._button("Apply clock format" if live else
                                "Save clock format for next Luna login",
                                apply, primary=True)

            def update(_widget=None):
                selected = formats.get_active_id()
                example.set_text("Preview: " + ("2:05 PM" if selected == "12h"
                                                else "14:05"))
                save.set_sensitive(selected in luna_panel_settings.FORMATS
                                   and selected != current_format)

            formats.connect("changed", update)
            update()
            self._state(f"Current saved clock format: {current_format}"
                        + ("" if live else " · " + _("next Luna login")))

        self._text("Quick Launch programs", css="ricespice-section")
        ql_items = luna_quick_launch.load()
        installed = default_apps.installed_applications()
        builtin_names = dict(luna_quick_launch.BUILTINS)
        for idx, item in enumerate(ql_items):
            if item.startswith("desktop:"):
                did = item[len("desktop:"):]
                disp = installed.get(did, {}).get("Name", did)
            else:
                disp = _(builtin_names.get(item, item))
            qrow = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
            qlbl = self.Gtk.Label(label=disp)
            qlbl.set_xalign(0)
            qrow.pack_start(qlbl, True, True, 0)
            up_btn = self.Gtk.Button(label="↑")
            up_btn.set_sensitive(idx > 0)
            up_btn.connect("clicked", lambda _b, i=idx: self._background(
                lambda: luna_quick_launch.save(
                    ql_items[:i - 1] + [ql_items[i], ql_items[i - 1]] + ql_items[i + 1:]
                ),
                lambda _r: self.show_page("taskbar"),
            ))
            dn_btn = self.Gtk.Button(label="↓")
            dn_btn.set_sensitive(idx + 1 < len(ql_items))
            dn_btn.connect("clicked", lambda _b, i=idx: self._background(
                lambda: luna_quick_launch.save(
                    ql_items[:i] + [ql_items[i + 1], ql_items[i]] + ql_items[i + 2:]
                ),
                lambda _r: self.show_page("taskbar"),
            ))
            rm_btn = self.Gtk.Button(label=_("Remove"))
            rm_btn.connect("clicked", lambda _b, i=idx: self._background(
                lambda: luna_quick_launch.save(ql_items[:i] + ql_items[i + 1:]),
                lambda _r: self.show_page("taskbar"),
            ))
            qrow.pack_start(up_btn, False, False, 0)
            qrow.pack_start(dn_btn, False, False, 0)
            qrow.pack_start(rm_btn, False, False, 0)
            self.content.pack_start(qrow, False, False, 0)

        ql_add_box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        ql_combo = self.Gtk.ComboBoxText()
        ql_combo.get_accessible().set_name("Add to Quick Launch")
        for bid, bname in luna_quick_launch.BUILTINS:
            if bid not in ql_items:
                ql_combo.append(bid, _(bname))
        for did, entry in sorted(installed.items(), key=lambda kv: kv[1].get("Name", kv[0]).casefold()):
            key = f"desktop:{did}"
            if key not in ql_items:
                ql_combo.append(key, entry.get("Name", did))
        ql_combo.set_active(0)
        ql_add_btn = self.Gtk.Button(label=_("Add to Quick Launch"))
        ql_add_btn.set_sensitive(len(ql_items) < luna_quick_launch.MAX_ITEMS)
        ql_add_btn.connect("clicked", lambda _b: self._background(
            lambda: luna_quick_launch.save(ql_items + ([ql_combo.get_active_id()] if ql_combo.get_active_id() else [])),
            lambda _r: self.show_page("taskbar"),
        ))
        ql_reset_btn = self.Gtk.Button(label=_("Reset Quick Launch"))
        ql_reset_btn.connect("clicked", lambda _b: self._background(
            lambda: luna_quick_launch.reset(),
            lambda _r: self.show_page("taskbar"),
        ))
        self._bounded_combo(ql_combo)
        ql_add_box.pack_start(ql_combo, False, False, 0)
        ql_add_box.pack_start(ql_add_btn, False, False, 0)
        ql_add_box.pack_start(ql_reset_btn, False, False, 0)
        self.content.pack_start(ql_add_box, False, False, 0)

        self._text("Related controls", css="ricespice-section")
        flow = self._luna_new_flow()
        for key in ("notifications", "network", "audio", "power", "timezone", "appearance"):
            flow.add(self._luna_category_button(key))
        self.content.pack_start(flow, False, False, 0)
        self._text("Start favorites and recent programs are managed in the Start menu. "
                   "Per-app icon visibility is provider-owned; no false toggles "
                   "are shown.", css="ricespice-note")

    def _desktop_app_shortcuts_section(self, *, meridian_card=None) -> None:
        """Add or remove installed .desktop app shortcuts on the user's Desktop."""
        apps = desktop_shortcuts.available_apps()
        on_desktop = [a for a in apps if a["on_desktop"]]
        combo = self.Gtk.ComboBoxText()
        combo.get_accessible().set_name("Add application to Desktop")
        for app in apps:
            combo.append(str(app["id"]), str(app["name"]))
        if apps:
            combo.set_active(0)

        def add_selected(_b=None):
            chosen = combo.get_active_id()
            if not chosen:
                return
            self._background(
                lambda: desktop_shortcuts.add_to_desktop(chosen),
                lambda _p: (self._state(f"Added {chosen} to Desktop"),
                            self.show_page(self.page)),
            )

        add_box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        self._bounded_combo(combo)
        add_box.pack_start(combo, False, False, 0)
        if self.phantom:
            self._text("App shortcuts on Desktop", css="ricespice-section")
            combo.set_hexpand(True)
            self._button("Add to Desktop", add_selected, primary=True, parent=add_box)
            self.content.pack_start(add_box, False, False, 0)
        elif meridian_card is not None:
            add_btn = self.Gtk.Button(label=_("Add to Desktop"))
            add_btn.get_style_context().add_class("suggested-action")
            add_btn.connect("clicked", add_selected)
            add_box.pack_start(add_btn, False, False, 0)
            self._meridian_row(meridian_card, "App shortcuts on Desktop", add_box)
        else:
            self._text("App shortcuts on Desktop", css="ricespice-section")
            self.content.pack_start(add_box, False, False, 0)
            self._button("Add to Desktop", add_selected, primary=True, parent=add_box)

        for app in on_desktop:
            ident = str(app["id"])
            name = str(app["name"])
            rm_btn = self.Gtk.Button(label=_("Remove from Desktop"))
            rm_btn.connect(
                "clicked",
                lambda _b, did=ident: self._background(
                    lambda: desktop_shortcuts.remove_from_desktop(did),
                    lambda _r: (self._state(f"Removed {did} from Desktop"),
                                self.show_page(self.page)),
                ),
            )
            if meridian_card is not None:
                self._meridian_row(meridian_card, name, rm_btn, subtitle=ident)
            else:
                row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
                lbl = self.Gtk.Label(label=name)
                lbl.set_xalign(0)
                row.pack_start(lbl, True, True, 0)
                row.pack_start(rm_btn, False, False, 0)
                self.content.pack_start(row, False, False, 0)
        if self.phantom:
            return
        self._icon_theme_section(
            None if meridian_card is None else self._meridian_card("Icons"))
        self._terminal_style_section(
            None if meridian_card is None else self._meridian_card("Terminal"))
        self._browser_style_section(
            None if meridian_card is None else self._meridian_card("Browser"))
        if meridian_card is not None:
            widgets_btn = self.Gtk.Button(label=_("Desktop Widgets…"))
            widgets_btn.connect("clicked", lambda _b: self.show_page("widgets"))
            self._meridian_row(
                self._meridian_card("Desktop Widgets"),
                "Desktop Widgets",
                widgets_btn,
                subtitle="Configure visibility, positions and weather location.",
            )
        elif self.luna:
            self._desktop_widgets_section()
        else:
            widgets_btn = self.Gtk.Button(label=_("Desktop Widgets…"))
            widgets_btn.connect("clicked", lambda _b: self.show_page("widgets"))
            self.content.pack_start(widgets_btn, False, False, 0)

    def _terminal_style_section(self, meridian_card=None) -> None:
        """Switch for the per-rice terminal skin (colors, font, prompt); off = plain foot."""
        from . import terminal_skins
        switch = self.Gtk.Switch()
        switch.set_valign(self.Gtk.Align.CENTER)
        switch.set_active(terminal_skins.enabled())
        switch.get_accessible().set_name(_("Use rice terminal style"))
        switch.connect("notify::active", lambda sw, _p: self._background(
            lambda: terminal_skins.set_enabled(sw.get_active()),
            lambda _r: self._state("Terminal style saved")))
        note = "Colors, font and prompt of new terminals follow this rice. Your own shell files stay unchanged."
        if meridian_card is not None:
            self._meridian_row(meridian_card, "Use rice terminal style", switch, subtitle=note)
        else:
            self._text("Terminal", css="ricespice-section")
            self._text(note, css="ricespice-note")
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            label = self.Gtk.Label(label=_("Use rice terminal style"))
            label.set_xalign(0)
            row.pack_start(label, True, True, 0)
            row.pack_start(switch, False, False, 0)
            self.content.pack_start(row, False, False, 0)

    def _browser_style_section(self, meridian_card=None) -> None:
        """Switch for the per-rice Firefox/Waterfox skin (userChrome/userContent/user.js)."""
        from . import browser_skins
        switch = self.Gtk.Switch()
        switch.set_valign(self.Gtk.Align.CENTER)
        switch.set_active(browser_skins.enabled())
        switch.get_accessible().set_name(_("Use rice browser style"))

        def _toggle(want: bool) -> dict:
            if want:
                return browser_skins.apply()
            return browser_skins.restore()

        def _done(result: dict) -> None:
            if result.get("enabled"):
                if result.get("updated_profiles"):
                    self._state("Browser style updated (restart browser to apply)")
                else:
                    self._state("No Firefox or Waterfox profile found")
            else:
                self._state("Browser style restored")

        switch.connect("notify::active", lambda sw, _p: self._background(
            lambda: _toggle(sw.get_active()),
            _done))
        note = "Styles Firefox and Waterfox to match this rice. Restart the browser after changing."
        if meridian_card is not None:
            self._meridian_row(meridian_card, "Use rice browser style", switch, subtitle=note)
        else:
            self._text("Browser", css="ricespice-section")
            self._text(note, css="ricespice-note")
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            label = self.Gtk.Label(label=_("Use rice browser style"))
            label.set_xalign(0)
            row.pack_start(label, True, True, 0)
            row.pack_start(switch, False, False, 0)
            self.content.pack_start(row, False, False, 0)

    def _page_widgets(self) -> None:
        """Dedicated clean Desktop Widgets settings page."""
        from . import desktop_widgets_prefs as prefs
        look = ("phantom" if self.phantom else "meridian" if self.meridian
                else "win10" if self.win10 else "luna" if self.luna else "classic")
        declared = prefs.recipe_widgets(look)
        general_card = self._meridian_card("Desktop Widgets") if self.cards else None
        if self.phantom:
            self._phantom_desktop_icons_section()
        self._desktop_widgets_section(general_card, declared=declared, look=look)
        if self.phantom:
            self._phantom_clock_section()
            self._desktop_app_shortcuts_section()

    def _desktop_widgets_section(self, meridian_card=None, *, declared=None, look=None) -> None:
        """Show/hide desktop widgets, toggle individual widgets, reset positions, weather."""
        from . import desktop_widgets_prefs as prefs
        if look is None:
            look = ("phantom" if self.phantom else "meridian" if self.meridian
                    else "win10" if self.win10 else "luna" if self.luna else "classic")
        if declared is None:
            declared = prefs.recipe_widgets(look)
        switch = self.Gtk.Switch()
        switch.set_valign(self.Gtk.Align.CENTER)
        switch.get_accessible().set_name(_("Show desktop widgets"))
        switch.set_active(not prefs.load(None, look)["hidden"])
        switch.connect("notify::active", lambda sw, _p: self._background(
            lambda: prefs.set_hidden(None, look, not sw.get_active()),
            lambda _r: self._state("Desktop widgets saved")))
        reset = self.Gtk.Button(label=_("Reset widget positions"))
        reset.set_valign(self.Gtk.Align.CENTER)
        reset.connect("clicked", lambda _b: self._background(
            lambda: prefs.reset_positions(None, look),
            lambda _r: self._state("Widget positions reset")))
        note = "Drag a widget on the desktop to move it."
        switches = self._desktop_widget_switches(prefs, look, declared)
        if meridian_card is not None:
            self._meridian_row(meridian_card, "Show desktop widgets", switch, subtitle=note)
            self._meridian_row(meridian_card, "Reset widget positions", reset)
            if switches:
                items_card = self._meridian_card("Widgets")
                for caption, item_switch in switches:
                    self._meridian_row(items_card, caption, item_switch)
        else:
            self._text("Desktop Widgets", css="ricespice-section")
            self._text(note, css="ricespice-note")
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = self.Gtk.Label(label=_("Show desktop widgets"), xalign=0)
            row.pack_start(lbl, True, True, 0)
            row.pack_start(switch, False, False, 0)
            self.content.pack_start(row, False, False, 0)
            for caption, item_switch in switches:
                wrow = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
                wlbl = self.Gtk.Label(label=caption, xalign=0)
                wrow.pack_start(wlbl, True, True, 0)
                wrow.pack_start(item_switch, False, False, 0)
                self.content.pack_start(wrow, False, False, 0)
            self.content.pack_start(reset, False, False, 0)
        if any(kind == "weather" for _id, kind in declared):
            weather_card = self._meridian_card("Weather location") if self.cards else None
            self._weather_place_section(weather_card)
        if any(kind == "notes" for _id, kind in declared):
            notes_card = self._meridian_card("Sticky note") if self.cards else None
            self._sticky_note_section(notes_card)

    def _desktop_widget_switches(self, prefs, look, declared):
        """One clean Gtk.Switch per widget of this look's recipe (no duplicate CheckButton label)."""
        if not declared:
            return []
        disabled = set(prefs.load_disabled(None, look))
        default_off = prefs.recipe_default_off(look)
        enabled = set(prefs.load_enabled(None, look))
        kinds = [kind for _i, kind in declared]
        rows = []
        widgets: dict[str, Any] = {}

        def toggled(_sw, _param):
            off = {i for i, sw in widgets.items() if not sw.get_active() and i not in default_off}
            on = {i for i, sw in widgets.items() if sw.get_active() and i in default_off}
            self._background(lambda: prefs.set_choices(None, look, off, on),
                             lambda _r: self._state("Desktop widgets saved"))

        for widget_id, kind in declared:
            name = self.WIDGET_KIND_NAMES.get(kind, kind.replace("-", " ").capitalize())
            caption = _(name) + (f" ({widget_id})" if kinds.count(kind) > 1 else "")
            sw = self.Gtk.Switch()
            sw.set_valign(self.Gtk.Align.CENTER)
            sw.get_accessible().set_name(caption)
            sw.set_active(widget_id in enabled if widget_id in default_off
                          and widget_id not in disabled else widget_id not in disabled
                          and widget_id not in default_off)
            widgets[widget_id] = sw
            rows.append((caption, sw))
        for sw in widgets.values():
            sw.connect("notify::active", toggled)
        return rows

    WIDGET_KIND_NAMES = {
        "analog-clock": "Analog clock", "digital-clock": "Digital clock",
        "calendar": "Calendar", "vitals": "System vitals", "media": "Music",
        "weather": "Weather", "storage": "Storage", "net-speed": "Network speed",
        "notes": "Sticky note", "timer": "Focus timer", "updates": "System updates",
        "clock": "Clock", "date": "Date", "system": "System",
        "text": "Text", "network": "Network", "audio": "Audio", "battery": "Battery",
        "bluetooth": "Bluetooth",
    }

    def _sticky_note_section(self, meridian_card=None) -> None:
        """Edit the desktop Sticky Note widget (owner-private JSON, max 320 chars)."""
        from . import sticky_note
        current = sticky_note.load()
        title_entry = self.Gtk.Entry()
        title_entry.set_max_length(sticky_note.MAX_TITLE)
        title_entry.set_placeholder_text(_("Note title"))
        title_entry.set_text(current["title"])
        title_entry.get_accessible().set_name(_("Note title"))

        body_view = self.Gtk.TextView()
        body_view.set_wrap_mode(self.Gtk.WrapMode.WORD_CHAR)
        body_view.get_buffer().set_text(current["body"])
        body_view.get_accessible().set_name(_("Sticky note"))
        body_scroll = self.Gtk.ScrolledWindow()
        body_scroll.set_policy(self.Gtk.PolicyType.NEVER, self.Gtk.PolicyType.AUTOMATIC)
        body_scroll.set_min_content_height(78)
        body_scroll.set_max_content_height(120)
        body_scroll.set_shadow_type(self.Gtk.ShadowType.IN)
        body_scroll.add(body_view)

        save_btn = self.Gtk.Button(label=_("Save note"))
        save_btn.get_style_context().add_class("suggested-action")

        def save_it(_widget):
            buf = body_view.get_buffer()
            text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
            title = title_entry.get_text()
            self._background(
                lambda: sticky_note.save(None, title, text),
                lambda _r: self._state("Sticky note saved"),
            )

        save_btn.connect("clicked", save_it)
        if meridian_card is not None:
            self._meridian_row(meridian_card, "Note title", title_entry)
            meridian_card.pack_start(body_scroll, False, False, 6)
            btn_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            btn_row.pack_end(save_btn, False, False, 0)
            meridian_card.pack_start(btn_row, False, False, 4)
        else:
            self._text("Sticky note", css="ricespice-section")
            self.content.pack_start(title_entry, False, False, 2)
            self.content.pack_start(body_scroll, False, False, 4)
            btn_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            btn_row.pack_end(save_btn, False, False, 0)
            self.content.pack_start(btn_row, False, False, 2)

    def _desktop_widget_choices(self, prefs, look, declared):
        """One checkbox per widget of this look's recipe; unticked = switched off."""
        if not declared:
            return []
        disabled = set(prefs.load_disabled(None, look))
        default_off = prefs.recipe_default_off(look)
        enabled = set(prefs.load_enabled(None, look))
        kinds = [kind for _i, kind in declared]
        boxes = []
        checks = {}

        def toggled(_check):
            off = {i for i, c in checks.items() if not c.get_active() and i not in default_off}
            on = {i for i, c in checks.items() if c.get_active() and i in default_off}
            self._background(lambda: prefs.set_choices(None, look, off, on),
                             lambda _r: self._state("Desktop widgets saved"))

        for widget_id, kind in declared:
            name = self.WIDGET_KIND_NAMES.get(kind, kind.replace("-", " ").capitalize())
            caption = _(name) + (f" ({widget_id})" if kinds.count(kind) > 1 else "")
            check = self.Gtk.CheckButton(label=caption)
            check.get_accessible().set_name(caption)
            check.set_active(widget_id in enabled if widget_id in default_off
                             and widget_id not in disabled else widget_id not in disabled
                             and widget_id not in default_off)
            checks[widget_id] = check
            boxes.append((caption, check))
        for check in checks.values():
            check.connect("toggled", toggled)
        return boxes

    def _weather_place_section(self, meridian_card=None) -> None:
        """Pick the weather widget's place (city search only when Search is pressed)."""
        from . import weather
        current = weather.load_config()
        entry = self.Gtk.Entry()
        entry.set_placeholder_text(_("City"))
        entry.get_accessible().set_name(_("Weather place"))
        search = self.Gtk.Button(label=_("Search"))
        results = self.Gtk.ComboBoxText()
        results.get_accessible().set_name(_("Search results"))
        found: list[dict] = []
        shown = _("Weather place") + ": " + (current["name"] if current else _("not set"))
        place_label = self.Gtk.Label(label=shown, xalign=0.0)

        def populated(items):
            found[:] = items or []
            results.remove_all()
            for item in found:
                results.append_text(item["label"])
            if found:
                results.set_active(0)
                results_row.set_no_show_all(False)
                results_row.show_all()
                self._state("Pick a place and press Use this place")
            else:
                results_row.hide()
                self._state("No places found (or search unavailable offline)")

        def run_search(_widget):
            query = entry.get_text()

            def work():
                try:
                    return weather.search(query)
                except (OSError, ValueError):
                    return []

            self._background(work, populated)

        use = self.Gtk.Button(label=_("Use this place"))

        def choose(_widget):
            index = results.get_active()
            if not 0 <= index < len(found):
                return
            item = found[index]

            def saved(_r):
                place_label.set_text(_("Weather place") + ": " + item["name"])
                self._state("Weather place saved")

            self._background(
                lambda: weather.save_config(None, item["name"], item["lat"], item["lon"]), saved)

        search.connect("clicked", run_search)
        entry.connect("activate", run_search)
        use.connect("clicked", choose)
        results_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        results_row.pack_start(results, True, True, 0)
        results_row.pack_start(use, False, False, 0)
        results_row.set_no_show_all(True)
        box = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=8)
        line = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        line.pack_start(entry, True, True, 0)
        line.pack_start(search, False, False, 0)
        for child in (place_label, line, results_row):
            box.pack_start(child, False, False, 0)
        if meridian_card is not None:
            self._meridian_row(meridian_card, "Weather location", box,
                               subtitle="Searching sends the city name to Open-Meteo.")
        else:
            self._text("Weather location", css="ricespice-section")
            self._text("Searching sends the city name to Open-Meteo.", css="ricespice-note")
            self.content.pack_start(box, False, False, 0)

    def _icon_theme_section(self, meridian_card=None) -> None:
        """Icon theme of this look's shell (menus, taskbar/dock, launchers)."""
        from . import desktop_icons
        look = ("meridian" if self.meridian else "win10" if self.win10
                else "luna" if self.luna else "phantom" if self.phantom else "classic")
        combo = self.Gtk.ComboBoxText()
        combo.get_accessible().set_name("Icon theme")
        combo.append("", _("Rice default"))
        for directory, name in desktop_icons.installed_icon_themes():
            combo.append(directory, name)
        current = desktop_icons.load_theme(look) or ""
        if not combo.set_active_id(current):
            combo.set_active_id("")

        def changed(widget):
            chosen = widget.get_active_id() or None
            self._background(
                lambda: (desktop_icons.save_theme(look, chosen), desktop_icons.notify_shell()),
                lambda _r: self._state("Icon theme saved"))

        combo.connect("changed", changed)
        note = ("Used by the menus, the taskbar and app shortcuts of this rice."
                if (self.luna or self.win10) else
                "Used by the menus, the taskbar or Dock and app shortcuts of this rice.")
        if meridian_card is not None:
            self._meridian_row(meridian_card, "Icon theme", combo, subtitle=note)
        else:
            self._text("Icon theme", css="ricespice-section")
            self._text(note, css="ricespice-note")
            self.content.pack_start(combo, False, False, 0)

    def _reopen_settings_for_live_rice(self, target_token: str) -> None:
        """If live-switching changed between Meridian/Luna/Win10/generic, reopen settings in the new UI."""
        new_meridian = "meridian" in target_token
        new_luna = "xp-luna" in target_token
        new_win10 = "win10" in target_token
        new_phantom = "phantom" in target_token
        if (new_meridian == self.meridian and new_luna == self.luna
                and new_win10 == self.win10 and new_phantom == self.phantom):
            self.show_page(self.page)
            return
        # launch() starts the new window only after this one has given up the
        # single-instance socket, so the two never race for it. It opens on
        # the rice choice again, in the look of the new rice.
        self.reopen_requested = True
        self.reopen_look = ("meridian" if new_meridian else "luna" if new_luna
                            else "win10" if new_win10 else "phantom" if new_phantom else "")
        self.reopen_page = RICE_CHOICE_PAGE
        self.window.destroy()

    def _graphics_mode_section(self) -> None:
        self._text("Graphics & Memory Mode", css="ricespice-section")
        rmode = renderer_prefs.load()
        rcombo = self.Gtk.ComboBoxText()
        rcombo.get_accessible().set_name("Graphics & Memory Mode")
        rcombo.append("auto", _("Auto (GPU — smooth, Nvidia & Gaming)"))
        rcombo.append("low-ram", _("Low-RAM (CPU pixman — lowest RAM)"))
        rcombo.set_active_id("low-ram" if rmode == "low-ram" else "auto")
        self.content.pack_start(rcombo, False, False, 0)
        rcombo.connect("changed", lambda w: self._background(
            lambda: renderer_prefs.save(w.get_active_id() or "auto"),
            lambda _s: self._state("Graphics mode saved (applies on next login)")))

    def _phantom_desktop_icons_section(self) -> None:
        self._text("System desktop icons", css="ricespice-section")
        d_icons = meridian_settings.load_desktop_icons()
        hidden_actions = meridian_settings.load_hidden_actions()
        flag_map = {"documents": "files", "computer": "drives", "trash": "trash", "network": "network"}
        for iaction, ilabel in (
            ("documents", "Files"),
            ("computer", "Computer"),
            ("internet", "Browser"),
            ("terminal", "Terminal"),
            ("trash", "Trash"),
        ):
            shown = iaction not in hidden_actions
            if shown and iaction in flag_map:
                shown = bool(d_icons.get(flag_map[iaction], True))
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("phantom-item-row")
            lbl = self.Gtk.Label(label=_(ilabel), xalign=0)
            lbl.get_style_context().add_class("phantom-row-label")
            sw = self.Gtk.Switch()
            sw.set_active(shown)
            sw.set_valign(self.Gtk.Align.CENTER)
            sw.get_accessible().set_name(_(ilabel))
            sw.connect("notify::active", lambda w, _p, act=iaction: self._background(
                lambda: meridian_settings.set_desktop_icon_hidden(act, not bool(w.get_active())),
                lambda _r: self._state("Desktop icon preference saved"),
            ))
            row.pack_start(lbl, True, True, 0)
            row.pack_start(sw, False, False, 0)
            self.content.pack_start(row, False, False, 0)

    def _appearance(self):
        def present():
            model = appearance_model()
            self._text("Desktop design", css="ricespice-section")
            self._rice_picker()
            self._text("Running now: " + model["running_text"], css="ricespice-note")
            self._state("Next login: " + model["next_login_text"])
            if self.luna:
                self._text("System desktop icons", css="ricespice-section")
                d_icons = meridian_settings.load_desktop_icons()
                for ikey, ilabel in (
                    ("drives", "My Computer"),
                    ("files", "My Documents"),
                    ("trash", "Recycle Bin"),
                    ("network", "My Network Places"),
                ):
                    chk = self.Gtk.CheckButton(label=_(ilabel))
                    chk.set_active(bool(d_icons.get(ikey, True)))
                    chk.connect("toggled", lambda w, k=ikey: self._background(
                        lambda: meridian_settings.save_desktop_icons({k: bool(w.get_active())}),
                        lambda _r: self._state("Desktop icon preference saved"),
                    ))
                    self.content.pack_start(chk, False, False, 0)
            if self.phantom:
                self._icon_theme_section(None)
                self._terminal_style_section()
                self._browser_style_section()
                self._graphics_mode_section()
                self._show_content()
                return
            if self.win10:
                self._icon_theme_section(None)
                self._terminal_style_section()
                self._browser_style_section()
                self._button("Open Wallpaper settings…", lambda: self.show_page("wallpaper"))
                self._graphics_mode_section()
                self._show_content()
                return
            self._desktop_app_shortcuts_section()
            self._text("Desktop background", css="ricespice-section")
            self._text("Wallpapers belong to Rice recipes. The installed Rice Creator "
                       "can select bundled backgrounds or import verified private PNGs. "
                       "Save and activate that recipe to use its wallpaper; this Control "
                       "Panel does not silently overwrite the running desktop.",
                       css="ricespice-note")
            if backend.external_tool("luna_creator") is not None:
                self._button("Open Rice Creator for wallpaper and themes…",
                             lambda: self._background(
                                 lambda: backend.open_external("luna_creator"),
                                 lambda _result: self._state("Rice Creator launch requested")))
            else:
                self._text("Rice Creator is not installed. Wallpaper editing is "
                           "unavailable in this session.", css="ricespice-note")
            self._button("Open Display & Wallpaper settings…", lambda: self.show_page("displays"))
            self._graphics_mode_section()
            self._show_content()

        try:
            present()
        except (OSError, recipes.RecipeError) as exc:
            self._state(f"Rice selection unavailable: {exc}")

    # ---- Meridian System Settings pages (M8-3, real shared backends) --------

    def _meridian_clock_format(self) -> None:
        """Menu bar clock: 24-hour or 12-hour (read live by the shell from luna-panel.json)."""
        self._text("Time format", css="ricespice-section")
        try:
            current = luna_panel_settings.load()
        except luna_panel_settings.LunaPanelError as exc:
            self._text(f"Clock preferences unavailable: {exc}", css="ricespice-note")
            return
        saved = current["clock_format"]
        self._text("Shown in the menu bar clock and applied as soon as you choose it. "
                   "The first day of the week is not configurable yet.", css="ricespice-note")
        row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
        group = None
        for fmt, label in (("24h", _("24-hour  ·  14:05")), ("12h", _("12-hour  ·  2:05 PM"))):
            button = self.Gtk.RadioButton.new_with_label_from_widget(group, label)
            group = group or button
            button.set_active(fmt == saved)
            button.get_accessible().set_name(f"Clock format {fmt}")

            def chosen(widget, fmt=fmt):
                if not widget.get_active() or fmt == saved:
                    return
                self._background(
                    lambda: luna_panel_settings.save({"clock_format": fmt}, expected=current),
                    lambda _saved: self.show_page("region"))

            button.connect("toggled", chosen)
            row.pack_start(button, False, False, 0)
        self.content.pack_start(row, False, False, 0)

    def _meridian_search_changed(self, entry) -> None:
        text = entry.get_text().strip()
        if text:
            self._input_tab_from_search(text)
            self._meridian_home(matches=meridian_settings.meridian_search_matches(text))
        elif self.page == "home":
            self._meridian_home()

    def _meridian_search_activate(self, entry) -> None:
        matches = meridian_settings.meridian_search_matches(entry.get_text())
        self._input_tab_from_search(entry.get_text())
        if matches:
            self.show_page(matches[0])

    def _meridian_build_toolbar(self, page_column, nav_scroll, navigation) -> None:
        """Big Sur chrome: back + Show All, the pane title, and the search field on top."""
        Gtk = self.Gtk
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.get_style_context().add_class("meridian-toolbar")
        self.meridian_back = Gtk.Button(label="‹")
        self.meridian_back.get_accessible().set_name("Back to all preferences")
        self.meridian_back.set_tooltip_text(_("Show All"))
        self.meridian_back.connect("clicked", lambda _b: self.show_home())
        bar.pack_start(self.meridian_back, False, False, 0)
        show_all = Gtk.Button()
        show_all.add(Gtk.Image.new_from_icon_name("view-grid-symbolic", Gtk.IconSize.BUTTON))
        show_all.get_accessible().set_name("Show All preferences")
        show_all.set_tooltip_text(_("Show All"))
        show_all.connect("clicked", lambda _b: self.show_home())
        bar.pack_start(show_all, False, False, 0)
        self.meridian_title = Gtk.Label(label=_("System Settings"), xalign=0)
        self.meridian_title.get_style_context().add_class("meridian-toolbar-title")
        bar.pack_start(self.meridian_title, True, True, 6)
        # The search field lives in the toolbar; the hidden sidebar keeps the page buttons.
        navigation.remove(self.search_entry)
        self.search_entry.set_size_request(200, -1)
        bar.pack_end(self.search_entry, False, False, 0)
        page_column.pack_start(bar, False, False, 0)

    MERIDIAN_PANE_WIDTH = 720  # outer width of a pane column, content padding included

    def _meridian_regroup(self) -> None:
        """Give every pane the Big Sur structure: heading, then a rounded card.

        Pages that pack bare buttons, combo boxes and sliders straight into the column get
        those controls gathered into one card per run; runs of plain text become footnotes;
        a run of only buttons at the very top becomes a toolbar row. Idempotent, and a no-op
        for the Show All grid.
        """
        Gtk = self.Gtk
        if getattr(self, "page", "") in ("", "home"):
            return
        content = self.content

        def has(widget, name):
            return widget.get_style_context().has_class(name)

        def heading(widget):
            return isinstance(widget, Gtk.Label) and (
                has(widget, "ricespice-section") or has(widget, "meridian-group-title")
                or has(widget, "ricespice-title") or has(widget, "ricespice-desc"))

        def fixed(widget):
            return heading(widget) or any(has(widget, name) for name in (
                "ricespice-card", "ricespice-tabs", "meridian-pane-header", "meridian-toolbar-row"))

        runs: list[list[Any]] = []
        run: list[Any] = []
        seen_fixed = False
        starts_page: list[bool] = []
        after_section: list[bool] = []
        last_fixed = None
        for child in content.get_children():
            if fixed(child):
                if run:
                    runs.append(run)
                    run = []
                seen_fixed = seen_fixed or not has(child, "meridian-pane-header")
                last_fixed = child
                continue
            if not run:
                starts_page.append(not seen_fixed)
                after_section.append(last_fixed is not None and isinstance(last_fixed, Gtk.Label)
                                     and (has(last_fixed, "ricespice-section")
                                          or has(last_fixed, "meridian-group-title")))
            run.append(child)
        if run:
            runs.append(run)
        self._meridian_rowify_tabs(content)
        for items, leading, sectioned in zip(runs, starts_page, after_section):
            controls = [w for w in items if not isinstance(w, Gtk.Label)]
            position = list(content.get_children()).index(items[0])
            if not controls and sectioned and len(items) >= 2:
                controls = items  # facts under a section heading: one card, not loose notes
            if not controls:
                for label in items:
                    label.get_style_context().add_class("meridian-footnote")
                continue
            if leading and all(type(w) is Gtk.Button for w in items):
                holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                holder.get_style_context().add_class("meridian-toolbar-row")
                holder.set_halign(Gtk.Align.END)
            else:
                holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                holder.get_style_context().add_class("ricespice-card")
            for widget in items:
                content.remove(widget)
            if holder.get_orientation() == Gtk.Orientation.HORIZONTAL:
                for widget in items:
                    holder.pack_start(widget, False, False, 0)
            else:
                self._meridian_fill_card(holder, items)
            content.pack_start(holder, False, False, 0)
            content.reorder_child(holder, position)
            holder.show_all()

    def _meridian_rowify(self, box) -> None:
        """Turn the caption + field pairs inside a tab page or holder box into card rows."""
        Gtk = self.Gtk
        if getattr(box, "_meridian_rowified", False):
            return
        children = box.get_children()
        if not children:
            return
        for child in children:
            box.remove(child)
        self._meridian_fill_card(box, children)
        box._meridian_rowified = True
        box.show_all()

    def _meridian_rowify_tabs(self, widget) -> None:
        Gtk = self.Gtk
        if isinstance(widget, Gtk.Notebook):
            for index in range(widget.get_n_pages()):
                page = widget.get_nth_page(index)
                if isinstance(page, Gtk.Box):
                    self._meridian_rowify(page)
            return
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                self._meridian_rowify_tabs(child)

    def _meridian_fill_card(self, card, items) -> None:
        """Pack loose controls into a card; a short caption plus a field become one row."""
        Gtk = self.Gtk
        fields = (Gtk.ComboBox, Gtk.Entry, Gtk.SpinButton, Gtk.Scale, Gtk.Switch)
        units: list[tuple[str, Any, Any]] = []
        index = 0
        while index < len(items):
            widget = items[index]
            following = items[index + 1] if index + 1 < len(items) else None
            if (isinstance(widget, Gtk.Label) and following is not None
                    and isinstance(following, fields) and len(widget.get_text()) <= 48
                    and "\n" not in widget.get_text()):
                units.append(("row", widget, following))
                index += 2
                continue
            if type(widget) is Gtk.Button:
                group = [widget]
                while index + len(group) < len(items) and type(items[index + len(group)]) is Gtk.Button:
                    group.append(items[index + len(group)])
                units.append(("buttons", group, None))
                index += len(group)
                continue
            units.append(("plain", widget, None))
            index += 1
        previous = None
        for kind, first, second in units:
            if previous is not None and "row" in (previous, kind):
                sep = Gtk.Box()
                sep.get_style_context().add_class("meridian-row-sep")
                card.pack_start(sep, False, False, 0)
            previous = kind
            if kind == "buttons":
                strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                strip.set_halign(Gtk.Align.START)
                strip.set_margin_top(4)
                for button in first:
                    strip.pack_start(button, False, False, 0)
                card.pack_start(strip, False, False, 0)
                continue
            if kind == "plain":
                if isinstance(first, Gtk.Label):
                    first.get_style_context().add_class("meridian-row-sub")
                card.pack_start(first, False, False, 0)
                continue
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.get_style_context().add_class("meridian-row")
            first.set_xalign(0.0)
            first.get_style_context().add_class("meridian-row-label")
            second.set_valign(Gtk.Align.CENTER)
            if isinstance(second, (Gtk.ComboBox, Gtk.Entry, Gtk.SpinButton)):
                second.set_size_request(230, -1)
            elif isinstance(second, Gtk.Scale):
                second.set_size_request(260, -1)
                second.set_draw_value(False)
            if isinstance(second, Gtk.Switch):
                second.set_halign(Gtk.Align.END)
            row.pack_start(first, True, True, 0)
            row.pack_end(second, False, False, 0)
            card.pack_start(row, False, False, 0)

    def _meridian_natural_buttons(self, container) -> None:
        """Plain action buttons stacked in a vertical box keep their natural width."""
        Gtk = self.Gtk
        vertical = (isinstance(container, Gtk.Box)
                    and container.get_orientation() == Gtk.Orientation.VERTICAL)
        for child in container.get_children():
            if type(child) is Gtk.Button:
                if vertical:
                    child.set_halign(Gtk.Align.START)
            elif isinstance(child, (Gtk.Box, Gtk.Frame, Gtk.Notebook, Gtk.Grid,
                                    Gtk.Bin)) and not isinstance(
                    child, (Gtk.ComboBox, Gtk.Button, Gtk.Scale, Gtk.Entry)):
                self._meridian_natural_buttons(child)

    @staticmethod
    def _bounded_combo(combo, chars: int = 24) -> None:
        """One long application name must not make the whole page wider than the window."""
        for cell in combo.get_cells():
            cell.set_property("ellipsize", 3)
            cell.set_property("width-chars", chars)

    def _meridian_fit_content(self, viewport, allocation) -> None:
        """Keep a pane at a readable width, centred; the Show All grid may use the full width.

        GTK 3 has no maximum width, so the side margins take up the rest of the window.
        """
        if not getattr(self, "meridian", False):
            return
        margin = 0
        if self._meridian_narrow:
            available = viewport.get_allocated_width()
            if available > self.MERIDIAN_PANE_WIDTH:
                margin = (available - self.MERIDIAN_PANE_WIDTH) // 2
        if getattr(self, "_meridian_margin", None) != margin:
            # Padding (not margins) so the page colour also fills the side areas.
            self._meridian_margin = margin
            provider = getattr(self, "_meridian_pad_provider", None)
            if provider is None:
                provider = self.Gtk.CssProvider()
                self.content.get_style_context().add_provider(
                    provider, self.Gtk.STYLE_PROVIDER_PRIORITY_USER)
                self._meridian_pad_provider = provider
            provider.load_from_data(
                (".ricespice-content { padding: 24px %dpx; }" % (30 + margin)).encode())

    def _meridian_pane_header(self, name: str, title: str, description: str) -> None:
        """Badge, title and one-line description at the top of a pane (like Big Sur's panes)."""
        Gtk = self.Gtk
        icon_name, badge_cls, _sep = meridian_settings.MERIDIAN_SIDEBAR_BADGES.get(
            name, ("emblem-system-symbolic", "meridian-badge-slate", False))
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        header.get_style_context().add_class("meridian-pane-header")
        badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        badge.get_style_context().add_class("meridian-badge")
        badge.get_style_context().add_class("meridian-badge-large")
        badge.get_style_context().add_class(badge_cls)
        badge.set_valign(Gtk.Align.CENTER)
        image = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.LARGE_TOOLBAR)
        image.set_pixel_size(26)
        badge.pack_start(image, True, True, 0)
        header.pack_start(badge, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_valign(Gtk.Align.CENTER)
        name_label = Gtk.Label(label=_(title), xalign=0.0)
        name_label.get_style_context().add_class("meridian-pane-title")
        text.pack_start(name_label, False, False, 0)
        desc = Gtk.Label(label=_(description), xalign=0.0)
        desc.set_line_wrap(True)
        desc.get_style_context().add_class("meridian-pane-desc")
        text.pack_start(desc, False, False, 0)
        header.pack_start(text, True, True, 0)
        self.content.pack_start(header, False, False, 0)

    def _meridian_sync_toolbar(self, name: str) -> None:
        if self.meridian_back is None:
            return
        at_home = name == "home"
        self.meridian_back.set_sensitive(not at_home)
        if at_home:
            title = _("System Settings")
        else:
            title = next((_(t) for k, t, _d in self.sections if k == name), _("System Settings"))
        self.meridian_title.set_text(title)
        self.window.set_title(title)

    def _meridian_tile(self, key: str):
        Gtk = self.Gtk
        title = next((t for k, t, _d in self.sections if k == key), key)
        icon_name, badge_cls, _sep = meridian_settings.MERIDIAN_SIDEBAR_BADGES.get(
            key, ("emblem-system-symbolic", "meridian-badge-slate", False))
        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.get_style_context().add_class("meridian-tile")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        badge.get_style_context().add_class("meridian-badge")
        badge.get_style_context().add_class(badge_cls)
        badge.set_halign(Gtk.Align.CENTER)
        img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.LARGE_TOOLBAR)
        img.set_pixel_size(28)
        badge.pack_start(img, True, True, 0)
        box.pack_start(badge, False, False, 0)
        label = Gtk.Label(label=_(title))
        label.set_line_wrap(True)
        label.set_justify(Gtk.Justification.CENTER)
        label.set_max_width_chars(14)
        box.pack_start(label, False, False, 0)
        button.add(box)
        button.get_accessible().set_name(f"{title} settings")
        button.connect("clicked", lambda _b, name=key: self.show_page(name))
        return button

    def _meridian_home(self, matches=None) -> None:
        """Show All grid (or the search results when ``matches`` is given)."""
        Gtk = self.Gtk
        self._begin_view("home")
        self._meridian_sync_toolbar("home")
        user = self._meridian_profile_card()
        self.content.pack_start(user, False, False, 0)
        groups = (
            ((_("Search results"), tuple(matches)),) if matches is not None
            else tuple((_(title), keys) for title, keys in meridian_settings.MERIDIAN_HOME_GROUPS)
        )
        if matches is not None and not matches:
            self._text("No matching settings. Try Wi-Fi, Sound, Display or Battery.",
                       css="ricespice-note")
        for title, keys in groups:
            if not keys:
                continue
            heading = Gtk.Label(label=title, xalign=0)
            heading.get_style_context().add_class("meridian-group-title")
            self.content.pack_start(heading, False, False, 0)
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_homogeneous(True)
            flow.set_max_children_per_line(6)
            flow.set_min_children_per_line(2)
            flow.set_column_spacing(4)
            flow.set_row_spacing(4)
            flow.set_valign(Gtk.Align.START)
            for key in keys:
                flow.add(self._meridian_tile(key))
            self.content.pack_start(flow, False, False, 0)
        self._show_content()

    def _meridian_profile_card(self):
        """Sidebar header: real picture + name, a button that opens the users page."""
        Gtk = self.Gtk
        import getpass
        import socket as _socket
        user_name = getpass.getuser() or "User"
        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.get_style_context().add_class("meridian-profile-button")
        button.get_accessible().set_name(_("Open your profile"))
        button.set_tooltip_text(_("Open your profile"))
        prof = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        prof.get_style_context().add_class("meridian-profile")
        pixbuf = profile_picture.pixbuf(dict(os.environ), user_name, 38)
        if pixbuf is not None:
            avatar = Gtk.Image.new_from_pixbuf(pixbuf)
            avatar.set_size_request(38, 38)
        else:
            avatar = Gtk.Label(label=user_name[:1].upper())
            avatar.get_style_context().add_class("meridian-avatar")
        self._meridian_avatar = avatar
        prof.pack_start(avatar, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        name = Gtk.Label(label=user_name, xalign=0)
        name.get_style_context().add_class("meridian-profile-name")
        sub = Gtk.Label(label=_socket.gethostname(), xalign=0)
        sub.get_style_context().add_class("meridian-profile-sub")
        text.pack_start(name, False, False, 0)
        text.pack_start(sub, False, False, 0)
        prof.pack_start(text, True, True, 0)
        button.add(prof)
        button.connect("clicked", lambda _b: self.show_page("users"))
        self._meridian_profile_button = button
        return button

    def _meridian_focus(self) -> None:
        is_win10 = getattr(self, "win10", False)
        self._text("Focus assist" if is_win10 else "Do Not Disturb", css="ricespice-section")
        self._text(
            "Silences incoming notification banners through the active RicePop/Mako notification service.",
            css="ricespice-note",
        )
        self._button("Refresh Focus assist state" if is_win10 else "Refresh Focus state",
                     lambda: self.show_page("focus"))

        def present(status):
            enabled = bool(status["do_not_disturb"])
            self._state(ricepop_i18n.text("dnd_on" if enabled else "dnd_off"))
            self._button(
                ricepop_i18n.text("toggle_off" if enabled else "toggle_on"),
                lambda: self._background(
                    lambda: notifications.set_dnd(not enabled, expected=enabled),
                    lambda _res: self.show_page("focus"),
                ),
                primary=True,
            )
            self._show_content()

        self._background(notifications.dnd_status, present)

    def _meridian_shortcuts(self) -> None:
        card = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("ricespice-card")
        title_lbl = self.Gtk.Label(label=_("Meridian Shortcuts"))
        title_lbl.set_xalign(0.0)
        title_lbl.get_style_context().add_class("ricespice-section")
        card.pack_start(title_lbl, False, False, 0)
        note_lbl = self.Gtk.Label(
            label=_("Customize shell shortcuts and apply them live to the running Meridian session.")
        )
        note_lbl.set_xalign(0.0)
        note_lbl.set_line_wrap(True)
        note_lbl.get_style_context().add_class("ricespice-note")
        card.pack_start(note_lbl, False, False, 0)
        tiles_lbl = self.Gtk.Label(label=_(window_tiles.HINT))
        tiles_lbl.set_xalign(0.0)
        tiles_lbl.set_line_wrap(True)
        tiles_lbl.get_style_context().add_class("ricespice-note")
        card.pack_start(tiles_lbl, False, False, 0)
        current = meridian_settings.load_shortcuts()
        entries: dict[str, Any] = {}
        specs = (
            ("finder", "Finder", ("W-e", "W-S-e")),
            ("ricebowl_menu", "RiceBowl Menu", ("C-A-m", "F10", "")),
            ("spotlight", "Spotlight / App Finder", ("Super_L", "W-space", "A-space")),
            ("control_center", "Control Center", ("Control_R", "W-c", "")),
            ("launchpad", "Launchpad", ("F4", "W-a")),
            ("mission_control", "Mission Control", ("C-Up", "W-Up")),
            ("notif_center", "Notification Center", ("W-n", "")),
            ("lock_screen", "Lock Screen", ("W-C-q", "W-l")),
        )
        for key_id, title, presets in specs:
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = self.Gtk.Label(label=_(title))
            lbl.set_xalign(0.0)
            lbl.set_size_request(180, -1)
            entry = self.Gtk.Entry()
            entry.set_text(current.get(key_id, ""))
            entry.set_width_chars(14)
            entries[key_id] = entry
            row.pack_start(lbl, False, False, 0)
            row.pack_start(entry, False, False, 0)
            for preset in presets:
                btn_lbl = preset if preset else _("Off")
                if self.meridian and preset:
                    btn_lbl = meridian_settings.shortcut_glyphs(preset)
                btn = self.Gtk.Button(label=btn_lbl)
                btn.set_tooltip_text(preset or _("Off"))
                btn.connect("clicked", lambda _b, e=entry, v=preset: e.set_text(v))
                row.pack_start(btn, False, False, 0)
            card.pack_start(row, False, False, 0)

        def _save_shortcuts(_btn: Any) -> None:
            payload = {k: e.get_text().strip() for k, e in entries.items()}
            self._background(
                lambda: meridian_settings.save_shortcuts(payload),
                lambda _saved: self._state("Meridian shortcuts saved and reloaded"),
            )

        save_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
        save_btn = self.Gtk.Button(label=_("Apply shortcuts"))
        save_btn.get_style_context().add_class("suggested-action")
        save_btn.connect("clicked", _save_shortcuts)
        save_row.pack_start(save_btn, False, False, 0)
        card.pack_start(save_row, False, False, 0)
        self.content.pack_start(card, False, False, 0)
        self._meridian_custom_shortcuts()
        self._meridian_clipboard_history()

    def _meridian_clipboard_history(self) -> None:
        """Opt-in clipboard history (RAM only): switch, state and the way to open it."""
        card = self._meridian_card("Clipboard History")
        if shutil.which("wl-paste") is None or shutil.which("wl-copy") is None:
            self._meridian_row(card, "Clipboard history unavailable", None,
                               subtitle="Install wl-clipboard (wl-paste and wl-copy) to keep a clipboard history.")
            return
        switch = self.Gtk.Switch()
        switch.set_active(clip.autostart_enabled())
        switch.get_accessible().set_name(_("Keep clipboard history"))

        def changed(widget, _state):
            wanted = widget.get_active()

            def work():
                clip.set_autostart(wanted)
                if wanted:
                    clip.start_detached()
                else:
                    clip.stop_running()
                return wanted

            self._background(work, lambda result: self._state(
                str(result) if isinstance(result, Exception) else
                ("Clipboard history is on" if result else "Clipboard history is off and was cleared")))
            return False

        switch.connect("state-set", changed)
        self._meridian_row(
            card, "Keep clipboard history", switch,
            subtitle="Remembers the last 20 text copies, in memory only: nothing is written to disk and "
                     "everything is gone when you log out or turn this off. Copies marked by password "
                     "managers are never kept. Images and files are not kept.")
        open_button = self.Gtk.Button(label=_("Open clipboard history"))
        open_button.connect("clicked", lambda _b: self._background(
            lambda: subprocess.Popen(
                [sys.executable, "-B", str(Path(__file__).resolve().parents[2] / "launcher.py"),
                 "de", "clip", "--clip-op", "gui"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True) and None,
            lambda result: self._state(str(result) if isinstance(result, Exception) else "Opening clipboard history")))
        self._meridian_row(card, "Shortcut", open_button, subtitle="Shift + Super + V opens the history.")

    def _meridian_modifier_keys(self) -> None:
        from . import keyboard_layout
        mod_card = self._meridian_card("Modifier Keys")
        current_mods = set(keyboard_layout.load_modifier_options())
        swap_check = self.Gtk.CheckButton(label=_("Swap Ctrl and Super"))
        swap_check.set_active("ctrl:swap_lwin_lctl" in current_mods)
        caps_combo = self.Gtk.ComboBoxText()
        caps_options = [("", _("Default")), ("caps:ctrl_modifier", "Ctrl"), ("caps:escape", "Escape")]
        for _opt, label in caps_options:
            caps_combo.append_text(label)
        active_caps = next(
            (i for i, (opt, _l) in enumerate(caps_options) if opt and opt in current_mods),
            0,
        )
        caps_combo.set_active(active_caps)

        def save_modifiers(*_args) -> None:
            chosen = []
            if swap_check.get_active():
                chosen.append("ctrl:swap_lwin_lctl")
            caps_idx = max(0, caps_combo.get_active())
            if caps_options[caps_idx][0]:
                chosen.append(caps_options[caps_idx][0])

            def work():
                keyboard_layout.save_modifier_options(chosen)
                return "saved"

            self._background(work, lambda _r: self._state("Modifier keys saved"))

        swap_check.connect("toggled", save_modifiers)
        caps_combo.connect("changed", save_modifiers)
        self._meridian_row(mod_card, "Ctrl / Super", swap_check)
        self._meridian_row(mod_card, "Caps Lock", caps_combo)

    def _meridian_custom_shortcuts(self) -> None:
        self._custom_shortcuts(self._meridian_card("Custom Shortcuts"), "meridian")

    def _custom_shortcuts(self, card: Any, rice: str) -> None:
        """Your own key combinations that start a program (validated, applied live)."""
        load, save = ((meridian_settings.load_custom_shortcuts, meridian_settings.save_custom_shortcuts)
                      if rice == "meridian" else
                      (lambda: shell_keys.load_custom(rice), lambda items: shell_keys.save_custom(rice, items)))
        note = self.Gtk.Label(
            label=_("Add a key combination that starts a program, for example W-e and \"foot\". "
                    "Keys use the labwc syntax (C=Ctrl, A=Alt, S=Shift, W=Super). The command is "
                    "started directly, without shell syntax such as pipes. Keys this rice already "
                    "uses are refused."), xalign=0.0)
        note.set_line_wrap(True)
        note.get_style_context().add_class("ricespice-note")
        card.pack_start(note, False, False, 0)
        rows_box = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=6)
        card.pack_start(rows_box, False, False, 0)
        rows: list[tuple[Any, Any, Any]] = []

        def add_row(key: str = "", command: str = "") -> None:
            row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
            key_entry = self.Gtk.Entry()
            key_entry.set_text(key)
            key_entry.set_width_chars(12)
            key_entry.set_placeholder_text(_("Key, e.g. W-e"))
            key_entry.get_accessible().set_name(_("Shortcut key"))
            command_entry = self.Gtk.Entry()
            command_entry.set_text(command)
            command_entry.set_hexpand(True)
            command_entry.set_placeholder_text(_("Command, e.g. foot"))
            command_entry.get_accessible().set_name(_("Shortcut command"))
            remove = self.Gtk.Button(label=_("Remove"))
            record = (row, key_entry, command_entry)

            def removed(_b, record=record):
                rows.remove(record)
                record[0].destroy()

            remove.connect("clicked", removed)
            for widget, expand in ((key_entry, False), (command_entry, True), (remove, False)):
                row.pack_start(widget, expand, expand, 0)
            rows.append(record)
            rows_box.pack_start(row, False, False, 0)
            if self.phantom:
                self._phantom_dress(row)
            row.show_all()

        try:
            for item in load():
                add_row(item["key"], item["command"])
        except OSError as exc:
            self._state(f"Custom shortcuts unavailable: {exc}")

        def apply() -> None:
            items = [{"key": k.get_text(), "command": c.get_text()}
                     for _row, k, c in rows if k.get_text().strip() or c.get_text().strip()]
            self._background(
                lambda: save(items),
                lambda _saved: self._state("Custom shortcuts saved and applied"),
            )

        buttons = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
        add_btn = self.Gtk.Button(label=_("Add Shortcut"))
        add_btn.connect("clicked", lambda _b: add_row())
        apply_btn = self.Gtk.Button(label=_("Apply custom shortcuts"))
        apply_btn.get_style_context().add_class("suggested-action")
        apply_btn.connect("clicked", lambda _b: apply())
        buttons.pack_start(add_btn, False, False, 0)
        buttons.pack_start(apply_btn, False, False, 0)
        card.pack_start(buttons, False, False, 0)

    def _meridian_card(self, title: str | None = None) -> Any:
        if title:
            hdr = self.Gtk.Label(label=_(title), xalign=0.0)
            hdr.get_style_context().add_class("meridian-group-title")
            self.content.pack_start(hdr, False, False, 0)
        card = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("ricespice-card")
        self.content.pack_start(card, False, False, 0)
        return card

    def _meridian_row(
        self,
        card: Any,
        label: str,
        control: Any,
        *,
        subtitle: str | None = None,
        divider: bool = True,
    ) -> None:
        if divider and card.get_children():
            sep = self.Gtk.Box()
            sep.get_style_context().add_class("meridian-row-sep")
            card.pack_start(sep, False, False, 0)
        row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=12)
        row.get_style_context().add_class("meridian-row")
        left = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=2)
        left.set_valign(self.Gtk.Align.CENTER)
        lbl = self.Gtk.Label(label=_(label), xalign=0.0)
        lbl.get_style_context().add_class("meridian-row-label")
        left.pack_start(lbl, False, False, 0)
        if subtitle:
            sub = self.Gtk.Label(label=_(subtitle), xalign=0.0)
            sub.set_line_wrap(True)
            sub.get_style_context().add_class("meridian-row-sub")
            left.pack_start(sub, False, False, 0)
        row.pack_start(left, True, True, 0)
        if control is not None:
            control.set_valign(self.Gtk.Align.CENTER)
            row.pack_end(control, False, False, 0)
        card.pack_start(row, False, False, 0)

    def _meridian_night_shift(self) -> None:
        """Night Shift card: mode, schedule, warmth. Real gamma control or an honest error."""
        Gtk = self.Gtk
        is_win10 = getattr(self, "win10", False)
        card = self._meridian_card("Night Light" if is_win10 else "Night Shift")
        status = daily_tools.night_light_status()
        unavail = "Night light unavailable" if is_win10 else "Night Shift unavailable"
        try:
            saved = night_shift.load()
        except Exception as exc:  # noqa: BLE001
            self._meridian_row(card, unavail, None, subtitle=str(exc))
            return
        if not status["available"]:
            self._meridian_row(card, unavail, None,
                               subtitle="Install wlsunset or gammastep to change the screen colour.")
            return
        mode = Gtk.ComboBoxText()
        mode.get_accessible().set_name(
            _("Night light schedule" if getattr(self, "win10", False) else "Night Shift schedule")
        )
        for ident, label in (("off", "Off"), ("on", "On until turned off"),
                             ("custom", "Custom schedule"), ("sun", "Sunset to sunrise")):
            mode.append(ident, _(label))
        mode.set_active_id(saved["mode"])
        self._meridian_row(card, "Schedule", mode,
                           subtitle="Warms the screen colour in the evening to reduce blue light.")
        time_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        fields = {}
        for key, label in (("from", "From"), ("to", "To")):
            time_box.pack_start(Gtk.Label(label=_(label)), False, False, 0)
            entry = Gtk.Entry()
            entry.set_width_chars(6)
            entry.set_max_length(5)
            entry.set_text(saved[key])
            entry.get_accessible().set_name(_(label) + " (HH:MM)")
            time_box.pack_start(entry, False, False, 0)
            fields[key] = entry
        self._meridian_row(card, "Times", time_box, subtitle="Warm from the first time until the second (24 h).")
        place = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for key, label in (("lat", "Latitude"), ("lon", "Longitude")):
            place.pack_start(Gtk.Label(label=_(label)), False, False, 0)
            entry = Gtk.Entry()
            entry.set_width_chars(8)
            entry.set_text("" if saved[key] is None else f"{saved[key]:g}")
            entry.get_accessible().set_name(_(label))
            place.pack_start(entry, False, False, 0)
            fields[key] = entry
        self._meridian_row(card, "Location", place,
                           subtitle="Needed for sunset and sunrise. Typed in by you, never looked up.")
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        scale.set_size_request(220, -1)
        scale.set_draw_value(False)
        low, high = daily_tools.NIGHT_SHIFT_MIN_K, daily_tools.NIGHT_SHIFT_MAX_K
        scale.set_value(round((high - saved["temp_k"]) * 100 / (high - low)))
        scale.get_accessible().set_name(_("Warmth"))
        self._meridian_row(card, "Warmth", scale, subtitle="Less warm to more warm.")

        def sync(_widget=None):
            current = mode.get_active_id()
            for key in ("from", "to"):
                fields[key].set_sensitive(current == "custom")
            for key in ("lat", "lon"):
                fields[key].set_sensitive(current == "sun")

        mode.connect("changed", sync)
        sync()

        def number(entry):
            text = entry.get_text().strip().replace(",", ".")
            return float(text) if text else None

        def apply_night_shift(_widget=None):
            chosen = mode.get_active_id() or "off"
            try:
                changes = {"mode": chosen,
                           "temp_k": round(high - scale.get_value() * (high - low) / 100, -2),
                           "from": fields["from"].get_text().strip(),
                           "to": fields["to"].get_text().strip(),
                           "lat": number(fields["lat"]), "lon": number(fields["lon"])}
                changes["temp_k"] = int(changes["temp_k"])
            except ValueError:
                self._state("Latitude and longitude must be numbers")
                return

            def work():
                settings = night_shift.save(changes)
                return night_shift.apply(settings)

            self._background(work, lambda result: self._state(
                str(result) if isinstance(result, Exception) else
                ("Night Shift is on" if result.get("active") else "Night Shift is off")))

        self._button("Apply Night Shift", apply_night_shift, parent=card)

    def _meridian_defaults(self) -> None:
        from gi.repository import Pango

        card = self._meridian_card("Default applications")
        search = self.Gtk.Entry()
        search.set_placeholder_text("Filter programs...")
        search.get_accessible().set_name("Filter programs")
        self._meridian_row(card, "Filter programs", search)

        def present(info):
            role_combos = []

            def populate(combo, candidates, current, query):
                selected = combo.get_active_id() or current
                combo.remove_all()
                needle = query.strip().casefold()
                for candidate in candidates:
                    if needle and needle not in candidate["name"].casefold() \
                            and needle not in candidate["id"].casefold():
                        continue
                    prefix = "★ " if candidate.get("recommended") else ""
                    combo.append(candidate["id"], f"{prefix}{candidate['name']}")
                if selected:
                    combo.set_active_id(selected)

            for row in info["roles"]:
                if not row["candidates"]:
                    self._meridian_row(card, row["label"], None, subtitle="not set")
                    continue
                box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
                combo = self.Gtk.ComboBoxText()
                combo.get_accessible().set_name(row["label"])
                populate(combo, row["candidates"], row["current"], search.get_text())
                role_combos.append((combo, row["candidates"], row["current"]))
                # Long program names must not push the row out of the page.
                for cell in combo.get_cells():
                    cell.set_property("ellipsize", Pango.EllipsizeMode.END)
                    cell.set_property("width-chars", 24)
                box.pack_start(combo, False, False, 0)

                def apply(_b, row=row, combo=combo):
                    chosen = combo.get_active_id()
                    if chosen is None:
                        self._state("Select a program first")
                        return
                    self._background(
                        lambda: default_apps.set_default(
                            row["role"], chosen, expected=row["current"]),
                        lambda name: (self._state(f"{row['label']} set to {name}"),
                                      self.show_page("defaults")))

                self._button("Apply", apply, primary=True, parent=box)
                self._meridian_row(
                    card, row["label"], box,
                    subtitle="Current: " + (row["current_name"] or "not set"))

            search.connect(
                "changed",
                lambda entry: [
                    populate(combo, candidates, current, entry.get_text())
                    for combo, candidates, current in role_combos
                ],
            )
            self._show_content()

        self._background(default_apps.snapshot, present)

    def _reload_meridian_css(self) -> None:
        provider = getattr(self, "_css_provider", None)
        if provider is None or not self.meridian:
            return
        meridian_css = (
            meridian_settings.MERIDIAN_DARK_CSS
            if meridian_appearance.prefers_dark(None)
            else meridian_settings.MERIDIAN_LIGHT_CSS
        )
        meridian_css = meridian_settings.accent_css(
            meridian_css, meridian_settings.load_appearance_accent())
        provider.load_from_data(CSS + b"\n" + meridian_css.encode("utf-8"))

    def _meridian_wallpaper(self) -> None:
        if self.phantom:  # rice, icons and terminal have their own Phantom page
            self._meridian_wallpaper_grid()
            return
        try:
            self._rice_picker(self._meridian_card("Desktop design"))
        except (OSError, recipes.RecipeError):
            pass
        card = self._meridian_card("Appearance")
        current_mode = meridian_settings.load_appearance_mode()
        row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        for mode_id, label in (("light", "Light"), ("dark", "Dark"), ("system", "System"),
                               ("auto", "Auto")):
            btn = self.Gtk.Button(label=_(label))
            if mode_id == current_mode:
                btn.get_style_context().add_class("suggested-action")
            btn.connect(
                "clicked",
                lambda _b, m=mode_id: self._background(
                    lambda: meridian_settings.save_appearance_mode(m),
                    lambda saved: (
                        self._reload_meridian_css(),
                        self._state(f"Appearance set to {saved}"),
                        self.show_page("wallpaper"),
                    ),
                ),
            )
            row.pack_start(btn, False, False, 0)
        self._meridian_row(card, "Appearance", row, subtitle=f"Current mode: {current_mode}")
        auto_from, auto_to = meridian_settings.load_appearance_auto()
        auto_box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        auto_fields = []
        for label, value in (("From", auto_from), ("To", auto_to)):
            auto_box.pack_start(self.Gtk.Label(label=_(label)), False, False, 0)
            entry = self.Gtk.Entry()
            entry.set_width_chars(6)
            entry.set_max_length(5)
            entry.set_text(value)
            entry.get_accessible().set_name(_(label) + " (HH:MM)")
            auto_box.pack_start(entry, False, False, 0)
            auto_fields.append(entry)
        auto_apply = self.Gtk.Button(label=_("Set Auto times"))
        auto_apply.connect("clicked", lambda _b: self._background(
            lambda: meridian_settings.save_appearance_mode(
                "auto", auto=(auto_fields[0].get_text().strip(), auto_fields[1].get_text().strip())),
            lambda saved: (self._state(str(saved) if isinstance(saved, Exception)
                                       else "Auto appearance saved"),
                           None if isinstance(saved, Exception) else self.show_page("wallpaper"))))
        auto_box.pack_start(auto_apply, False, False, 0)
        self._meridian_row(
            card, "Auto: dark between", auto_box,
            subtitle="With Auto the desktop shell switches to dark at the first time and back at "
                     "the second, while it runs. GTK and Qt apps pick the matching look only "
                     "when the session starts.")
        swatches = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        current_accent = meridian_settings.load_appearance_accent()
        is_dark_accent = meridian_appearance.prefers_dark(recipes.load("meridian"))
        for _name, accent_label, colour in meridian_settings.ACCENTS:
            swatch = self.Gtk.Button()
            swatch.set_size_request(26, 26)
            swatch.get_accessible().set_name(_(accent_label))
            swatch.set_tooltip_text(_(accent_label))
            swatch_css = self.Gtk.CssProvider()
            ring_color = "#ffffff" if is_dark_accent else "#1c222b"
            ring = f"3px solid {ring_color}" if colour == current_accent else "1px solid #c8cdd8"
            swatch_css.load_from_data(
                f"button {{ background-image: none; background-color: {colour}; "
                f"border-radius: 13px; min-width: 26px; min-height: 26px; padding: 0; "
                f"border: {ring}; }}".encode("utf-8"))
            swatch.get_style_context().add_provider(
                swatch_css, self.Gtk.STYLE_PROVIDER_PRIORITY_USER)
            swatch.connect(
                "clicked",
                lambda _b, c=colour: self._background(
                    lambda: meridian_settings.save_appearance_accent(c),
                    lambda _saved: (self._reload_meridian_css(),
                                    self._state("Accent colour saved"),
                                    self.show_page("wallpaper"))))
            swatches.pack_start(swatch, False, False, 0)
        self._meridian_row(
            card, "Accent colour", swatches,
            subtitle="Applies at once to the menu bar, Dock, menus and panels of the desktop "
                     "shell; this window follows the next time it opens. GTK and Qt apps keep "
                     "their own blue accent: they are themed by their own toolkit.")
        btn_side_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        current_side = meridian_settings.load_window_buttons()
        for side_id, side_label in (("left", "Left"), ("right", "Right")):
            side_btn = self.Gtk.Button(label=_(side_label))
            if side_id == current_side:
                side_btn.get_style_context().add_class("suggested-action")
            side_btn.connect(
                "clicked",
                lambda _b, s=side_id: self._background(
                    lambda: meridian_settings.save_window_buttons(s),
                    lambda saved: (
                        self._state(str(saved) if isinstance(saved, Exception)
                                    else "Window buttons saved"),
                        None if isinstance(saved, Exception) else self.show_page("wallpaper"),
                    ),
                ),
            )
            btn_side_row.pack_start(side_btn, False, False, 0)
        from . import window_chrome as _wc
        btn_side_sub = (
            "Places close, minimize and maximize buttons on the left or right across windows, "
            "GTK/Electron apps and Waterfox/Firefox (restart open browser windows to apply)."
            if _wc.labwc_has_titlebar_layout()
            else "Places buttons on the left or right in GTK/Electron apps and Waterfox/Firefox "
                 "(restart open browser windows). Server-side window titlebars stay on the right "
                 "under labwc 0.7.x (left requires labwc 0.8+)."
        )
        self._meridian_row(card, "Window buttons", btn_side_row, subtitle=btn_side_sub)
        for flag, label, subtitle in (
            ("reduce_motion", "Reduce motion",
             "Shell menus, the Dock, Launchpad, RiceBowl window fades and GTK app animations "
             "change at once instead of animating. Third-party window movement remains owned "
             "by the compositor."),
            ("reduce_transparency", "Reduce transparency",
             "Menu bar, Dock, menus and panels use solid colours instead of the tinted "
             "wallpaper. This is a pre-tinted look, not live blur, and windows behind a panel "
             "are never blurred.")):
            switch = self.Gtk.Switch()
            switch.set_active(meridian_settings.load_appearance_flag(flag))
            switch.get_accessible().set_name(_(label))
            switch.connect(
                "notify::active",
                lambda sw, _p, f=flag: self._background(
                    lambda: meridian_settings.save_appearance_flag(f, bool(sw.get_active())),
                    lambda saved: self._state(
                        str(saved) if isinstance(saved, Exception) else "Appearance switch saved")))
            self._meridian_row(card, label, switch, subtitle=subtitle)
        self._meridian_wallpaper_grid()
        app_card = self._meridian_card("App shortcuts on Desktop")
        self._desktop_app_shortcuts_section(meridian_card=app_card)
        self._show_content()

    def _meridian_wallpaper_grid(self) -> None:
        """Desktop & Screen Saver: preview, thumbnail grid, fit mode (real wallpaper backend)."""
        from gi.repository import GdkPixbuf

        bundled = sorted(wallpaper_prefs.bundled_wallpapers(),
                         key=lambda item: (not item[0].startswith("meridian"), item[0]))
        saved = wallpaper_prefs.load()
        state = {"path": saved["path"] if saved else _rice_wallpaper(),
                 "mode": saved["mode"] if saved else "fill"}
        card = self._meridian_card("Desktop Background")
        preview = self.Gtk.Image()
        preview.set_halign(self.Gtk.Align.CENTER)
        name_label = self._label("", css="ricespice-note")

        def show(path: str) -> None:
            name_label.set_text(_(wallpaper_prefs.label_for(path)) if path
                                else _("Rice default"))

            def draw(still: str) -> None:
                # A slow video still must not replace a newer choice.
                if path != state["path"]:
                    return
                try:
                    preview.set_from_pixbuf(
                        GdkPixbuf.Pixbuf.new_from_file_at_scale(still, 320, 180, True))
                except Exception:  # noqa: BLE001 - unreadable image: show nothing, not a fake
                    preview.clear()

            self._wallpaper_still(path, draw)

        def apply(reset: bool = False) -> None:
            path = None if reset else (state["path"] or None)
            mode = state["mode"]

            def work():
                wallpaper_prefs.save(path, mode, dynamic=dyn_check.get_active())
                if os.environ.get("RICEBOWL_DE_LIVE") == "1":
                    try:
                        return ("applied-live" if live.request("reload-wallpaper").get("ok")
                                else "saved-next-login")
                    except (OSError, ValueError, live.LiveError):
                        pass
                return "saved-next-login"

            self._background(work, lambda status: self._state(
                "Wallpaper applied" if status == "applied-live"
                else "Wallpaper saved for the next RiceBowl login"))

        card.pack_start(preview, False, False, 6)
        card.pack_start(name_label, False, False, 0)
        card.pack_start(self._label(_(LIVE_WALLPAPER_NOTE), css="ricespice-note"), False, False, 0)
        dyn_check = self.Gtk.CheckButton(label=_("Automatic light/dark wallpaper"))
        dyn_check.set_active(bool((wallpaper_prefs.load() or {}).get("dynamic", False)))
        dyn_check.connect("toggled", lambda _w: apply(False))
        card.pack_start(dyn_check, False, False, 4)
        flow = self.Gtk.FlowBox()
        flow.set_selection_mode(self.Gtk.SelectionMode.SINGLE)
        flow.set_max_children_per_line(6)
        flow.set_homogeneous(True)
        flow.set_row_spacing(8)
        flow.set_column_spacing(8)
        paths: dict[int, str] = {}

        def add_thumb(path: str, label: str) -> None:
            box = self.Gtk.Box(orientation=self.Gtk.Orientation.VERTICAL, spacing=2)
            image = self.Gtk.Image()

            def draw(still: str) -> None:
                try:
                    image.set_from_pixbuf(
                        GdkPixbuf.Pixbuf.new_from_file_at_scale(still, 112, 63, True))
                except Exception:  # noqa: BLE001
                    image.set_from_icon_name("image-missing", self.Gtk.IconSize.DIALOG)

            self._wallpaper_still(path, draw)
            box.pack_start(image, False, False, 0)
            caption = self.Gtk.Label(label=label)
            caption.set_max_width_chars(14)
            caption.set_ellipsize(3)
            box.pack_start(caption, False, False, 0)
            child = self.Gtk.FlowBoxChild()
            child.add(box)
            child.get_accessible().set_name(label)
            flow.add(child)
            paths[child.get_index()] = path
            if path == state["path"]:
                flow.select_child(child)

        for _stem, label, path in bundled:
            add_thumb(str(path), _(label))
        if state["path"] and state["path"] not in paths.values():
            add_thumb(state["path"], Path(state["path"]).name)

        def chosen(_flow, child) -> None:
            path = paths.get(child.get_index())
            if path and path != state["path"]:
                for other in galleries:
                    other.unselect_all()
                state["path"] = path
                show(path)
                apply()

        flow.connect("child-activated", chosen)
        card.pack_start(flow, False, False, 6)
        show(state["path"])

        mode_combo = self.Gtk.ComboBoxText()
        mode_combo.get_accessible().set_name(_("Wallpaper position"))
        for mode, label in (("fill", "Fill Screen"), ("fit", "Fit to Screen"),
                            ("stretch", "Stretch to Fill Screen"), ("center", "Center"),
                            ("tile", "Tile")):
            mode_combo.append(mode, _(label))
        mode_combo.set_active_id(state["mode"])

        def mode_changed(combo) -> None:
            new_mode = combo.get_active_id()
            if new_mode and new_mode != state["mode"]:
                state["mode"] = new_mode
                apply()

        mode_combo.connect("changed", mode_changed)
        self._meridian_row(card, "Position", mode_combo)

        def browse() -> None:
            dialog = self.Gtk.FileChooserDialog(
                title=_("Choose wallpaper"), transient_for=self.window,
                action=self.Gtk.FileChooserAction.OPEN)
            dialog.add_buttons(_("Cancel"), self.Gtk.ResponseType.CANCEL,
                               _("Open"), self.Gtk.ResponseType.OK)
            dialog.add_filter(self._wallpaper_filter())
            picked = dialog.get_filename() if dialog.run() == self.Gtk.ResponseType.OK else None
            dialog.destroy()
            if picked:
                state["path"] = picked
                show(picked)
                add_thumb(picked, Path(picked).name)
                flow.show_all()
                apply()

        buttons = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        browse_btn = self.Gtk.Button(label=_("Choose Picture…"))
        browse_btn.connect("clicked", lambda _w: browse())
        reset_btn = self.Gtk.Button(label=_("Use Default"))
        reset_btn.connect("clicked", lambda _w: apply(reset=True))
        buttons.pack_start(browse_btn, False, False, 0)
        buttons.pack_start(reset_btn, False, False, 0)
        self._meridian_row(card, "Your pictures", buttons)

        def pick(path: str) -> None:
            flow.unselect_all()
            state["path"] = path
            show(path)
            apply()

        per_screen = screen_wallpapers.build(self.Gtk, _, self._state)
        if per_screen is not None:
            self._meridian_card("Wallpaper per screen").pack_start(per_screen, False, False, 4)

        galleries = self._wallpaper_galleries(self._meridian_card("Own galleries"), pick,
                                              lambda: state["path"])

        if self.win10 or self.phantom:
            return
        icons_card = self._meridian_card("Desktop Icons")
        icons_note = self._label("Choose which built-in icons appear on the Meridian desktop.",
                                 css="ricespice-note")
        icons_card.pack_start(icons_note, False, False, 2)
        icon_state = meridian_settings.load_desktop_icons()
        icon_rows = (
            ("files", "Files (Documents)"),
            ("trash", "Trash"),
            ("home", "Home Folder"),
            ("downloads", "Downloads"),
            ("pictures", "Pictures"),
            ("music", "Music"),
            ("drives", "Drives"),
            ("removable_drives", "Removable Drives"),
        )
        for key, label in icon_rows:
            switch = self.Gtk.Switch()
            switch.set_active(icon_state[key])
            switch.get_accessible().set_name(_(label))

            def toggled(sw, _pspec, icon_key=key):
                meridian_settings.save_desktop_icons({icon_key: sw.get_active()})
                self._state("Desktop icons updated")

            switch.connect("notify::active", toggled)
            self._meridian_row(icons_card, label, switch)

    @staticmethod
    def _meridian_duration(seconds) -> str:
        """A timeout in plain words: Never, 15 minutes, 1 hour (seconds only when not whole minutes)."""
        try:
            seconds = int(seconds)
        except (TypeError, ValueError):
            return _("Never")
        if seconds <= 0:
            return _("Never")
        if seconds % 3600 == 0:
            hours = seconds // 3600
            return _("1 hour") if hours == 1 else _("{} hours").format(hours)
        if seconds % 60 == 0:
            minutes = seconds // 60
            return _("1 minute") if minutes == 1 else _("{} minutes").format(minutes)
        return _("{} seconds").format(seconds)

    def _meridian_lockscreen(self) -> None:
        card = self._meridian_card("Screen Lock")
        screen_off = 0
        suspend_s = 0
        battery_suspend_s = 0
        try:
            policy, _note = energy_policy.load()
            screen_off = policy.get("screen_off_s", 0)
            suspend_s = policy.get("suspend_idle_s", 0)
            battery_suspend_s = policy.get("battery_suspend_idle_s", 0)
        except Exception as exc:  # noqa: BLE001
            self._state(f"Lock screen policy unavailable: {exc}")
        val_off = self.Gtk.Label(label=self._meridian_duration(screen_off))
        val_off.get_style_context().add_class("meridian-row-value")
        self._meridian_row(card, "Display sleep timeout", val_off)
        val_sus = self.Gtk.Label(
            label=f"{self._meridian_duration(suspend_s)} (AC) · {self._meridian_duration(battery_suspend_s)} (Battery)"
        )
        val_sus.get_style_context().add_class("meridian-row-value")
        self._meridian_row(card, "Idle suspend timeout", val_sus)
        btn_box = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=8)
        lock_btn = self.Gtk.Button(label=_("Lock Screen Now"))
        lock_btn.get_style_context().add_class("suggested-action")
        lock_btn.connect(
            "clicked",
            lambda _b: self._background(
                lambda: lock.lock_screen(),
                lambda _res: self._state("Screen lock requested"),
            ),
        )
        bat_btn = self.Gtk.Button(label=_("Open Battery & Sleep timeouts…"))
        bat_btn.connect("clicked", lambda _b: self.show_page("battery"))
        btn_box.pack_start(bat_btn, False, False, 0)
        btn_box.pack_start(lock_btn, False, False, 0)
        self._meridian_row(
            card,
            "Lock Screen",
            btn_box,
            subtitle=("Locks with the Windows 10 lock screen of this rice." if getattr(self, "win10", False) else
                      "Meridian uses swaylock (ext-session-lock) with a blurred wallpaper and centred avatar."),
        )
        if self.meridian:
            # Optional hardware: one quiet row here instead of a sidebar pane of its own.
            finger_btn = self.Gtk.Button(label=_("Fingerprint Options…"))
            finger_btn.connect("clicked", lambda _b: self.show_page("fingerprint"))
            self._meridian_row(card, "Fingerprint", finger_btn,
                               subtitle="Only if your computer has a supported fingerprint reader.")
        self._show_content()

    def _meridian_dock_menubar(self) -> None:
        prefs = meridian_settings.load_dock_prefs()
        corners = meridian_settings.load_hot_corners()

        dock_card = self._meridian_card("Dock")

        size_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        for sz in (36, 48, 64, 80):
            btn = self.Gtk.Button(label=f"{sz} px")
            if prefs["icon_size"] == sz:
                btn.get_style_context().add_class("suggested-action")
            btn.connect(
                "clicked",
                lambda _b, s=sz: self._background(
                    lambda: meridian_settings.save_dock_prefs({**meridian_settings.load_dock_prefs(), "icon_size": s}),
                    lambda _r: (self._state(f"Dock icon size saved: {s} px"), self.show_page("dock")),
                ),
            )
            size_row.pack_start(btn, False, False, 0)
        self._meridian_row(dock_card, "Size", size_row)

        mag_sw = self.Gtk.Switch()
        mag_sw.set_active(bool(prefs["magnification"]))
        mag_sw.connect(
            "notify::active",
            lambda sw, _p: self._background(
                lambda: meridian_settings.save_dock_prefs(
                    {**meridian_settings.load_dock_prefs(), "magnification": bool(sw.get_active())}
                ),
                lambda _r: self._state("Dock magnification updated"),
            ),
        )
        self._meridian_row(dock_card, "Magnification", mag_sw)
        for pref_key, pref_label in (
            ("show_trash", "Show Trash in Dock"),
            ("show_running_apps", "Show unpinned running apps"),
            ("show_indicators", "Show indicators for open applications"),
        ):
            sw = self.Gtk.Switch()
            sw.set_active(bool(prefs.get(pref_key, True)))
            sw.get_accessible().set_name(_(pref_label))
            sw.connect(
                "notify::active",
                lambda w, _p, k=pref_key: self._background(
                    lambda: meridian_settings.save_dock_prefs({**meridian_settings.load_dock_prefs(), k: w.get_active()}),
                    lambda _r: self._state("Dock preferences saved"),
                ),
            )
            self._meridian_row(dock_card, pref_label, sw)

        pos_row = self.Gtk.Box(orientation=self.Gtk.Orientation.HORIZONTAL, spacing=6)
        for pos, label in (("left", "Left"), ("bottom", "Bottom"), ("right", "Right")):
            btn = self.Gtk.Button(label=_(label))
            if prefs["position"] == pos:
                btn.get_style_context().add_class("suggested-action")
            btn.connect(
                "clicked",
                lambda _b, p=pos: self._background(
                    lambda: meridian_settings.save_dock_prefs({**meridian_settings.load_dock_prefs(), "position": p}),
                    lambda _r: (self._state(f"Dock position saved: {p}"), self.show_page("dock")),
                ),
            )
            pos_row.pack_start(btn, False, False, 0)
        self._meridian_row(dock_card, "Position on Screen", pos_row)

        hide_sw = self.Gtk.Switch()
        hide_sw.set_active(bool(prefs["auto_hide"]))
        hide_sw.connect(
            "notify::active",
            lambda sw, _p: self._background(
                lambda: meridian_settings.save_dock_prefs(
                    {**meridian_settings.load_dock_prefs(), "auto_hide": bool(sw.get_active())}
                ),
                lambda _r: self._state("Dock auto-hide updated"),
            ),
        )
        self._meridian_row(dock_card, "Automatically hide and show the Dock", hide_sw)

        hc_card = self._meridian_card("Hot Corners")
        for corner_key, corner_label in (
            ("top_left", "Top Left"),
            ("top_right", "Top Right"),
            ("bottom_left", "Bottom Left"),
            ("bottom_right", "Bottom Right"),
        ):
            combo = self.Gtk.ComboBoxText()
            combo.get_accessible().set_name(_(corner_label))
            for action, action_label in HOT_CORNER_LABELS:
                combo.append(action, _(action_label))
            combo.set_active_id(corners.get(corner_key, "none"))

            def corner_changed(widget, key=corner_key):
                chosen = widget.get_active_id()
                if chosen is None or chosen == corners.get(key):
                    return
                updated = {**corners, key: chosen}
                self._background(
                    lambda: meridian_settings.save_hot_corners(updated),
                    lambda saved: (corners.update(saved),
                                   self._state("Hot Corner saved")),
                )

            combo.connect("changed", corner_changed)
            self._meridian_row(hc_card, corner_label, combo)
        dwell = self.Gtk.ComboBoxText()
        dwell.get_accessible().set_name(_("Hot Corner delay"))
        for millis, dwell_label in HOT_CORNER_DWELLS:
            dwell.append(str(millis), _(dwell_label))
        dwell.set_active_id(str(corners.get("dwell_ms", 150)))

        def dwell_changed(widget):
            chosen = widget.get_active_id()
            if chosen is None or int(chosen) == corners.get("dwell_ms"):
                return
            updated = {**corners, "dwell_ms": int(chosen)}
            self._background(
                lambda: meridian_settings.save_hot_corners(updated),
                lambda saved: (corners.update(saved), self._state("Hot Corner delay saved")),
            )

        dwell.connect("changed", dwell_changed)
        self._meridian_row(
            hc_card, "Delay", dwell,
            subtitle="How long the pointer must rest in the corner. A delay avoids "
                     "accidental triggers. Holding a modifier key is not available: the "
                     "shell cannot read the keyboard from a screen corner.")
        reset_btn = self.Gtk.Button(label=_("Reset Hot Corners to Off"))
        reset_btn.connect(
            "clicked",
            lambda _b: self._background(
                lambda: meridian_settings.save_hot_corners(
                    {**{k: "none" for k in ("top_left", "top_right", "bottom_left",
                                            "bottom_right")},
                     "dwell_ms": corners.get("dwell_ms", 150)}
                ),
                lambda _r: (self._state("Hot Corners reset to off"), self.show_page("dock")),
            ),
        )
        self._meridian_row(hc_card, "Reset Hot Corners", reset_btn)
        self._show_content()

    def _meridian_about(self) -> None:
        card = self._meridian_card("Device specifications" if getattr(self, "win10", False) else "About This Computer")
        for label, value in meridian_settings.about_info():
            val = self.Gtk.Label(label=str(value))
            val.set_selectable(True)
            val.get_style_context().add_class("meridian-row-value")
            self._meridian_row(card, label, val)
        self._show_content()


VPN_PROFILE_KINDS = frozenset(("vpn", "wireguard"))


def launch(*, page: str = "network", luna: bool = False, meridian: bool = False,
           win10: bool = False, phantom: bool = False) -> None:
    if sum((bool(luna), bool(meridian), bool(win10), bool(phantom))) > 1:
        raise backend.SettingsError("Choose either Luna, Meridian, Windows 10, or Phantom settings view")
    if meridian:
        target = meridian_settings.resolve_page(page)
        valid_pages = {section[0] for section in meridian_settings.MERIDIAN_SECTIONS} | {"home"}
    elif win10:
        target = ten_settings.resolve_page(page)
        valid_pages = {section[0] for section in ten_settings.WIN10_SECTIONS} | {"home"}
    else:
        if phantom:
            target = PHANTOM_ALIASES.get(page, input_tabs.resolve(page))
        else:
            target = page if page == "keybinds" else input_tabs.resolve(page)
        valid_pages = {section[0] for section in (
            LUNA_SECTIONS if luna else PHANTOM_SECTIONS if phantom else SECTIONS)}
        if luna:
            valid_pages.add("home")
    if target not in valid_pages:
        raise backend.SettingsError("This settings page is unavailable")
    # One Control Panel per session: a second request re-points the open window.
    guard = settings_instance.acquire()
    if guard is not None:
        try:
            if not guard.try_own():
                if guard.forward(page) is not None:
                    return
                guard = None  # owner never answered; open a window as before
        except OSError:
            guard = None
    try:
        Gtk, Gdk, GLib = _gtk_modules()
    except (ImportError, ValueError) as exc:
        if guard is not None:
            guard.release()
        raise backend.SettingsError("RiceSpice requires GTK3 introspection support") from exc
    ok, _arguments = Gtk.init_check([])
    if not ok:
        if guard is not None:
            guard.release()
        raise backend.SettingsError("A working graphical display is required for RiceSpice")
    window = None
    try:
        window = RiceSpiceWindow(Gtk, Gdk, GLib, page=page, luna=luna, meridian=meridian,
                                 win10=win10, phantom=phantom)
        if guard is not None and guard.server is not None:
            GLib.io_add_watch(guard.server.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN,
                              lambda _fd, _cond: (guard.handle_ready(window.open_page), True)[1])
        _follow_rice_switches(window, GLib, os.environ)
        Gtk.main()
    finally:
        if guard is not None:
            guard.release()
    if window is not None and getattr(window, "reopen_requested", False):
        _reopen_in_new_rice(getattr(window, "reopen_look", None),
                            getattr(window, "reopen_page", None))


# The page that holds the rice choice ("Themes"); Meridian shows it on its
# Wallpaper page.
RICE_CHOICE_PAGE = "appearance"


def reopen_arguments(look: str | None, page: str | None) -> list[str]:
    """CLI arguments of `de settings` for the window after a rice switch.

    Without a known look the CLI picks the rice on screen and its home page.
    """
    if look not in ("meridian", "luna", "win10", "phantom"):
        return ["de", "settings"]
    if page == RICE_CHOICE_PAGE:
        target = meridian_settings.resolve_page(page) if look == "meridian" else page
    else:
        target = "network" if look == "phantom" else "home"
    return ["de", "settings", f"--{look}", "--page", target]


def session_flavour(env) -> str:
    """The settings look that matches the rice on screen: meridian, luna, win10, phantom or ''."""
    from . import window_chrome
    if window_chrome.session_shows_meridian(env):
        return "meridian"
    if window_chrome.session_shows_luna(env):
        return "luna"
    if window_chrome.session_shows_win10(env):
        return "win10"
    if env.get("RICEBOWL_DE_SESSION_CONFIG") and window_chrome.session_shows_phantom(env):
        return "phantom"
    return ""


def window_flavour(*, luna: bool, meridian: bool, win10: bool, phantom: bool = False) -> str:
    return ("meridian" if meridian else "luna" if luna else "win10" if win10
            else "phantom" if phantom else "")


def rice_left_window(window_look: str, screen_look: str) -> bool:
    """True when a rice switch left the open window in the look of the old rice.

    A generic window (opened with --page and no look) is never restyled; an
    unknown screen look ('') is never a reason to restyle either.
    """
    return bool(window_look) and bool(screen_look) and window_look != screen_look


def _follow_rice_switches(window, GLib, env) -> None:
    """Restyle the open window when the rice changes, from anywhere.

    The live switch rewrites the session's private labwc rc.xml for every rice.
    One inotify watch (no polling) notices it; the window then closes and
    launch() opens the same settings again in the look of the new rice.
    """
    config = env.get("RICEBOWL_DE_SESSION_CONFIG")
    if not config:
        return
    look = window_flavour(luna=window.luna, meridian=window.meridian,
                          win10=window.win10, phantom=getattr(window, "phantom", False))
    if not look:
        return
    try:
        from gi.repository import Gio
        monitor = Gio.File.new_for_path(str(Path(config) / "rc.xml")).monitor_file(
            Gio.FileMonitorFlags.WATCH_MOVES, None)
    except Exception:
        return
    pending = []

    def check():
        pending.clear()
        screen = session_flavour(env)
        if not window.closed and rice_left_window(look, screen):
            window.reopen_requested = True
            window.reopen_look = screen
            # Stay on the rice choice when the switch was made there.
            here = getattr(window, "page", None)
            on_choice = here == RICE_CHOICE_PAGE or (look == "meridian" and here == "wallpaper")
            window.reopen_page = RICE_CHOICE_PAGE if on_choice else "home"
            window.window.destroy()
        return False

    def changed(*_args):
        if not pending:  # one check after a burst of writes
            pending.append(GLib.timeout_add(300, check))

    monitor.connect("changed", changed)
    window._rice_monitor = monitor  # keep it alive as long as the window


def _reopen_in_new_rice(look: str | None = None, page: str | None = None) -> None:
    """Replace this process with settings in the rice now on screen."""
    cli = Path(__file__).resolve().parents[2] / "launcher.py"
    try:
        os.execv(sys.executable, [sys.executable, "-B", str(cli),
                                  *reopen_arguments(look, page)])
    except OSError:
        pass


def launch_display_confirmation(token: str) -> None:
    """Short-lived on-login approval window; closing it never commits a trial."""
    if not wayland_displays._in_session() or os.environ.get("RICEBOWL_DE_NESTED") != "0":
        raise backend.SettingsError("Display confirmation requires a full RiceBowl login")
    change = display_guard.DisplayChange(token, wayland_displays.runtime_root())
    display_guard._state_path(change)  # Validate the exact token before GTK startup.
    Gtk, _Gdk, GLib = _gtk_modules()
    if not Gtk.init_check([])[0]:
        raise backend.SettingsError("Cannot show the monitor confirmation window")
    window = Gtk.Window(title="RiceBowl · Confirm monitor layout")
    window.set_default_size(470, 180)
    try:
        from . import window_anim
        window_anim.attach(window)
    except Exception:  # noqa: BLE001 - animation must never block confirmation
        pass
    window.set_position(Gtk.WindowPosition.CENTER)
    window.set_keep_above(True)
    window.connect("destroy", lambda _widget: Gtk.main_quit())
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    content.set_border_width(24)
    window.add(content)
    label = Gtk.Label(label="The saved monitor layout was tried automatically. "
                      "Keep it within 18 seconds or it will be restored.")
    label.set_line_wrap(True)
    label.set_xalign(0)
    content.pack_start(label, True, True, 0)
    keep = Gtk.Button(label="Keep this monitor layout")
    keep.get_accessible().set_name("Confirm and keep the complete monitor layout")
    keep.set_sensitive(False)
    content.pack_start(keep, False, False, 0)
    approval_sent = [False]

    def approve(_button):
        if approval_sent[0]:
            return
        try:
            display_guard.keep_change(change)
            approval_sent[0] = True
            label.set_text("Confirmation sent. Verifying the display layout…")
            keep.set_sensitive(False)
        except (OSError, RuntimeError, ValueError) as exc:
            label.set_text("Cannot confirm: " + str(exc) + ". Rollback remains active.")

    keep.connect("clicked", approve)

    def refresh():
        try:
            state, detail = display_guard.read_status(change)
        except (OSError, RuntimeError, ValueError):
            label.set_text("Monitor guard unavailable. Await its automatic rollback.")
            keep.set_sensitive(False)
            return False
        if state == "pending":
            if not approval_sent[0]:
                label.set_text("Confirm the saved layout within 18 seconds, or it will roll back.")
            keep.set_sensitive(not approval_sent[0])
        elif state == "starting":
            keep.set_sensitive(False)
        else:
            keep.set_sensitive(False)
            label.set_text("Monitor layout: " + state + ". " + detail)
            GLib.timeout_add(1300, lambda: (window.destroy(), False)[1])
            return False
        return True

    window.show_all()
    window.present()
    refresh()
    GLib.timeout_add(220, refresh)
    Gtk.main()
