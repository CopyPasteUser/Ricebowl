"""Versioned, data-only active theme protocol (``active-theme.toml`` v1).

RiceBowl writes ``$XDG_CONFIG_HOME/ricebowl/active-theme.toml`` (owner-private,
atomic replacement) whenever the active rice or dark/light mode changes.
Companion Riceware apps and RiceBowl GTK tools watch this file with Linux
``inotify`` + ``eventfd`` (0 idle wakeups) so even a brand-new recipe created
from a mockup styles every app immediately without rebuilding anything.
"""

from __future__ import annotations

import os
import re
import stat
import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .recipes import PanelRecipe

FORMAT_VERSION = 1
MAX_BYTES = 8192

BUILTIN_RECIPES = frozenset({
    "classic",
    "chrome",
    "win10",
    "xp-luna",
    "xp-luna-columns",
    "meridian",
    "phantom",
})

VALID_BASE_THEMES = frozenset({"windows10", "xp-luna", "macos", "phantom"})
VALID_COLOR_MODES = frozenset({"dark", "light"})
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
PALETTE_COLOR_KEYS = (
    "surface",
    "surface_alt",
    "canvas",
    "text",
    "subtle",
    "accent",
    "accent_text",
    "border",
    "error",
)

# Built-in palettes matched to the existing RiceBowl / Riceware themes.
_BUILTIN_PALETTES: dict[tuple[str, str], dict[str, Any]] = {
    ("xp-luna", "light"): {
        "surface": "#ece9d8",
        "surface_alt": "#f5f3e7",
        "canvas": "#ffffff",
        "text": "#000000",
        "subtle": "#3c3c3c",
        "accent": "#316ac5",
        "accent_text": "#ffffff",
        "border": "#aca899",
        "error": "#b00020",
        "corner_radius": 3,
        "border_width": 1,
    },
    ("xp-luna", "dark"): {
        "surface": "#25272d",
        "surface_alt": "#2e313a",
        "canvas": "#17191f",
        "text": "#f0f2f5",
        "subtle": "#a6aebc",
        "accent": "#3b82f6",
        "accent_text": "#ffffff",
        "border": "#4d6b99",
        "error": "#ff6b6b",
        "corner_radius": 3,
        "border_width": 1,
    },
    ("windows10", "light"): {
        "surface": "#f3f3f3",
        "surface_alt": "#e6e6e6",
        "canvas": "#ffffff",
        "text": "#111111",
        "subtle": "#5c5c5c",
        "accent": "#0078d7",
        "accent_text": "#ffffff",
        "border": "#cccccc",
        "error": "#c42b1c",
        "corner_radius": 0,
        "border_width": 1,
    },
    ("windows10", "dark"): {
        "surface": "#202020",
        "surface_alt": "#2b2b2b",
        "canvas": "#191919",
        "text": "#ffffff",
        "subtle": "#a5a5a5",
        "accent": "#0078d7",
        "accent_text": "#ffffff",
        "border": "#3d3d3d",
        "error": "#ff6b6b",
        "corner_radius": 0,
        "border_width": 1,
    },
    ("macos", "light"): {
        "surface": "#ececec",
        "surface_alt": "#f4f4f5",
        "canvas": "#ffffff",
        "text": "#1d1d1f",
        "subtle": "#6e6e73",
        "accent": "#007aff",
        "accent_text": "#ffffff",
        "border": "#d1d1d6",
        "error": "#d70015",
        "corner_radius": 8,
        "border_width": 1,
    },
    ("macos", "dark"): {
        "surface": "#2a2a2c",
        "surface_alt": "#323234",
        "canvas": "#1e1e1e",
        "text": "#e8e8ea",
        "subtle": "#98989d",
        "accent": "#0a84ff",
        "accent_text": "#ffffff",
        "border": "#3d3d40",
        "error": "#ff453a",
        "corner_radius": 8,
        "border_width": 1,
    },
    ("phantom", "dark"): {
        "surface": "#0a0a0c",
        "surface_alt": "#141418",
        "canvas": "#0a0a0c",
        "text": "#ffffff",
        "subtle": "#b8b8c0",
        "accent": "#d90416",
        "accent_text": "#ffffff",
        "border": "#ffffff",
        "error": "#ff1f33",
        "corner_radius": 0,
        "border_width": 2,
    },
    ("phantom", "light"): {
        "surface": "#f5f5f5",
        "surface_alt": "#ffffff",
        "canvas": "#ffffff",
        "text": "#0a0a0c",
        "subtle": "#4a4a52",
        "accent": "#d90416",
        "accent_text": "#ffffff",
        "border": "#0a0a0c",
        "error": "#d90416",
        "corner_radius": 0,
        "border_width": 2,
    },
}


def active_theme_path(env: Mapping[str, str] | None = None) -> Path:
    """Return ``$XDG_CONFIG_HOME/ricebowl/active-theme.toml`` (or ``~/.config/...``)."""
    environ = os.environ if env is None else env
    raw = environ.get("XDG_CONFIG_HOME") or ""
    if raw and os.path.isabs(raw):
        base = Path(raw)
    else:
        home = environ.get("HOME") or str(Path.home())
        base = Path(home) / ".config"
    return base / "ricebowl" / "active-theme.toml"


def _parse_hex(value: str, fallback: str = "#202020") -> tuple[int, int, int]:
    cleaned = value.strip() if isinstance(value, str) else ""
    if not HEX_RE.match(cleaned):
        cleaned = fallback
    return int(cleaned[1:3], 16), int(cleaned[3:5], 16), int(cleaned[5:7], 16)


def _format_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _luminance(hex_color: str) -> float:
    r, g, b = (c / 255.0 for c in _parse_hex(hex_color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _blend(a: str, b: str, ratio_b: float) -> str:
    ra, ga, ba = _parse_hex(a)
    rb, gb, bb = _parse_hex(b)
    t = max(0.0, min(1.0, ratio_b))
    return _format_hex((
        round(ra * (1.0 - t) + rb * t),
        round(ga * (1.0 - t) + gb * t),
        round(ba * (1.0 - t) + bb * t),
    ))


def _toml_str(value: str) -> str:
    cleaned = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")
    cleaned = "".join(ch for ch in cleaned if ord(ch) >= 32)
    return f'"{cleaned}"'


def resolve_base_theme(recipe: PanelRecipe) -> str:
    """Map a recipe to one of the 4 supported native client layout families."""
    from . import taskotto

    wp = recipe.wallpaper or ""
    if recipe.recipe_id == "phantom" or wp.startswith("phantom"):
        return "phantom"
    if recipe.recipe_id in ("xp-luna", "xp-luna-columns") or taskotto.WALLPAPER_THEME.get(wp) == "xp-luna":
        return "xp-luna"
    if recipe.recipe_id == "meridian" or taskotto.WALLPAPER_THEME.get(wp) == "macos":
        return "macos"
    return "windows10"


def resolve_color_mode(recipe: PanelRecipe, env: Mapping[str, str] | None = None) -> str:
    """Resolve ``dark`` or ``light`` from the rice's settings or surface luminance."""
    base = resolve_base_theme(recipe)
    environ = os.environ if env is None else env
    if base == "phantom":
        scheme = environ.get("RICEBOWL_COLOR_SCHEME", "").strip().lower()
        if scheme == "prefer-light":
            return "light"
        return "dark"
    if base == "xp-luna":
        scheme = environ.get("RICEBOWL_COLOR_SCHEME", "").strip().lower()
        if scheme == "prefer-dark":
            return "dark"
        return "light"
    try:
        if recipe.recipe_id == "win10":
            from . import ten_settings
            return "dark" if ten_settings.load_win10_prefs(environ).get("dark_mode", True) else "light"
        if recipe.recipe_id == "meridian" or base == "macos":
            from . import meridian_appearance
            return "dark" if meridian_appearance.prefers_dark(recipe, environ) else "light"
    except Exception:  # noqa: BLE001 - fall back to recipe luminance
        pass
    surface = recipe.colors[0] if recipe.colors else "#202020"
    return "dark" if _luminance(surface) < 0.45 else "light"


def derive_palette(
    recipe: PanelRecipe,
    base_theme: str,
    color_mode: str,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return validated palette tokens for built-in or custom mockup recipes."""
    if recipe.recipe_id in BUILTIN_RECIPES:
        key = (base_theme, color_mode)
        if key not in _BUILTIN_PALETTES:
            key = (base_theme, "light" if base_theme == "xp-luna" else "dark")
        pal = dict(_BUILTIN_PALETTES[key])
        read_user_accent = env is None or bool(env.get("HOME") or env.get("XDG_CONFIG_HOME"))
        if read_user_accent:
            try:
                override_accent: str | None = None
                if base_theme == "macos":
                    from . import meridian_settings
                    override_accent = meridian_settings.load_appearance_accent(env)
                elif base_theme == "windows10":
                    from . import ten_settings
                    override_accent = ten_settings.load_win10_prefs(env).get("accent")
                if isinstance(override_accent, str) and HEX_RE.match(override_accent.strip()):
                    acc = override_accent.strip().lower()
                    pal["accent"] = acc
                    pal["accent_text"] = "#0a0a0c" if _luminance(acc) > 0.55 else "#ffffff"
            except Exception:  # noqa: BLE001 - fall back to default built-in accent
                pass
        return pal

    surface_raw, text_raw, accent_raw = recipe.colors
    surface = _format_hex(_parse_hex(surface_raw, "#202020"))
    text = _format_hex(_parse_hex(text_raw, "#f3f7fa"))
    accent = _format_hex(_parse_hex(accent_raw, "#0078d7"))

    if recipe.theme is not None:
        if HEX_RE.match(getattr(recipe.theme, "accent", "") or ""):
            accent = recipe.theme.accent.lower()
        if HEX_RE.match(getattr(recipe.theme, "surface", "") or ""):
            surface = recipe.theme.surface.lower()
        if HEX_RE.match(getattr(recipe.theme, "text", "") or ""):
            text = recipe.theme.text.lower()

    is_dark = color_mode == "dark"
    surface_alt = _blend(surface, "#ffffff" if is_dark else "#000000", 0.08)
    canvas = _blend(surface, "#000000" if is_dark else "#ffffff", 0.25 if is_dark else 0.70)
    subtle = _blend(text, surface, 0.45)
    border = _blend(surface, text, 0.25)
    accent_text = "#0a0a0c" if _luminance(accent) > 0.55 else "#ffffff"
    error = "#ff453a" if is_dark else "#d70015"

    corner_radius = 6
    if recipe.theme is not None and isinstance(getattr(recipe.theme, "radius", None), int):
        corner_radius = max(0, min(16, recipe.theme.radius))
    elif base_theme in ("phantom", "windows10"):
        corner_radius = 0
    elif base_theme == "xp-luna":
        corner_radius = 3

    border_width = 2 if base_theme == "phantom" else 1
    return {
        "surface": surface,
        "surface_alt": surface_alt,
        "canvas": canvas,
        "text": text,
        "subtle": subtle,
        "accent": accent,
        "accent_text": accent_text,
        "border": border,
        "error": error,
        "corner_radius": corner_radius,
        "border_width": border_width,
    }


def build_dict(recipe: PanelRecipe, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Build the validated in-memory dictionary matching ``active-theme.toml`` v1."""
    base_theme = resolve_base_theme(recipe)
    color_mode = resolve_color_mode(recipe, env)
    use_custom = recipe.recipe_id not in BUILTIN_RECIPES
    palette = derive_palette(recipe, base_theme, color_mode, env)
    return {
        "format_version": FORMAT_VERSION,
        "recipe_id": recipe.recipe_id,
        "name": recipe.name[:64],
        "base_theme": base_theme,
        "color_mode": color_mode,
        "use_custom_palette": use_custom,
        "palette": palette,
    }


def render(recipe: PanelRecipe, env: Mapping[str, str] | None = None) -> bytes:
    """Render deterministic, data-only ``active-theme.toml`` v1 bytes."""
    data = build_dict(recipe, env)
    pal = data["palette"]
    lines = [
        f"format_version = {FORMAT_VERSION}",
        f"recipe_id = {_toml_str(data['recipe_id'])}",
        f"name = {_toml_str(data['name'])}",
        f"base_theme = {_toml_str(data['base_theme'])}",
        f"color_mode = {_toml_str(data['color_mode'])}",
        f"use_custom_palette = {'true' if data['use_custom_palette'] else 'false'}",
        "",
        "[palette]",
    ]
    for key in PALETTE_COLOR_KEYS:
        lines.append(f"{key} = {_toml_str(pal[key])}")
    lines.append(f"corner_radius = {int(pal['corner_radius'])}")
    lines.append(f"border_width = {int(pal['border_width'])}")
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def sync(recipe: PanelRecipe | str, env: Mapping[str, str] | None = None) -> Path:
    """Atomically write owner-private ``active-theme.toml`` (0600) and return its path."""
    if isinstance(recipe, str):
        from . import recipes as recipes_mod
        loaded = recipes_mod.load(recipe)
    else:
        loaded = recipe
    payload = render(loaded, env)
    if len(payload) > MAX_BYTES:
        raise ValueError("active-theme.toml exceeds size limit")
    target = active_theme_path(env)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".active-theme-", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, target)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)
    try:
        from . import toolkit_bridge
        toolkit_bridge.sync_best_effort(build_dict(loaded, env), env)
    except Exception:  # noqa: BLE001 - toolkit bridge is strictly best-effort
        pass
    try:
        from . import browser_skins
        browser_skins.sync_if_enabled(loaded, env)
    except Exception:  # noqa: BLE001 - browser sync is strictly best-effort
        pass
    return target


def sync_best_effort(recipe: PanelRecipe | str, env: Mapping[str, str] | None = None) -> bool:
    """Write ``active-theme.toml`` without crashing callers on I/O or config errors."""
    try:
        sync(recipe, env)
        return True
    except Exception:  # noqa: BLE001 - best-effort sync must never break session/settings
        return False


def load_from(path: Path) -> dict[str, Any] | None:
    """Strictly load and validate an owner-private regular ``active-theme.toml``."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077
                    or info.st_size > MAX_BYTES):
                return None
            raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return None
        data = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if not isinstance(data, dict) or data.get("format_version") != FORMAT_VERSION:
        return None
    if data.get("base_theme") not in VALID_BASE_THEMES:
        return None
    if data.get("color_mode") not in VALID_COLOR_MODES:
        return None
    if not isinstance(data.get("recipe_id"), str) or not isinstance(data.get("name"), str):
        return None
    if not isinstance(data.get("use_custom_palette"), bool):
        return None
    pal = data.get("palette")
    if not isinstance(pal, dict):
        return None
    for key in PALETTE_COLOR_KEYS:
        val = pal.get(key)
        if not isinstance(val, str) or not HEX_RE.match(val):
            return None
    radius = pal.get("corner_radius")
    border_w = pal.get("border_width")
    if type(radius) is not int or not 0 <= radius <= 16:
        return None
    if type(border_w) is not int or not 1 <= border_w <= 3:
        return None
    return data


def load(env: Mapping[str, str] | None = None) -> dict[str, Any] | None:
    """Load and validate ``active-theme.toml`` for the current user."""
    return load_from(active_theme_path(env))
