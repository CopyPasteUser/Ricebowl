"""Folders with the user's own desktop pictures, shared by every rice.

Only the folder is remembered (``wallpaper-galleries.json``); nothing is copied,
so a picture added to the folder later appears by itself. Scanning may touch a
slow or absent network drive: call :func:`scan` from a worker thread.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import NamedTuple

from . import preferences, wallpaper_prefs

_FILE = "wallpaper-galleries.json"
MAX_FOLDERS = 16
MAX_PICTURES = 500
_MAX_DEPTH = 3
_MAX_ENTRIES = 20_000


class Gallery(NamedTuple):
    folder: str
    reachable: bool
    pictures: list[str]
    more: bool  # the folder holds more than MAX_PICTURES


def folders(file: str = _FILE) -> list[str]:
    """Remembered folders in the order they were added; a broken file means none."""
    try:
        raw = preferences._checked_file(preferences._directory() / file)
        data = json.loads(raw, object_pairs_hook=preferences._unique_json_object) if raw else None
    except (OSError, ValueError, UnicodeError, RecursionError, preferences.PreferenceError):
        return []
    if type(data) is not dict or data.get("version") != 1 or type(data.get("folders")) is not list:
        return []
    found = [item for item in data["folders"] if type(item) is str and os.path.isabs(item)]
    return list(dict.fromkeys(found))[:MAX_FOLDERS]


def _write(items: list[str], file: str = _FILE) -> None:
    directory = preferences._directory()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{file}-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"version": 1, "folders": items}, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, directory / file)
    finally:
        Path(temporary).unlink(missing_ok=True)


def add(folder: str | Path, file: str = _FILE) -> list[str]:
    """Remember ``folder``; adding one twice changes nothing."""
    path = Path(folder)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("The gallery must be an existing folder")
    current = folders(file)
    if str(path) in current:
        return current
    if len(current) >= MAX_FOLDERS:
        raise ValueError("No more galleries can be added")
    _write([*current, str(path)], file)
    return [*current, str(path)]


def remove(folder: str, file: str = _FILE) -> list[str]:
    """Forget ``folder``. The pictures in it stay untouched."""
    left = [item for item in folders(file) if item != folder]
    _write(left, file)
    return left


def scan(folder: str) -> Gallery:
    """Pictures in ``folder`` and up to three levels below, hidden ones left out."""
    pictures: list[str] = []
    entries = 0
    pending = [(folder, 0)]
    reachable = True
    while pending and len(pictures) <= MAX_PICTURES and entries < _MAX_ENTRIES:
        current, depth = pending.pop(0)
        try:
            with os.scandir(current) as listing:
                found = sorted(listing, key=lambda item: item.name.casefold())
        except OSError:
            if current == folder:
                reachable = False
            continue
        entries += len(found)
        for entry in found:
            if entry.name.startswith("."):
                continue
            try:
                # Links to folders are not followed: they can lead in a circle.
                if entry.is_dir(follow_symlinks=False):
                    if depth + 1 < _MAX_DEPTH:
                        pending.append((entry.path, depth + 1))
                elif (os.path.splitext(entry.name)[1].lower() in wallpaper_prefs.MEDIA_EXTENSIONS
                        and entry.is_file()):
                    pictures.append(entry.path)
            except OSError:
                continue
    return Gallery(folder, reachable, pictures[:MAX_PICTURES], len(pictures) > MAX_PICTURES)
