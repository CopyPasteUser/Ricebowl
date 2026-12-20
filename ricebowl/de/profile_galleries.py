"""Folders with the user's own profile pictures, like the wallpaper galleries.

Only the folder is remembered (``profile-picture-galleries.json``); a picture
added to it later appears by itself. :func:`scan` may touch a slow network
drive: call it from a worker thread.
"""
from __future__ import annotations

from pathlib import Path

from . import wallpaper_galleries
from .wallpaper_galleries import Gallery

FILE = "profile-picture-galleries.json"
MAX_SHOWN = 48  # pictures offered per folder on the account page

__all__ = ["FILE", "Gallery", "add", "folders", "remove", "scan"]


def folders() -> list[str]:
    return wallpaper_galleries.folders(FILE)


def add(folder: str | Path) -> list[str]:
    return wallpaper_galleries.add(folder, FILE)


def remove(folder: str) -> list[str]:
    return wallpaper_galleries.remove(folder, FILE)


def scan(folder: str) -> Gallery:
    found = wallpaper_galleries.scan(folder)
    return found._replace(pictures=found.pictures[:MAX_SHOWN],
                          more=found.more or len(found.pictures) > MAX_SHOWN)
