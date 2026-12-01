"""My Computer as a drive view (P1-6): GVfs ``computer:///`` when it exists.

GVfs owns the drive list (disks, USB sticks, mounts). When its ``computer``
backend is installed, ``gio open computer:///`` shows it in the user's default
file manager. When it is not, the root folder opens instead and a balloon says
the drive view is unavailable; nothing is faked.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable


def has_computer_backend(gio: str, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> bool:
    """Whether GIO can list ``computer:///`` right now (one short probe per click)."""
    try:
        return run([gio, "list", "computer:///"], stdin=subprocess.DEVNULL, capture_output=True,
                   timeout=10, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def open_computer(which: Callable[[str], str | None] = shutil.which,
                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
                  popen: Callable[..., subprocess.Popen] = subprocess.Popen,
                  notify: Callable[[str, str], object] | None = None) -> int:
    gio = which("gio")
    if not gio:
        print("RiceBowl: My Computer needs gio (libglib2.0-bin)", file=sys.stderr)
        if notify:
            notify("Arbeitsplatz", "Die Laufwerksansicht benötigt gio (libglib2.0-bin).")
        return 3
    if has_computer_backend(gio, run):
        popen([gio, "open", "computer:///"], stdin=subprocess.DEVNULL, start_new_session=True)
        return 0
    popen([gio, "open", "/"], stdin=subprocess.DEVNULL, start_new_session=True)
    message = ("Die Laufwerksansicht ist nicht verfügbar (GVfs-Dienst computer:// fehlt, "
               "Paket gvfs). Das Dateisystem wurde geöffnet.")
    print(f"RiceBowl: {message}", file=sys.stderr)
    if notify:
        notify("Arbeitsplatz", message)
    return 0
