"""Milestone 3 tests: GTK4 Luna stylesheet, prefer-light dconf, labwc serverDecoration, and XP lock backdrop."""

from __future__ import annotations

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from ricebowl.de import lock, luna_appearance, recipes, window_chrome


class Milestone3VisualCohesionTests(unittest.TestCase):
    def test_gtk4_luna_stylesheet_present_and_defines_xp_palette(self):
        css_path = luna_appearance.GTK_THEME_SOURCE / "gtk-4.0" / "gtk.css"
        self.assertTrue(css_path.is_file())
        css = css_path.read_text(encoding="utf-8")
        self.assertIn("#ece9d8", css)
        self.assertIn("#245edb", css)
        self.assertIn("@define-color window_bg_color", css)

    def test_luna_dconf_requests_prefer_light(self):
        host = luna_appearance.Host(True, True, True, True, "DMZ-White", (), "/usr/bin/dconf")
        keys = luna_appearance.dconf_keys(host, themes=True, font="Tahoma 9", cursor_size=24)
        self.assertEqual(keys.get("color-scheme"), "'prefer-light'")

    def test_labwc_rc_requests_server_decorations_and_strips_cleanly(self):
        base = "<labwc_config><keyboard /></labwc_config>"
        luna_xml = window_chrome.labwc_rc(base, recipes.load("xp-luna-columns"))
        root = ET.fromstring(luna_xml)
        self.assertEqual(root.findtext("core/decoration"), "server")
        stripped = ET.fromstring(window_chrome.without_luna_rc(luna_xml))
        self.assertIsNone(stripped.find("core"))

    def test_install_private_theme_writes_valid_luna_lock_backdrop_used_by_swaylock(self):
        base = "<labwc_config><keyboard /></labwc_config>"
        with tempfile.TemporaryDirectory(prefix="ricebowl-labwc-") as tmp:
            config = Path(tmp)
            config.chmod(0o700)
            window_chrome.install_private_theme(config)
            backdrop = config / "luna-lock.png"
            self.assertTrue(backdrop.is_file())
            raw = backdrop.read_bytes()
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
            (config / "rc.xml").write_text(
                window_chrome.labwc_rc(base, recipes.load("xp-luna-columns")), encoding="utf-8")
            (config / "rc.xml").chmod(0o600)  # the lock reads only private rc files, whatever the umask
            argv = lock.swaylock_argv("/usr/bin/swaylock", {"RICEBOWL_DE_SESSION_CONFIG": str(config)})
            self.assertIn("--image", argv)
            self.assertIn(str(backdrop), argv)
            self.assertIn("--scaling", argv)


if __name__ == "__main__":
    unittest.main()
