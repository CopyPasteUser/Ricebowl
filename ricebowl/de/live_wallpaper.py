"""Live wallpapers: a looping video or GIF as desktop background.

``riceplate-native --wallpaper --video`` plays the file; ``ffmpeg`` decodes it
without sound. Everything else that shows the wallpaper (settings, rice
switcher, lock screen, panel tint) uses a still of its first frame, which is
made once and kept in the cache directory.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

EXTENSIONS = frozenset((".mp4", ".m4v", ".webm", ".mkv", ".mov", ".avi", ".gif"))
MAX_BYTES = 2 * 1024 * 1024 * 1024
_TIMEOUT = 20


def is_video(path: str | Path) -> bool:
    return Path(path).suffix.lower() in EXTENSIONS


def _poster_path(video: Path) -> Path:
    base = os.environ.get("XDG_CACHE_HOME", "")
    cache = Path(base) if os.path.isabs(base) else Path.home() / ".cache"
    info = video.stat()
    key = f"{video}\0{info.st_size}\0{info.st_mtime_ns}".encode("utf-8", "surrogateescape")
    return cache / "ricebowl" / "live-wallpaper" / (hashlib.sha256(key).hexdigest()[:32] + ".jpg")


def cached_poster(video: str | Path) -> Path | None:
    """The still of ``video`` if it was made before."""
    try:
        poster = _poster_path(Path(video))
        return poster if poster.stat().st_size else None
    except OSError:
        return None


def poster(video: str | Path) -> Path:
    """The first frame of ``video`` as a JPEG. ``ValueError`` tells why there is none."""
    video = Path(video)
    ready = cached_poster(video)
    if ready is not None:
        return ready
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None or shutil.which("ffprobe") is None:
        raise ValueError("Video wallpapers need ffmpeg. Install the ffmpeg package.")
    try:
        target = _poster_path(video)
        target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".poster-", suffix=".jpg", dir=target.parent)
        os.close(fd)
    except OSError as error:
        raise ValueError(f"The video cannot be read: {error}") from error
    try:
        # Only local files: a playlist renamed to .mp4 must not reach the network.
        done = subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file",
             "-i", f"file:{video}", "-map", "0:V:0", "-frames:v", "1",
             "-vf", "scale='min(1920,iw*sar)':-2,setsar=1", "-q:v", "3", "-update", "1",
             f"file:{temporary}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=_TIMEOUT, check=False)
        if done.returncode or not os.path.getsize(temporary):
            raise ValueError("ffmpeg cannot play this video")
        os.replace(temporary, target)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("ffmpeg cannot play this video") from error
    finally:
        Path(temporary).unlink(missing_ok=True)
    return target


def still(path: str | Path) -> Path | None:
    """A picture that stands for ``path``: itself, or the still of a video."""
    if not is_video(path):
        return Path(path)
    try:
        return poster(path)
    except ValueError:
        return None


def command(argv: list[str], video: Path | None, which: Callable[[str], str | None],
            env: Mapping[str, str] | None = None) -> list[str]:
    """``argv`` of the still wallpaper, playing ``video`` where that is possible.

    ``argv`` is ``[renderer, "--image", still, "--mode", mode]``. Only
    riceplate-native plays videos; without it or without ffmpeg the still stays.
    """
    if video is None or not which("ffmpeg") or not which("ffprobe"):
        return argv
    backend = (os.environ if env is None else env).get("RICEBOWL_WALLPAPER_BACKEND", "")
    native = which("riceplate-native")
    if not native or backend.strip().lower() == "swaybg":
        return argv
    return [native, "--wallpaper", *argv[argv.index("--image"):], "--video", str(video)]
