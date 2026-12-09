"""Optional, owner-private next-login RicePop banner preferences.

The active notification host is never reconfigured from this module; the
Wayland session supervisor renders a small disposable Mako config at login.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Mapping

from . import preferences


DEFAULTS = {"font_family": "Sans", "font_size": 12,
            "default_timeout": 0, "max_visible": 5}
_FAMILY = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}\Z")
_SIZES = (10, 12, 14, 16)
_TIMEOUTS = (0, 4000, 7000, 12000)
_COUNTS = (2, 3, 5, 8)
_FILE = "ricepop-appearance.json"


def validate(values: Mapping) -> dict:
    if not isinstance(values, Mapping) or set(values) != set(DEFAULTS):
        raise ValueError("Unsupported RicePop appearance fields")
    value = dict(values)
    if (type(value["font_family"]) is not str
            or not _FAMILY.fullmatch(value["font_family"])
            or type(value["font_size"]) is not int or value["font_size"] not in _SIZES
            or type(value["default_timeout"]) is not int
            or value["default_timeout"] not in _TIMEOUTS
            or type(value["max_visible"]) is not int
            or value["max_visible"] not in _COUNTS):
        raise ValueError("Unsupported RicePop font or notification duration")
    return value


def load_optional() -> dict | None:
    raw = preferences._checked_file(preferences._directory() / _FILE)
    if raw is None:
        return None
    if len(raw) > 2048:
        raise ValueError("RicePop settings are oversized")
    try:
        obj = json.loads(raw, object_pairs_hook=preferences._unique_json_object)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("RicePop settings are invalid JSON") from exc
    if (type(obj) is not dict or type(obj.get("version")) is not int
            or obj["version"] != 1):
        raise ValueError("Unsupported RicePop settings version")
    return validate({key: value for key, value in obj.items() if key != "version"})


def load() -> dict:
    return load_optional() or dict(DEFAULTS)


def save(values: Mapping, *, expected: Mapping) -> dict:
    """Compare-and-set; no effect on another session or active Mako process."""
    candidate, old = validate(values), validate(expected)
    directory = preferences._directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        raise ValueError("RiceBowl configuration directory is not private")
    descriptor = os.open(directory / ".ricepop.lock", os.O_CREAT | os.O_RDWR |
                         os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(descriptor, "rb") as lock:
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise ValueError("Unsafe RicePop preference lock")
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if load() != old:
            raise ValueError("RicePop settings changed; refresh before applying")
        fd, temporary = tempfile.mkstemp(prefix=".ricepop-", dir=directory)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(json.dumps({"version": 1, **candidate},
                                      sort_keys=True).encode("utf-8"))
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, directory / _FILE)
            # The file's fsync covers its bytes, not the newly published name.
            # Persist the containing directory before confirming a saved
            # next-login notification choice to the user.
            directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return candidate


_HEADER = "# RiceBowl Wayland RicePop: private per-login notification host\n"
_DND = "[mode=ricebowl-do-not-disturb]\ninvisible=1\n"
# XP Luna balloon tip (LX7): pale-yellow #ffffe1, black text, 1 px dark
# border, rounded corners, bold title, bottom-right above the taskbar (Mako
# is a non-exclusive layer surface, so labwc keeps it out of the panel's
# exclusive zone). Only keys Mako 1.8 (Ubuntu 24.04) and 1.11 both parse.
# P0-6: balloons expire after 10 s. ``layer=top`` is deliberate: P0-7 put
# RicePlate's Luna tray popups (volume, power, network) on the overlay layer,
# above Mako, so an open XP card stays above a balloon (smoke_luna_balloon.sh
# checks it). ``bottom`` would put the balloon behind every app window, which
# hides notifications, so it is not used.
LUNA_BALLOON = (
    ("background-color", "#ffffe1"), ("text-color", "#000000"),
    ("border-size", "1"), ("border-color", "#000000"), ("border-radius", "6"),
    ("padding", "8,10"), ("margin", "6,10"), ("width", "320"),
    ("anchor", "bottom-right"), ("format", r"<b>%s</b>\n%b"),
    ("layer", "top"), ("default-timeout", "10000"),
    # P2-8: the app's own icon at the left, as XP shows it (no Microsoft art);
    # a click anywhere dismisses (Mako's default, stated so it is explicit).
    ("icons", "1"), ("icon-location", "left"), ("max-icon-size", "32"),
    ("on-button-left", "dismiss"),
)
# Critical balloons never time out (P0-6; a saved RicePop timeout must not
# turn them into disappearing ones either, so this stays after those keys).
# P2-8: critical balloons also get a red 2 px border. Mako draws no separate
# close button and no speech-bubble tail, so neither is faked: the balloon
# closes on click, and a tail is a documented platform limit.
LUNA_CRITICAL = ("[urgency=critical]\ndefault-timeout=0\n"
                 "border-color=#cc0000\nborder-size=2\n")
LUNA_FONT = "Tahoma 9"

# M7-3: Meridian top-right rounded Mako banners (light & dark), staying well
# below the 2048-byte limit enforced by notifications._expected_mako_config.
MERIDIAN_BANNER_COMMON = (
    ("border-size", "1"), ("border-radius", "12"), ("padding", "10,14"),
    ("margin", "32,12,0,0"), ("width", "336"), ("anchor", "top-right"),
    ("format", r"<b>%s</b>\n%b"), ("layer", "top"), ("default-timeout", "7000"),
    ("icons", "1"), ("icon-location", "left"), ("max-icon-size", "32"),
    ("on-button-left", "dismiss"),
)
MERIDIAN_BANNER_LIGHT = (
    ("background-color", "#f4f5f8"), ("text-color", "#1c2028"),
    ("border-color", "#c8cdd8"),
)
MERIDIAN_BANNER_DARK = (
    ("background-color", "#232730"), ("text-color", "#eef1f6"),
    ("border-color", "#424a59"),
)
MERIDIAN_FONT = "Inter 10"
MERIDIAN_CRITICAL = ("[urgency=critical]\ndefault-timeout=0\n"
                     "border-color=#d9382e\nborder-size=2\n")


def render(values: Mapping) -> str:
    """Only a small vetted subset of Mako's upstream configuration language."""
    value = validate(values)
    return (_HEADER +
            f"font={value['font_family']} {value['font_size']}\n"
            f"default-timeout={value['default_timeout']}\n"
            f"max-visible={value['max_visible']}\n" + _DND)


def render_session(values: Mapping | None, *, luna: bool,
                   meridian: bool = False, meridian_dark: bool = False,
                   on_notify: str | None = None) -> str | None:
    """The Mako config for one login, or ``None`` for the shipped default.

    Override order, lowest first: the rice's style (XP Luna balloons or
    Meridian top-right banners), then the user's saved RicePop choices (font,
    timeout, visible count), then the Do Not Disturb mode, which must stay last
    so it can hide every popup. Non-Luna/non-Meridian output is byte-identical
    to :func:`render` (or the shipped file).
    """
    if not luna and not meridian:
        return None if values is None else render(values)
    if meridian and not luna:
        lines = [_HEADER, "# Meridian notification banners (session-only)\n"]
        palette = MERIDIAN_BANNER_DARK if meridian_dark else MERIDIAN_BANNER_LIGHT
        for key, value in (*palette, *MERIDIAN_BANNER_COMMON):
            if values is not None and key == "default-timeout":
                continue
            lines.append(f"{key}={value}\n")
        if values is None:
            lines.append(f"font={MERIDIAN_FONT}\n")
        else:
            value = validate(values)
            lines += [f"font={value['font_family']} {value['font_size']}\n",
                      f"default-timeout={value['default_timeout']}\n",
                      f"max-visible={value['max_visible']}\n"]
        lines.append(MERIDIAN_CRITICAL)
        lines.append(_DND)
        return "".join(lines)
    lines = [_HEADER, "# XP Luna balloon style (session-only)\n"]
    # A saved RicePop timeout replaces Luna's 10 s (one value per key).
    lines += [f"{key}={value}\n" for key, value in LUNA_BALLOON
              if not (values is not None and key == "default-timeout")]
    if on_notify is not None:
        # LX9 optional chime: a fixed player + asset argv (luna_sounds).
        if not re.fullmatch(r"exec /[A-Za-z0-9._/+-]+ /[A-Za-z0-9._/+-]+\.wav", on_notify):
            raise ValueError("Unsafe Luna notification sound command")
        lines.append(f"on-notify={on_notify}\n")
    if values is None:
        lines.append(f"font={LUNA_FONT}\n")
    else:
        value = validate(values)
        lines += [f"font={value['font_family']} {value['font_size']}\n",
                  f"default-timeout={value['default_timeout']}\n",
                  f"max-visible={value['max_visible']}\n"]
    lines.append(LUNA_CRITICAL)
    lines.append(_DND)
    return "".join(lines)
