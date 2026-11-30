"""Daily-driver settings backends for the Luna Control Panel (Lane S).

Users, Updates, Printers, Language and Region, keyboard layout and the
read-only logind power policy. Every reader returns real data or raises
``SettingsError`` with the reason (tool missing, service not running), which
the Control Panel shows as the page's unavailable state. Writes use fixed argv,
validate against the live inventory, refuse stale expectations and read the
value back. Nothing here starts a daemon, runs a shell or touches user
configuration beyond ``lpoptions -d`` (the user's own default printer).
"""
from __future__ import annotations

import os
import pwd
import re
import shutil
import subprocess
from typing import Any

from macrice import authorization

from .settings_backend import SettingsDenied, SettingsError

MAX_OUTPUT = 512 * 1024
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+:-]{0,127}\Z")
_LAYOUT = re.compile(r"[a-z]{2,3}(?:_[A-Za-z0-9]{1,8})?\Z")


def _run(argv: list[str], *, timeout: int = 8, tool: str = "") -> str:
    """Fixed-argv, locale-independent, size-bounded read or policy action."""
    binary = shutil.which(argv[0])
    if binary is None:
        raise SettingsError(f"{tool or argv[0]} is not installed")
    try:
        result = subprocess.run([binary, *argv[1:]], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=timeout, check=False,
                                env={**os.environ, "LC_ALL": "C", "LANG": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SettingsError(f"{tool or argv[0]} is unavailable or timed out") from exc
    if result.returncode and authorization.is_authorization_denial(result.stderr):
        raise SettingsDenied()
    if result.returncode:
        reason = result.stderr[:200].decode("utf-8", "replace").strip()
        raise SettingsError(f"{tool or argv[0]} failed" + (f": {reason}" if reason else ""))
    if len(result.stdout) > MAX_OUTPUT:
        raise SettingsError(f"{tool or argv[0]} returned oversized data")
    return result.stdout.decode("utf-8", "replace")


# --- Users -------------------------------------------------------------------

# Fixed terminal launch lines that run ``passwd`` themselves. The password is
# typed into passwd's own prompt; RiceBowl never sees or stores it.
_TERMINALS = (("foot", "passwd"), ("alacritty", "-e", "passwd"),
              ("kitty", "passwd"), ("xterm", "-e", "passwd"),
              ("gnome-terminal", "--", "passwd"), ("xfce4-terminal", "-e", "passwd"),
              ("x-terminal-emulator", "-e", "passwd"))


def password_command(which=None) -> tuple[str, ...] | None:
    which = which or shutil.which
    if which("passwd") is None:
        return None
    return next((cmd for cmd in _TERMINALS if which(cmd[0])), None)


def users_snapshot() -> dict[str, Any]:
    try:
        entry = pwd.getpwuid(os.getuid())
    except KeyError as exc:
        raise SettingsError("The current user is not in the account database") from exc
    groups = sorted({g.gr_name for g in _groups(entry.pw_name)})
    command = password_command()
    return {"user": entry.pw_name, "uid": entry.pw_uid,
            "name": entry.pw_gecos.split(",")[0] or entry.pw_name,
            "home": entry.pw_dir, "shell": entry.pw_shell, "groups": groups,
            "password_tool": command[0] if command else None}


def _groups(user: str):
    import grp
    return [g for g in grp.getgrall() if user in g.gr_mem] + [grp.getgrgid(os.getgid())]


def change_password(*, which=shutil.which, popen=subprocess.Popen) -> str:
    """Open a terminal running ``passwd``; returns the terminal used."""
    command = password_command(which)
    if command is None:
        raise SettingsError("No terminal with passwd is available; run passwd in a terminal")
    try:
        popen(list(command), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True)
    except OSError as exc:
        raise SettingsError("Could not start the terminal") from exc
    return command[0]


# --- Updates -----------------------------------------------------------------

UPDATE_TOOLS = (("mintupdate",), ("update-manager",), ("gnome-software", "--mode=updates"),
                ("pk-update-viewer",), ("apper", "--updates"), ("synaptic",))
_INST = re.compile(r"^Inst (\S+) (?:\[([^\]]*)\] )?\(([^ )]+)")


def update_tool(which=None) -> tuple[str, ...] | None:
    which = which or shutil.which
    return next((cmd for cmd in UPDATE_TOOLS if which(cmd[0])), None)


def updates_snapshot() -> dict[str, Any]:
    """Pending apt upgrades from the cached package lists (simulation only).

    ``apt-get -s`` with ``NoLocking`` neither needs root nor downloads
    anything, so the list is only as fresh as the last ``apt update``.
    """
    out = _run(["apt-get", "-s", "-o", "Debug::NoLocking=true", "upgrade"],
               timeout=25, tool="apt-get")
    packages = []
    for line in out.splitlines():
        match = _INST.match(line)
        if match:
            packages.append({"name": match[1], "old": match[2] or "", "new": match[3]})
    tool = update_tool()
    return {"count": len(packages), "packages": packages[:200],
            "tool": tool[0] if tool else None}


def open_update_tool(*, which=shutil.which, popen=subprocess.Popen) -> str:
    tool = update_tool(which)
    if tool is None:
        raise SettingsError("No update tool (Update Manager, Software) is installed")
    try:
        popen(list(tool), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True)
    except OSError as exc:
        raise SettingsError("Could not start the update tool") from exc
    return tool[0]


# --- Printers (CUPS) ---------------------------------------------------------

PRINTER_TOOLS = (("system-config-printer",), ("cinnamon-settings", "printers"),
                 ("gnome-control-center", "printers"))
_PRINTER = re.compile(r"printer (\S+) (.*)")


def printer_tool(which=None) -> tuple[str, ...] | None:
    which = which or shutil.which
    return next((cmd for cmd in PRINTER_TOOLS if which(cmd[0])), None)


def _default_printer() -> str | None:
    out = _run(["lpstat", "-d"], tool="lpstat").strip()
    match = re.fullmatch(r"system default destination: (\S+)", out)
    return match[1] if match else None


def printers_snapshot() -> dict[str, Any]:
    """Real CUPS queues and default. Unavailable when CUPS is not running."""
    state = _run(["lpstat", "-r"], tool="lpstat").strip()
    if state != "scheduler is running":
        raise SettingsError("The CUPS print service is not running")
    printers = []
    for line in _run(["lpstat", "-p"], tool="lpstat").splitlines():
        match = _PRINTER.match(line)
        if match and _NAME.fullmatch(match[1]):
            text = match[2]
            status = ("printing" if text.startswith("now printing") else
                      "disabled" if text.startswith("disabled") else
                      "idle" if text.startswith("is idle") else "ready")
            printers.append({"name": match[1], "status": status})
    tool = printer_tool()
    return {"printers": printers, "default": _default_printer(),
            "tool": tool[0] if tool else None}


def set_default_printer(name: str, *, expected: str | None) -> str:
    """Make ``name`` the user's default printer; stale or unknown names refused."""
    if type(name) is not str or not _NAME.fullmatch(name):
        raise SettingsError("Choose a listed printer")
    before = printers_snapshot()
    if name not in {p["name"] for p in before["printers"]}:
        raise SettingsError("That printer is no longer available; refresh")
    if before["default"] != expected:
        raise SettingsError("The default printer changed; refresh before applying")
    if name == expected:
        return name
    _run(["lpoptions", "-d", name], tool="lpoptions")
    if _default_printer() != name:
        raise SettingsError("Default printer may have changed; verification failed")
    return name


def open_printer_tool(*, which=shutil.which, popen=subprocess.Popen) -> str:
    tool = printer_tool(which)
    if tool is None:
        raise SettingsError("No printer setup tool (system-config-printer) is installed")
    try:
        popen(list(tool), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True)
    except OSError as exc:
        raise SettingsError("Could not start the printer setup tool") from exc
    return tool[0]


# --- Language, region and keyboard layout ------------------------------------

def _localectl_status() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in _run(["localectl", "status", "--no-pager"], tool="localectl").splitlines():
        key, _, value = line.partition(":")
        if value:
            values[key.strip()] = value.strip()
    if not values:
        raise SettingsError("localectl returned no locale data")
    return values


def region_snapshot() -> dict[str, Any]:
    """System locale and X11 layout from systemd-localed; session locale too."""
    status = _localectl_status()
    return {"system_locale": status.get("System Locale", "unset").replace("LANG=", ""),
            "console_keymap": status.get("VC Keymap", "n/a"),
            "layout": status.get("X11 Layout", "n/a"),
            "variant": status.get("X11 Variant", ""),
            "options": status.get("X11 Options", ""),
            "session_locale": os.environ.get("LANG", "")}


def keyboard_layouts() -> tuple[str, ...]:
    rows = _run(["localectl", "list-x11-keymap-layouts", "--no-pager"],
                tool="localectl").split()
    layouts = tuple(sorted({row for row in rows if _LAYOUT.fullmatch(row)}))
    if not layouts:
        raise SettingsError("No keyboard layouts are available")
    return layouts


def set_keyboard_layout(layout: str, *, expected: str) -> str:
    """Polkit-gated system keyboard layout via systemd-localed, with readback.

    labwc reads the layout when it starts, so it applies at the next login.
    """
    if type(layout) is not str or not _LAYOUT.fullmatch(layout) or type(expected) is not str:
        raise SettingsError("Choose a listed keyboard layout")
    if layout not in keyboard_layouts():
        raise SettingsError("That keyboard layout is not offered by this system")
    current = region_snapshot()["layout"]
    if current != expected:
        raise SettingsError("Keyboard layout changed; refresh before applying")
    if layout == current:
        return layout
    _run(["localectl", "set-x11-keymap", layout], tool="localectl")
    if region_snapshot()["layout"] != layout:
        raise SettingsError("Keyboard layout may have changed; verification failed")
    return layout
