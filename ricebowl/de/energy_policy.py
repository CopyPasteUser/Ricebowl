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
import sys
import tempfile
from pathlib import Path

from . import preferences

# XP-like laptop defaults (owner decision O-12): on AC the screen turns off
# after 15 minutes and the computer never stands by; on battery after 5 and
# 15 minutes. ``screen_off_s``/``suspend_idle_s`` keep their schema-1 names and
# are the plugged-in values; ``battery_*`` apply when the session starts while
# running on battery (swayidle timers are fixed per login, nothing polls).
VERSION = 2
DEFAULTS = {"lock_s": 600, "screen_off_s": 900, "suspend_idle_s": 0,
            "battery_screen_off_s": 300, "battery_suspend_idle_s": 900,
            "lid": "suspend", "power_button": "ask"}
_SECONDS_KEYS = ("lock_s", "screen_off_s", "suspend_idle_s",
                 "battery_screen_off_s", "battery_suspend_idle_s")
# Schema 1 had no lock field (fixed 600 s), no battery split and the same
# 900/1800 s defaults on AC and battery.
_LEGACY_KEYS = {"screen_off_s", "suspend_idle_s", "lid", "power_button"}
_LEGACY_DEFAULTS = {"screen_off_s": 900, "suspend_idle_s": 1800}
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
    for key in _SECONDS_KEYS:
        value = result[key]
        if type(value) is not int or not 0 <= value <= _MAX_SECONDS or 0 < value < 30:
            raise EnergyError(f"{key} must be 0 (never) or 30..{_MAX_SECONDS} seconds")
    if result["lid"] not in LID_CHOICES:
        raise EnergyError("lid must be one of " + ", ".join(LID_CHOICES))
    if result["power_button"] not in POWER_BUTTON_CHOICES:
        raise EnergyError("power_button must be one of " + ", ".join(POWER_BUTTON_CHOICES))
    return result


def migrate(stored: object) -> dict:
    """Validate a stored file of any schema version and return a version-2 policy.

    A schema-1 file (no ``version``) keeps every value the owner changed and
    mirrors it to the battery set; fields still at the old 15/30 minute
    defaults move to the new defaults. The fixed 600 s lock becomes ``lock_s``.
    """
    if type(stored) is dict and "version" in stored:
        if stored["version"] != VERSION:
            raise EnergyError("Unsupported energy policy version")
        return validate({key: value for key, value in stored.items() if key != "version"})
    if type(stored) is not dict or not set(stored) <= _LEGACY_KEYS:
        raise EnergyError("Unexpected energy policy fields")
    legacy = validate({**DEFAULTS, **stored})  # type checks of the old fields
    result = dict(DEFAULTS)
    result["lid"], result["power_button"] = legacy["lid"], legacy["power_button"]
    for key, old_default in _LEGACY_DEFAULTS.items():
        if key in stored and stored[key] != old_default:
            result[key] = stored[key]
            result["battery_" + key] = stored[key]
    return validate(result)


UNREADABLE = ("The saved energy settings are damaged and were ignored. "
              "Save them again in the settings under Power.")


def _unusable(exc: Exception) -> tuple[dict, str]:
    print(f"RiceBowl: energy policy ignored: {exc}", file=sys.stderr)
    return dict(DEFAULTS), UNREADABLE


def load() -> tuple[dict, str | None]:
    """The saved policy, or the defaults plus a plain sentence when unusable."""
    try:
        raw = preferences._checked_file(preferences._directory() / _FILE)
    except (OSError, preferences.PreferenceError) as exc:
        return _unusable(exc)
    if raw is None:
        return dict(DEFAULTS), None
    try:
        return migrate(json.loads(raw)), None
    except (UnicodeError, ValueError, RecursionError) as exc:
        return _unusable(exc)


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
            json.dump({"version": VERSION, **merged}, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, directory / _FILE)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return merged


def on_battery(root: str | Path = "/sys/class/power_supply") -> bool:
    """True when a battery exists and no mains supply is online (read once)."""
    battery = mains = False
    try:
        supplies = sorted(Path(root).iterdir())
    except OSError:
        return False
    for supply in supplies:
        try:
            kind = (supply / "type").read_text(encoding="ascii").strip()
            if kind == "Battery":
                scope = supply / "scope"  # peripheral batteries (mice) say "Device"
                if not scope.exists() or scope.read_text(encoding="ascii").strip() != "Device":
                    battery = True
            elif (supply / "online").read_text(encoding="ascii").strip() == "1":
                mains = True
        except (OSError, UnicodeError):
            continue
    return battery and not mains


_WLR_RANDR_LOOP = ('for o in $("$1" | sed -n "s/^\\([^ ]\\+\\) .*/\\1/p"); '
                   'do "$1" --output "$o" "$2"; done')


def screen_power_command(state: str, *, wlopm: str | None,
                         wlr_randr: str | None = None) -> str | None:
    """Command turning every output ``--on``/``--off`` via ``wlopm``.

    ``wlr_randr`` is kept only for call-signature compatibility: disabling the
    sole output via ``wlr-randr --off`` removes all outputs from the layout and
    segfaults labwc 0.7.4. Return ``None`` when ``wlopm`` is unavailable.
    """
    _ = wlr_randr
    if wlopm:
        return shlex.join([wlopm, state, "*"])
    return None


def idle_arguments(policy: dict, *, wlopm: str | None, suspend_command: str,
                   lock_command: str | None = None,
                   battery: bool = False, wlr_randr: str | None = None,
                   restore_command: str | None = None) -> tuple[list[str], list[str]]:
    """Extra swayidle arguments and honest notices for the policy.

    ``battery`` selects the on-battery timeouts. With ``lock_command`` the
    idle lock timer (``lock_s``, 0 = never) is the first timer.

    Screen off needs ``wlopm`` (wlr output-power-management); without it the
    timeout is skipped and a notice is returned, never silently ignored.
    """
    args: list[str] = []
    notices: list[str] = []
    prefix = "battery_" if battery else ""
    screen_off, suspend_idle = policy[prefix + "screen_off_s"], policy[prefix + "suspend_idle_s"]
    if lock_command and policy["lock_s"]:
        args += ["timeout", str(policy["lock_s"]), lock_command]
    if screen_off:
        off = screen_power_command("--off", wlopm=wlopm, wlr_randr=None)
        if off:
            on = screen_power_command("--on", wlopm=wlopm, wlr_randr=None)
            if restore_command:
                # Re-applying the saved preset after wlr-randr --on / wlopm --on
                # prevents compositors from falling back to default scale/mode.
                on = shlex.join(["sh", "-c", f"{on}; {restore_command}"])
            args += ["timeout", str(screen_off), off, "resume", on]
        else:
            notices.append("Screen-off timeout is unavailable: wlopm is not installed.")
    if suspend_idle:
        args += ["timeout", str(suspend_idle), suspend_command]
    if restore_command:
        args += ["after-resume", restore_command]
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
