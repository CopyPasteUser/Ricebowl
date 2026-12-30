"""Session companions started with the full native login, only when installed.

Every entry is a fixed executable name (never recipe-provided). A missing tool
is reported honestly (stderr + one notification) naming the feature it
disables; nothing is faked and the session still starts. The supervisor owns
spawning and its one bounded retry (``_OptionalService``).
"""
from __future__ import annotations

import json
import os
import stat
from collections.abc import Callable, Mapping
from pathlib import Path

POLKIT_AGENTS = ("polkit-mate-authentication-agent-1", "mate-polkit",
                 "polkit-kde-authentication-agent-1", "lxqt-policykit-agent",
                 "lxpolkit", "polkit-gnome-authentication-agent-1")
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
         is_exec: Callable[[str], bool] = _is_exec,
         native_luna: bool = False
         ) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """(services to start as (label, argv), honest notices for what is missing)."""
    services: list[tuple[str, list[str]]] = []
    notices: list[str] = []
    if not polkit_agents(which, is_exec):
        notices.append("No polkit authentication agent is installed: administrator "
                       "prompts (mounting, power, network settings) cannot be answered. "
                       "Install lxpolkit or policykit-1-gnome.")
    from . import controller_settings
    controller = controller_settings.command(which)
    if controller and (controller_settings.load() or controller_settings.load_gestures()):
        services.append(("game controller and touchpad gestures", controller))
    if native_luna:
        return services, notices
    if bluetooth is None:
        bluetooth = bluetooth_hardware()
    for label, names, extra, hint, notice in APPLETS:
        path = next((found for name in names if (found := which(name))), None)
        if path:
            services.append((label, [path, *extra]))
        elif notice is True or (notice is None and bluetooth):
            notices.append(f"The {label} is not installed: {hint}.")
    return services, notices


UDISKS_DAEMONS = ("/usr/libexec/udisks2/udisksd", "/usr/lib/udisks2/udisksd",
                  "/usr/lib/x86_64-linux-gnu/udisks2/udisksd")


def drive_watch(which: Callable[[str], str | None],
                is_exec: Callable[[str], bool] = _is_exec) -> tuple[bool, str | None]:
    """(start the udisks2 drive watcher?, honest notice when it cannot run).

    The watcher needs udisks2 itself plus gdbus, busctl and notify-send; the
    session starts it as ``ricebowl de drive-watch`` (event-driven, no polling).
    """
    missing = [label for label, present in (
        ("udisks2", bool(which("udisksctl")) or any(is_exec(path) for path in UDISKS_DAEMONS)),
        ("libglib2.0-bin (gdbus)", bool(which("gdbus"))),
        ("systemd (busctl)", bool(which("busctl"))),
        ("libnotify-bin (notify-send)", bool(which("notify-send")))) if not present]
    if missing:
        return False, f"Removable-drive balloons are unavailable: install {', '.join(missing)}."
    return True, None


ACCESSIBILITY_REGISTRIES = ("/usr/libexec/at-spi2-registryd",
                            "/usr/lib/at-spi2-core/at-spi2-registryd",
                            "/usr/lib/x86_64-linux-gnu/at-spi2-registryd")
ACCESSIBILITY_REGISTRY = "accessibility registry"


def wayland_accessibility_registry(env: Mapping[str, str],
                                   is_exec: Callable[[str], bool] | None = None
                                   ) -> list[str] | None:
    """argv of a session-owned AT-SPI registry that never opens the X display.

    at-spi2-registryd (2.52) connects to ``$DISPLAY`` whenever
    ``WAYLAND_DISPLAY`` is unset. The accessibility bus launcher is a long-lived
    user service, often started by an earlier X11 login, so a registry it
    activates inherits ``DISPLAY=:0`` without ``WAYLAND_DISPLAY`` and keeps the
    lazy Xwayland server running for the whole login. Started first by the
    supervisor with this session's environment, the registry owns its bus
    name in Wayland mode and ends with the session, leaving the shared bus and
    a later X11 login untouched. An already running registry wins (it exits 0).
    """
    if not env.get("WAYLAND_DISPLAY"):
        return None
    is_exec = is_exec or _is_exec
    path = next((candidate for candidate in ACCESSIBILITY_REGISTRIES if is_exec(candidate)),
                None)
    return [path, "--use-gnome-session"] if path else None


_NOTICE_STATE = "setup-notice.json"


def _state_file(*, create: bool, name: str = _NOTICE_STATE) -> Path | None:
    configured = os.environ.get("XDG_STATE_HOME")
    root = Path(configured) if configured else Path.home() / ".local" / "state"
    if not root.is_absolute():
        return None
    directory = root / "ricebowl"
    try:
        if create:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
    except OSError:
        return None
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o022):
        return None
    return directory / name


def _read_seen(path: Path) -> set[str]:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return set()
    try:
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or info.st_size > 65_536):
            return set()
        data = json.loads(os.read(descriptor, 65_536).decode("utf-8"))
    except (OSError, ValueError):
        return set()
    finally:
        os.close(descriptor)
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        return set()
    return set(data)


def unseen_notices(notices: list[str]) -> list[str]:
    """The notices not yet shown in a balloon for the same missing-tool set.

    The first login shows everything; later logins show only entries that
    were not already shown (a newly missing tool). The owner-private state
    (``$XDG_STATE_HOME/ricebowl/setup-notice.json``, mode 0600) always records
    the current set, so a tool that was installed and later removed again
    notifies once more. Any state error fails open: the notice is shown.
    """
    path = _state_file(create=True)
    if path is None:
        return list(notices)
    seen = _read_seen(path)
    fresh = [line for line in notices if line not in seen]
    if set(notices) != seen:
        temporary = path.with_name(f".{path.name}.{os.getpid()}")
        try:
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                 | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(sorted(set(notices)), handle)
            os.replace(temporary, path)
        except OSError:
            Path(temporary).unlink(missing_ok=True)
    return fresh
