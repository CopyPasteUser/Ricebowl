"""Share nearby (S9.5): hand files to LocalSend, an existing open tool and protocol.

RiceBowl does not implement a network protocol and never installs anything. When
LocalSend is missing the caller gets an honest "not installed" state with an install
hint. The receiving device always shows its own accept prompt (unless its owner has
turned on LocalSend's quick-save on that device).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Sequence

FLATPAK_ID = "org.localsend.localsend_app"
NATIVE = ("localsend_app", "localsend")
MAX_FILES = 64
INSTALL_HINT = ("Install LocalSend (https://localsend.org) to share with nearby devices, for "
                "example with: flatpak install flathub org.localsend.localsend_app")


def status(*, which=shutil.which, run=subprocess.run) -> dict:
    """``{"available", "launcher", "flatpak", "reason", "hint"}``; never raises."""
    for name in NATIVE:
        found = which(name)
        if found:
            return {"available": True, "launcher": [found], "flatpak": False,
                    "reason": "", "hint": ""}
    flatpak = which("flatpak")
    if flatpak:
        try:
            if run([flatpak, "info", FLATPAK_ID], capture_output=True, timeout=10).returncode == 0:
                return {"available": True, "launcher": [flatpak, "run", FLATPAK_ID],
                        "flatpak": True, "reason": "", "hint": ""}
        except (OSError, subprocess.SubprocessError):
            pass
    return {"available": False, "launcher": None, "flatpak": False,
            "reason": "LocalSend is not installed.", "hint": INSTALL_HINT}


def _checked_files(paths: Sequence[str | os.PathLike]) -> list[str]:
    if len(paths) > MAX_FILES:
        raise ValueError("Too many files to share at once")
    checked = []
    for item in paths:
        path = Path(item)
        if not path.is_absolute() or not path.is_file() or path.is_symlink():
            raise ValueError("Only existing regular files can be shared")
        checked.append(str(path))
    return checked


def open_app(paths: Sequence[str | os.PathLike] = (), *, popen=subprocess.Popen,
             state: dict | None = None) -> str:
    """Start LocalSend, with ``paths`` on its command line when it is a native install.

    Returns ``"opened-with-files"`` or ``"opened"`` (no files given, or Flatpak, which
    cannot see arbitrary paths: add them in the app). Raises ``RuntimeError`` with the
    honest reason when LocalSend is not available.
    """
    chosen = state or status()
    if not chosen["available"]:
        raise RuntimeError(chosen["reason"])
    files = _checked_files(paths)
    argv = list(chosen["launcher"])
    with_files = bool(files) and not chosen["flatpak"]
    if with_files:
        argv += files
    try:
        popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        raise RuntimeError("LocalSend could not be started.") from exc
    return "opened-with-files" if with_files else "opened"
