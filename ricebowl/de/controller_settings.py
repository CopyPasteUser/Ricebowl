"""Game controller as mouse and keyboard: the setting and the connected devices.

On by default. The choice is one owner-private ``controller.json``;
``riceplate-native --controller`` watches it and ends when it is switched off.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from . import preferences

_NAME = "controller.json"
_BTN_SOUTH = 0x130


class Controller(NamedTuple):
    name: str
    readable: bool  # this user may read its events


def load() -> bool:
    """Whether controllers move the desktop; missing or unreadable means yes."""
    try:
        raw = preferences._checked_file(preferences._directory() / _NAME)
        data = json.loads(raw) if raw else {}
    except (OSError, ValueError, preferences.PreferenceError):
        return True
    enabled = data.get("enabled", True) if isinstance(data, dict) else True
    return enabled if type(enabled) is bool else True


def save(enabled: bool) -> bool:
    if type(enabled) is not bool:
        raise ValueError("enabled must be a boolean")
    directory = preferences._directory()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o022):
        raise ValueError("Unsafe RiceBowl preference directory")
    fd, temporary = tempfile.mkstemp(prefix=".controller-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "enabled": enabled}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory / _NAME)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return enabled


def command(which: Callable[[str], str | None] = shutil.which) -> list[str] | None:
    native = which("riceplate-native")
    return [native, "--controller"] if native else None


def apply(enabled: bool) -> bool:
    """Save, and start the helper in a running session. It ends by itself when off.

    A second helper sees the first one's lock and exits at once.
    """
    save(enabled)
    argv = command()
    if enabled and argv and preferences.live_session_directory() is not None:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    return enabled


def connected(listing: str | None = None) -> list[Controller]:
    """Controllers the kernel knows now, from ``/proc/bus/input/devices``."""
    if listing is None:
        try:
            listing = Path("/proc/bus/input/devices").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
    found = []
    for block in listing.split("\n\n"):
        name = re.search(r'^N: Name="(.*)"$', block, re.MULTILINE)
        event = re.search(r"^H: Handlers=.*\b(event\d+)\b", block, re.MULTILINE)
        keys = re.search(r"^B: KEY=(.*)$", block, re.MULTILINE)
        axes = re.search(r"^B: ABS=(.*)$", block, re.MULTILINE)
        if not (name and event and keys and axes):
            continue
        if _has_bit(keys[1], _BTN_SOUTH) and _has_bit(axes[1], 0) and _has_bit(axes[1], 1):
            found.append(Controller(name[1].strip(),
                                    os.access(f"/dev/input/{event[1]}", os.R_OK)))
    return found


def _has_bit(words: str, bit: int) -> bool:
    """Is ``bit`` set in a kernel bitmap ("ffff 0 30", highest word first)?"""
    size = 64 if os.sysconf("SC_LONG_BIT") == 64 else 32
    parts = words.split()[::-1]
    try:
        return bit // size < len(parts) and bool(int(parts[bit // size], 16) >> bit % size & 1)
    except ValueError:
        return False
