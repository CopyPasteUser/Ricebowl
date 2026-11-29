"""Full-session Wayland screen lock with best-effort RiceClip memory cleanup.

Only an already-running opt-in watcher is contacted. No history is copied,
read, persisted, logged, or exposed to the locker.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping

from . import clip


class ScreenLockError(RuntimeError):
    """The compositor was not successfully locked."""


# XP Luna lock (LX7): the welcome-screen blue with a white ring, XP orange
# key highlights, green "verifying" and red "wrong" states. A fixed reviewed
# table, never recipe/user-provided strings. Every other rice keeps
# swaylock's defaults (and the user's own ~/.config/swaylock/config).
LUNA_SWAYLOCK_OPTIONS = (
    ("--color", "5a7edc"),
    ("--inside-color", "2b55c0"), ("--ring-color", "ffffff"),
    ("--line-color", "1c3f94"), ("--separator-color", "00000000"),
    ("--key-hl-color", "f7a933"), ("--bs-hl-color", "c4402b"),
    ("--text-color", "ffffff"),
    ("--inside-clear-color", "2b55c0"), ("--ring-clear-color", "ffffff"),
    ("--line-clear-color", "1c3f94"), ("--text-clear-color", "ffffff"),
    ("--inside-ver-color", "2f7d22"), ("--ring-ver-color", "ffffff"),
    ("--line-ver-color", "1c3f94"), ("--text-ver-color", "ffffff"),
    ("--inside-wrong-color", "c4402b"), ("--ring-wrong-color", "ffffff"),
    ("--line-wrong-color", "1c3f94"), ("--text-wrong-color", "ffffff"),
    ("--font", "Tahoma"),
)


def swaylock_argv(locker: str, environment: Mapping[str, str] | None = None) -> list[str]:
    """The one swaylock command line for every RiceBowl lock path.

    ``-f`` returns only once the compositor confirmed the lock. Luna colours
    are added only while the session's private labwc config shows Luna
    (``window_chrome.session_shows_luna``); detection can never fail a lock.
    """
    from . import window_chrome

    env = os.environ if environment is None else environment
    argv = [locker, "-f"]
    try:
        luna = window_chrome.session_shows_luna(env)
    except Exception:  # noqa: BLE001 - styling must never block locking
        luna = False
    if luna:
        argv.append("--indicator-idle-visible")
        for option, value in LUNA_SWAYLOCK_OPTIONS:
            argv.extend((option, value))
    return argv


def lock_screen(
    *,
    environment: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    clear: Callable[[str], dict[str, object]] = clip.request,
) -> dict[str, object]:
    """Lock the active full RiceBowl session before clearing volatile history.

    swaylock -f returns once the compositor reports the screen locked, and
    swayidle -w waits for our command before allowing suspend. Failed
    cleanup NEVER prevents the user from getting a locked screen.
    """
    env = dict(os.environ if environment is None else environment)
    if (env.get("RICEBOWL_DE_NESTED") != "0"
            or env.get("RICEBOWL_DE_SHELL_CHILD") != "1"
            or not env.get("WAYLAND_DISPLAY")):
        raise ScreenLockError("Screen locking is available only in a full RiceBowl Wayland session")
    locker = which("swaylock")
    if not locker:
        raise ScreenLockError("swaylock is unavailable; screen not locked")
    try:
        run(swaylock_argv(locker, env), check=True, timeout=20, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ScreenLockError("swaylock failed; screen lock not confirmed") from exc

    # Never block/unlock the actual screen on a missing, terminated or busy
    # clipboard watcher; report the distinction rather than pretending clean.
    try:
        # Pause first so asynchronous clipboard events cannot re-fill history
        # immediately after the clear. User must explicitly resume recording
        # after unlock; this is intentional privacy-first behavior.
        pause = clear("pause")
        cleared = clear("clear") if pause.get("ok") and pause.get("paused") else {"ok": False}
    except clip.ClipError as exc:
        # RiceClip is disabled by default. A verified absent socket is not a
        # failure; a socket that exists but cannot be reached is a warning.
        inactive = False
        if exc.code == "not_running":
            try:
                inactive = not clip.socket_path().exists()
            except clip.ClipError:
                pass
        return {"locked": True, "riceclip_cleared": False,
                "riceclip_inactive": inactive}
    except OSError:
        return {"locked": True, "riceclip_cleared": False,
                "riceclip_inactive": False}
    return {"locked": True, "riceclip_cleared": bool(cleared.get("ok")),
            "riceclip_inactive": False}
