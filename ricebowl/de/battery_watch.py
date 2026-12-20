"""Event-driven low-battery warning from UPower (no polling).

Subscribes to PropertiesChanged of the UPower display device with
``gdbus monitor`` and posts one notification per escalation of UPower's own
``WarningLevel`` (3 low, 4 critical, 5 action). A warning is re-armed once the
level returns to none. Without gdbus/notify-send the watcher says so once on
stderr and exits instead of faking battery state.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable

from . import child_lifetime, session_text

DEVICE = "/org/freedesktop/UPower/devices/DisplayDevice"
_LEVEL = re.compile(r"'WarningLevel':\s*<uint32\s+(\d+)>")
_MESSAGES = {
    3: ("normal", "Battery low", "Save your work and plug in the charger."),
    4: ("critical", "Battery critically low",
        "Plug in the charger now; the computer may shut down soon."),
    5: ("critical", "Battery almost empty", "The computer is about to stop; save your work."),
}


def levels(lines: Iterable[str]) -> Iterable[int]:
    for line in lines:
        for match in _LEVEL.finditer(line):
            yield int(match.group(1))


def notifications(lines: Iterable[str]) -> Iterable[tuple[str, str, str]]:
    """Yield (urgency, title, body) once per escalation; re-armed at level <= 1."""
    highest = 0
    for level in levels(lines):
        if level <= 1:
            highest = 0
        elif level > highest and level in _MESSAGES:
            highest = level
            yield _MESSAGES[level]


def run(which: Callable[[str], str | None] = shutil.which,
        popen: Callable[..., subprocess.Popen] = subprocess.Popen,
        notify: Callable[[list[str]], object] | None = None) -> int:
    gdbus, send = which("gdbus"), which("notify-send")
    if not gdbus or not send:
        print("RiceBowl: low-battery warning unavailable: install "
              + ("libglib2.0-bin (gdbus)" if not gdbus else "libnotify-bin (notify-send)"),
              file=sys.stderr)
        return 3
    if notify is None:
        def notify(argv: list[str]) -> object:
            return subprocess.run(argv, stdin=subprocess.DEVNULL, timeout=10, check=False)
    process = popen([gdbus, "monitor", "--system", "--dest", "org.freedesktop.UPower",
                     "--object-path", DEVICE], stdout=subprocess.PIPE, text=True,
                    stdin=subprocess.DEVNULL, preexec_fn=child_lifetime.die_with_parent())
    try:
        for urgency, title, body in notifications(process.stdout):
            notify([send, "--app-name=RiceBowl", f"--urgency={urgency}",
                    "--icon=battery-caution",
                    session_text.tr(title), session_text.tr(body)])
    finally:
        process.terminate()
    print("RiceBowl: UPower monitor ended; low-battery warning stopped", file=sys.stderr)
    return 1
