"""Tests for the Qt5/Qt6 (qt5ct/qt6ct) and GTK4/Libadwaita theme bridge."""

from __future__ import annotations

import configparser
from pathlib import Path

from ricebowl.de import active_theme, toolkit_bridge


def _balanced_braces(css: str) -> bool:
    depth = 0
    for ch in css:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def test_qt_palette_has_20_roles_per_group() -> None:
    theme = {
        "base_theme": "macos",
        "color_mode": "dark",
        "palette": {
            "surface": "#2a2a2c",
            "surface_alt": "#323234",
            "canvas": "#1e1e1e",
            "text": "#e8e8ea",
            "subtle": "#98989d",
            "accent": "#8f5bd6",
            "accent_text": "#ffffff",
            "border": "#3d3d40",
            "error": "#ff453a",
            "corner_radius": 8,
            "border_width": 1,
        },
    }
    text = toolkit_bridge.render_qt_palette(theme)
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    assert parser.has_section("ColorScheme")
    for key in ("active_colors", "disabled_colors", "inactive_colors"):
        colors = [item.strip() for item in parser.get("ColorScheme", key).split(",")]
        assert len(colors) == 20, f"{key} had {len(colors)} entries"
        assert all(c.startswith("#ff") and len(c) == 9 for c in colors)
    assert "#ff8f5bd6" in parser.get("ColorScheme", "active_colors")


def test_gtk4_css_balanced_for_phantom_and_meridian() -> None:
    for base, mode, radius in (("phantom", "dark", 0), ("macos", "light", 8)):
        css = toolkit_bridge.render_gtk4_css({
            "base_theme": base,
            "color_mode": mode,
            "palette": {
                "surface": "#0a0a0c" if mode == "dark" else "#ececec",
                "surface_alt": "#141418" if mode == "dark" else "#f4f4f5",
                "canvas": "#0a0a0c" if mode == "dark" else "#ffffff",
                "text": "#ffffff" if mode == "dark" else "#1d1d1f",
                "accent": "#d90416" if base == "phantom" else "#007aff",
                "accent_text": "#ffffff",
                "border": "#ffffff" if base == "phantom" else "#d1d1d6",
                "error": "#ff1f33",
                "corner_radius": radius,
                "border_width": 2 if base == "phantom" else 1,
            },
        })
        assert "@define-color window_bg_color" in css
        assert "@define-color accent_bg_color" in css
        assert _balanced_braces(css)


def test_active_theme_sync_writes_qt_and_gtk4_private_files(tmp_path: Path) -> None:
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    active_theme.sync("phantom", env=env)
    qt_path = toolkit_bridge.qt_palette_path(env)
    gtk4_path = toolkit_bridge.gtk4_css_path(env)
    assert qt_path.is_file()
    assert gtk4_path.is_file()
    assert (qt_path.stat().st_mode & 0o777) == 0o600
    assert (gtk4_path.stat().st_mode & 0o777) == 0o600
    assert "#ffd90416" in qt_path.read_text(encoding="utf-8")
    assert "#d90416" in gtk4_path.read_text(encoding="utf-8")
