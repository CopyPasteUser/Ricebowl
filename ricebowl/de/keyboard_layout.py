"""Per-session keyboard layout for the opt-in labwc session.

labwc 0.7.x reads its XKB layout from ``XKB_DEFAULT_*`` and falls back to US.
A display-manager Wayland session does not source ``/etc/default/keyboard``, so
the session reads the system setting (read-only) and exports it to its own
compositor environment only. Nothing outside the session is written; leaving
the session reverts it. An already exported ``XKB_DEFAULT_LAYOUT`` wins.
"""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from collections.abc import Mapping, MutableMapping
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
    merged_opts = _merged_xkb_options(found.get("XKB_DEFAULT_OPTIONS", ""))
    if merged_opts:
        found["XKB_DEFAULT_OPTIONS"] = merged_opts
    env.update(found)
    return found


# --- P1-5: session-only layout switching ------------------------------------
# The layout can be switched at runtime without touching the system (XFCE,
# /etc/default/keyboard, localectl). labwc 0.7.1 re-reads the ``environment``
# file of its config dir on ``--reconfigure`` and rebuilds every keyboard keymap
# from XKB_DEFAULT_*. Both files live in the private, disposable session config
# dir, so leaving the session reverts everything (decision O-4). The system-wide
# ``localectl`` change stays a separate, explicit Control Panel action
# (``daily_settings.set_keyboard_layout``).
STATE_NAME = "keyboard-layout.json"
ENVIRONMENT_NAME = "environment"
_CODE = re.compile(r"[a-z]{2,3}\Z")
_MAX_RING = 8
_MAX_BYTES = 1024
_EXTRA = ("XKB_DEFAULT_MODEL", "XKB_DEFAULT_OPTIONS")
FALLBACK_LAYOUT = "us"
MODIFIERS_FILE = "meridian-keyboard-modifiers.json"
ALLOWED_MODIFIER_OPTIONS = (
    "ctrl:swap_lwin_lctl",
    "caps:ctrl_modifier",
    "caps:escape",
    "caps:none",
)


def load_modifier_options() -> list[str]:
    """Return allowlisted session XKB modifier options from owner-private config."""
    from . import preferences
    try:
        raw = preferences._checked_file(preferences._directory() / MODIFIERS_FILE)
    except (OSError, preferences.PreferenceError):
        return []
    if not raw or len(raw) > 1024:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        return []
    if type(data) is not dict or data.get("version") != 1:
        return []
    opts = data.get("options")
    if type(opts) is not list:
        return []
    return [o for o in opts if type(o) is str and o in ALLOWED_MODIFIER_OPTIONS]


def save_modifier_options(options: list[str]) -> list[str]:
    """Validate and atomically store allowlisted XKB modifier options."""
    from . import preferences
    cleaned = [o for o in dict.fromkeys(options) if o in ALLOWED_MODIFIER_OPTIONS]
    directory = preferences._directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    preferences._atomic_text(
        directory / MODIFIERS_FILE,
        json.dumps({"version": 1, "options": cleaned}, sort_keys=True) + "\n",
    )
    return cleaned


def _merged_xkb_options(base_value: str) -> str:
    parts = [p.strip() for p in base_value.split(",") if p.strip()]
    for opt in load_modifier_options():
        if opt not in parts:
            parts.append(opt)
    return ",".join(parts)


class LayoutError(ValueError):
    """The session layout cannot be read or changed; the message says why."""


def _directory(env: Mapping[str, str]) -> Path:
    from . import preferences
    directory = preferences.live_session_directory(env)
    if directory is None:
        raise LayoutError("Not inside a running RiceBowl session")
    return directory


def _write(path: Path, text: str) -> None:
    from .preferences import _atomic_text
    _atomic_text(path, text)


def _valid_state(data: object) -> dict | None:
    if (not isinstance(data, dict) or set(data) != {"version", "active", "layouts", "base"}
            or data["version"] != 1 or not isinstance(data["active"], str)
            or not isinstance(data["layouts"], list) or not isinstance(data["base"], dict)
            or set(data["base"]) != {"layout", "variant"}):
        return None
    layouts, base = data["layouts"], data["base"]
    if (not 1 <= len(layouts) <= _MAX_RING or len(set(map(str, layouts))) != len(layouts)
            or any(type(c) is not str or not _CODE.fullmatch(c) for c in layouts)
            or data["active"] not in layouts or type(base["layout"]) is not str
            or not _CODE.fullmatch(base["layout"]) or type(base["variant"]) is not str
            or not _SAFE.fullmatch(base["variant"])):
        return None
    return {"version": 1, "active": data["active"], "layouts": list(layouts),
            "base": {"layout": base["layout"], "variant": base["variant"]}}


def load_state(directory: Path) -> dict | None:
    """The session's layout state, or None when absent or not ours."""
    path = directory / STATE_NAME
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_size > _MAX_BYTES):
            return None
        return _valid_state(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def _save_state(directory: Path, state: dict) -> None:
    _write(directory / STATE_NAME, json.dumps(state, sort_keys=True) + "\n")


def init_state(directory: Path, env: Mapping[str, str]) -> dict | None:
    """Record the layout this session starts with so the taskbar can show it.

    Nothing is recorded (and no indicator is shown) when the session has no
    plain layout code to start from, e.g. a system layout list such as ``de,us``.
    """
    first = env.get("XKB_DEFAULT_LAYOUT", "")
    if not _CODE.fullmatch(first):
        return None
    variant = env.get("XKB_DEFAULT_VARIANT", "")
    if not _SAFE.fullmatch(variant) or "," in variant:
        variant = ""
    ring = [first] + ([FALLBACK_LAYOUT] if first != FALLBACK_LAYOUT else [])
    state = {"version": 1, "active": first, "layouts": ring,
             "base": {"layout": first, "variant": variant}}
    _save_state(directory, state)
    return state


def status(env: Mapping[str, str] | None = None) -> dict:
    """Real session state; ``available`` is False with a ``reason`` otherwise."""
    env = os.environ if env is None else env
    try:
        directory = _directory(env)
    except LayoutError as error:
        return {"available": False, "reason": str(error), "active": "", "layouts": []}
    state = load_state(directory)
    if state is None:
        return {"available": False, "active": "", "layouts": [],
                "reason": "This session has no switchable keyboard layout"}
    return {"available": True, "reason": "", "active": state["active"],
            "layouts": state["layouts"], "base": state["base"]["layout"]}


def environment_text(state: dict, env: Mapping[str, str]) -> str:
    """The private labwc ``environment`` file for ``state['active']``."""
    base = state["base"]
    variant = base["variant"] if state["active"] == base["layout"] else ""
    # labwc 0.7.1 skips an empty value, which would leave the previous layout's
    # variant exported (``us(nodeadkeys)`` does not exist and fails to compile).
    # A lone comma is "no variant" to libxkbcommon for any single layout.
    variant = variant or ","
    lines = [f"XKB_DEFAULT_LAYOUT={state['active']}", f"XKB_DEFAULT_VARIANT={variant}"]
    for name in _EXTRA:
        value = env.get(name, "")
        if name == "XKB_DEFAULT_OPTIONS":
            value = _merged_xkb_options(value)
        if value and _SAFE.fullmatch(value):
            lines.append(f"{name}={value}")
    return "\n".join(lines) + "\n"


def switch(code: str, *, env: Mapping[str, str] | None = None, reconfigure=None,
           available=None) -> dict:
    """Make ``code`` the layout of this session only and tell labwc to reload.

    ``available`` (layout codes the system offers) is checked when given. Both
    private files are restored if labwc refuses the reload.
    """
    env = os.environ if env is None else env
    if type(code) is not str or not _CODE.fullmatch(code):
        raise LayoutError("Choose a layout code such as de or us")
    if available is not None and code not in available:
        raise LayoutError("That keyboard layout is not offered by this system")
    directory = _directory(env)
    state = load_state(directory)
    if state is None:
        raise LayoutError("This session has no switchable keyboard layout")
    ring = state["layouts"] if code in state["layouts"] else [*state["layouts"], code]
    keep = {code, state["active"], state["base"]["layout"]}
    while len(ring) > _MAX_RING:
        ring.remove(next(c for c in ring if c not in keep))
    new = {**state, "active": code, "layouts": ring}
    target = directory / ENVIRONMENT_NAME
    try:
        old_env = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        old_env = None
    except (OSError, UnicodeDecodeError) as exc:
        raise LayoutError("Cannot read the session keyboard settings") from exc
    if reconfigure is None:
        from . import preferences
        reconfigure = preferences._reconfigure
    try:
        from .rice_cursors import cursor_lines
        # The live rice switch keeps its cursor theme in the same file.
        _write(target, "".join(f"{line}\n" for line in
                               [*environment_text(new, env).splitlines(), *cursor_lines(old_env)]))
        _save_state(directory, new)
        reconfigure(env)
    except (OSError, ValueError) as exc:
        try:
            if old_env is None:
                target.unlink(missing_ok=True)
            else:
                _write(target, old_env)
            _save_state(directory, state)
            reconfigure(env)
        except (OSError, ValueError):
            pass
        raise LayoutError(str(exc) or "Could not apply the keyboard layout") from exc
    return status(env)


def cycle(*, env: Mapping[str, str] | None = None, reconfigure=None) -> dict:
    """Next layout of the session ring (the switch-key action)."""
    env = os.environ if env is None else env
    state = load_state(_directory(env))
    if state is None:
        raise LayoutError("This session has no switchable keyboard layout")
    ring = state["layouts"]
    return switch(ring[(ring.index(state["active"]) + 1) % len(ring)], env=env,
                  reconfigure=reconfigure)
