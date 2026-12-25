"""Explicit, private capture of the currently running Wayland output.

Not an automatic nested-session launcher: the user must run this inside the
desired compositor, and the resulting PNG can contain sensitive screen data.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

from . import session_text

MAX_CAPTURE_BYTES = 64 * 1024 * 1024
MAX_DIMENSION = 8192
MAX_PIXELS = 16_777_216


class CaptureError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__({
            "invalid_capture_request": "Choose a new absolute .png output path",
            "capture_unavailable": "Requires a running Wayland session and grim",
            "capture_failed": "Wayland screenshot failed or was invalid",
            "invalid_selection": "Choose a valid screenshot mode and output",
            "selection_unavailable": "Region selection requires slurp in a Wayland session",
            "selection_cancelled": "Region selection was cancelled or failed",
            "clipboard_unavailable": "Wayland clipboard copy requires wl-copy",
            "clipboard_failed": "Could not copy the screenshot to the Wayland clipboard",
        }[code])


def _capture_args(mode: str, monitor: str | None) -> list[str]:
    if mode == "full" and monitor is None:
        return []
    if mode == "output" and monitor and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", monitor):
        return ["-o", monitor]
    if mode == "region" and monitor is None:
        slurp = shutil.which("slurp")
        if not slurp:
            raise CaptureError("selection_unavailable")
        try:
            chosen = subprocess.run([slurp, "-f", "%x,%y %wx%h"], capture_output=True,
                                    text=True, timeout=120, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CaptureError("selection_unavailable") from exc
        if chosen.returncode != 0:
            raise CaptureError("selection_cancelled")
        if len(chosen.stdout) > 64:
            raise CaptureError("invalid_selection")
        geometry = chosen.stdout.strip()
        match = re.fullmatch(r"(-?\d+),(-?\d+) (\d+)x(\d+)", geometry)
        if match:
            x, y, width, height = map(int, match.groups())
            if (-32768 <= x <= 32768 and -32768 <= y <= 32768
                    and 1 <= width <= MAX_DIMENSION and 1 <= height <= MAX_DIMENSION
                    and width * height <= MAX_PIXELS):
                return ["-g", geometry]
        raise CaptureError("invalid_selection")
    raise CaptureError("invalid_selection")


def capture(output: Path | None, *, mode: str = "full",
            monitor: str | None = None) -> dict[str, object]:
    """Capture on explicit invocation; never overwrite files, including symlinks."""
    if output is None or not output.is_absolute() or output.suffix.lower() != ".png":
        raise CaptureError("invalid_capture_request")
    if not output.parent.is_dir() or os.path.lexists(output):
        raise CaptureError("invalid_capture_request")
    grim = shutil.which("grim")
    if not os.environ.get("WAYLAND_DISPLAY") or not grim:
        raise CaptureError("capture_unavailable")
    # All selection happens before creating the private output; cancellation
    # never leaves an empty file behind.
    args = _capture_args(mode, monitor)

    try:
        descriptor, temporary = tempfile.mkstemp(prefix=".ricebowl-capture-", dir=output.parent)
    except OSError as exc:
        raise CaptureError("invalid_capture_request") from exc
    try:
        with os.fdopen(descriptor, "wb") as stream:
            try:
                subprocess.run([grim, *args, "-"], stdout=stream, stderr=subprocess.DEVNULL,
                               timeout=30, check=True)
            except (OSError, subprocess.SubprocessError) as exc:
                raise CaptureError("capture_failed") from exc
        size = os.stat(temporary).st_size
        if not 57 <= size <= MAX_CAPTURE_BYTES:
            raise CaptureError("capture_failed")
        with open(temporary, "rb") as stream:
            header = stream.read(33)
            stream.seek(-12, os.SEEK_END)
            trailer = stream.read(12)
        if (header[:8] != b"\x89PNG\r\n\x1a\n"
                or header[8:16] != b"\x00\x00\x00\x0dIHDR"
                or zlib.crc32(header[12:29]) != struct.unpack(">I", header[29:33])[0]
                or trailer != b"\x00\x00\x00\x00IEND\xaeB`\x82"):
            raise CaptureError("capture_failed")
        width, height = struct.unpack(">II", header[16:24])
        if (not 1 <= width <= MAX_DIMENSION or not 1 <= height <= MAX_DIMENSION
                or width * height > MAX_PIXELS):
            raise CaptureError("capture_failed")
        digest = hashlib.sha256()
        with open(temporary, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        try:
            os.link(temporary, output, follow_symlinks=False)
        except OSError as exc:
            raise CaptureError("invalid_capture_request") from exc
        return {
            "capture_version": 1,
            "source": "current-wayland-compositor",
            "mode": mode,
            "path": str(output),
            "width": width,
            "height": height,
            "bytes": size,
            "sha256": digest.hexdigest(),
            "mutates_active_desktop": False,
        }
    except OSError as exc:
        raise CaptureError("capture_failed") from exc
    finally:
        os.unlink(temporary)


def copy_to_clipboard(*, mode: str = "full", monitor: str | None = None) -> dict[str, object]:
    """Capture once into a private temporary PNG; wl-copy owns the selection.

    The temporary screenshot is removed even if the clipboard owner fails.
    Neither pixels nor the private temporary pathname appear in the report.
    """
    wl_copy = shutil.which("wl-copy")
    if not os.environ.get("WAYLAND_DISPLAY") or not wl_copy:
        raise CaptureError("clipboard_unavailable")
    with tempfile.TemporaryDirectory(prefix="riceshot-") as directory:
        location = Path(directory) / "screenshot.png"
        report = capture(location, mode=mode, monitor=monitor)
        try:
            with location.open("rb") as pixels:
                subprocess.run([wl_copy, "--type", "image/png"], stdin=pixels,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=30, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CaptureError("clipboard_failed") from exc
    report.pop("path")
    report.pop("mutates_active_desktop")  # Clipboard selection did change.
    report["destination"] = "clipboard"
    report["clipboard_updated"] = True
    return report


# ---------------------------------------------------------------------------
# P1-7: the Print / Alt+Print screenshot keys (Luna session)
# ---------------------------------------------------------------------------

FOLDER_NAME = "Screenshots"  # msgid: "Bildschirmfotos" in a German session (session_text)
FILE_STEM = "Screenshot"  # msgid: "Bildschirmfoto" in a German session
_USER_DIRS = re.compile(r'^XDG_PICTURES_DIR=(?:"([^"\n]*)"|(\S+))\s*$', re.MULTILINE)
PLACES = ("screenshots", "desktop", "documents", "clipboard")
MAX_DELAY = 30
# Opens the picture only after the balloon's Open action was chosen.
# `timeout` bounds the wait: if the notification server dies (logout) the
# NotificationClosed signal never comes and the waiter used to stay forever.
BALLOON_WAIT_SECONDS = 3600
_BALLOON_SCRIPT = (
    f'file=$1; shift; answer=$(timeout {BALLOON_WAIT_SECONDS} "$@" </dev/null) || exit 0; '
    '[ "$answer" = open ] || exit 0; '
    'if command -v xdg-open >/dev/null 2>&1; then exec xdg-open "$file"; fi; '
    'exec gio open "$file"')


def _user_dir(key: str, fallback: str, environ: dict[str, str] | None = None) -> Path | None:
    """``$XDG_<key>_DIR`` from the user's ``user-dirs.dirs``; ``~/<fallback>`` otherwise."""
    env = os.environ if environ is None else environ
    home = env.get("HOME")
    if not home or not os.path.isabs(home):
        return None
    configured = env.get("XDG_CONFIG_HOME")
    config = Path(configured) if configured and os.path.isabs(configured) else Path(home) / ".config"
    try:
        text = (config / "user-dirs.dirs").read_text(encoding="utf-8")[:65_536]
    except (OSError, UnicodeDecodeError):
        text = ""
    match = re.search(rf'^XDG_{key}_DIR=(?:"([^"\n]*)"|(\S+))\s*$', text, re.MULTILINE)
    if match:
        value = (match.group(1) or match.group(2) or "").replace("$HOME", home)
        if os.path.isabs(value) and value.rstrip("/") != home.rstrip("/"):
            return Path(value)
    return Path(home) / fallback


def pictures_dir(environ: dict[str, str] | None = None) -> Path | None:
    """``$XDG_PICTURES_DIR`` from the user's ``user-dirs.dirs``; ``~/Pictures`` otherwise."""
    return _user_dir("PICTURES", "Pictures", environ)


def place_folder(place: str, environ: dict[str, str] | None = None) -> Path | None:
    """The folder a screenshot is saved in for ``place`` (None: clipboard or unknown home)."""
    if place == "desktop":
        return _user_dir("DESKTOP", "Desktop", environ)
    if place == "documents":
        return _user_dir("DOCUMENTS", "Documents", environ)
    return None


def screenshot_path(now: time.struct_time | None = None,
                    environ: dict[str, str] | None = None, folder: Path | None = None) -> Path:
    """A fresh ``Bildschirmfoto <date> <time>[ (n)].png`` in the screenshot folder
    (``Screenshots`` / ``Screenshot ...`` in an English session)."""
    if folder is None:
        base = pictures_dir(environ)
        if base is None:
            raise CaptureError("invalid_capture_request")
        folder = base / session_text.tr(FOLDER_NAME, environ)
    stem = session_text.tr(FILE_STEM, environ)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CaptureError("invalid_capture_request") from exc
    stamp = time.strftime("%Y-%m-%d %H.%M.%S", now or time.localtime())
    candidate = folder / f"{stem} {stamp}.png"
    number = 1
    while os.path.lexists(candidate):
        number += 1
        candidate = folder / f"{stem} {stamp} ({number}).png"
    return candidate


def balloon(title: str, body: str, *, open_file: Path | None = None, icon: str = "camera-photo",
            urgency: str = "normal", popen=subprocess.Popen) -> bool:
    """One Mako balloon; with ``open_file`` an Open action that opens the picture.

    The waiting ``notify-send --wait`` lives in a detached ``sh`` so the key
    handler returns at once. False when notify-send is missing.
    """
    send = shutil.which("notify-send")
    if not send:
        return False
    argv = [send, "--app-name=RiceBowl", f"--urgency={urgency}", f"--icon={icon}"]
    if open_file is None:
        argv += [title, body]
    else:
        argv += ["--wait", f"--action=open={session_text.tr('Open')}", title, body]
        argv = ["sh", "-c", _BALLOON_SCRIPT, "sh", str(open_file), *argv]
    try:
        popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


def _copy_file(path: Path) -> bool:
    wl_copy = shutil.which("wl-copy")
    if not wl_copy:
        return False
    try:
        with path.open("rb") as pixels:
            subprocess.run([wl_copy, "--type", "image/png"], stdin=pixels,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


# English msgids; session_text.tr gives the session language at the balloon.
_BALLOON_ERRORS = {
    "capture_unavailable": "A Wayland session and grim are required.",
    "capture_failed": "The screen could not be captured.",
    "selection_unavailable": "Window selection needs slurp (not installed).",
    "invalid_selection": "The selection was not valid.",
    "invalid_capture_request": "The Screenshots folder cannot be created.",
    "clipboard_unavailable": "The screenshot could not be copied to the clipboard.",
    "clipboard_failed": "The screenshot could not be copied to the clipboard.",
}


def take_screenshot(*, window: bool = False, environ: dict[str, str] | None = None,
                    delay: int = 0, place: str = "screenshots", copy: bool = True,
                    thumbnail: bool = True, annotate: bool = False) -> int:
    """Print: whole screen; Alt+Print: one window; Shift+Super+5: the panel's choices.

    labwc 0.7 exposes no active-window geometry, so the window shot is a
    slurp rectangle the user drags over the window (never a guess). A
    cancelled selection is silent. Exit 0 saved, 2 failed, 3 cancelled.
    ``delay`` waits that many seconds first (the selection then happens
    after the wait), ``place`` picks the folder or the clipboard only,
    ``copy`` also copies a saved file, ``thumbnail`` shows the picture itself
    as the balloon icon.
    """
    mode = "region" if window else "full"
    if type(delay) is not int or not 0 <= delay <= MAX_DELAY or place not in PLACES:
        print("RiceBowl: screenshot options are not valid", file=sys.stderr)
        return 2
    if delay:
        balloon(session_text.trf("Screenshot in {seconds} seconds", environ, seconds=delay), "")
        time.sleep(delay)
    if place == "clipboard":
        try:
            report = copy_to_clipboard(mode=mode)
        except CaptureError as exc:
            if exc.code == "selection_cancelled":
                return 3
            print(f"RiceBowl: screenshot failed: {exc}", file=sys.stderr)
            balloon(session_text.tr("Screenshot not saved", environ),
                    session_text.tr(_BALLOON_ERRORS.get(exc.code, "The capture failed."), environ),
                    icon="dialog-error", urgency="critical")
            return 2
        balloon(session_text.tr("Screenshot copied to clipboard", environ), "")
        _screenshot_sound(environ)
        print(f"RiceBowl: screenshot to clipboard ({report['width']}x{report['height']})",
              file=sys.stderr)
        return 0
    try:
        target = screenshot_path(environ=environ, folder=place_folder(place, environ))
        report = capture(target, mode=mode)
    except CaptureError as exc:
        if exc.code == "selection_cancelled":
            return 3
        print(f"RiceBowl: screenshot failed: {exc}", file=sys.stderr)
        balloon(session_text.tr("Screenshot not saved", environ),
                session_text.tr(_BALLOON_ERRORS.get(exc.code, "The capture failed."), environ),
                icon="dialog-error", urgency="critical")
        return 2
    copied = copy and _copy_file(target)
    body = f"{target.name}\n{session_text.trf('Folder: {folder}', environ, folder=target.parent)}"
    if copy:
        body += "\n" + session_text.tr(
            "Also copied to the clipboard." if copied else
            "Not copied to the clipboard (wl-clipboard missing or error).", environ)
    # The real session shows the picture itself in the corner; the notification is the fallback
    # (no layer shell, preview switched off, or a caller-supplied test environment).
    from . import shot_preview
    if annotate and environ is None:
        try:
            subprocess.Popen(shot_preview._annotate_argv(target),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass
    elif not (thumbnail and environ is None and shot_preview.available()
              and shot_preview.spawn(target)):
        balloon(session_text.tr("Screenshot saved", environ), body, open_file=target,
                icon=str(target) if thumbnail else "camera-photo")
    _screenshot_sound(environ)
    print(f"RiceBowl: screenshot {report['path']} ({report['width']}x{report['height']})",
          file=sys.stderr)
    return 0


def _screenshot_sound(environ: dict[str, str] | None) -> None:
    if environ is None:  # a caller-supplied environment is a test or a nested run: stay silent
        try:
            from . import system_sounds
            system_sounds.play("screenshot")
        except Exception:  # noqa: BLE001 - a sound must never fail a screenshot
            pass
