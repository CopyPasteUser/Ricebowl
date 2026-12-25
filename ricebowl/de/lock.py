"""Full-session Wayland screen lock with best-effort RiceClip memory cleanup.

Only an already-running opt-in watcher is contacted. No history is copied,
read, persisted, logged, or exposed to the locker.
"""

from __future__ import annotations

import ctypes
import os
import select
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from . import clip, lock_scene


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
    # Caps Lock is detected by swaylock itself (xkb state): orange ring and an
    # opaque orange centre reading "Caps Lock", never a guess from our side.
    ("--indicator-caps-lock", None),
    ("--inside-caps-lock-color", "b45309"), ("--ring-caps-lock-color", "f7a933"),
    ("--line-caps-lock-color", "1c3f94"), ("--text-caps-lock-color", "ffffff"),
    ("--caps-lock-key-hl-color", "ffd27a"), ("--caps-lock-bs-hl-color", "c4402b"),
    ("--font", "Tahoma"),
)

# Welcome scene (lock_scene.py): the avatar is part of the backdrop and sits
# under swaylock's ring, so the idle/typing centre must be see-through. The
# states that carry text ("Verifying", "Wrong", "Caps Lock", "Cleared") keep an
# opaque centre so their wording stays readable.
LUNA_WELCOME_OVERRIDES = {"--inside-color": "00000000"}

# Meridian lock ring options (M8-4): swaylock owns ext-session-lock and draws its own
# live input indicator ring over the centred user avatar on the blurred wallpaper.
MERIDIAN_SWAYLOCK_OPTIONS: tuple[tuple[str, str | None], ...] = (
    ("--color", "1f2b3d"),
    ("--inside-color", "00000000"), ("--ring-color", "ffffffcc"),
    ("--line-color", "00000033"), ("--text-color", "ffffff"),
    ("--key-hl-color", "2b6ef2"), ("--bs-hl-color", "d94a38"),
    ("--separator-color", "00000000"),
    ("--inside-clear-color", "232730e0"), ("--ring-clear-color", "d6deec"),
    ("--line-clear-color", "00000033"), ("--text-clear-color", "ffffff"),
    ("--inside-ver-color", "2b6ef2e6"), ("--ring-ver-color", "ffffff"),
    ("--line-ver-color", "00000033"), ("--text-ver-color", "ffffff"),
    ("--inside-wrong-color", "c4402be6"), ("--ring-wrong-color", "ffffff"),
    ("--line-wrong-color", "00000033"), ("--text-wrong-color", "ffffff"),
    ("--indicator-caps-lock", None),
    ("--inside-caps-lock-color", "b45309e6"), ("--ring-caps-lock-color", "f7a933"),
    ("--line-caps-lock-color", "00000033"), ("--text-caps-lock-color", "ffffff"),
    ("--caps-lock-key-hl-color", "ffd27a"), ("--caps-lock-bs-hl-color", "c4402b"),
    ("--font", "Inter"),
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
        backdrop = _luna_lock_backdrop(env)
        if backdrop is not None:
            argv.extend(("--image", str(backdrop)))
        scene = lock_scene.prepare(env)  # None on any problem: static backdrop only
        if scene is not None:
            for output, path in scene.images:
                argv.extend(("--image", f"{output}:{path}"))
        if backdrop is not None or scene is not None:
            argv.extend(("--scaling", "stretch"))
        overrides = LUNA_WELCOME_OVERRIDES if scene is not None else {}
        for option, value in LUNA_SWAYLOCK_OPTIONS:
            argv.append(option)
            if value is not None:
                argv.append(overrides.get(option, value))
        if scene is not None:
            argv.extend(("--indicator-radius", str(scene.radius),
                         "--indicator-thickness", str(scene.thickness)))
            if scene.center is not None:
                argv.extend(("--indicator-x-position", str(scene.center[0]),
                             "--indicator-y-position", str(scene.center[1])))
        return argv
    try:
        meridian = window_chrome.session_shows_meridian(env)
    except Exception:  # noqa: BLE001 - styling must never block locking
        meridian = False
    if meridian:
        argv.append("--indicator-idle-visible")
        scene = lock_scene.prepare_meridian(env)
        if scene is not None:
            for output, path in scene.images:
                argv.extend(("--image", f"{output}:{path}"))
            argv.extend(("--scaling", "stretch"))
        try:
            from . import meridian_settings
            raw_accent = meridian_settings.load_appearance_accent(env).lstrip("#")
            accent_hex = raw_accent if len(raw_accent) == 6 else "2b6ef2"
        except Exception:  # noqa: BLE001 - fall back to default Meridian accent
            accent_hex = "2b6ef2"
        overrides = {
            "--key-hl-color": accent_hex,
            "--inside-ver-color": f"{accent_hex}e6",
        }
        for option, value in MERIDIAN_SWAYLOCK_OPTIONS:
            argv.append(option)
            if value is not None:
                argv.append(overrides.get(option, value))
        if scene is not None:
            argv.extend(("--indicator-radius", str(scene.radius),
                         "--indicator-thickness", str(scene.thickness)))
            if scene.center is not None:
                argv.extend(("--indicator-x-position", str(scene.center[0]),
                             "--indicator-y-position", str(scene.center[1]),
                             "--font-size", str(max(8, scene.radius // 2))))
        return argv
    try:
        win10 = window_chrome.session_shows_win10(env)
    except Exception:  # noqa: BLE001 - styling must never block locking
        win10 = False
    if win10:
        accent = "0078d7"
        try:
            from . import ten_settings
            raw = str(ten_settings.load_win10_prefs(env).get("accent", "")).lstrip("#")
            if len(raw) == 6:
                accent = raw
        except Exception:  # noqa: BLE001
            pass
        argv.extend([
            "--color", "000000",
            "--indicator-idle-visible",
            "--ring-color", "3a3a3aff",
            "--inside-color", "1f1f1fcc",
            "--key-hl-color", f"{accent}ff",
            "--bs-hl-color", "e81123ff",
            "--text-color", "ffffffff",
        ])
    return argv


def _luna_lock_backdrop(env: Mapping[str, str]) -> Path | None:
    """Return owner-private luna-lock.png if present as a regular file, else None."""
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG", "")
    config = Path(raw)
    if not raw or not config.is_absolute() or not config.name.startswith("ricebowl-labwc-"):
        return None
    candidate = config / "luna-lock.png"
    try:
        info = candidate.lstat()
        if (os.path.isfile(candidate) and not candidate.is_symlink()
                and info.st_uid == os.getuid() and 0 < info.st_size <= 2 * 1024 * 1024):
            return candidate
    except OSError:
        return None
    return None


# P0-8: a swaylock that dies while the session is locked leaves a blank,
# locked screen (ext-session-lock keeps the lock until a client unlocks it).
# swaylock -f daemonizes, so nobody can read its exit status; a short-lived
# guard process owns it instead: it becomes a child subreaper, so the
# orphaned daemon is reparented to it and its exit status is observable.
# Exit 0 means the user authenticated and the compositor is unlocked; any
# other end (signal, crash, abort) relaunches swaylock, at most MAX_RELAUNCHES
# times within RELAUNCH_WINDOW seconds. Nothing here can unlock the session.
MAX_RELAUNCHES = 5
RELAUNCH_WINDOW = 60.0
EXIT_BURST = 0.5
_PR_SET_CHILD_SUBREAPER = 36
_GUARD_CODE = ("import sys; sys.path.insert(0, sys.argv[1]); "
               "from ricebowl.de.lock import guard_main; raise SystemExit(guard_main(sys.argv[2:]))")


def _project_root() -> str:
    return str(Path(__file__).resolve().parents[2])


def _guard_argv(argv: list[str]) -> list[str]:
    return [sys.executable, "-I", "-c", _GUARD_CODE, _project_root(), *argv]


def _become_subreaper() -> bool:
    try:
        return ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def _launch(argv: list[str]) -> int:
    """One ``swaylock -f``: its parent returns 0 only once the lock is confirmed."""
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, check=False, timeout=20).returncode
    except (OSError, subprocess.SubprocessError):
        return 1


def _clean(status: int) -> bool:
    return os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0


def _poll_child() -> tuple[int, int] | None:
    pid, status = os.waitpid(-1, os.WNOHANG)  # ChildProcessError: none left
    return (pid, status) if pid else None


def guard_main(argv: list[str], *, report_fd: int = 1,
               launch: Callable[[list[str]], int] = _launch,
               reap: Callable[[], tuple[int, int]] = lambda: os.wait(),
               poll: Callable[[], tuple[int, int] | None] = _poll_child,
               clock: Callable[[], float] = time.monotonic,
               sleep: Callable[[float], None] = time.sleep,
               subreaper: Callable[[], bool] = _become_subreaper) -> int:
    """Lock, tell the caller, then keep the locker alive until a real unlock.

    swaylock leaves two adopted processes: the daemon and its PAM helper (which
    always exits 0 on EOF), so one lock end is a short burst of exits. A burst
    with every status clean is an unlock; any signal or non-zero status, with
    nothing left running, means the locker died while locked.
    """
    reaper = subreaper()
    first = launch(argv)
    try:
        os.write(report_fd, b"locked\n" if first == 0 else b"failed\n")
    except OSError:
        pass
    if first != 0 or not reaper:
        return first  # cannot observe the daemon: behave as before
    attempts: list[float] = []
    while True:
        try:
            statuses = [reap()[1]]
        except ChildProcessError:
            return 0  # no locker left to watch
        gone = False
        deadline = clock() + EXIT_BURST
        while not gone:
            try:
                event = poll()
            except ChildProcessError:
                gone = True
                continue
            if event is not None:
                statuses.append(event[1])
            elif clock() >= deadline:
                break
            else:
                sleep(0.02)
        if not gone:
            continue  # something is still running (a lone PAM helper ended)
        if all(_clean(status) for status in statuses):
            return 0  # authenticated unlock: never relaunch
        # Locker crashed or was killed while locked: show a password field again.
        while True:
            now = clock()
            attempts = [moment for moment in attempts if now - moment < RELAUNCH_WINDOW]
            if len(attempts) >= MAX_RELAUNCHES:
                return 1
            attempts.append(now)
            if launch(argv) == 0:
                break
            sleep(0.25)


def supervised_lock(argv: list[str], *, timeout: float = 20.0) -> None:
    """Lock through a guard process; return only after the lock is confirmed.

    Raises ``subprocess.SubprocessError`` when the lock was not confirmed.
    """
    reader, writer = os.pipe()
    try:
        guard = subprocess.Popen(
            _guard_argv(argv),
            stdin=subprocess.DEVNULL, stdout=writer, stderr=subprocess.DEVNULL,
            start_new_session=True, close_fds=True)
    except OSError:
        os.close(reader)
        os.close(writer)
        raise
    os.close(writer)
    try:
        ready, _, _ = select.select([reader], [], [], timeout)
        answer = os.read(reader, 16) if ready else b""
    finally:
        os.close(reader)
    if answer.strip() != b"locked":
        if guard.poll() is None:
            guard.terminate()
        raise subprocess.SubprocessError("swaylock did not confirm the lock")


def announce_failure(reason: str, *, environment: Mapping[str, str] | None = None,
                     which: Callable[[str], str | None] = shutil.which,
                     run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> bool:
    """Tell the user, visibly, that the screen was NOT locked (best effort).

    ``ricebowl de lock`` otherwise reports only on stderr, which an idle-lock
    run from swayidle or a panel click never shows. This never claims a lock
    and never affects the exit status: the caller re-raises the real error.
    """
    from . import ui_catalog

    env = dict(os.environ if environment is None else environment)
    notifier = which("notify-send")
    if not notifier or not env.get("WAYLAND_DISPLAY"):
        return False
    language = ui_catalog.language(env)
    try:
        run([notifier, "--app-name=RiceBowl", "--urgency=critical", "--expire-time=0",
             ui_catalog.translate("Screen not locked", language),
             ui_catalog.translate(reason, language)],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def native_lock_argv(
    native_bin: str,
    environment: Mapping[str, str] | None = None,
    *,
    ready_fd: int | None = None,
) -> list[str]:
    """Build argv for ``riceplate-native --lock`` matching the active rice."""
    from . import meridian_appearance, recipes, wallpaper_prefs, window_chrome

    env = os.environ if environment is None else environment
    try:
        if window_chrome.session_shows_luna(env):
            recipe_id = "xp-luna"
        elif window_chrome.session_shows_meridian(env):
            recipe_id = "meridian"
        elif window_chrome.session_shows_phantom(env):
            recipe_id = "phantom"
        elif window_chrome.session_shows_win10(env):
            recipe_id = "win10"
        else:
            recipe_id = "neutral"
    except Exception:
        recipe_id = "neutral"
    argv = [native_bin, "--lock", "--recipe", recipe_id]
    if recipe_id in ("meridian", "phantom"):
        try:
            recipe = recipes.load(recipe_id)
            wp, _mode = wallpaper_prefs.for_recipe(recipe, env)
            if wp.is_file():
                argv.extend(["--wallpaper", str(wp)])
        except Exception:
            pass
    elif recipe_id == "win10":
        try:
            wp, _mode = wallpaper_prefs.for_recipe(recipes.load("win10"), env)
            if wp.is_file():
                argv.extend(["--wallpaper", str(wp)])
        except Exception:
            pass  # the plain Windows 10 background still locks the screen
    if ready_fd is not None:
        argv.extend(["--ready-fd", str(ready_fd)])
    return argv


def _run_native_lock(native_bin: str, env: Mapping[str, str], *, timeout: float = 10.0,
                     fallback: str | None = None) -> bool:
    """Spawn ``riceplate-native --lock`` and wait for ``locked\\n`` on ready_fd.

    It watches itself and comes back after a crash; the command after ``--`` is
    what it hands over to when it keeps crashing.
    """
    r_fd, w_fd = os.pipe()
    try:
        argv = native_lock_argv(native_bin, env, ready_fd=w_fd)
        if fallback:
            argv += ["--", *_guard_argv([fallback, "-f"])]
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            pass_fds=(w_fd,),
            start_new_session=True,
            close_fds=True,
            env=dict(env),
        )
    except OSError:
        os.close(r_fd)
        os.close(w_fd)
        return False
    os.close(w_fd)
    try:
        ready, _, _ = select.select([r_fd], [], [], timeout)
        answer = os.read(r_fd, 16) if ready else b""
    finally:
        os.close(r_fd)
    if answer.strip() == b"locked":
        return True
    if proc.poll() is None:
        try:  # the lock and the parent that watches it
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            proc.terminate()
    return False


def lock_screen(
    *,
    environment: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess] | None = None,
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
    native = which("riceplate-native") if env.get("RICEBOWL_LOCKER", "native") != "swaylock" else None
    if not locker and not native:
        raise ScreenLockError("swaylock is unavailable; screen not locked")
    try:
        if run is None:
            if native and _run_native_lock(native, env, fallback=locker):
                pass
            elif locker:
                supervised_lock(swaylock_argv(locker, env))
            else:
                raise ScreenLockError("native lock failed and swaylock is unavailable")
        else:
            if not locker:
                raise ScreenLockError("swaylock is unavailable; screen not locked")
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
