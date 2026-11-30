"""Session companions started with the full native login, only when installed.

Every entry is a fixed executable name (never recipe-provided). A missing tool
is reported honestly (stderr + one notification) naming the feature it
disables; nothing is faked and the session still starts. The supervisor owns
spawning and its one bounded retry (``_OptionalService``).
"""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

POLKIT_AGENTS = ("lxpolkit", "mate-polkit", "polkit-gnome-authentication-agent-1",
                 "polkit-mate-authentication-agent-1", "lxqt-policykit-agent",
                 "polkit-kde-authentication-agent-1")
# Distribution libexec locations that are not on PATH.
POLKIT_DIRS = ("/usr/lib/policykit-1-gnome", "/usr/libexec", "/usr/lib/mate-polkit",
               "/usr/lib/polkit-gnome", "/usr/libexec/polkit-gnome",
               "/usr/lib/lxqt-policykit", "/usr/lib/x86_64-linux-gnu/libexec",
               "/usr/lib/kf5", "/usr/lib/x86_64-linux-gnu/libexec/kf5")

# (label, executables in order of preference, extra argv, package hint, missing_is_notice)
APPLETS = (
    ("network applet", ("nm-applet",), ["--indicator"],
     "install network-manager-gnome (nm-applet) for the network tray icon and "
     "Wi-Fi passwords", True),
    ("Bluetooth applet", ("blueman-applet",), [],
     "install blueman for Bluetooth pairing", None),  # notice only with hardware
    ("update notifier", ("mintupdate-launcher", "update-notifier"), [], "", False),
)


def _is_exec(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def polkit_agents(which: Callable[[str], str | None],
                  is_exec: Callable[[str], bool] = _is_exec) -> list[str]:
    """Installed polkit agents: PATH first, then distribution libexec dirs."""
    found: list[str] = []
    for name in POLKIT_AGENTS:
        path = which(name)
        if not path:
            path = next((candidate for directory in POLKIT_DIRS
                         if is_exec(candidate := f"{directory}/{name}")), None)
        if path:
            found.append(path)
    return found


def bluetooth_hardware(root: str = "/sys/class/bluetooth") -> bool:
    try:
        return any(Path(root).iterdir())
    except OSError:
        return False


def plan(which: Callable[[str], str | None], *, bluetooth: bool | None = None,
         is_exec: Callable[[str], bool] = _is_exec
         ) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """(services to start as (label, argv), honest notices for what is missing)."""
    services: list[tuple[str, list[str]]] = []
    notices: list[str] = []
    if not polkit_agents(which, is_exec):
        notices.append("No polkit authentication agent is installed: administrator "
                       "prompts (mounting, power, network settings) cannot be answered. "
                       "Install lxpolkit or policykit-1-gnome.")
    if bluetooth is None:
        bluetooth = bluetooth_hardware()
    for label, names, extra, hint, notice in APPLETS:
        path = next((found for name in names if (found := which(name))), None)
        if path:
            services.append((label, [path, *extra]))
        elif notice is True or (notice is None and bluetooth):
            notices.append(f"The {label} is not installed: {hint}.")
    return services, notices
