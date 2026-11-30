"""Ask the owner's open GUI applications to quit before the session ends.

Log Off / Turn Off / Restart must not discard unsaved work silently. This sends
SIGTERM (the standard "please quit"; GTK/Qt apps then run their normal close
path and may ask to save) to the user's own Wayland/X11 clients, waits a
bounded time and reports who is still running. Nothing is ever SIGKILLed here.
The caller either aborts with the list ("Waiting for: ...") or, only on an
explicit ``force``, continues with the logout, where logind ends what is left.
"""
from __future__ import annotations

import os
import signal
import time
from collections.abc import Callable
from pathlib import Path

# Session infrastructure that is not "open work" and ends with the session.
_INFRASTRUCTURE = frozenset((
    "labwc", "riceplate-native", "waybar", "mako", "swaybg", "swayidle", "swaylock",
    "systemd", "dbus-daemon", "dbus-run-session", "dbus-broker", "sh", "bash", "dash",
    "sleep", "systemd-inhibit", "gdbus", "xdg-desktop-portal", "sd-pam",
    "wireplumber", "pipewire", "pipewire-pulse", "pulseaudio", "Xwayland", "at-spi-bus-launcher",
    "at-spi2-registryd", "dconf-service", "gnome-keyring-d", "ssh-agent", "gpg-agent",
    "lxpolkit", "mate-polkit", "polkit-gnome-au", "polkit-mate-aut", "lxqt-policykit",
    "nm-applet", "blueman-applet", "blueman-tray", "mintupdate-laun", "update-notifier",
    "ibus-daemon", "fcitx5", "orca", "pw-play", "paplay", "wl-paste", "wl-copy",
    "python3", "python",  # session helpers; a python GUI app is not recognised
))
_INFRASTRUCTURE_PREFIXES = ("gvfs", "xdg-", "at-spi", "dbus-", "pipewire", "ibus-",
                            "polkit", "gnome-keyring", "evolution-", "tracker-", "goa-")
_WAIT_SECONDS = 10.0


def _is_infrastructure(name: str) -> bool:
    return name in _INFRASTRUCTURE or name.startswith(_INFRASTRUCTURE_PREFIXES)


def _ancestors(proc: str) -> frozenset[int]:
    """This process and its parents (RicePlate, the supervisor, labwc)."""
    chain, pid = set(), os.getpid()
    while pid > 1 and pid not in chain:
        chain.add(pid)
        try:
            stat = (Path(proc) / str(pid) / "stat").read_text()
            pid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return frozenset(chain)


def open_apps(proc: str = "/proc", uid: int | None = None,
              display: str | None = None, own: frozenset[int] | None = None) -> list[tuple[int, str]]:
    """(pid, name) of this user's GUI clients of the current display."""
    uid = os.getuid() if uid is None else uid
    own = _ancestors(proc) if own is None else own
    wanted = display if display is not None else os.environ.get("WAYLAND_DISPLAY", "")
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if not wanted or not runtime:
        return []  # not inside a Wayland session: nothing is ours to close
    apps: list[tuple[int, str]] = []
    try:
        entries = list(Path(proc).iterdir())
    except OSError:
        return apps
    for entry in entries:
        if not entry.name.isdigit() or int(entry.name) in own:
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            name = (entry / "comm").read_text().strip()
            environment = (entry / "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if _is_infrastructure(name):
            continue
        # Same Wayland socket in the same runtime dir: never another session's apps.
        shown = (f"WAYLAND_DISPLAY={wanted}".encode() in environment
                 and f"XDG_RUNTIME_DIR={runtime}".encode() in environment)
        if shown:
            apps.append((int(entry.name), name))
    return sorted(apps)


class AppsStillOpen(Exception):
    def __init__(self, names: list[str]):
        self.names = names
        super().__init__("Waiting for: " + ", ".join(names)
                         + ". They may have unsaved work; close them or choose End now.")


def close_apps(*, listing: Callable[[], list[tuple[int, str]]] = open_apps,
               kill: Callable[[int, int], None] = os.kill,
               sleep: Callable[[float], None] = time.sleep,
               clock: Callable[[], float] = time.monotonic,
               wait: float = _WAIT_SECONDS) -> list[str]:
    """SIGTERM every open app once; return the (sorted, unique) names still running."""
    apps = listing()
    for pid, _name in apps:
        try:
            kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = clock() + wait
    while apps and clock() < deadline:
        sleep(0.25)
        apps = listing()
    return sorted({name for _pid, name in apps})


def ensure_closed(*, force: bool = False, **hooks) -> list[str]:
    """Ask apps to close; raise AppsStillOpen unless ``force``. Returns leftovers."""
    left = close_apps(**hooks)
    if left and not force:
        raise AppsStillOpen(left)
    return left
