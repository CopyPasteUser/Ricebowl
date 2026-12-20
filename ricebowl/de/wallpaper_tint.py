"""Wallpaper tint for the Meridian menu bar and Dock (S10.1 "vibrancy" without compositor blur).

When the wallpaper changes, one tiny image read gives the average colour of the strip behind the
menu bar and of the strip behind the Dock. The result is two ``#rrggbb`` values in
``wallpaper-tint.json`` inside the session-private config directory (``RICEBOWL_DE_SESSION_CONFIG``),
so a session leaves nothing in the owner's profile. The shell mixes a little of each into its panel colour. Nothing is blurred
live, no image stays in memory, and windows behind a panel are not blurred. An unreadable image
leaves no file, so the shell keeps its solid palette colours.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping

FILE_NAME = "wallpaper-tint.json"
SAMPLE_WIDTH, SAMPLE_HEIGHT = 96, 54
TOP_ROWS = 2        # about 4 % of the height: the menu bar strip
BOTTOM_ROWS = 6     # about 11 % of the height: the Dock strip
BOTTOM_COLUMNS = (0.25, 0.75)  # the centred part of the width where the Dock floats


def _hex(red: float, green: float, blue: float) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c))) for c in (red, green, blue))


def zone_means(pixels: bytes, width: int, height: int, channels: int = 3,
               rowstride: int | None = None) -> dict[str, str]:
    """Average colours of the top and bottom strips of an RGB(A) buffer."""
    if width < 1 or height < 1 or channels < 3:
        raise ValueError("Unsupported pixel buffer")
    stride = rowstride or width * channels
    if len(pixels) < stride * (height - 1) + width * channels:
        raise ValueError("Pixel buffer is too short")

    def mean(rows: range, columns: range) -> str:
        total = [0, 0, 0]
        count = 0
        for y in rows:
            base = y * stride
            for x in columns:
                at = base + x * channels
                total[0] += pixels[at]
                total[1] += pixels[at + 1]
                total[2] += pixels[at + 2]
                count += 1
        if not count:
            raise ValueError("Empty zone")
        return _hex(*(value / count for value in total))

    top = range(0, min(TOP_ROWS, height))
    bottom = range(max(0, height - BOTTOM_ROWS), height)
    left, right = (int(width * f) for f in BOTTOM_COLUMNS)
    return {"top": mean(top, range(width)),
            "bottom": mean(bottom, range(left, max(left + 1, right)))}


def _load_pixels(path: Path) -> tuple[bytes, int, int, int, int]:
    """Return (pixels, width, height, channels, rowstride) of a downscaled copy."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
    except (ImportError, ValueError):
        GdkPixbuf = GLib = None
    if GdkPixbuf is not None:
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(path), SAMPLE_WIDTH, SAMPLE_HEIGHT, False)
            return (pixbuf.get_pixels(), pixbuf.get_width(), pixbuf.get_height(),
                    pixbuf.get_n_channels(), pixbuf.get_rowstride())
        except GLib.Error:
            pass  # unreadable for GdkPixbuf: try the next decoder
    from PIL import Image  # raises ImportError when absent: caller treats it as "no tint"
    with Image.open(path) as image:
        small = image.convert("RGB").resize((SAMPLE_WIDTH, SAMPLE_HEIGHT))
        return small.tobytes(), SAMPLE_WIDTH, SAMPLE_HEIGHT, 3, SAMPLE_WIDTH * 3


SAMPLE_TIMEOUT_SECONDS = 20
# Runs in a short-lived child: GdkPixbuf/PIL, GObject and cairo would otherwise stay
# mapped in the resident session supervisor for the whole login (measured about
# 2.7 MiB PSS / 7.5 MiB RSS per decode). ``-I`` keeps PYTHONPATH and the user site out.
_SAMPLER = ("import json, sys; sys.path.insert(0, sys.argv[1]); "
            "from ricebowl.de.wallpaper_tint import _compute_here; "
            "print(json.dumps(_compute_here(sys.argv[2])))")


def _compute_here(path: str | Path) -> dict[str, str] | None:
    """Decode in this process; ``compute`` runs this in a child process."""
    try:
        resolved = Path(path)
        if not resolved.is_file() or resolved.stat().st_size > 32 * 1024 * 1024:
            return None
        return zone_means(*_load_pixels(resolved))
    except (ImportError, ValueError, OSError):
        return None


def _valid_tint(value: object) -> dict[str, str] | None:
    if not isinstance(value, dict) or set(value) != {"top", "bottom"}:
        return None
    for colour in value.values():
        if not (isinstance(colour, str) and len(colour) == 7 and colour[0] == "#"
                and all(c in "0123456789abcdef" for c in colour[1:])):
            return None
    return {"top": value["top"], "bottom": value["bottom"]}


def compute(path: str | Path) -> dict[str, str] | None:
    """Tint colours for a wallpaper image, or ``None`` when it cannot be read.

    The image is decoded in a short-lived child process so that no image library
    stays loaded in the caller (the resident session supervisor).
    """
    try:
        resolved = Path(path)
        if not resolved.is_file():
            return None
    except (OSError, ValueError):
        return None
    package_root = str(Path(__file__).resolve().parents[2])
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-c", _SAMPLER, package_root, str(resolved)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=SAMPLE_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    try:
        return _valid_tint(json.loads(result.stdout.decode("utf-8").strip() or "null"))
    except (UnicodeDecodeError, ValueError):
        return None


def _session_dir(env: Mapping[str, str]) -> Path | None:
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG", "")
    if not raw or not os.path.isabs(raw):
        return None
    try:
        info = os.lstat(raw)
    except OSError:
        return None
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        return None
    return Path(raw)


def publish(path: str | Path | None, env: Mapping[str, str] | None = None) -> bool:
    """Write the tint for ``path`` (or remove a stale file). Best effort, never raises.

    Does nothing without a session-private config directory: it is never created here.
    """
    from . import meridian_settings
    try:
        folder = _session_dir(env if env is not None else os.environ)
        if folder is None:
            return False
        target = folder / FILE_NAME
        tint = compute(path) if path else None
        if tint is None:
            try:
                target.unlink()
            except FileNotFoundError:
                pass
            return False
        body: dict[str, Any] = {"version": 1, **tint}
        meridian_settings._write_private_json(target, body)
        return True
    except OSError:
        return False
