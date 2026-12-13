"""Meridian GTK3/GTK4 control rules (S10.4): present, balanced and free of unfilled placeholders."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = [ROOT / "assets/themes" / theme / folder / "gtk.css"
         for theme in ("RiceBowl-Meridian", "RiceBowl-Meridian-Dark")
         for folder in ("gtk-3.0", "gtk-4.0")]


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parts[-3]}/{p.parts[-2]}")
def test_controls_block_is_complete(path):
    css = path.read_text(encoding="utf-8")
    assert "Meridian controls" in css
    assert css.count("{") == css.count("}")
    assert not re.search(r"\{[a-z_]+\}", css), "unfilled palette placeholder"
    for needle in ("scrollbar slider", "switch slider", "tooltip", ".linked > button:checked",
                   "entry:focus", "scale trough"):
        assert needle in css, needle
    menu = "popover > contents" if "gtk-4.0" in str(path) else "menuitem:hover"
    assert menu in css


def test_dark_and_light_differ_in_control_colours():
    light = FILES[0].read_text(encoding="utf-8")
    dark = FILES[2].read_text(encoding="utf-8")
    assert "#ffffff; color: #1c222b;" in light.split("Meridian controls")[1]
    assert "#3a4150" in dark.split("Meridian controls")[1]
