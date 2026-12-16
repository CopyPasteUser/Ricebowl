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
"""


@dataclass(frozen=True)
class Win10SettingsCategory:
    key: str
    title: str
    subtitle: str
    icon_name: str
    target_section: str


WIN10_CATEGORIES: tuple[Win10SettingsCategory, ...] = (
    Win10SettingsCategory("system", "System", "Display, sound, notifications, power", "preferences-system", "display"),
    Win10SettingsCategory("devices", "Devices", "Bluetooth, mouse, keyboard", "input-mouse", "bluetooth"),
    Win10SettingsCategory("network", "Network & Internet", "Wi-Fi, network status", "network-wireless", "wifi"),
    Win10SettingsCategory("personalization", "Personalization", "Background, colors, lock screen, taskbar", "preferences-desktop-wallpaper", "appearance"),
    Win10SettingsCategory("apps", "Apps", "Default apps, optional features", "applications-other", "default_apps"),
    Win10SettingsCategory("accounts", "Accounts", "Your info, picture, fingerprint", "system-users", "users"),
    Win10SettingsCategory("time_language", "Time & Language", "Language, keyboard layout", "preferences-desktop-locale", "language"),
    Win10SettingsCategory("gaming", "Gaming & Graphics", "GPU renderer, low-RAM mode", "applications-games", "graphics"),
)


def category_for_key(key: str) -> Win10SettingsCategory | None:
    for item in WIN10_CATEGORIES:
        if item.key == key:
            return item
    return None
