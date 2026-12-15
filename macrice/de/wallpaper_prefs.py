"""Owner-private Wayland desktop wallpaper override for RiceBowl (Milestone 2).

Stores an optional user-selected wallpaper path and swaybg scaling mode under
RiceBowl's private configuration directory (never touches XFCE or ~/.config).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import preferences

_FILE = "ricespice-wallpaper.json"
MODES = ("fill", "fit", "stretch", "center", "tile")
_EXTENSIONS = frozenset((".jpg", ".jpeg", ".png", ".webp"))
_MAX_BYTES = 32 * 1024 * 1024
BUNDLED_DIR = Path(__file__).resolve().parents[2] / "assets" / "wallpapers"

_BUNDLED_LABELS = {
    "luna-hills": "Luna Hills (XP Luna)",
    "classic-teal": "Classic Teal",
    "aero-seven-blue": "Aero Seven Blue",
    "aero-seven-night": "Aero Seven Night",
    "aurora-day": "Aurora Day",
    "aurora-night": "Aurora Night",
    "chrome-pastel": "Chrome Pastel",
    "frutiger-future": "Frutiger Future",
    "ten-blue": "Ten Blue",
    "ten-midnight": "Ten Midnight",
    "meridian-day": "Meridian Day",
    "meridian-night": "Meridian Night",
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


def _validate_image(path: str | Path) -> Path:
    raw = Path(path)
    if not raw.is_absolute():
        raise ValueError("Wallpaper path must be absolute")
    resolved = raw.resolve(strict=True)
    if not resolved.is_file() or resolved.suffix.lower() not in _EXTENSIONS:
        raise ValueError("Wallpaper must be a PNG, JPEG or WebP image file")
    size = resolved.stat().st_size
    if size <= 0 or size > _MAX_BYTES:
        raise ValueError("Wallpaper file is empty or larger than 32 MB")
    return resolved


def load() -> dict | None:
    """Return {'path': str, 'mode': str} if a valid override is saved, else None."""
    try:
        raw = preferences._checked_file(preferences._directory() / _FILE)
    except (OSError, ValueError, preferences.PreferenceError):
        return None
    if raw is None:
        return None
    try:
        data = json.loads(raw, object_pairs_hook=preferences._unique_json_object)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if (type(data) is not dict or data.get("version") != 1
            or not ({"version", "path", "mode"} <= set(data))
            or (set(data) - {"version", "path", "mode", "dynamic"})):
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


def save(path: str | Path | None, mode: str = "fill", *, dynamic: bool = False) -> dict | None:
    """Persist a private wallpaper override, or clear it when path is None."""
    if mode not in MODES:
        raise ValueError("Unsupported wallpaper mode")
    if type(dynamic) is not bool:
        raise ValueError("dynamic must be a boolean")
    directory = preferences._directory()
    target = directory / _FILE
    if path is None:
        try:
            target.unlink()
        except FileNotFoundError:
            pass
        return None
    resolved = _validate_image(path)
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    payload = {"version": 1, "path": str(resolved), "mode": mode, "dynamic": dynamic}
    fd, temporary = tempfile.mkstemp(prefix=".ricespice-wallpaper-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps(payload, sort_keys=True).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"path": str(resolved), "mode": mode, "dynamic": dynamic}


def resolve(default_path: Path, *, dark: bool | None = None) -> tuple[Path, str]:
    """Return (image_path, swaybg_mode) honouring any valid user override."""
    override = load()
    if override is not None:
        chosen = Path(override["path"])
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
