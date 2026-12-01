"""Owner-private RiceSpice preferences for the opt-in labwc session.

Input settings are saved here and applied to the *running* session by
rewriting the session's private rc.xml and asking labwc to reload it
(``apply_live``); they are also compiled into the next login's rc.xml. No
setting here writes to XFCE, ~/.config/labwc, GSettings or system services.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Mapping


DEFAULTS = {
    "input_enabled": False,
    "accessibility_enabled": False,
    "screen_reader_enabled": False,
    "high_contrast": False,
    "pointer_speed": 0.0,
    "touchpad_speed": 0.0,
    "trackpoint_speed": 0.0,
    "disable_while_typing": True,
    "natural_scroll": False,
    "tap_to_click": True,
    "repeat_rate": 25,
    "repeat_delay": 600,
    "cursor_size": 24,
    "gtk_text_scale": 1.0,
}
_SPEEDS = (-1.0, -0.5, 0.0, 0.5, 1.0)
_RATES = (15, 25, 35, 50)
_DELAYS = (300, 450, 600, 800, 1000)
_CURSORS = (24, 32, 48, 64)
_TEXT_SCALES = (1.0, 1.25, 1.5)
_MAX_BYTES = 2048
_V3_KEYS = {"touchpad_speed", "trackpoint_speed", "disable_while_typing"}
_V2_KEYS = set(DEFAULTS) - _V3_KEYS
_LEGACY_KEYS = _V2_KEYS - {"screen_reader_enabled", "high_contrast"}


class PreferenceError(ValueError):
    """RiceSpice input/preferences file is invalid, stale or unsafe."""


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate keys throughout nested settings JSON."""
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise PreferenceError("Duplicate private RiceBowl settings JSON key")
        found[key] = value
    return found


def _directory() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    if base is None:
        base = str(Path.home() / ".config")
    if not Path(base).is_absolute():
        raise PreferenceError("XDG_CONFIG_HOME must be absolute")
    return Path(base) / "ricebowl"


def _validate(values: object) -> dict:
    if not isinstance(values, dict) or set(values) != set(DEFAULTS):
        raise PreferenceError("Unexpected RiceSpice preference fields")
    result = dict(values)
    if (type(result["input_enabled"]) is not bool
            or type(result["accessibility_enabled"]) is not bool
            or type(result["screen_reader_enabled"]) is not bool
            or type(result["high_contrast"]) is not bool
            or type(result["pointer_speed"]) not in (int, float)
            or result["pointer_speed"] not in _SPEEDS
            or type(result["touchpad_speed"]) not in (int, float)
            or result["touchpad_speed"] not in _SPEEDS
            or type(result["trackpoint_speed"]) not in (int, float)
            or result["trackpoint_speed"] not in _SPEEDS
            or type(result["disable_while_typing"]) is not bool
            or type(result["natural_scroll"]) is not bool
            or type(result["tap_to_click"]) is not bool
            or type(result["repeat_rate"]) is not int or result["repeat_rate"] not in _RATES
            or type(result["repeat_delay"]) is not int or result["repeat_delay"] not in _DELAYS
            or type(result["cursor_size"]) is not int or result["cursor_size"] not in _CURSORS
            or type(result["gtk_text_scale"]) not in (int, float)
            or result["gtk_text_scale"] not in _TEXT_SCALES):
        raise PreferenceError("Unsupported RiceSpice preference value")
    for key in ("pointer_speed", "touchpad_speed", "trackpoint_speed"):
        result[key] = float(result[key])
    result["gtk_text_scale"] = float(result["gtk_text_scale"])
    return result


def _checked_file(path: Path) -> bytes | None:
    parent = path.parent
    if parent.exists() or parent.is_symlink():
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o022):
            raise PreferenceError("Unsafe RiceBowl configuration directory")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise PreferenceError("Cannot read private RiceSpice preferences") from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > _MAX_BYTES):
            raise PreferenceError("Unsafe RiceSpice preference file")
        return stream.read(_MAX_BYTES + 1)


def load() -> dict:
    return _decode(_checked_file(_directory() / "ricespice.json"))


def load_optional() -> dict | None:
    raw = _checked_file(_directory() / "ricespice.json")
    return None if raw is None else _decode(raw)


def _decode(raw: bytes | None) -> dict:
    if raw is None:
        return dict(DEFAULTS)
    if len(raw) > _MAX_BYTES:
        raise PreferenceError("RiceSpice preferences exceed the size limit")
    try:
        obj = json.loads(raw, object_pairs_hook=_unique_json_object)
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise PreferenceError("Invalid RiceSpice preference JSON") from exc
    if (not isinstance(obj, dict) or type(obj.get("version")) is not int
            or obj["version"] not in (1, 2, 3)):
        raise PreferenceError("Unsupported RiceSpice preference version")
    data = {key: value for key, value in obj.items() if key != "version"}
    if obj["version"] == 1:
        if set(data) != _LEGACY_KEYS:
            raise PreferenceError("Invalid legacy RiceSpice preference fields")
        data.update(screen_reader_enabled=False, high_contrast=False)
    if obj["version"] in (1, 2):
        # Before separate devices existed one speed covered all of them.
        if set(data) != _V2_KEYS:
            raise PreferenceError("Invalid RiceSpice preference fields")
        speed = data["pointer_speed"]
        data.update(touchpad_speed=speed, trackpoint_speed=speed, disable_while_typing=True)
    return _validate(data)


def save(values: Mapping, *, expected: Mapping) -> dict:
    """Write only after checking the snapshot the UI actually displayed."""
    new = _validate(dict(values))
    old = _validate(dict(expected))
    directory = _directory()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        raise PreferenceError("RiceBowl settings directory must not be group-writable")
    lock_fd = os.open(directory / ".ricespice.lock", os.O_CREAT | os.O_RDWR |
                      os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(lock_fd, "rb") as lock:
        lock_info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(lock_info.st_mode) or lock_info.st_uid != os.getuid()
                or lock_info.st_mode & 0o077):
            raise PreferenceError("Unsafe RiceSpice preference lock")
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if load() != old:
            raise PreferenceError("Preferences changed elsewhere; refresh before applying")
        fd, name = tempfile.mkstemp(prefix=".ricespice-", dir=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(json.dumps({"version": 3, **new}, sort_keys=True).encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, directory / "ricespice.json")
            # The renamed name is not durable merely because its data was
            # fsynced. Never report a saved next-login setting until the
            # containing directory entry has also been persisted.
            directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            Path(name).unlink(missing_ok=True)
    return new


_DEVICES = Path("/proc/bus/input/devices")
_NAME_LINE = re.compile(r'N: Name="(.*)"\Z')
_STICK = re.compile(r"track\s?point|pointing\s?stick", re.I)
_PAD = re.compile(r"touch\s?pad|track\s?pad|clickpad", re.I)
_MAX_RC = 65_536
_BASE_RC = ".ricebowl-base-rc.xml"


def input_devices(source: Path = _DEVICES) -> dict[str, list[str]]:
    """Real TrackPoint and touchpad device names from the kernel, or empty lists.

    labwc selects touchpads by type but a TrackPoint only by its exact device
    name, so the name must come from the machine and is never invented.
    """
    found: dict[str, list[str]] = {"touchpads": [], "trackpoints": []}
    try:
        text = source.read_text(encoding="utf-8", errors="replace")[:262_144]
    except OSError:
        return found
    for line in text.splitlines():
        match = _NAME_LINE.match(line)
        if not match or not match[1] or len(match[1]) > 128:
            continue
        name = match[1]
        kind = ("trackpoints" if _STICK.search(name) else
                "touchpads" if _PAD.search(name) else None)
        if kind and name not in found[kind]:
            found[kind].append(name)
    return found


def render_input(source: str, values: Mapping, devices: Mapping | None = None) -> str:
    """Return rc.xml text with exactly our input section for ``values``.

    Idempotent: keyboard repeat and every ``<libinput>`` block is removed first,
    so applying twice (or after "restore inherited settings") never stacks
    duplicates, and unrelated keybinds and theme sections are untouched.
    """
    values = _validate(dict(values))
    if len(source) > _MAX_RC:
        raise PreferenceError("Private labwc rc.xml exceeds maximum size")
    try:
        root = ET.fromstring(source)
    except ET.ParseError as exc:
        raise PreferenceError("Private labwc rc.xml is not valid XML") from exc
    if root.tag != "labwc_config":
        raise PreferenceError("Unexpected labwc XML document")
    for keyboard in root.findall("keyboard"):
        for name in ("repeatRate", "repeatDelay"):
            for node in keyboard.findall(name):
                keyboard.remove(node)
    for node in root.findall("libinput"):
        root.remove(node)
    if values["input_enabled"]:
        keyboard = root.find("keyboard")
        if keyboard is None:
            keyboard = ET.SubElement(root, "keyboard")
        for key, name in (("repeat_rate", "repeatRate"), ("repeat_delay", "repeatDelay")):
            ET.SubElement(keyboard, name).text = str(values[key])
        libinput = ET.SubElement(root, "libinput")
        natural = "yes" if values["natural_scroll"] else "no"

        def device(category: str, speed: float, *extra: tuple[str, str]) -> None:
            node = ET.SubElement(libinput, "device", category=category)
            ET.SubElement(node, "pointerSpeed").text = str(speed)
            for tag, text in extra:
                ET.SubElement(node, tag).text = text
        device("default", values["pointer_speed"], ("naturalScroll", natural))
        device("touchpad", values["touchpad_speed"], ("naturalScroll", natural),
               ("tap", "yes" if values["tap_to_click"] else "no"),
               ("disableWhileTyping", "yes" if values["disable_while_typing"] else "no"))
        for name in (devices or {}).get("trackpoints", ()):
            device(name, values["trackpoint_speed"])
    ET.indent(root)
    return ("<?xml version='1.0' encoding='UTF-8'?>\n"
            + ET.tostring(root, encoding="unicode") + "\n")


def configure_labwc(path: Path, values: Mapping, devices: Mapping | None = None) -> None:
    """Modify only the copied, per-session compositor XML."""
    values = _validate(dict(values))
    if not values["input_enabled"]:
        return
    text = render_input(path.read_text(encoding="utf-8"), values,
                        input_devices() if devices is None else devices)
    _atomic_text(path, text)


def _atomic_text(path: Path, content: str) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".ricebowl-labwc-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def live_session_directory(env: Mapping[str, str] | None = None) -> Path | None:
    """The running session's private labwc config dir, or None outside one."""
    env = os.environ if env is None else env
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG", "")
    if not raw or not os.path.isabs(raw) or not env.get("LABWC_PID", "").isdigit():
        return None
    directory = Path(raw)
    try:
        info = directory.lstat()
        marker = (directory / ".ricebowl-managed").lstat()
        rc = (directory / "rc.xml").lstat()
    except OSError:
        return None
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077
            or not stat.S_ISREG(marker.st_mode) or not stat.S_ISREG(rc.st_mode)
            or rc.st_uid != os.geteuid()):
        return None
    return directory


def _reconfigure(env: Mapping[str, str]) -> None:
    binary = shutil.which("labwc")
    if binary is None:
        raise PreferenceError("labwc is not installed")
    try:
        subprocess.run([binary, "--reconfigure"], env=dict(env), check=True, timeout=4,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise PreferenceError("labwc did not accept the reload") from exc


def apply_live(values: Mapping, *, devices: Mapping | None = None,
               env: Mapping[str, str] | None = None, reconfigure=None) -> bool:
    """Apply input settings to the running session now.

    Rewrites the private rc.xml (and the pre-rice baseline, so a later live rice
    switch keeps them) then reloads labwc. Returns False when there is no
    RiceBowl session to apply to; raises ``PreferenceError`` (files restored)
    when labwc refuses the reload.
    """
    env = os.environ if env is None else env
    directory = live_session_directory(env)
    if directory is None:
        return False
    values = _validate(dict(values))
    names = input_devices() if devices is None else devices
    targets = [directory / "rc.xml"]
    base = directory / _BASE_RC
    if base.is_file() and not base.is_symlink():
        targets.append(base)
    old: dict[Path, str] = {}
    new: dict[Path, str] = {}
    for path in targets:
        try:
            old[path] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise PreferenceError("Cannot read the session compositor settings") from exc
        new[path] = render_input(old[path], values, names)
    changed = [path for path in targets if new[path] != old[path]]
    reload = reconfigure or _reconfigure
    try:
        for path in changed:
            _atomic_text(path, new[path])
        reload(env)
    except (OSError, PreferenceError) as exc:
        for path in changed:
            try:
                _atomic_text(path, old[path])
            except OSError:
                pass
        try:
            reload(env)
        except (OSError, PreferenceError):
            pass
        raise PreferenceError(str(exc) or "Could not apply the input settings") from exc
    return True


def apply_session_environment(env: dict[str, str], values: Mapping) -> None:
    values = _validate(dict(values))
    if values["accessibility_enabled"]:
        env["XCURSOR_SIZE"] = str(values["cursor_size"])
        env["GDK_DPI_SCALE"] = str(values["gtk_text_scale"])
        if values["high_contrast"]:
            env["GTK_THEME"] = "HighContrast"
