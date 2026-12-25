"""Versioned, data-only bridge from a RicePlate panel recipe to Taskotto.

The desktop recipe itself is JSON and must not be passed to Taskotto's TOML
loader. Export a small, validated appearance-only file instead; Taskotto is
optional and does not need to be installed to create the file.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

from .recipes import PanelRecipe, _write_private_new, load


FORMAT_VERSION = 1

# Only explicit, supported background identifiers may select a visual family.
# Generic/custom panel-only recipes stay on Taskotto's independent base UI.
WALLPAPER_THEME = {
    "aero-seven-blue": "windows7",
    "aero-seven-night": "windows7",
    "luna-hills": "xp-luna",
    "classic-teal": "windows98",
    "ten-blue": "windows10",
    "ten-midnight": "windows10",
    "chrome-pastel": "chromeos",
    "frutiger-future": "frutiger-aero",
    "aurora-day": "macos",
    "aurora-night": "macos",
    "meridian-day": "macos",
    "meridian-night": "macos",
}


def color_mode(recipe: PanelRecipe, env: Mapping[str, str] | None = None) -> str:
    """"dark" or "light" as the rice's own setting says; "auto" when unknown.

    Win10 follows its Settings dark mode switch (dark by default), Meridian its
    appearance preference. XP Luna and every other rice stay light.
    """
    env = os.environ if env is None else env
    try:
        if recipe.recipe_id == "phantom":
            return "dark"
        if recipe.recipe_id == "win10":
            from . import ten_settings

            return "dark" if ten_settings.load_win10_prefs(env).get("dark_mode", True) else "light"
        if WALLPAPER_THEME.get(recipe.wallpaper) == "macos":
            from . import meridian_appearance

            return "dark" if meridian_appearance.prefers_dark(recipe, env) else "light"
    except Exception:  # noqa: BLE001 - a broken preference file must not block the handoff
        return "auto"
    return "light"


# Looks that ship both a light and a dark palette in Taskotto. For these the
# handoff must NOT bake surface/text/mode: the app follows the live desktop
# colour scheme and picks its own palette (a baked light surface made the
# window white on a dark desktop, and froze the mode at session start).
FOLLOWS_SCHEME = frozenset({"macos", "windows10", "phantom"})


def render(recipe: PanelRecipe, env: Mapping[str, str] | None = None) -> bytes:
    """Return a deterministic Taskotto v1 TOML handoff; never embed commands."""
    if recipe.recipe_id == "phantom":
        base = "phantom"
    else:
        base = WALLPAPER_THEME.get(recipe.wallpaper, "chromeos" if recipe.recipe_id == "chrome" else "system")
    name = f"RiceBowl: {recipe.name}"
    # The validated RicePlate name is intentionally bounded by its own schema.
    if len(name) > 64 or any(ord(char) < 32 for char in name):
        raise ValueError("RicePlate recipe name cannot fit in Taskotto's 64-char field")
    background, foreground, active = recipe.colors
    if base == "win10":
        try:
            from . import ten_settings
            saved = str(ten_settings.load_win10_prefs().get("accent", "")).strip()
            if len(saved) == 7 and saved.startswith("#"):
                active = saved
        except Exception:  # noqa: BLE001 - fall back to recipe accent
            pass
    lines = [
        f"format_version = {FORMAT_VERSION}",
        f"name = {json.dumps(name, ensure_ascii=True)}",
        f"base_theme = {json.dumps(base)}",
        "",
        "[appearance]",
        f"accent = {json.dumps(active)}",
    ]
    if base not in FOLLOWS_SCHEME:
        lines += [
            f"surface = {json.dumps(background)}",
            f"text = {json.dumps(foreground)}",
        ]
    lines.append("navigation = \"auto\"")
    if base not in FOLLOWS_SCHEME:
        lines.append(f"mode = {json.dumps(color_mode(recipe, env))}")
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def export(token: str, destination: Path) -> PanelRecipe:
    """Validate RicePlate input and atomically create a new owner-only TOML."""
    recipe = load(token)
    _write_private_new(destination, render(recipe), suffix=".toml")
    return recipe
