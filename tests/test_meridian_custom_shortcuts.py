"""User-defined Meridian keyboard shortcuts: validated file, applied to a private rc.xml."""

import json
import os
import stat
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from ricebowl.de import meridian_settings, window_chrome


class CustomShortcutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {"XDG_CONFIG_HOME": self.tmp.name, "HOME": self.tmp.name}

    def test_round_trip_is_owner_private_and_listed(self):
        saved = meridian_settings.save_custom_shortcuts(
            [{"key": "W-j", "command": "foot --title Hello"}], env=self.env)
        self.assertEqual(saved, [{"key": "W-j", "command": "foot --title Hello"}])
        self.assertEqual(meridian_settings.load_custom_shortcuts(env=self.env), saved)
        path = Path(self.tmp.name) / "ricebowl" / "meridian-custom-shortcuts.json"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_rejects_reserved_duplicate_and_malformed_entries(self):
        bad = (
            [{"key": "W-q", "command": "foot"}],            # quit-app belongs to the shell
            [{"key": "W-j", "command": "a"}, {"key": "W-j", "command": "b"}],
            [{"key": "", "command": "foot"}],
            [{"key": "W-j", "command": ""}],
            [{"key": "W-j", "command": "foot\nbar"}],
            [{"key": "W e", "command": "foot"}],
            [{"key": "W-%d" % n, "command": "foot"} for n in range(21)],
            "not a list",
        )
        for items in bad:
            with self.subTest(items=str(items)[:40]):
                with self.assertRaises(ValueError):
                    meridian_settings.save_custom_shortcuts(items, env=self.env)
        self.assertEqual(meridian_settings.load_custom_shortcuts(env=self.env), [])

    def test_world_readable_file_is_ignored(self):
        meridian_settings.save_custom_shortcuts([{"key": "W-j", "command": "foot"}], env=self.env)
        path = Path(self.tmp.name) / "ricebowl" / "meridian-custom-shortcuts.json"
        os.chmod(path, 0o644)
        self.assertEqual(meridian_settings.load_custom_shortcuts(env=self.env), [])

    def test_keybinds_reach_rc_xml_and_disappear_when_removed(self):
        keyboard = ET.Element("keyboard")
        meridian_settings.save_custom_shortcuts([{"key": "W-j", "command": "foot"}], env=self.env)
        window_chrome._apply_meridian_keybinds(keyboard, env=self.env)
        # A Super combination first cancels the pending bare-Super tap, then runs.
        keys = {k.get("key"): [c.text for c in k.findall("./action/command")] for k in keyboard}
        self.assertEqual(keys["W-j"][-1], meridian_settings.CUSTOM_SHORTCUT_MARKER + "foot")
        meridian_settings.save_custom_shortcuts([], env=self.env)
        window_chrome._apply_meridian_keybinds(keyboard, env=self.env)
        self.assertNotIn("W-j", {k.get("key") for k in keyboard})
        self.assertIn("W-q", {k.get("key") for k in keyboard})


if __name__ == "__main__":
    unittest.main()
