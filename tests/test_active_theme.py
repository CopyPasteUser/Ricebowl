from __future__ import annotations

import dataclasses
import os
import tempfile
from pathlib import Path
from unittest import mock

from ricebowl.de import active_theme, gtk_theme_bridge, recipes, taskotto


def test_builtin_recipes_produce_valid_toml_without_custom_palette():
    for recipe_id, expected_base in (
        ("win10", "windows10"),
        ("xp-luna-columns", "xp-luna"),
        ("meridian", "macos"),
        ("phantom", "phantom"),
    ):
        recipe = recipes.load(recipe_id)
        data = active_theme.build_dict(recipe, env={})
        assert data["format_version"] == 1
        assert data["base_theme"] == expected_base
        assert data["use_custom_palette"] is False
        for key in active_theme.PALETTE_COLOR_KEYS:
            assert active_theme.HEX_RE.match(data["palette"][key]), (recipe_id, key)


def test_custom_recipe_enables_custom_palette_and_derives_colors():
    base = recipes.load("classic")
    custom = dataclasses.replace(
        base,
        recipe_id="cyber-mint",
        name="Cyber Mint",
        wallpaper=None,
        colors=("#101820", "#e6f7f2", "#00d4a0"),
        theme=None,
    )
    data = active_theme.build_dict(custom, env={})
    assert data["use_custom_palette"] is True
    assert data["color_mode"] == "dark"
    assert data["palette"]["surface"] == "#101820"
    assert data["palette"]["accent"] == "#00d4a0"
    assert data["palette"]["accent_text"] == "#0a0a0c"
    css = gtk_theme_bridge.build_css(data).decode("utf-8")
    assert "#101820" in css
    assert "#00d4a0" in css


def test_sync_and_load_roundtrip_and_rejects_unsafe_files():
    with tempfile.TemporaryDirectory() as tmp:
        env = {"XDG_CONFIG_HOME": tmp, "HOME": tmp}
        out = active_theme.sync("phantom", env=env)
        assert out == Path(tmp) / "ricebowl" / "active-theme.toml"
        assert (out.stat().st_mode & 0o777) == 0o600
        loaded = active_theme.load(env)
        assert loaded is not None
        assert loaded["base_theme"] == "phantom"
        assert loaded["color_mode"] == "dark"
        assert loaded["palette"]["accent"] == "#d90416"

        # Group-readable file must be rejected.
        out.chmod(0o640)
        assert active_theme.load_from(out) is None
        out.chmod(0o600)

        # Symlink must be rejected.
        link = Path(tmp) / "link.toml"
        link.symlink_to(out)
        assert active_theme.load_from(link) is None

        # Oversized file must be rejected.
        big = Path(tmp) / "big.toml"
        big.write_bytes(b"#" * (active_theme.MAX_BYTES + 10))
        big.chmod(0o600)
        assert active_theme.load_from(big) is None


def test_taskotto_bridge_handles_phantom():
    phantom = recipes.load("phantom")
    text = taskotto.render(phantom).decode("utf-8")
    assert 'base_theme = "phantom"' in text
    assert 'accent = "#d90416"' in text
    assert "surface =" not in text
    assert "text =" not in text
    assert "mode =" not in text
    assert taskotto.color_mode(phantom, {}) == "dark"


def test_gtk_theme_bridge_phantom_css_uses_square_borders():
    data = active_theme.build_dict(recipes.load("phantom"), env={})
    css = gtk_theme_bridge.build_css(data).decode("utf-8")
    assert "border-radius: 0px;" in css
    assert "2px solid" in css


def test_gtk_theme_bridge_css_parses_cleanly_for_all_rices_and_modes():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    for base in ("macos", "windows10", "xp-luna", "phantom"):
        for mode in ("dark", "light"):
            theme = {
                "format_version": 1,
                "base_theme": base,
                "color_mode": mode,
                "palette": dict(active_theme._BUILTIN_PALETTES[(base, mode)]),
            }
            provider = Gtk.CssProvider()
            errors: list[str] = []
            provider.connect("parsing-error", lambda _p, _s, err: errors.append(err.message))
            provider.load_from_data(gtk_theme_bridge.build_css(theme))
            assert errors == [], (base, mode, errors)


def test_refresh_current_always_syncs_active_theme_without_session_env():
    from ricebowl.de import riceprofile
    with tempfile.TemporaryDirectory() as tmp:
        env = {"XDG_CONFIG_HOME": tmp, "HOME": tmp}
        with mock.patch("ricebowl.de.ten_settings.load_win10_prefs", return_value={"dark_mode": False}):
            riceprofile.refresh_current(recipes.load("win10"), env=env)
        loaded = active_theme.load(env)
        assert loaded is not None
        assert loaded["base_theme"] == "windows10"
        assert loaded["color_mode"] == "light"
