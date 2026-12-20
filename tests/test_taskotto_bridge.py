"""Contract tests for RiceBowl's optional Taskotto v1 TOML handoff."""

import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import recipes, taskotto


FIXTURE = Path(__file__).parent / "fixtures/taskotto-classic-v1.toml"


class TaskottoBridgeTests(unittest.TestCase):
    def test_classic_fixture_is_reproducible_versioned_data(self):
        content = taskotto.render(recipes.load("classic"))
        self.assertEqual(content, FIXTURE.read_bytes())
        self.assertIn(b"format_version = 1\n", content)
        self.assertIn(b'base_theme = "system"\n', content)
        self.assertIn(b'accent = "#4179aa"\n', content)
        self.assertIn(b'surface = "#203c59"\n', content)
        self.assertIn(b'text = "#f3f7fa"\n', content)

    def test_scheme_capable_looks_bake_no_colors_or_mode(self):
        generic = recipes.load("classic")
        for wallpaper in ("meridian-night", "meridian-day", "ten-blue", "ten-midnight"):
            text = taskotto.render(dataclasses.replace(generic, wallpaper=wallpaper)).decode()
            for key in ("surface", "text", "mode"):
                self.assertNotIn(f"{key} =", text, wallpaper)
            self.assertIn("accent =", text)
        luna = taskotto.render(dataclasses.replace(generic, wallpaper="luna-hills")).decode()
        self.assertIn("surface =", luna)

    def test_color_mode_follows_each_rices_own_setting(self):
        generic = recipes.load("classic")
        win10 = dataclasses.replace(generic, recipe_id="win10")
        with mock.patch("ricebowl.de.ten_settings.load_win10_prefs",
                        return_value={"dark_mode": True}):
            self.assertEqual(taskotto.color_mode(win10, {}), "dark")
        with mock.patch("ricebowl.de.ten_settings.load_win10_prefs",
                        return_value={"dark_mode": False}):
            self.assertEqual(taskotto.color_mode(win10, {}), "light")
        meridian = dataclasses.replace(generic, wallpaper="meridian-night")
        with mock.patch("ricebowl.de.meridian_appearance.prefers_dark", return_value=True):
            self.assertEqual(taskotto.color_mode(meridian, {}), "dark")
        with mock.patch("ricebowl.de.meridian_appearance.prefers_dark", side_effect=OSError):
            self.assertEqual(taskotto.color_mode(meridian, {}), "auto")
        luna = dataclasses.replace(generic, wallpaper="luna-hills")
        self.assertEqual(taskotto.color_mode(luna, {}), "light")

    def test_only_known_wallpapers_select_historical_rice(self):
        generic = recipes.load("classic")
        for wallpaper, theme in taskotto.WALLPAPER_THEME.items():
            recipe = dataclasses.replace(generic, wallpaper=wallpaper)
            self.assertIn(f'base_theme = "{theme}"\n'.encode(), taskotto.render(recipe))
        self.assertIn(b'base_theme = "chromeos"\n', taskotto.render(recipes.load("chrome")))
        self.assertIn(b'base_theme = "system"\n', taskotto.render(
            dataclasses.replace(generic, wallpaper=None)))

    def test_export_is_owner_only_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "taskotto-rice.toml"
            result = taskotto.export("classic", output)
            self.assertEqual(result.recipe_id, "classic")
            self.assertEqual(output.read_bytes(), FIXTURE.read_bytes())
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                taskotto.export("chrome", output)
            self.assertEqual(output.read_bytes(), FIXTURE.read_bytes())
            with self.assertRaisesRegex(recipes.RecipeError, "absolute .toml"):
                taskotto.export("classic", Path("relative.toml"))

    def test_cli_exports_and_rejects_incompatible_options(self):
        from ricebowl.cli import main
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.toml"
            with mock.patch("builtins.print"):
                self.assertEqual(main(["de", "taskotto-export", "--recipe", "classic",
                                       "--output", str(path)]), 0)
            self.assertEqual(path.read_bytes(), FIXTURE.read_bytes())
            with mock.patch("sys.stderr"):
                self.assertEqual(main(["de", "taskotto-export", "--recipe", "classic",
                                       "--output", str(path), "--nested"]), 1)
                self.assertEqual(main(["de", "taskotto-export", "--recipe", "classic",
                                       "--output", str(path)]), 1)


if __name__ == "__main__":
    unittest.main()
