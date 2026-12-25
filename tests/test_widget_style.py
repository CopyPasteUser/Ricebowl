"""Desktop widget style (meridian | luna | cobalt) is validated recipe data."""

import json
import unittest
from pathlib import Path

from ricebowl.de import creator_contract, drafts, recipes, review

EXAMPLES = Path(__file__).parent.parent / "examples/wayland"


def _manifest(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def _recipe(name):
    return recipes.parse((EXAMPLES / f"{name}.json").read_bytes())


class WidgetStyleTests(unittest.TestCase):
    def test_shipped_rices_choose_their_own_widget_look(self):
        self.assertEqual(_recipe("win10").composition.widget_style,
                         "cobalt")
        self.assertEqual(
            _recipe("xp-luna-columns").composition.widget_style,
            "luna")
        meridian = _recipe("meridian")
        self.assertEqual(meridian.composition.widget_style, "meridian")
        cobalt = _recipe("win10").composition
        self.assertEqual([w.kind for w in cobalt.widgets],
                         ["digital-clock", "calendar", "vitals", "media", "weather",
                          "storage", "net-speed", "notes", "timer", "updates"])
        self.assertEqual(cobalt.default_off_widgets,
                         ("weather-tile", "storage-tile", "net-tile",
                          "notes-tile", "timer-tile", "updates-tile"))
        self.assertEqual(meridian.composition.default_off_widgets,
                         ("weather", "storage", "net-speed", "notes", "timer", "updates"))

    def test_unknown_style_and_old_schema_are_rejected(self):
        for bad in ("neon", "Luna", "", None, 3, ["luna"]):
            data = _manifest("win10")
            data["composition"]["widget_style"] = bad
            with self.assertRaises(recipes.RecipeError, msg=repr(bad)):
                recipes.parse(json.dumps(data).encode())
        data = _manifest("win10")
        data["schema_version"] = 8
        with self.assertRaises(recipes.RecipeError):
            recipes.parse(json.dumps(data).encode())

    def test_style_round_trips_through_the_review_manifest(self):
        recipe = _recipe("win10")
        self.assertEqual(review._manifest(recipe)["composition"]["widget_style"], "cobalt")
        meridian = _recipe("meridian")
        self.assertNotIn("widget_style", review._manifest(meridian)["composition"])

    def test_creator_may_edit_only_known_styles(self):
        self.assertIn("/composition/widget_style", creator_contract.EDITABLE_PATHS)
        for style in recipes.DESKTOP_WIDGET_STYLES:
            self.assertTrue(drafts._allowed_value("/composition/widget_style", style, 14))
        for bad in ("neon", 1, None):
            self.assertFalse(drafts._allowed_value("/composition/widget_style", bad, 14))
        self.assertFalse(drafts._allowed_value("/composition/widget_style", "luna", 8))


if __name__ == "__main__":
    unittest.main()
