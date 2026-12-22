"""Luna Fidelity 2.0 uses a private labwc theme without affecting other rices."""

from pathlib import Path
import unittest

from ricebowl.de import recipes
from ricebowl.de.window_chrome import labwc_chrome


ROOT = Path(__file__).resolve().parents[1] / "examples" / "wayland"


class LunaWindowFidelityTests(unittest.TestCase):
    def test_luna_titles_have_distinct_flat_active_inactive_colours(self):
        # labwc 0.7.x draws one flat title colour; gradients/button geometry
        # keys do not exist there and would be silently ignored.
        luna = recipes.parse((ROOT / "xp-luna-columns.json").read_bytes())
        chrome = labwc_chrome(luna)
        self.assertIsNotNone(chrome)
        self.assertIn("window.active.title.bg.color: #2259d6", chrome)
        self.assertIn("window.inactive.title.bg.color: #7a96df", chrome)
        self.assertIn("titlebar.height: 28", chrome)
        self.assertIn("border.width: 2", chrome)
        for dead in ("Gradient", "colorTo", "window.button.", "window.titlebar.padding"):
            self.assertNotIn(dead, chrome)
        self.assertEqual(chrome.count("window.active.title.bg.color:"), 1)

    def test_non_columns_and_legacy_rices_unchanged(self):
        regular = recipes.parse((ROOT / "xp-luna.json").read_bytes())
        self.assertIsNone(labwc_chrome(regular))
        # Other recipe-derived column themes must not inherit XP-specific hardcoded colors.
        another = recipes.parse((ROOT / "xp-luna-columns.json").read_bytes())
        from dataclasses import replace
        variant = replace(another, recipe_id="not-xp-luna")
        theme = labwc_chrome(variant)
        self.assertIn(f"window.active.title.bg.color: {another.menu_palette.header}", theme)
        self.assertNotIn("window.active.title.bg.color: #4b9bed", theme)

    def test_schema_14_menu_palette_reaches_title_bar_and_buttons(self):
        from dataclasses import replace
        old = recipes.parse((ROOT / "xp-luna.json").read_bytes())
        new = replace(old, schema_version=14, recipe_id="own-rice")
        theme, palette = labwc_chrome(new), old.menu_palette
        self.assertIn(f"window.active.title.bg.color: {palette.header}\n", theme)
        self.assertIn("window.active.button.unpressed.image.color: "
                      f"{palette.header_foreground}\n", theme)


if __name__ == "__main__":
    unittest.main()
