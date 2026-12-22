"""XDG autostart for the native Luna session (P1-10, owner decision O-1).

Runs the user's ``~/.config/autostart`` and ``$XDG_CONFIG_DIRS/autostart``
entries per the XDG Autostart spec: a user file overrides a system file of the
same name, ``Hidden`` masks it, ``OnlyShowIn``/``NotShowIn`` use the session's
``XDG_CURRENT_DESKTOP`` names, ``TryExec`` must resolve. Entries that duplicate
a service RiceBowl already supervises (applets, polkit agents, notification
daemons, XFCE session parts) and helpers that only work on X11 are skipped and
reported. Only the native session
calls this; the XFCE session never does. ``RICEBOWL_DE_AUTOSTART=0`` turns it off.
"""
from __future__ import annotations

import fnmatch
import os
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import session_services
from .default_apps import _config_dirs, config_home, read_desktop_entry, try_exec_ok

MAX_ENTRIES = 200

# Executables RiceBowl provides itself or that conflict with its shell.
_OWN = {exe for _label, exes, _args, _hint, _notice in session_services.APPLETS
        for exe in exes}
_OWN |= set(session_services.POLKIT_AGENTS)
_OWN |= {"mako", "dunst", "swaync", "xfce4-notifyd", "notify-osd",
         "mate-notification-daemon", "xfsettingsd", "xfdesktop", "tint2", "polybar",
         "waybar", "lxpanel",
         # X11 docks, compositors and a second Wi-Fi icon next to the rice's own.
         "plank", "docky", "nm-tray", "cairo-dock", "latte-dock", "picom", "compton", "mintupdate", "gnome-software",
         "macos-control-center", "blueman-tray"}
# Helpers that only act on an X server: in a Wayland session they sit in memory
# (xiccd and light-locker also keep Xwayland alive) and do nothing.
_X11_ONLY = {"touchegg", "xiccd", "light-locker"}
_OWN_PATTERNS = ("xfce4-*", "xfce-*", "polkit-*-authentication-agent-1", "*polkit-agent*")
_FIELD_CODES = set("fFuUdDnNickvm")


@dataclass(frozen=True)
class Entry:
    name: str
    argv: tuple[str, ...]
    cwd: str | None = None


def exec_argv(value: str) -> list[str] | None:
    """Exec= without field codes and without a shell; None if unparsable."""
    try:
        words = shlex.split(value)
    except ValueError:
        return None
    out: list[str] = []
    for word in words:
        if len(word) == 2 and word[0] == "%" and word[1] in _FIELD_CODES:
            continue
        cleaned, i = "", 0
        while i < len(word):
            if word[i] == "%" and i + 1 < len(word):
                if word[i + 1] == "%":
                    cleaned += "%"
                elif word[i + 1] not in _FIELD_CODES:
                    cleaned += word[i:i + 2]
                i += 2
            else:
                cleaned += word[i]
                i += 1
        out.append(cleaned)
    return out or None


def unwanted_in_session(argv: list[str]) -> str | None:
    """Why an Exec has no place here (duplicate service, X11-only helper), else None."""
    words = list(argv)
    if os.path.basename(words[0]) == "env":
        words = [w for w in words[1:] if "=" not in w and not w.startswith("-")] or words
    base = os.path.basename(words[0])
    if base in _OWN or any(fnmatch.fnmatch(base, p) for p in _OWN_PATTERNS):
        return f"{base} duplicates a RiceBowl session service"
    if base in _X11_ONLY:
        return f"{base} only works on X11"
    return None


def skip_reason(entry: dict[str, str], desktops: list[str],
                which=shutil.which) -> str | None:
    if entry.get("Type", "Application") != "Application":
        return "not an application"
    if entry.get("Hidden", "").lower() == "true":
        return "Hidden"
    if entry.get("X-GNOME-Autostart-enabled", "").lower() == "false":
        return "disabled (X-GNOME-Autostart-enabled=false)"
    only = {d for d in entry.get("OnlyShowIn", "").split(";") if d}
    if only and not only & set(desktops):
        return "OnlyShowIn excludes this desktop"
    if {d for d in entry.get("NotShowIn", "").split(";") if d} & set(desktops):
        return "NotShowIn excludes this desktop"
    if not entry.get("Exec"):
        return "no Exec"
    if not try_exec_ok(entry, which):
        return "TryExec not found"
    if entry.get("Terminal", "").lower() == "true":
        return "needs a terminal (Terminal=true)"
    return None


def plan(env, which=shutil.which) -> tuple[list[Entry], list[tuple[str, str]]]:
    """(entries to start, [(file, reason) skipped]) in deterministic order."""
    desktops = [d for d in env.get("XDG_CURRENT_DESKTOP", "").split(":") if d]
    chosen: dict[str, Path] = {}
    for base in (config_home(env), *_config_dirs(env)):
        try:
            files = sorted((base / "autostart").iterdir())
        except OSError:
            continue
        for path in files:
            if path.name.endswith(".desktop"):
                chosen.setdefault(path.name, path)  # user overrides system by filename
    run: list[Entry] = []
    skipped: list[tuple[str, str]] = []
    for name in sorted(chosen)[:MAX_ENTRIES]:
        entry = read_desktop_entry(chosen[name])
        if entry is None:
            skipped.append((name, "unreadable"))
            continue
        reason = skip_reason(entry, desktops, which)
        argv = None if reason else exec_argv(entry["Exec"])
        if not reason and argv is None:
            reason = "unparsable Exec"
        if not reason:
            reason = unwanted_in_session(argv)
        if reason:
            skipped.append((name, reason))
            continue
        cwd = entry.get("Path")
        run.append(Entry(entry.get("Name", name), tuple(argv),
                         cwd if cwd and os.path.isdir(cwd) else None))
    return run, skipped
