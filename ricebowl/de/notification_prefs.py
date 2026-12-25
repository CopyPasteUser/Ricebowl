"""Optional, owner-private next-login RicePop banner preferences.

The active notification host is never reconfigured from this module; the
Wayland session supervisor renders a small disposable Mako config at login
and again when it switches the rice.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Mapping

from . import preferences

if TYPE_CHECKING:
    from .recipes import PanelRecipe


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
    ("format", r"<span size='small' alpha='70%%'>%a</span>\n<b>%s</b>\n%b"), ("layer", "top"), ("default-timeout", "7000"),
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


# Windows 10 toasts: flat square cards at the bottom right, above the taskbar.
WIN10_TOAST_COMMON = (
    ("border-size", "1"), ("border-radius", "0"), ("padding", "14,16"),
    ("margin", "0,12,12,0"), ("width", "364"), ("height", "160"), ("anchor", "bottom-right"),
    ("format", r"<b>%s</b>\n%b\n<span size='small' alpha='65%%'>%a</span>"),
    ("layer", "top"), ("default-timeout", "7000"),
    ("icons", "1"), ("icon-location", "left"), ("max-icon-size", "48"),
    ("on-button-left", "dismiss"),
)
WIN10_CRITICAL = ("[urgency=critical]\ndefault-timeout=0\n"
                  "border-color=#e81123\nborder-size=2\n")
WIN10_TOAST_LIGHT = (
    ("background-color", "#f2f2f2"), ("text-color", "#000000"), ("border-color", "#cccccc"),
)
WIN10_TOAST_DARK = (
    ("background-color", "#1f1f1f"), ("text-color", "#ffffff"), ("border-color", "#484848"),
)


PHANTOM_FONT = "Inter Bold 11"
PHANTOM_CRITICAL = "\n[urgency=critical]\nborder-color=#d90416ff\ndefault-timeout=0\n"
PHANTOM_TOAST = (
    ("background-color", "#0d0d0dff"), ("text-color", "#ffffffff"),
    ("border-color", "#ffffffff"), ("border-size", "4"), ("border-radius", "0"),
    ("padding", "12"), ("margin", "54,16,0,0"), ("width", "360"), ("height", "240"), ("anchor", "top-right"),
    ("markup", "1"),
    ("format", r'<span background="#ffffff" color="#0a0a0c" weight="bold"> %a // NOTIFICATION </span>\n<b>%s</b>\n%b'),
    ("layer", "top"), ("default-timeout", "5000"),
    ("icons", "1"), ("icon-location", "left"), ("max-icon-size", "32"),
    ("on-button-left", "dismiss"),
)


def for_recipe(recipe: PanelRecipe, env: Mapping[str, str],
               which: Callable[[str], str | None]) -> str:
    """Complete Mako config of ``recipe`` for this session, the plain style included."""
    from . import meridian_appearance, rice_sounds, session, ten_settings, window_chrome
    luna = window_chrome.uses_luna_theme(recipe)
    meridian = window_chrome.uses_meridian_theme(recipe)
    phantom = window_chrome.uses_phantom_theme(recipe)
    full = env.get("RICEBOWL_DE_NESTED") == "0"
    try:
        values = load_optional() if full else None
    except (OSError, RuntimeError, ValueError) as exc:
        # A damaged preference file never costs the rice's style.
        print(f"RiceBowl: ignoring RicePop preferences: {exc}", file=sys.stderr)
        values = None
    rendered = render_session(
        values, luna=luna, meridian=meridian, phantom=phantom,
        meridian_dark=meridian and meridian_appearance.prefers_dark(recipe, env),
        win10_dark=(bool(ten_settings.load_win10_prefs(env).get("dark_mode", True))
                    if window_chrome.uses_win10_theme(recipe) else None),
        on_notify=(rice_sounds.mako_on_notify(
            "luna" if luna else "meridian" if meridian else "phantom" if phantom
            else "win10" if window_chrome.uses_win10_theme(recipe) else None, which)
            if full else None))
    return rendered or (session.resources() / "mako.conf").read_text(encoding="utf-8")


def render(values: Mapping) -> str:
    """Only a small vetted subset of Mako's upstream configuration language."""
    value = validate(values)
    return (_HEADER +
            f"font={value['font_family']} {value['font_size']}\n"
            f"default-timeout={value['default_timeout']}\n"
            f"max-visible={value['max_visible']}\n" + _DND)


_ON_NOTIFY_OK = (
    re.compile(r"exec /[A-Za-z0-9._/+-]+ /[A-Za-z0-9._/+-]+\.wav"),
    re.compile(r"exec /[A-Za-z0-9._/+-]+ de sound --event notification(?: --look (?:luna|meridian|win10|phantom))?"),
)


def _on_notify_line(on_notify: str) -> str:
    if not any(pattern.fullmatch(on_notify) for pattern in _ON_NOTIFY_OK):
        raise ValueError("Unsafe notification sound command")
    return f"on-notify={on_notify}\n"


def render_session(values: Mapping | None, *, luna: bool,
                   meridian: bool = False, meridian_dark: bool = False,
                   win10_dark: bool | None = None,
                   phantom: bool = False,
                   on_notify: str | None = None) -> str | None:
    """The Mako config for one login, or ``None`` for the shipped default.

    Override order, lowest first: the rice's style (XP Luna balloons or
    Meridian top-right banners), then the user's saved RicePop choices (font,
    timeout, visible count), then the Do Not Disturb mode, which must stay last
    so it can hide every popup. Non-Luna/non-Meridian output is byte-identical
    to :func:`render` (or the shipped file).
    """
    if not luna and not meridian and not phantom and win10_dark is None:
        return None if values is None else render(values)
    if not luna:
        if phantom:
            lines = [_HEADER, "# Phantom Noir-Comic banners (session-only)\n"]
            style = PHANTOM_TOAST
        elif meridian:
            lines = [_HEADER, "# Meridian notification banners (session-only)\n"]
            style = (*(MERIDIAN_BANNER_DARK if meridian_dark else MERIDIAN_BANNER_LIGHT),
                     *MERIDIAN_BANNER_COMMON)
        else:
            lines = [_HEADER, "# Windows 10 toasts (session-only)\n"]
            style = (*(WIN10_TOAST_DARK if win10_dark else WIN10_TOAST_LIGHT),
                     *WIN10_TOAST_COMMON)
        for key, value in style:
            if values is not None and key == "default-timeout":
                continue
            lines.append(f"{key}={value}\n")
        if values is None:
            lines.append(f"font={PHANTOM_FONT if phantom else MERIDIAN_FONT}\n")
        else:
            value = validate(values)
            lines += [f"font={value['font_family']} {value['font_size']}\n",
                      f"default-timeout={value['default_timeout']}\n",
                      f"max-visible={value['max_visible']}\n"]
        lines.append(PHANTOM_CRITICAL if phantom else (WIN10_CRITICAL if win10_dark is not None else MERIDIAN_CRITICAL))
        lines.append(_DND)
        if on_notify is not None:
            lines.insert(2, _on_notify_line(on_notify))
        return "".join(lines)
    lines = [_HEADER, "# XP Luna balloon style (session-only)\n"]
    # A saved RicePop timeout replaces Luna's 10 s (one value per key).
    lines += [f"{key}={value}\n" for key, value in LUNA_BALLOON
              if not (values is not None and key == "default-timeout")]
    if on_notify is not None:
        # Optional chime: a fixed player + asset argv, or `ricebowl de sound`.
        lines.append(_on_notify_line(on_notify))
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
