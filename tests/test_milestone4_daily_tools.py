"""Milestone 4 tests: Night Light, Safely Remove Hardware (USB), and Wayland Screenshot helpers."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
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
