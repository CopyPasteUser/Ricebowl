"""Night Shift (S9.2): warm screen colour on a schedule, sun times or on demand.

The preference lives in an owner-private file. Applying it starts the one
backend process that ``daily_tools`` already manages (wlsunset, gammastep or the
shell's own ``--night-light``, real wlr-gamma-control), only while it is on; when no
backend, no gamma support or no location is available the caller gets an
honest error, never a fake "on".
"""
from __future__ import annotations

import json
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Any

from . import daily_tools, preferences

MODES = ("off", "on", "custom", "sun")
_FILE = "meridian-night-shift.json"
_TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
DEFAULTS: dict[str, Any] = {"mode": "off", "temp_k": 3800, "from": "21:00", "to": "07:00",
                            "lat": None, "lon": None}
_KEYS = {"version", *DEFAULTS}


def _clean(value: object) -> dict[str, Any] | None:
    if type(value) is not dict or value.get("version") != 1 or set(value) - _KEYS:
        return None
    result = dict(DEFAULTS)
    result.update({key: value[key] for key in DEFAULTS if key in value})
    if result["mode"] not in MODES:
        return None
    temp = result["temp_k"]
    if type(temp) is not int or not daily_tools.NIGHT_SHIFT_MIN_K <= temp <= daily_tools.NIGHT_SHIFT_MAX_K:
        return None
    for key in ("from", "to"):
        if type(result[key]) is not str or not _TIME.fullmatch(result[key]):
            return None
    if result["from"] == result["to"] and result["mode"] == "custom":
        return None
    for key, limit in (("lat", 90.0), ("lon", 180.0)):
        item = result[key]
        if item is None:
            continue
        if type(item) not in (int, float) or isinstance(item, bool) or not -limit <= item <= limit:
            return None
        result[key] = float(item)
    if result["mode"] == "sun" and (result["lat"] is None or result["lon"] is None):
        return None
    return result


def load() -> dict[str, Any]:
    try:
        raw = preferences._checked_file(preferences._directory() / _FILE)
    except (OSError, preferences.PreferenceError):
        return dict(DEFAULTS)
    if raw is None or len(raw) > 1024:
        return dict(DEFAULTS)
    try:
        value = json.loads(raw)
    except (UnicodeError, ValueError):
        return dict(DEFAULTS)
    return _clean(value) or dict(DEFAULTS)


def save(changes: dict[str, Any]) -> dict[str, Any]:
    if type(changes) is not dict:
        raise ValueError("Night Shift takes a settings object")
    cleaned = _clean({"version": 1, **load(), **changes})
    if cleaned is None:
        raise ValueError("Night Shift needs a warmth from 2700 to 5500 K, times as HH:MM "
                         "(different from each other) and a location for sun times")
    directory = preferences._directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        raise ValueError("RiceBowl configuration directory is not private")
    fd, temporary = tempfile.mkstemp(prefix=".meridian-nightshift-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump({"version": 1, **cleaned}, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, directory / _FILE)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return cleaned


def schedule_for(settings: dict[str, Any]) -> dict[str, Any] | None:
    """The ``daily_tools`` schedule for a saved mode (``on`` has none)."""
    if settings["mode"] == "custom":
        return {"mode": "custom", "from": settings["from"], "to": settings["to"]}
    if settings["mode"] == "sun":
        return {"mode": "sun", "lat": settings["lat"], "lon": settings["lon"]}
    return None


def apply(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Make the running backend match ``settings`` (default: the saved ones).

    Raises ``RuntimeError`` with an honest message when it cannot.
    """
    chosen = settings or load()
    if chosen["mode"] == "off":
        return daily_tools.set_night_light(False)
    # "on" with no schedule keeps the manual behaviour: warm now, until switched off.
    return daily_tools.set_night_light(True, chosen["temp_k"], schedule_for(chosen))


def active() -> bool:
    return bool(daily_tools.night_light_status()["active"])


def restore_at_login() -> bool:
    """Start the saved schedule in a new session; never raises. ``True`` if started."""
    try:
        saved = load()
        if saved["mode"] == "off" or active():
            return False
        apply(saved)
        return True
    except Exception:  # noqa: BLE001 - login must never wait on or fail because of colour
        return False


def toggle() -> dict[str, Any]:
    """Control Center switch: stop it when running, otherwise start the saved schedule.

    With nothing saved (mode off) the switch means "warm now, until switched off".
    Raises ``RuntimeError`` with the honest reason when it cannot start.
    """
    if active():
        return daily_tools.set_night_light(False)
    saved = load()
    if saved["mode"] == "off":
        saved = {**saved, "mode": "on"}
    return apply(saved)
