"""P1-8: opt-in auto-rotate preference and honest touch/OSK availability.

Auto-rotate is OFF by default (decision O-9). The preference is one owner-private
``touch.json``; RicePlate watches it and starts or stops its event-driven
``monitor-sensor`` worker. Nothing here rotates a screen or polls a sensor.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

_NAME = "touch.json"
_MAX_BYTES = 256
# First installed wins; all are real on-screen keyboards for Wayland.
OSK_CANDIDATES = ("wvkbd-mobintl", "wvkbd-deskintl", "squeekboard", "onboard")


class TouchSettingsError(ValueError):
    """The preference file is unsafe, invalid or cannot be written."""


def _directory() -> Path:
    root = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    if not root.is_absolute():
        raise TouchSettingsError("XDG_CONFIG_HOME must be absolute")
    return root / "ricebowl"


def load() -> bool:
    """Whether auto-rotate is enabled; a missing file means off."""
    try:
        fd = os.open(_directory() / _NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise TouchSettingsError("Cannot open touch preferences") from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or info.st_size > _MAX_BYTES):
            raise TouchSettingsError("Unsafe touch preferences file")
        raw = stream.read(_MAX_BYTES + 1)
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise TouchSettingsError("Invalid touch preferences") from exc
    if (not isinstance(data, dict) or set(data) != {"version", "auto_rotate"}
            or data["version"] != 1 or type(data["auto_rotate"]) is not bool):
        raise TouchSettingsError("Invalid touch preferences")
    return data["auto_rotate"]


def save(auto_rotate: bool) -> bool:
    if type(auto_rotate) is not bool:
        raise TouchSettingsError("auto_rotate must be a boolean")
    directory = _directory()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o022):
        raise TouchSettingsError("Unsafe touch preference directory")
    fd, name = tempfile.mkstemp(prefix=".touch-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json.dumps({"version": 1, "auto_rotate": auto_rotate},
                                    sort_keys=True).encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, directory / _NAME)
    finally:
        Path(name).unlink(missing_ok=True)
    return auto_rotate


def _has_accelerometer() -> bool | None:
    """True/False from iio-sensor-proxy over D-Bus; None when it cannot be asked."""
    busctl = shutil.which("busctl")
    if busctl is None:
        return None
    try:
        done = subprocess.run(
            [busctl, "--system", "get-property", "net.hadess.SensorProxy",
             "/net/hadess/SensorProxy", "net.hadess.SensorProxy", "HasAccelerometer"],
            capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.split() == ["b", "true"]


def rotation_status() -> dict:
    """``{"available": bool, "reason": str}``; the reason is a catalog string."""
    if shutil.which("monitor-sensor") is None:
        return {"available": False,
                "reason": "Auto-rotate needs iio-sensor-proxy (monitor-sensor), "
                          "which is not installed"}
    if shutil.which("wlr-randr") is None:
        return {"available": False, "reason": "Auto-rotate needs wlr-randr, which "
                                               "is not installed"}
    sensor = _has_accelerometer()
    if sensor is None:
        return {"available": False,
                "reason": "The iio-sensor-proxy service does not answer"}
    if not sensor:
        return {"available": False, "reason": "No accelerometer was found"}
    return {"available": True, "reason": ""}


def osk_command() -> list[str] | None:
    for name in OSK_CANDIDATES:
        path = shutil.which(name)
        if path:
            return [path]
    return None


def launch_osk() -> str:
    """Start the first installed on-screen keyboard; returns its name."""
    command = osk_command()
    if command is None:
        raise TouchSettingsError("No on-screen keyboard is installed")
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        raise TouchSettingsError("The on-screen keyboard could not be started") from exc
    return Path(command[0]).name
