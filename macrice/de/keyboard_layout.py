"""Per-session keyboard layout for the opt-in labwc session.

labwc 0.7.x reads its XKB layout from ``XKB_DEFAULT_*`` and falls back to US.
A display-manager Wayland session does not source ``/etc/default/keyboard``, so
the session reads the system setting (read-only) and exports it to its own
compositor environment only. Nothing outside the session is written; leaving
the session reverts it. An already exported ``XKB_DEFAULT_LAYOUT`` wins.
"""
from __future__ import annotations

import re
import subprocess
from collections.abc import MutableMapping
from pathlib import Path

_FILE = Path("/etc/default/keyboard")
_FIELDS = (("XKBLAYOUT", "XKB_DEFAULT_LAYOUT"), ("XKBVARIANT", "XKB_DEFAULT_VARIANT"),
           ("XKBOPTIONS", "XKB_DEFAULT_OPTIONS"), ("XKBMODEL", "XKB_DEFAULT_MODEL"))
_SAFE = re.compile(r"[A-Za-z0-9_,:+\-]*")
# XKB options that turn the Windows key into Alt/Meta/Hyper, so no key is
# Super (Mod4) any more and every labwc ``W-`` shortcut of the session (Win+E,
# Win+R, Win+L, Win+F) could never match. Dropped for this session only; the
# system setting is untouched. Swaps that keep a Super key (swap_lalt_lwin) stay.
_NO_SUPER = frozenset({"altwin:meta_win", "altwin:alt_win", "altwin:hyper_win",
                       "altwin:left_meta_win", "altwin:meta_alt"})


def _parse_file(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r'\s*(XKB[A-Z]+)=["\']?([^"\']*)["\']?\s*(#.*)?', line)
        if match:
            values[match[1]] = match[2].strip()
    return values


def _localectl() -> dict[str, str]:
    try:
        out = subprocess.run(["localectl", "status"], capture_output=True, text=True,
                             timeout=3, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    names = {"X11 Layout": "XKBLAYOUT", "X11 Variant": "XKBVARIANT",
             "X11 Options": "XKBOPTIONS", "X11 Model": "XKBMODEL"}
    values = {}
    for line in out.splitlines():
        key, _, value = line.partition(":")
        if key.strip() in names and value.strip() not in ("", "(unset)", "n/a"):
            values[names[key.strip()]] = value.strip()
    return values


def detect(path: Path = _FILE, localectl=_localectl) -> dict[str, str]:
    """XKB_DEFAULT_* values from the system keyboard setting (read-only)."""
    try:
        values = _parse_file(path.read_text(encoding="utf-8"))
    except OSError:
        values = {}
    if not values.get("XKBLAYOUT"):
        values = localectl()
    result = {}
    for source, target in _FIELDS:
        value = values.get(source, "")
        if target == "XKB_DEFAULT_OPTIONS":
            value = ",".join(o for o in value.split(",") if o not in _NO_SUPER)
        if value and _SAFE.fullmatch(value):
            result[target] = value
    return result if "XKB_DEFAULT_LAYOUT" in result else {}


def apply(env: MutableMapping[str, str], **kwargs) -> dict[str, str]:
    """Export the system layout into ``env`` unless a layout is already set."""
    if env.get("XKB_DEFAULT_LAYOUT"):
        return {}
    found = detect(**kwargs)
    env.update(found)
    return found
