"""Windows 10 Settings metadata, categories, and tile/taskbar preferences."""
from __future__ import annotations

from dataclasses import dataclass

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
