"""Ctrl+Shift+Esc opens the installed task manager in every rice, Taskotto first."""
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from ricebowl.de import luna_hotkeys, ten_hotkeys, window_chrome


def _which(*present):
    return lambda name: f"/usr/bin/{name}" if name in present else None


class TaskManagerKeys(unittest.TestCase):
    def test_taskotto_wins_over_other_task_managers(self):
        self.assertEqual(luna_hotkeys.task_manager(_which("lxtask", "taskotto")), "taskotto")
        self.assertEqual(luna_hotkeys.task_manager(_which("lxtask")), "lxtask")
        self.assertIsNone(luna_hotkeys.task_manager(_which()))

    def test_win10_binds_the_task_manager_only_when_installed(self):
        for found, expect in (("taskotto", "taskotto"), (None, None)):
            with mock.patch.object(luna_hotkeys, "task_manager", return_value=found):
                keyboard = ET.Element("keyboard")
                ten_hotkeys.apply_win10_keybinds(keyboard)
                binds = {kb.get("key"): kb.findtext("action/command") for kb in keyboard}
                self.assertEqual(binds.get("C-S-Escape"), expect)
                labels = dict(ten_hotkeys.shortcut_list())
                self.assertEqual(labels.get("Open Task Manager") is not None, found is not None)
        with mock.patch.object(luna_hotkeys, "task_manager", return_value="taskotto"):
            self.assertIn(("Open Task Manager", "Ctrl + Shift + Esc"), ten_hotkeys.shortcut_list())

    def test_meridian_binds_the_task_manager_only_when_installed(self):
        for found in ("taskotto", None):
            with mock.patch.object(luna_hotkeys, "task_manager", return_value=found):
                binds = dict(window_chrome._meridian_execute_keybinds({}, include_custom=False))
                self.assertEqual(binds.get("C-S-Escape"), found)


if __name__ == "__main__":
    unittest.main()
