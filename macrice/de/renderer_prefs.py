"""Graphics & Memory renderer preferences shared across all RiceBowl Wayland rices.

Stored in owner-private ``~/.config/ricebowl/renderer.json`` (version 1, 0600,
atomic rename). Default mode is ``auto`` (hardware GPU ``gles2`` with automatic
Nvidia detection; ``low-ram`` forces ``WLR_RENDERER=pixman`` to save ~40-60 MB
RAM at the cost of CPU-composited animations).
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path
from typing import Any, Mapping

from . import preferences

VERSION = 1
MODES = ("auto", "gpu", "low-ram")
DEFAULT_MODE = "auto"
_FILE = "renderer.json"


def detect_nvidia(
    sys_root: Path = Path("/sys"),
    dev_root: Path = Path("/dev"),
) -> bool:
    """True when the Nvidia kernel module or device node is present."""
    try:
        if (sys_root / "module" / "nvidia").exists():
            return True
    except OSError:
        pass
    try:
        if (dev_root / "nvidiactl").exists():
            return True
    except OSError:
        pass
    return False


def load() -> dict[str, Any]:
    """Read owner-private renderer preferences, falling back to ``auto``."""
    try:
        raw = preferences._checked_file(preferences._directory() / _FILE)
    except (OSError, preferences.PreferenceError):
        return {"version": VERSION, "mode": DEFAULT_MODE}
    if raw is None:
        return {"version": VERSION, "mode": DEFAULT_MODE}
    try:
        data = json.loads(raw)
    except (UnicodeError, ValueError):
        return {"version": VERSION, "mode": DEFAULT_MODE}
    if not isinstance(data, dict) or data.get("version") != VERSION:
        return {"version": VERSION, "mode": DEFAULT_MODE}
    mode = data.get("mode", DEFAULT_MODE)
    if mode not in MODES:
        mode = DEFAULT_MODE
    return {"version": VERSION, "mode": mode}


def save(mode: str) -> dict[str, Any]:
    """Validate and atomically write ``renderer.json`` (0600)."""
    if mode not in MODES:
        raise ValueError(f"Unsupported renderer mode: {mode!r}")
    directory = preferences._directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o022
    ):
        raise preferences.PreferenceError("RiceBowl configuration directory is not private")
    payload = {"version": VERSION, "mode": mode}
    fd, temporary = tempfile.mkstemp(prefix=".renderer-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(payload, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, directory / _FILE)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return payload


def resolve_env(
    env: Mapping[str, str],
    *,
    prefs: Mapping[str, Any] | None = None,
    nvidia: bool | None = None,
    labwc_version: tuple[int, int] | None = None,
) -> dict[str, str]:
    """Return a copy of ``env`` with ``WLR_RENDERER`` and Nvidia vars resolved."""
    out = dict(env)
    explicit = out.get("RICEBOWL_LABWC_RENDERER", "").strip()
    if explicit and explicit != "auto":
        out["WLR_RENDERER"] = explicit
        return out

    mode = (prefs if prefs is not None else load()).get("mode", DEFAULT_MODE)
    if mode == "low-ram":
        out["WLR_RENDERER"] = "pixman"
        return out

    is_nvidia = detect_nvidia() if nvidia is None else nvidia
    if is_nvidia:
        out["WLR_RENDERER"] = "gles2"
        out.setdefault("GBM_BACKEND", "nvidia-drm")
        out.setdefault("__GLX_VENDOR_LIBRARY_NAME", "nvidia")
        if labwc_version is None or labwc_version < (0, 8):
            out.setdefault("WLR_NO_HARDWARE_CURSORS", "1")
    else:
        out.pop("WLR_RENDERER", None)
    return out
