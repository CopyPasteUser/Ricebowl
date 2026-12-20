"""Ask the owner's open GUI applications to quit before the session ends.

Log Off / Turn Off / Restart must not discard unsaved work silently. SIGTERM
is NOT a "please quit": editors such as gedit or Mousepad install no SIGTERM
handler and die at once without their "Save changes?" prompt. So the request
goes to the resident RicePlate panel (the ``close-windows`` verb of its private
desktop socket), which sends ``zwlr_foreign_toplevel_handle_v1.close`` to every
window, exactly like clicking its X. Programs with unsaved work then show their
own save prompt and stay open; after a bounded wait RicePlate shows
"Waiting for: <program>" with Cancel / End Now and answers this helper:

* ``closed``      every window closed itself: carry on.
* ``cancelled``   the owner pressed Cancel: abort the Log Off / Turn Off.
* ``end-now``     the owner chose End Now: only now is SIGTERM sent (never
                  SIGKILL) and the session ends even if something survives.
* ``unavailable`` no panel / no window list: nothing is signalled; the caller
                  gets the list of open programs and aborts unless ``force``.
"""
from __future__ import annotations

import os
import signal
import socket
import time
from collections.abc import Callable
from pathlib import Path

# Session infrastructure that is not "open work" and ends with the session.
_INFRASTRUCTURE = frozenset((
    "labwc", "riceplate-native", "riceplate-nativ",  # comm is cut to 15 characters
    "waybar", "mako", "swaybg", "swayidle", "swaylock",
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
# Programs exit moments after their last window closed; windowless helpers
# cannot hold unsaved work, so this is only a short courtesy wait.
_SETTLE_SECONDS = 3.0
# The owner may take a while over a save prompt; Cancel is always available,
# so this only bounds a panel that died mid-request.
_ANSWER_SECONDS = 900.0
_VERB = b"close-windows"
_PANEL_SOCKET = "riceplate-luna-desktop.sock"
_ANSWERS = frozenset(("closed", "cancelled", "end-now", "unavailable"))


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


class CloseCancelled(Exception):
    """The owner pressed Cancel in the waiting dialog: abort the log off."""

    def __init__(self):
        super().__init__("Cancelled; nothing was changed")


def request_close_windows(*, runtime: str | None = None, timeout: float = _ANSWER_SECONDS) -> str:
    """Ask RicePlate to close every window; return its one-word answer.

    The reply socket is a private ``ricebowl-close-<pid>.sock`` next to the
    panel socket in the owner-private runtime dir. Any failure to reach the
    panel is ``unavailable`` (never a guess that windows are closed).
    """
    runtime = os.environ.get("XDG_RUNTIME_DIR", "") if runtime is None else runtime
    if not runtime or not os.path.isabs(runtime):
        return "unavailable"
    panel = os.path.join(runtime, _PANEL_SOCKET)
    mine = os.path.join(runtime, f"ricebowl-close-{os.getpid()}.sock")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        try:
            os.unlink(mine)
        except FileNotFoundError:
            pass
        old = os.umask(0o077)
        try:
            sock.bind(mine)
        finally:
            os.umask(old)
        sock.settimeout(timeout)
        sock.sendto(_VERB, panel)
        answer = sock.recv(32).decode("ascii", "replace")
        return answer if answer in _ANSWERS else "unavailable"
    except OSError:  # no panel, refused, or no answer in time
        return "unavailable"
    finally:
        sock.close()
        try:
            os.unlink(mine)
        except OSError:
            pass


class AppsStillOpen(Exception):
    def __init__(self, names: list[str]):
        self.names = names
        super().__init__("Waiting for: " + ", ".join(names)
                         + ". They may have unsaved work; close them or choose End now.")


def terminate_apps(*, listing: Callable[[], list[tuple[int, str]]] = open_apps,
                   kill: Callable[[int, int], None] = os.kill,
                   sleep: Callable[[float], None] = time.sleep,
                   clock: Callable[[], float] = time.monotonic,
                   wait: float = _WAIT_SECONDS) -> list[str]:
    """SIGTERM every open app once; return the (sorted, unique) names still running.

    Only for an explicit End Now: SIGTERM skips the save prompt of most editors.
    """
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


def close_apps(*, ask: Callable[[], str] = request_close_windows,
               listing: Callable[[], list[tuple[int, str]]] = open_apps,
               terminate: Callable[[], list[str]] = terminate_apps,
               sleep: Callable[[float], None] = time.sleep,
               clock: Callable[[], float] = time.monotonic,
               settle: float = _SETTLE_SECONDS) -> list[str]:
    """Close the owner's windows the polite way; return names still open.

    Raises ``CloseCancelled`` when the owner cancels. Returns ``[]`` when every
    window closed, or after an explicit End Now (the owner decided; whatever
    survives SIGTERM is ended by logind). Returns the open programs, having
    signalled nothing, when RicePlate cannot be asked.
    """
    answer = ask()
    if answer == "cancelled":
        raise CloseCancelled()
    if answer == "end-now":
        terminate()
        return []
    if answer == "closed":
        deadline = clock() + settle
        while listing() and clock() < deadline:
            sleep(0.25)
        return []
    return sorted({name for _pid, name in listing()})


def ensure_closed(*, force: bool = False, **hooks) -> list[str]:
    """Ask apps to close; raise AppsStillOpen unless ``force``. Returns leftovers."""
    left = close_apps(**hooks)
    if left and not force:
        raise AppsStillOpen(left)
    return left
