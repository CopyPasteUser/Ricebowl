"""One-time hint balloon after the first XP Luna login (audit item 21).

A first-time user is told, through the same notification path the session
already uses (``notify-send`` into Mako), how to open Start and the Control
Panel and how to return to XFCE. Shown at most once: the owner-private flag
``$XDG_STATE_HOME/ricebowl/first-run-hint.json`` (mode 0600, next to the
setup-notice state) is written only after the notification was really handed
to the notification service. When ``notify-send`` is missing or no
notification service answers, the hint goes to stderr instead, the flag is
NOT written and the next login tries again; nothing is faked. Nested previews
and non-Luna rices never show it, and any error here is swallowed so a hint
can never affect a login.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from . import session_services, ui_catalog

FLAG_NAME = "first-run-hint.json"
FLAG_VERSION = 1
WAIT_SECONDS = 4.0

# (title, body) per language. Facts: bare Super opens Start (luna_hotkeys),
# the Control Panel is a Start menu entry, Log Off ends the session so the
# login screen offers the Xfce Session again (docs/laptop-trial-plan.md).
TEXT = {
    "en": ("Welcome to RiceBowl XP Luna",
           "Click Start in the taskbar, or press the Windows (Super) key, to open the Start "
           "menu. The Control Panel is in the Start menu.\n"
           "To go back to XFCE: Start > Log Off, then choose Xfce Session on the login screen."),
    "de": ("Willkommen bei RiceBowl XP Luna",
           "Klicken Sie in der Taskleiste auf Start oder drücken Sie die Windows-Taste (Super), "
           "um das Startmenü zu öffnen. Die Systemsteuerung finden Sie im Startmenü.\n"
           "Zurück zu XFCE: Start > Abmelden, dann am Anmeldebildschirm „Xfce Session“ wählen."),
}


def hint_text(environ: Mapping[str, str] | None = None) -> tuple[str, str]:
    return TEXT.get(ui_catalog.language(environ), TEXT["en"])


def is_luna(recipe: str | None) -> bool:
    """True when the login rice is an XP Luna recipe (same test as the Mako theme)."""
    try:
        from . import window_chrome
        from .recipes import load
        return bool(window_chrome.uses_luna_theme(load(recipe or "classic")))
    except Exception:
        return False


def _mark_shown(path: Path) -> bool:
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"version": FLAG_VERSION, "shown": True}, handle)
        os.replace(temporary, path)
    except OSError:
        Path(temporary).unlink(missing_ok=True)
        return False
    return True


def show_once(env: Mapping[str, str], which: Callable[[str], str | None],
              spawn: Callable[..., subprocess.Popen[bytes]], *, luna: bool) -> str:
    """Show the hint if due. Returns what happened (also used by tests):

    ``not-applicable`` (nested preview or not Luna), ``already-shown``,
    ``no-state`` (no private state directory), ``no-notify-send``, ``unavailable`` (notification service refused) or
    ``shown``. Never raises.
    """
    try:
        if (not luna or env.get("RICEBOWL_DE_NESTED") != "0"
                or env.get("RICEBOWL_DE_SHELL_CHILD") != "1"):
            return "not-applicable"
        path = session_services._state_file(create=True, name=FLAG_NAME)
        if path is None:
            # Without a place to remember it the hint would repeat every login.
            print("RiceBowl: first-run hint skipped: no private state directory",
                  file=sys.stderr)
            return "no-state"
        if os.path.lexists(path):
            return "already-shown"
        title, body = hint_text(env)
        notify = which("notify-send")
        if not notify:
            print(f"RiceBowl: first-run hint not shown (libnotify-bin / notify-send is "
                  f"missing): {body}", file=sys.stderr)
            return "no-notify-send"
        process = spawn([notify, "--app-name=RiceBowl", "--expire-time=20000", title, body],
                        env=dict(env), stdin=subprocess.DEVNULL)
        try:
            code = process.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            code = 0  # a slow service still received it; never nag twice
        if code != 0:
            print("RiceBowl: first-run hint not shown (no notification service answered); "
                  f"it will be tried again at the next login: {body}", file=sys.stderr)
            return "unavailable"
        _mark_shown(path)
        return "shown"
    except Exception as exc:  # a hint must never affect the session
        print(f"RiceBowl: first-run hint skipped: {exc}", file=sys.stderr)
        return "unavailable"
