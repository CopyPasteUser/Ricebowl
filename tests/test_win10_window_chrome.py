"""Windows 10 window frames: session start, theme files and the live change."""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import lock, recipes, rust_supervisor, session, ten_chrome, window_chrome


class Win10ChromeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.runtime = root / "run"
        self.runtime.mkdir(mode=0o700)
        self.prefs = root / "config/ricebowl/win10_prefs.json"
        (root / "config").mkdir(mode=0o700)
        self.prefs.parent.mkdir(mode=0o700)
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root / "config"), "HOME": str(root)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.recipe = recipes.load("win10")

    def save(self, **values) -> None:
        self.prefs.write_text(json.dumps(values), encoding="utf-8")

    def config(self) -> Path:
        return session._custom_labwc_config(self.recipe, str(self.runtime))

    def test_session_starts_with_the_private_theme_and_saved_colours(self):
        self.save(dark_mode=False, titlebar_accent=True, accent="#107c10")
        config = self.config()
        self.assertIn("<name>RiceBowl-Ten</name>", (config / "rc.xml").read_text())
        chrome = (config / "themerc-override").read_text()
        self.assertIn("window.active.title.bg.color: #107c10\n", chrome)
        self.assertIn("window.active.label.text.color: #ffffff\n", chrome)
        theme = config / "share/themes/RiceBowl-Ten/openbox-3"
        self.assertEqual({path.name for path in theme.iterdir()}, set(ten_chrome.theme_files()))

    def test_only_keys_known_to_every_supported_labwc_are_written(self):
        for dark in (False, True):
            for accent in (False, True):
                keys = window_chrome.themerc_keys(ten_chrome.themerc(dark=dark, titlebar_accent=accent))
                self.assertLessEqual(set(keys), window_chrome.LABWC_THEMERC_KEYS)
                self.assertEqual(len(keys), len(set(keys)))

    def test_text_stays_readable_on_a_light_accent(self):
        self.assertIn("window.active.label.text.color: #111111\n",
                      ten_chrome.themerc(titlebar_accent=True, accent="#ffb900"))

    def test_a_broken_accent_never_reaches_the_theme_file(self):
        self.save(accent="#12\nborder.width: 90")
        self.assertEqual(ten_chrome.options()["accent"], "#0078d7")

    def test_glyphs_are_square_and_survive_the_xbm_bit_order(self):
        for name, rows in ten_chrome.GLYPHS.items():
            self.assertEqual({len(row) for row in rows} | {len(rows)}, {10}, name)
            data = [int(value, 16) for value in re.findall(r"0x[0-9a-f]{2}", ten_chrome.xbm(name, rows))]
            back = tuple("".join("#" if data[y * 2 + x // 8] >> (x % 8) & 1 else "." for x in range(10))
                         for y in range(10))
            self.assertEqual(back, rows)

    def test_live_change_rewrites_only_the_colours(self):
        self.save(dark_mode=True)
        config = self.config()
        rc = (config / "rc.xml").read_text()
        env = {**os.environ, "RICEBOWL_DE_SESSION_CONFIG": str(config)}
        with mock.patch.object(rust_supervisor, "_reconfigure") as reload:
            self.assertFalse(ten_chrome.refresh(env))
            reload.assert_not_called()
            self.save(dark_mode=False)
            self.assertTrue(ten_chrome.refresh(env))
            reload.assert_called_once()
        self.assertIn("window.active.title.bg.color: #ffffff\n", (config / "themerc-override").read_text())
        self.assertEqual((config / "rc.xml").read_text(), rc)

    def test_other_rices_and_missing_sessions_are_left_alone(self):
        self.assertFalse(ten_chrome.refresh({"RICEBOWL_DE_RECIPE": "win10"}))
        config = session._custom_labwc_config(recipes.load("meridian"), str(self.runtime))
        before = (config / "themerc-override").read_text()
        env = {"RICEBOWL_DE_SESSION_CONFIG": str(config), "RICEBOWL_DE_RECIPE": "win10"}
        self.assertFalse(ten_chrome.refresh(env))
        self.assertFalse(window_chrome.session_shows_win10(env))
        self.assertEqual((config / "themerc-override").read_text(), before)

    def test_lock_screen_shows_the_win10_page_over_the_desktop_wallpaper(self):
        env = {**os.environ, "RICEBOWL_DE_SESSION_CONFIG": str(self.config())}
        argv = lock.native_lock_argv("riceplate-native", env)
        self.assertEqual(argv[:4], ["riceplate-native", "--lock", "--recipe", "win10"])
        self.assertEqual(Path(argv[argv.index("--wallpaper") + 1]), recipes.wallpaper_path(self.recipe))
        chosen = recipes.wallpaper_path(self.recipe).with_name("ten-blue.jpg")
        with mock.patch("ricebowl.de.wallpaper_prefs.resolve", return_value=(chosen, "fill")):
            self.assertIn(str(chosen), lock.native_lock_argv("riceplate-native", env))



if __name__ == "__main__":
    unittest.main()
