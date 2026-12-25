"""The Windows 10 rice themes GTK programs inside its own session only."""

import stat
import tempfile
import unittest
from pathlib import Path

from ricebowl.de import meridian_appearance, recipes, ten_appearance, ten_settings, window_chrome


def nothing(_name):
    return None


class TenAppearance(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.config = self.home / "session"
        self.config.mkdir(mode=0o700)
        self.env = {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / "config"),
                    "XDG_CONFIG_DIRS": "/etc/xdg"}

    def prepare(self, env=None):
        return meridian_appearance.prepare(
            self.config, recipes.load("win10"), env or self.env, which=nothing)

    def css(self, version="3.0"):
        return (window_chrome.private_data_dir(self.config) / "themes" / ten_appearance.THEME_NAME
                / f"gtk-{version}" / "gtk.css").read_text(encoding="utf-8")

    def test_the_session_gets_a_private_theme_and_every_variable_comes_back(self):
        values = self.prepare()
        self.assertEqual(values["GTK_THEME"], ten_appearance.THEME_NAME)
        self.assertLessEqual(set(values), set(meridian_appearance.MANAGED))
        applied = meridian_appearance.environment(self.env, values)
        self.assertEqual(meridian_appearance.environment(applied, {}), self.env)
        for path in self.config.rglob("*"):
            if path.is_symlink():   # the read-only shipped cursor theme
                self.assertEqual(path.name, "RiceBowl-Win10-Cursors")
                continue
            self.assertFalse(stat.S_IMODE(path.lstat().st_mode) & 0o077, path)
        self.assertEqual(values["XCURSOR_THEME"], "RiceBowl-Win10-Cursors")
        self.assertFalse((self.home / "config" / "gtk-3.0").exists())
        ini = (self.config / "ten-gtk" / "gtk-3.0" / "settings.ini").read_text(encoding="utf-8")
        self.assertIn(f"gtk-icon-theme-name={ten_appearance.TEN_ICON_THEME_NAME}", ini)
        installed_icon = (
            window_chrome.private_data_dir(self.config)
            / "icons" / ten_appearance.TEN_ICON_THEME_NAME / "index.theme"
        )
        self.assertTrue(installed_icon.is_file())

    def test_the_theme_follows_mode_and_accent_without_a_new_session(self):
        values = self.prepare()
        env = {**self.env, **values, "RICEBOWL_DE_SESSION_CONFIG": str(self.config)}
        self.assertIn("#0078d7", self.css())
        self.assertIn("gtk-contained-dark.css", self.css())
        changed = {"dark_mode": False, "accent": "#ffb900"}
        self.assertTrue(ten_appearance.refresh(changed, env))
        for version in ("3.0", "4.0"):
            self.assertIn("#ffb900", self.css(version))
            self.assertNotIn("dark.css", self.css(version))
        # Another rice's session is never touched.
        self.assertFalse(ten_appearance.refresh(changed, {**env, "GTK_THEME": "RiceBowl-Meridian"}))
        self.assertFalse(ten_appearance.refresh(changed, self.env))

    def test_high_contrast_wins(self):
        self.assertNotIn("GTK_THEME", self.prepare({**self.env, "GTK_THEME": "HighContrast"}))

    def test_every_colour_word_is_filled_in_and_text_stays_readable(self):
        for dark in (True, False):
            for _name, accent in ten_settings.WIN10_ACCENTS:
                for gtk4 in (False, True):
                    css = ten_appearance.stylesheet(
                        {"dark_mode": dark, "accent": accent}, gtk4=gtk4)
                    body = css.split("\n", 2)[2]
                    self.assertNotRegex(body, r"\b[A-Z]{3,}\b")
                    self.assertEqual(body.count("{"), body.count("}"))
            palette = ten_appearance._PALETTES[dark]
            for ink, page in (("INK", "MENU"), ("INK", "MENUHOVER"), ("INK", "PAGE"),
                              ("MUTED", "BASE")):
                self.assertGreaterEqual(
                    ten_settings.contrast(palette[ink], palette[page]), 4.5, (dark, ink, page))

    def test_a_damaged_accent_falls_back(self):
        css = ten_appearance.stylesheet({"accent": "red; } * { color: blue"})
        self.assertIn("#0078d7", css)
        self.assertNotIn("color: blue", css)

    def test_gtk_accepts_the_stylesheet(self):
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk
        except (ImportError, ValueError):
            self.skipTest("GTK 3 is not installed")
        for dark in (True, False):
            provider = Gtk.CssProvider()
            errors = []
            provider.connect("parsing-error", lambda _p, _s, error: errors.append(error.message))
            css = ten_appearance.stylesheet({"dark_mode": dark, "accent": "#0078d7"})
            try:
                provider.load_from_data(css.encode())
            except Exception as error:  # GLib.Error
                errors.append(str(error))
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
