"""Game mode: full power and no notifications while playing, then back again.

Nothing runs in the background. Switching on remembers the present power
profile and Do Not Disturb; switching off restores each of them only if it
still has the value that game mode gave it.
"""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path

from . import notifications, preferences
from . import settings_backend as backend

_NAME = "game-mode.json"
_FAST = "performance"


class GameModeError(RuntimeError):
    """Nothing could be switched; the message is shown to the owner."""


def _load() -> dict | None:
    """What game mode changed ({} = nothing), or None while it is off."""
    try:
        raw = preferences._checked_file(preferences._directory() / _NAME)
        data = json.loads(raw) if raw else None
    except (OSError, ValueError, preferences.PreferenceError):
        return None
    return data if isinstance(data, dict) else None


def active() -> bool:
    return _load() is not None


def _save(data: dict) -> None:
    directory = preferences._directory()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".game-mode-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        os.replace(temporary, directory / _NAME)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _start() -> list[str]:
    changed: dict = {}
    problems, working = [], 0
    try:
        power = backend.power_snapshot()
        if _FAST not in power["supported"]:
            problems.append("This computer has no performance profile.")
        else:
            if power["current"] != _FAST:
                backend.set_power_profile(_FAST, expected=power["current"])
                changed["profile"] = power["current"]
            working += 1
    except backend.SettingsError as exc:
        problems.append(str(exc))
    try:
        if not notifications.dnd_status()["do_not_disturb"]:
            notifications.set_dnd(True, expected=False)
            changed["dnd"] = True
        working += 1
    except notifications.NotificationBridgeError as exc:
        problems.append(str(exc))
    if not working:
        raise GameModeError(problems[0])
    _save(changed)
    return problems


def _stop(changed: dict) -> list[str]:
    problems = []
    before = changed.get("profile")
    if isinstance(before, str):
        try:
            if backend.power_snapshot()["current"] == _FAST:
                backend.set_power_profile(before, expected=_FAST)
        except backend.SettingsError as exc:
            problems.append(str(exc))
    if changed.get("dnd") is True:
        try:
            if notifications.dnd_status()["do_not_disturb"]:
                notifications.set_dnd(False, expected=True)
        except notifications.NotificationBridgeError as exc:
            problems.append(str(exc))
    (preferences._directory() / _NAME).unlink(missing_ok=True)
    return problems


def switch(enabled: bool) -> list[str]:
    """Turn game mode on or off; returns what could not be switched."""
    changed = _load()
    if enabled == (changed is not None):
        return []
    return _start() if enabled else _stop(changed)


def end_leftover() -> None:
    """At login: the power profile outlives a restart, so a forgotten game mode ends here."""
    if active():
        with contextlib.suppress(Exception):  # never in the way of a login
            switch(False)
