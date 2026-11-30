"""Energy policy of the full native Luna session (screen off, idle suspend, lid, power key).

Pure data + argv builders; the session supervisor spawns the results. Nothing
here polls: swayidle owns the idle timers, logind owns lid/power-key events
(this module only asks for an inhibitor lock when the owner chose to override
them) and UPower pushes battery signals (see ``battery_watch``). The
preference file is owner-private (``~/.config/ricebowl/energy.json``); absent
or damaged means the defaults below. The power button never powers off
immediately: ``ask`` shows the Turn Off dialog, the other choices are
``suspend`` and ``nothing``.
"""
from __future__ import annotations

import json
import os
import shlex
import stat
import tempfile
from pathlib import Path

from . import preferences

DEFAULTS = {"screen_off_s": 900, "suspend_idle_s": 1800, "lid": "suspend",
            "power_button": "ask"}
LID_CHOICES = ("suspend", "nothing")
POWER_BUTTON_CHOICES = ("ask", "suspend", "nothing")
_MAX_SECONDS = 86_400
_FILE = "energy.json"


class EnergyError(ValueError):
    pass


def validate(values: object) -> dict:
    if type(values) is not dict or not set(values) <= set(DEFAULTS):
        raise EnergyError("Unexpected energy policy fields")
    result = {**DEFAULTS, **values}
    for key in ("screen_off_s", "suspend_idle_s"):
        value = result[key]
        if type(value) is not int or not 0 <= value <= _MAX_SECONDS or 0 < value < 30:
            raise EnergyError(f"{key} must be 0 (never) or 30..{_MAX_SECONDS} seconds")
    if result["lid"] not in LID_CHOICES:
        raise EnergyError("lid must be one of " + ", ".join(LID_CHOICES))
    if result["power_button"] not in POWER_BUTTON_CHOICES:
        raise EnergyError("power_button must be one of " + ", ".join(POWER_BUTTON_CHOICES))
    return result


def load() -> tuple[dict, str | None]:
    """The saved policy, or the defaults plus a one-line reason when unusable."""
    try:
        raw = preferences._checked_file(preferences._directory() / _FILE)
    except (OSError, preferences.PreferenceError) as exc:
        return dict(DEFAULTS), f"energy policy ignored: {exc}"
    if raw is None:
        return dict(DEFAULTS), None
    try:
        return validate(json.loads(raw)), None
    except (UnicodeError, ValueError, RecursionError) as exc:
        return dict(DEFAULTS), f"energy policy ignored: {exc}"


def save(changes: dict) -> dict:
    """Merge validated changes into the private file; never touches /etc."""
    current, _reason = load()
    merged = validate({**current, **changes})
    directory = preferences._directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        raise EnergyError("RiceBowl configuration directory is not private")
    fd, temporary = tempfile.mkstemp(prefix=".energy-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(merged, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, directory / _FILE)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return merged


def idle_arguments(policy: dict, *, wlopm: str | None,
                   suspend_command: str) -> tuple[list[str], list[str]]:
    """Extra swayidle arguments and honest notices for the policy.

    Screen off needs ``wlopm`` (wlr output-power-management); without it the
    timeout is skipped and a notice is returned, never silently ignored.
    """
    args: list[str] = []
    notices: list[str] = []
    if policy["screen_off_s"]:
        if wlopm:
            args += ["timeout", str(policy["screen_off_s"]), shlex.join([wlopm, "--off", "*"]),
                     "resume", shlex.join([wlopm, "--on", "*"])]
        else:
            notices.append("Screen-off timeout is unavailable: wlopm is not installed.")
    if policy["suspend_idle_s"]:
        args += ["timeout", str(policy["suspend_idle_s"]), suspend_command]
    return args, notices


def inhibitor_argv(policy: dict, *,
                   systemd_inhibit: str | None) -> tuple[list[str] | None, str | None]:
    """A logind block inhibitor so the session, not logind, handles the keys.

    The power key is always taken (a bare press must never power off at
    once). The lid is taken only when the owner chose "nothing".
    """
    if not systemd_inhibit:
        return None, ("Power button and lid are handled by the system defaults: "
                      "systemd-inhibit is not installed.")
    what = ["handle-power-key"] + (["handle-lid-switch"] if policy["lid"] == "nothing" else [])
    return [systemd_inhibit, "--what=" + ":".join(what), "--who=RiceBowl",
            "--why=RiceBowl session handles the power button and lid",
            "--mode=block", "sleep", "infinity"], None


def power_key_command(policy: dict) -> str | None:
    """Fixed command bound to XF86PowerOff (None = deliberately ignored)."""
    return {"ask": "riceplate-native --desktop-command turn-off",
            "suspend": "ricebowl de power --action suspend",
            "nothing": None}[policy["power_button"]]
