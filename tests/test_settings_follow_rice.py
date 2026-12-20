"""Open settings follow a rice switch made anywhere (Phase 2S)."""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

from ricebowl.de import settings, window_chrome


def rc(theme: str) -> str:
    return f"<labwc_config><theme><name>{theme}</name></theme></labwc_config>\n"


class FakeWindow:
    def __init__(self, **look):
        self.luna = look.get("luna", False)
        self.meridian = look.get("meridian", False)
        self.win10 = look.get("win10", False)
        self.closed = False
        self.reopen_requested = False
        self.destroyed = 0
        outer = self

        class Inner:
            def destroy(self):
                outer.destroyed += 1
                outer.closed = True
        self.window = Inner()


class FollowRiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Path(self.tmp.name) / "ricebowl-labwc-test"
        self.config.mkdir(mode=0o700)
        self.write(window_chrome.LUNA_THEME_NAME)
        self.env = {"RICEBOWL_DE_SESSION_CONFIG": str(self.config)}

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, theme: str, atomic: bool = False):
        target = self.config / "rc.xml"
        if atomic:
            part = self.config / "rc.xml.part"
            part.write_text(rc(theme))
            os.chmod(part, 0o600)
            os.replace(part, target)
        else:
            target.write_text(rc(theme))
            os.chmod(target, 0o600)

    def test_session_flavour_reads_the_rice_on_screen(self):
        self.assertEqual(settings.session_flavour(self.env), "luna")
        self.write(window_chrome.MERIDIAN_DARK_THEME_NAME)
        self.assertEqual(settings.session_flavour(self.env), "meridian")
        from ricebowl.de import ten_chrome
        self.write(ten_chrome.THEME_NAME)
        self.assertEqual(settings.session_flavour(self.env), "win10")
        self.assertEqual(settings.session_flavour({}), "")

    def test_only_a_real_change_of_look_restyles(self):
        self.assertTrue(settings.rice_left_window("luna", "meridian"))
        self.assertFalse(settings.rice_left_window("luna", "luna"))
        self.assertFalse(settings.rice_left_window("", "meridian"))
        self.assertFalse(settings.rice_left_window("luna", ""))

    def test_the_new_window_opens_on_the_rice_choice(self):
        self.assertEqual(settings.reopen_arguments("meridian", "appearance"),
                         ["de", "settings", "--meridian", "--page", "wallpaper"])
        self.assertEqual(settings.reopen_arguments("win10", "appearance"),
                         ["de", "settings", "--win10", "--page", "appearance"])
        self.assertEqual(settings.reopen_arguments("luna", "network"),
                         ["de", "settings", "--luna", "--page", "home"])
        self.assertEqual(settings.reopen_arguments(None, "appearance"), ["de", "settings"])

    def test_every_look_accepts_its_rice_choice_page(self):
        from ricebowl.de import meridian_settings, ten_settings
        self.assertIn("appearance", {s[0] for s in settings.LUNA_SECTIONS})
        self.assertIn("appearance", {s[0] for s in ten_settings.WIN10_SECTIONS})
        self.assertIn(meridian_settings.resolve_page("appearance"),
                      {s[0] for s in meridian_settings.MERIDIAN_SECTIONS})

    def run_loop(self, GLib, until, seconds=3.0):
        context = GLib.MainContext.default()
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            context.iteration(False)
            time.sleep(0.01)

    def follow(self, atomic: bool):
        try:
            from gi.repository import GLib
        except (ImportError, ValueError):
            self.skipTest("GLib introspection missing")
        window = FakeWindow(luna=True)
        window.page = "appearance"
        settings._follow_rice_switches(window, GLib, self.env)
        self.write(window_chrome.LUNA_THEME_NAME, atomic)  # same rice: stays
        self.run_loop(GLib, lambda: window.destroyed, 0.8)
        self.assertEqual(window.destroyed, 0)
        self.write(window_chrome.MERIDIAN_THEME_NAME, atomic)
        self.run_loop(GLib, lambda: window.destroyed)
        self.assertEqual(window.destroyed, 1)
        self.assertTrue(window.reopen_requested)
        self.assertEqual(window.reopen_look, "meridian")
        self.assertEqual(window.reopen_page, "appearance")

    def test_a_rewritten_rc_restyles_the_window(self):
        self.follow(atomic=False)

    def test_an_atomically_replaced_rc_restyles_the_window(self):
        self.follow(atomic=True)

    def test_a_generic_window_is_never_restyled(self):
        from gi.repository import GLib
        window = FakeWindow()
        settings._follow_rice_switches(window, GLib, self.env)
        self.assertFalse(hasattr(window, "_rice_monitor"))


if __name__ == "__main__":
    unittest.main()
