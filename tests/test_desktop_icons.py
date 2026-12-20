"""Custom Desktop icons: the bounded picture map written by `de desktop-icon`."""
import json
import tempfile
import unittest
from pathlib import Path

from ricebowl.de import desktop_icons


class DesktopIconMapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {"XDG_CONFIG_HOME": self.tmp.name, "HOME": self.tmp.name}
        self.picture = Path(self.tmp.name) / "star.png"
        self.picture.write_bytes(b"\x89PNG\r\n\x1a\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_and_reset_round_trip(self):
        item = Path("/home/u/Desktop/Report.txt")
        desktop_icons.set_icon(item, self.picture, self.env)
        self.assertEqual(desktop_icons.load(self.env), {str(item): str(self.picture)})
        raw = json.loads(desktop_icons.config_path(self.env).read_text())
        self.assertEqual(raw["version"], 1)
        desktop_icons.set_icon(item, None, self.env)
        self.assertEqual(desktop_icons.load(self.env), {})

    def test_rejects_non_pictures_and_relative_paths(self):
        item = Path("/home/u/Desktop/x")
        script = Path(self.tmp.name) / "run.sh"
        script.write_text("#!/bin/sh")
        with self.assertRaises(ValueError):
            desktop_icons.set_icon(item, script, self.env)
        with self.assertRaises(ValueError):
            desktop_icons.set_icon(item, Path("star.png"), self.env)
        with self.assertRaises(ValueError):
            desktop_icons.set_icon(item, Path(self.tmp.name) / "missing.png", self.env)

    def test_malformed_or_foreign_files_load_empty(self):
        path = desktop_icons.config_path(self.env)
        path.parent.mkdir(parents=True)
        path.write_text('{"version": 2, "icons": {"/a": "/b.png"}}')
        self.assertEqual(desktop_icons.load(self.env), {})
        path.write_text('{"version": 1, "icons": {"/a": "/b.exe", "rel": "/c.png", "/d": "/e.svg"}}')
        self.assertEqual(desktop_icons.load(self.env), {"/d": "/e.svg"})
        path.write_text("not json")
        self.assertEqual(desktop_icons.load(self.env), {})


class IconThemeTests(unittest.TestCase):
    def test_theme_per_look_round_trip_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_CONFIG_HOME": tmp, "HOME": tmp}
            desktop_icons.save_theme("meridian", "Papirus", env)
            desktop_icons.save_theme("win10", "Adwaita", env)
            self.assertEqual(desktop_icons.load_theme("meridian", env), "Papirus")
            desktop_icons.save_theme("meridian", None, env)
            self.assertIsNone(desktop_icons.load_theme("meridian", env))
            self.assertEqual(desktop_icons.load_theme("win10", env), "Adwaita")
            for bad in ("../x", ".hidden", ""):
                with self.assertRaises(ValueError):
                    desktop_icons.save_theme("luna", bad, env)
            with self.assertRaises(ValueError):
                desktop_icons.save_theme("nope", "Papirus", env)

    def test_installed_themes_skip_cursor_only_and_hicolor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, body in (("Papirus", "[Icon Theme]\nName=Papirus\nDirectories=48x48/apps\n"),
                               ("Breeze_Cursor", "[Icon Theme]\nName=Breeze Cursor\n"),
                               ("hicolor", "[Icon Theme]\nName=Hicolor\nDirectories=48x48/apps\n")):
                (root / name).mkdir()
                (root / name / "index.theme").write_text(body)
            self.assertEqual(desktop_icons.installed_icon_themes([root]), [("Papirus", "Papirus")])


if __name__ == "__main__":
    unittest.main()
