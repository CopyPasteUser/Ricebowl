"""Milestone 2 tests: private wallpaper preferences, live reload action, Bluetooth pairing/scan, and XP tabs."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import luna_control_panel as cpl
from ricebowl.de import settings_backend as backend
from ricebowl.de import wallpaper_prefs


class Milestone2ControlPanelTests(unittest.TestCase):
    def test_wallpaper_prefs_roundtrip_and_validation(self):
        bundled = wallpaper_prefs.bundled_wallpapers()
        self.assertTrue(any(stem == "luna-hills" for stem, _label, _path in bundled))
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg"
            img = Path(tmp) / "custom.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
            bad = Path(tmp) / "notes.txt"
            bad.write_text("not an image", encoding="utf-8")
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(cfg)}):
                self.assertIsNone(wallpaper_prefs.load())
                default_wp = bundled[0][2]
                self.assertEqual(wallpaper_prefs.resolve(default_wp), (default_wp, "fill"))
                saved = wallpaper_prefs.save(img, "fit")
                self.assertEqual(saved, {"path": str(img.resolve()), "mode": "fit", "dynamic": False})
                self.assertEqual(wallpaper_prefs.load(), saved)
                self.assertEqual(wallpaper_prefs.resolve(default_wp), (img.resolve(), "fit"))
                with self.assertRaises(ValueError):
                    wallpaper_prefs.save(bad, "fill")
                with self.assertRaises(ValueError):
                    wallpaper_prefs.save(img, "bogus")
                with self.assertRaises(ValueError):
                    wallpaper_prefs.save("relative.png", "fill")
                self.assertIsNone(wallpaper_prefs.save(None))
                self.assertIsNone(wallpaper_prefs.load())

    def test_bluetooth_scan_pair_and_remove_validation(self):
        with self.assertRaises(backend.SettingsError):
            backend.pair_bluetooth("not-a-mac")
        with self.assertRaises(backend.SettingsError):
            backend.remove_bluetooth("11:22:33")

        snap = {"powered": True, "adapter": "/org/bluez/hci0", "devices": []}
        ok = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(backend.shutil, "which", return_value="/usr/bin/bluetoothctl"), \
             mock.patch.object(backend, "bluetooth_snapshot", return_value=snap), \
             mock.patch.object(backend.subprocess, "run", return_value=ok) as run:
            self.assertEqual(backend.scan_bluetooth(5), snap)
            self.assertEqual(run.call_args.args[0], ("/usr/bin/bluetoothctl", "--timeout", "5", "scan", "on"))
            with mock.patch("ricebowl.de.bluetooth_pairing.pair") as pair:
                self.assertEqual(backend.pair_bluetooth("AA:BB:CC:DD:EE:FF", "prompt"), snap)
            pair.assert_called_once_with("AA:BB:CC:DD:EE:FF", "prompt", adapter=None)
            self.assertEqual(backend.remove_bluetooth("AA:BB:CC:DD:EE:FF"), snap)
            self.assertEqual(run.call_args.args[0], ("/usr/bin/bluetoothctl", "remove", "AA:BB:CC:DD:EE:FF"))

    def test_luna_control_panel_tabs_include_desktop_and_datetime(self):
        self.assertEqual(
            cpl.tab_labels("displays"),
            ("Settings", "Desktop", "Saved layout"),
        )
        self.assertEqual(
            cpl.tab_labels("timezone"),
            ("Date & Time", "Time Zone"),
        )


if __name__ == "__main__":
    unittest.main()
