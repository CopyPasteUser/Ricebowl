"""Milestone 4 tests: Night Light, Safely Remove Hardware (USB), and Wayland Screenshot helpers."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from ricebowl.de import daily_tools


class Milestone4DailyToolsTests(unittest.TestCase):
    def test_night_light_validation_and_missing_backend(self):
        with self.assertRaises(ValueError):
            daily_tools.set_night_light(True, temp_k=9999)
        with mock.patch.object(daily_tools, "night_light_backend", return_value=None), \
             mock.patch.object(daily_tools, "_read_night_light_record", return_value=None):
            status = daily_tools.night_light_status()
            self.assertFalse(status["available"])
            self.assertFalse(status["active"])
            with self.assertRaises(RuntimeError):
                daily_tools.set_night_light(True, temp_k=4200)

    def test_the_shell_itself_is_the_night_light_of_last_resort(self):
        with mock.patch.object(daily_tools.shutil, "which",
                               side_effect=lambda name: f"/usr/bin/{name}"
                               if name == "riceplate-native" else None):
            self.assertEqual(daily_tools.night_light_backend(), "riceplate-native")
        with mock.patch.object(daily_tools.shutil, "which", side_effect=lambda name: name):
            self.assertEqual(daily_tools.night_light_backend(), "wlsunset")
        argv = daily_tools.night_light_argv
        base = ["/b", "--night-light", "3800"]
        self.assertEqual(argv("riceplate-native", "/b", 3800, None), base)
        self.assertEqual(argv("riceplate-native", "/b", 3800,
                              {"mode": "custom", "from": "21:00", "to": "07:00"}),
                         [*base, "21:00", "07:00"])
        sun = argv("riceplate-native", "/b", 3800, {"mode": "sun", "lat": 50.0, "lon": 8.0})
        self.assertEqual(sun[:3], base)
        self.assertTrue(all(len(at) == 5 for at in sun[3:]))

    def test_sun_times_are_right_to_a_few_minutes(self):
        utc = timezone.utc
        minutes = lambda text: int(text[:2]) * 60 + int(text[3:])
        with mock.patch.dict(os.environ, {"TZ": "UTC"}):
            time.tzset()
            try:
                # Greenwich: 21 June 03:43 to 20:21, 21 December 08:04 to 15:53 (UTC).
                for day, rise, down in ((datetime(2026, 6, 21, 12, tzinfo=utc), "03:43", "20:21"),
                                        (datetime(2026, 12, 21, 12, tzinfo=utc), "08:04", "15:53")):
                    sunset, sunrise = daily_tools.sunset_and_sunrise(51.48, 0.0, day)
                    self.assertLess(abs(minutes(sunset) - minutes(down)), 8)
                    self.assertLess(abs(minutes(sunrise) - minutes(rise)), 8)
                with self.assertRaises(RuntimeError):
                    daily_tools.sunset_and_sunrise(80.0, 0.0, datetime(2026, 6, 21, tzinfo=utc))
            finally:
                os.environ.pop("TZ")
                time.tzset()

    def test_a_running_shell_is_never_taken_for_the_night_light(self):
        with tempfile.TemporaryDirectory() as runtime, \
             mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": runtime}):
            record = {"pid": os.getpid(), "backend": "riceplate-native", "temp_k": 4200}
            Path(runtime, "ricebowl-nightlight.json").write_text(json.dumps(record))
            real = Path.read_text
            with mock.patch.object(Path, "read_text", lambda path, **kw: "riceplate-nativ\n"
                                   if path.name == "comm" else real(path, **kw)):
                self.assertIsNone(daily_tools._read_night_light_record())
                with mock.patch.object(Path, "read_bytes",
                                       return_value=b"riceplate-native\0--night-light\x004200\0"):
                    self.assertEqual(daily_tools._read_night_light_record()["pid"], os.getpid())

    def test_removable_drives_filters_system_mounts_and_eject_validates_path(self):
        sample_lsblk = json.dumps({
            "blockdevices": [
                {
                    "name": "nvme0n1", "path": "/dev/nvme0n1", "rm": False, "tran": "nvme",
                    "size": "512G", "mountpoint": None,
                    "children": [
                        {"name": "nvme0n1p1", "path": "/dev/nvme0n1p1", "rm": False,
                         "size": "512G", "mountpoint": "/", "label": "root"}
                    ],
                },
                {
                    "name": "sda", "path": "/dev/sda", "rm": True, "tran": "usb",
                    "size": "32G", "mountpoint": None,
                    "children": [
                        {"name": "sda1", "path": "/dev/sda1", "rm": True,
                         "size": "32G", "mountpoint": "/media/user/USB32", "label": "USB32"}
                    ],
                },
            ]
        })
        ok = mock.Mock(returncode=0, stdout=sample_lsblk, stderr="")
        with mock.patch.object(daily_tools.shutil, "which", return_value="/usr/bin/lsblk"), \
             mock.patch.object(daily_tools.subprocess, "run", return_value=ok):
            drives = daily_tools.removable_drives()
        self.assertEqual(len(drives), 1)
        self.assertEqual(drives[0]["path"], "/dev/sda1")
        self.assertEqual(drives[0]["label"], "USB32")

        with self.assertRaises(ValueError):
            daily_tools.eject_drive("/etc/passwd")
        with mock.patch.object(daily_tools.shutil, "which", return_value="/usr/bin/udisksctl"), \
             mock.patch.object(daily_tools.subprocess, "run",
                               return_value=mock.Mock(returncode=0, stdout="", stderr="")) as run:
            msg = daily_tools.eject_drive("/dev/sda1")
        self.assertIn("/dev/sda1", msg)
        self.assertEqual(run.call_args_list[0].args[0], ["/usr/bin/udisksctl", "unmount", "-b", "/dev/sda1"])
        self.assertEqual(run.call_args_list[1].args[0], ["/usr/bin/udisksctl", "power-off", "-b", "/dev/sda"])

    def test_take_screenshot_clipboard_and_validation(self):
        with self.assertRaises(ValueError):
            with mock.patch.object(daily_tools.shutil, "which", return_value="/usr/bin/grim"):
                daily_tools.take_screenshot("invalid")
        with mock.patch.object(daily_tools.shutil, "which",
                               side_effect=lambda name: f"/usr/bin/{name}"), \
             mock.patch.object(daily_tools.subprocess, "run",
                               return_value=mock.Mock(returncode=0, stdout=b"\x89PNG")) as run:
            res = daily_tools.take_screenshot("full", clipboard=True)
        self.assertEqual(res, "clipboard")
        self.assertEqual(run.call_args_list[0].args[0], ["/usr/bin/grim", "-"])
        self.assertEqual(run.call_args_list[1].args[0], ["/usr/bin/wl-copy", "--type", "image/png"])


if __name__ == "__main__":
    unittest.main()
