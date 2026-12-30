"""Owner-private Wayland desktop wallpaper override for RiceBowl (Milestone 2).

Stores an optional user-selected wallpaper path and swaybg scaling mode under
RiceBowl's private configuration directory (never touches XFCE or ~/.config).
Every rice keeps its own picture, so a live switch brings back the one last
used there. Version 1 of the file held one picture for all rices.
The choice can also be a video or GIF, see ``live_wallpaper``; ``resolve`` and
``for_recipe`` then return its still picture and ``video_for`` the video.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from . import live_wallpaper, preferences

if TYPE_CHECKING:
    from .recipes import PanelRecipe

_FILE = "ricespice-wallpaper.json"
MODES = ("fill", "fit", "stretch", "center", "tile")
_EXTENSIONS = frozenset((".jpg", ".jpeg", ".png", ".webp"))
MEDIA_EXTENSIONS = _EXTENSIONS | live_wallpaper.EXTENSIONS
_MAX_BYTES = 32 * 1024 * 1024
BUNDLED_DIR = Path(__file__).resolve().parents[2] / "assets" / "wallpapers"

_BUNDLED_LABELS = {
    "luna-hills": "Rolling Hills",
    "classic-teal": "Classic Teal",
    "aero-seven-blue": "Glass Blue",
    "aero-seven-night": "Glass Night",
    "aurora-day": "Aurora Day",
    "aurora-night": "Aurora Night",
    "chrome-pastel": "Pastel",
    "frutiger-future": "Green Future",
    "ten-blue": "Ten Blue",
    "ten-midnight": "Ten Midnight",
    "meridian-day": "Meridian Day",
    "meridian-night": "Meridian Night",
    "phantom-crimson": "Phantom Crimson",
}

DYNAMIC_PAIRS = {
    "meridian-day": ("meridian-day", "meridian-night"),
    "meridian-night": ("meridian-day", "meridian-night"),
    "aurora-day": ("aurora-day", "aurora-night"),
    "aurora-night": ("aurora-day", "aurora-night"),
    "aero-seven-blue": ("aero-seven-blue", "aero-seven-night"),
    "aero-seven-night": ("aero-seven-blue", "aero-seven-night"),
    "ten-blue": ("ten-blue", "ten-midnight"),
    "ten-midnight": ("ten-blue", "ten-midnight"),
}


def bundled_wallpapers() -> list[tuple[str, str, Path]]:
    """Return sorted (stem, human label, absolute Path) for bundled original wallpapers."""
    if not BUNDLED_DIR.is_dir():
        return []
    found = []
    for entry in sorted(BUNDLED_DIR.iterdir()):
        if entry.is_file() and entry.suffix.lower() in _EXTENSIONS:
            label = _BUNDLED_LABELS.get(entry.stem, entry.stem.replace("-", " ").title())
            found.append((entry.stem, label, entry.resolve()))
    return found


def label_for(path: str | Path) -> str:
    """The picker's name of a bundled wallpaper, or the file name of the user's own."""
    chosen = Path(path)
    for _stem, label, bundled in bundled_wallpapers():
        if chosen == bundled:
            return label
    return chosen.name


def _validate_image(path: str | Path) -> Path:
    raw = Path(path)
    if not raw.is_absolute():
        raise ValueError("Wallpaper path must be absolute")
    resolved = raw.resolve(strict=True)
    if not resolved.is_file() or resolved.suffix.lower() not in MEDIA_EXTENSIONS:
        raise ValueError("Wallpaper must be a PNG, JPEG or WebP image, a video or a GIF")
    size = resolved.stat().st_size
    if live_wallpaper.is_video(resolved):
        if not 0 < size <= live_wallpaper.MAX_BYTES:
            raise ValueError("Wallpaper video is empty or larger than 2 GB")
        return resolved
    if size <= 0 or size > _MAX_BYTES:
        raise ValueError("Wallpaper file is empty or larger than 32 MB")
    return resolved


def _entry(data: object) -> dict | None:
    """One validated {'path', 'mode', 'dynamic'}, or None."""
    if (type(data) is not dict or not {"path", "mode"} <= set(data)
            or set(data) - {"path", "mode", "dynamic"}):
        return None
    path_val, mode = data["path"], data["mode"]
    dynamic = data.get("dynamic", False)
    if (type(path_val) is not str or type(mode) is not str or mode not in MODES
            or type(dynamic) is not bool):
        return None
    try:
        resolved = _validate_image(path_val)
    except (OSError, ValueError):
        return None
    return {"path": str(resolved), "mode": mode, "dynamic": dynamic}


def _read() -> tuple[dict | None, dict[str, object]]:
    """(picture of a version 1 file, raw pictures per rice)."""
    try:
        raw = preferences._checked_file(preferences._directory() / _FILE)
        data = json.loads(raw, object_pairs_hook=preferences._unique_json_object) if raw else None
    except (OSError, ValueError, UnicodeError, RecursionError, preferences.PreferenceError):
        return None, {}
    if type(data) is not dict:
        return None, {}
    if type(data.get("version")) is int and data["version"] == 1:
        return _entry({key: value for key, value in data.items() if key != "version"}), {}
    if data.get("version") == 2 and set(data) == {"version", "rices"} and type(data["rices"]) is dict:
        return None, data["rices"]
    return None, {}


def _write(rices: Mapping[str, object]) -> None:
    directory = preferences._directory()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".ricespice-wallpaper-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps({"version": 2, "rices": rices}, sort_keys=True).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, directory / _FILE)
    finally:
        Path(temporary).unlink(missing_ok=True)


def running_rice() -> str:
    """Id of the rice on screen: the live supervisor knows it best, then the environment."""
    from . import live
    try:
        active = live.request("status").get("active")
    except (OSError, ValueError, AttributeError, live.LiveError):
        active = None
    token = active if isinstance(active, str) and active else os.environ.get("RICEBOWL_DE_RECIPE")
    # An imported rice arrives as the path of its private file.
    return Path(token).stem if token else "classic"


def adopt(rice: str) -> None:
    """Give the one picture of a version 1 file to ``rice``, the rice it was chosen in."""
    shared, _rices = _read()
    if shared is not None:
        _write({rice: shared})


def load(rice: str | None = None) -> dict | None:
    """Saved {'path', 'mode', 'dynamic'} of ``rice`` (default: the running one), else None."""
    shared, rices = _read()
    return shared if shared is not None else _entry(rices.get(rice or running_rice()))


def save(path: str | Path | None, mode: str = "fill", *, dynamic: bool = False,
         rice: str | None = None) -> dict | None:
    """Persist the picture of one rice, or go back to its own one when path is None."""
    if mode not in MODES:
        raise ValueError("Unsupported wallpaper mode")
    if type(dynamic) is not bool:
        raise ValueError("dynamic must be a boolean")
    entry = None if path is None else {
        "path": str(_validate_image(path)), "mode": mode, "dynamic": dynamic}
    if entry is not None and live_wallpaper.is_video(entry["path"]):
        # Tells now, not at the next login, that a file cannot be played.
        live_wallpaper.poster(entry["path"])
    rice = rice or running_rice()
    _shared, rices = _read()
    rices = {name: value for name, value in rices.items() if name != rice}
    if entry is not None:
        rices[rice] = entry
    _write(rices)
    return entry


def resolve(default_path: Path, *, dark: bool | None = None,
            rice: str | None = None) -> tuple[Path, str]:
    """Return (image_path, swaybg_mode) honouring any valid user override."""
    override = load(rice)
    if override is not None:
        chosen = Path(override["path"])
        if live_wallpaper.is_video(chosen):
            still = live_wallpaper.still(chosen)
            return (still, override["mode"]) if still is not None else (default_path, "fill")
        if override.get("dynamic") and dark is not None:
            pair = DYNAMIC_PAIRS.get(chosen.stem)
            if pair is not None:
                partner_stem = pair[1] if dark else pair[0]
                for ext in (".jpg", ".jpeg", ".png", ".webp"):
                    candidate = BUNDLED_DIR / f"{partner_stem}{ext}"
                    if candidate.is_file():
                        chosen = candidate
                        break
        return chosen, override["mode"]
    return default_path, "fill"


def video_for(rice: str | None = None) -> Path | None:
    """The video ``rice`` plays as its wallpaper, or None for a still picture."""
    override = load(rice)
    if override is None or not live_wallpaper.is_video(override["path"]):
        return None
    return Path(override["path"])


def for_recipe(recipe: PanelRecipe, env: Mapping[str, str] | None = None) -> tuple[Path, str]:
    """(image, swaybg mode) ``recipe`` shows now, with its own picture and light/dark mode."""
    from . import meridian_appearance, recipes, ten_settings, window_chrome
    if window_chrome.uses_win10_theme(recipe):
        dark = bool(ten_settings.load_win10_prefs(env).get("dark_mode", True))
    else:
        dark = meridian_appearance.prefers_dark(recipe, env)
    return resolve(recipes.wallpaper_path(recipe), dark=dark, rice=recipe.recipe_id)
