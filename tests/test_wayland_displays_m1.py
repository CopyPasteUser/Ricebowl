"""Milestone 1 tests: EDID mode deduplication, logical resolution scales, and guarded rotation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl import display_guard as guard
from ricebowl.de import wayland_displays


SAMPLE_DUP_EDID = """\
eDP-1 "Lenovo ThinkPad X1 Yoga 2nd"
  Physical size: 310x170 mm
  Enabled: yes
  Modes:
    2560x1440 px, 60.000000 Hz (preferred)
    2560x1440 px, 60.000000 Hz (current)
    2560x1440 px, 48.000000 Hz
  Position: 0,0
  Transform: 90
  Scale: 1.500000
"""


class WaylandDisplaysMilestone1Tests(unittest.TestCase):
    def test_duplicate_edid_modes_are_deduplicated_and_transform_parsed(self):
        outputs = wayland_displays.parse(SAMPLE_DUP_EDID)
        self.assertEqual(len(outputs), 1)
        out = outputs[0]
        self.assertEqual(out.name, "eDP-1")
        self.assertEqual(out.modes, ("2560x1440@60.000000Hz", "2560x1440@48.000000Hz"))
        self.assertEqual(out.current_mode, "2560x1440@60.000000Hz")
        self.assertEqual(out.scale, 1.5)
        self.assertEqual(out.transform, "90")

    def test_logical_size_covers_hidpi_scales_and_rotation(self):
        self.assertEqual(wayland_displays.logical_size("2560x1440@60Hz", 1.0), (2560, 1440))
        self.assertEqual(wayland_displays.logical_size("2560x1440@60Hz", 1.33), (1925, 1083))
        self.assertEqual(wayland_displays.logical_size("2560x1440@60Hz", 1.6), (1600, 900))
        self.assertEqual(wayland_displays.logical_size("2560x1440@60Hz", 2.0), (1280, 720))
        self.assertEqual(wayland_displays.logical_size("2560x1440@60Hz", 1.6, "90"), (900, 1600))
        self.assertEqual(wayland_displays.logical_size("2560x1440@60Hz", 1.6, "270"), (900, 1600))
        self.assertEqual(wayland_displays.logical_size("2560x1440@60Hz", 1.6, "180"), (1600, 900))
        self.assertIn(1.33, wayland_displays.SCALES)
        self.assertIn(1.6, wayland_displays.SCALES)
        self.assertIn(1.75, wayland_displays.SCALES)

    def test_begin_change_and_worker_rollback_rotation(self):
        initial = (wayland_displays.Output(
            "eDP-1", "2560x1440@60Hz", ("2560x1440@60Hz",), 1.5, (0, 0), (310, 170), "normal"),)
        rotated = (wayland_displays.Output(
            "eDP-1", "2560x1440@60Hz", ("2560x1440@60Hz",), 1.6, (0, 0), (310, 170), "90"),)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.chmod(0o700)
            with mock.patch.object(wayland_displays, "inventory", return_value=initial), \
                 mock.patch.object(wayland_displays, "runtime_root", return_value=root), \
                 mock.patch.object(wayland_displays.subprocess, "Popen") as popen:
                with self.assertRaises(ValueError):
                    wayland_displays.begin_change("eDP-1", "2560x1440@60Hz", 1.5, transform="bogus")
                change = wayland_displays.begin_change(
                    "eDP-1", "2560x1440@60Hz", 1.6, position=(0, 0), transform="90")
                popen.assert_called_once()
                req = json.loads(guard._request_path(change).read_text(encoding="utf-8"))
                self.assertEqual(req["transform"], "90")
                self.assertEqual(req["old_transform"], "normal")

            calls: list[tuple] = []
            state = [initial]

            def fake_set(name, mode, scale, position=None, environ=None, transform=None):
                calls.append((name, mode, scale, position, transform))
                state[0] = rotated if transform == "90" else initial

            with mock.patch.object(wayland_displays, "inventory", side_effect=lambda: state[0]), \
                 mock.patch.object(wayland_displays, "_set", side_effect=fake_set), \
                 mock.patch.object(guard, "TIMEOUT_SECONDS", 0.05):
                rc = wayland_displays.run_worker(change)
            self.assertEqual(rc, 1)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][4], "90")
            self.assertEqual(calls[1][4], "normal")


if __name__ == "__main__":
    unittest.main()
