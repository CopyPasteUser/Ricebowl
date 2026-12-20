import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import clip, preferences, window_chrome


class SensitiveTests(unittest.TestCase):
    def test_password_manager_hint_is_detected(self):
        self.assertTrue(clip.is_sensitive("text/plain\nx-kde-passwordManagerHint\n"))
        self.assertTrue(clip.is_sensitive("TEXT/plain\n x-kde-passwordmanagerhint "))
        self.assertFalse(clip.is_sensitive("text/plain\ntext/html\n"))
        self.assertFalse(clip.is_sensitive(""))

    def test_ingest_skips_marked_copies(self):
        with mock.patch.dict(os.environ, {"CLIPBOARD_STATE": "data"}), \
             mock.patch.object(clip, "_offered_types", return_value="x-kde-passwordManagerHint\n"), \
             mock.patch.object(clip, "request") as sent:
            self.assertEqual(clip.ingest(), {"ok": True, "recorded": False})
            sent.assert_not_called()


class QuitTests(unittest.TestCase):
    def test_quit_forgets_everything(self):
        history = clip.History()
        history.handle({"op": "ingest", "state": "data", "text": "secret"})
        self.assertEqual(history.handle({"op": "quit"}), {"ok": True})
        self.assertEqual(history.items, [])

    def test_stop_running_without_watcher_is_false(self):
        with mock.patch.object(clip, "request", side_effect=clip.ClipError("not_running")):
            self.assertFalse(clip.stop_running())
            self.assertFalse(clip.is_running())


class AutostartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.chmod(self.tmp.name, 0o700)
        patcher = mock.patch.object(preferences, "_directory", return_value=Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_off_by_default_and_round_trip(self):
        self.assertFalse(clip.autostart_enabled())
        clip.set_autostart(True)
        self.assertTrue(clip.autostart_enabled())
        clip.set_autostart(False)
        self.assertFalse(clip.autostart_enabled())
        with self.assertRaises(ValueError):
            clip.set_autostart("yes")

    def test_malformed_file_means_off(self):
        (Path(self.tmp.name) / "meridian-clipboard-history.json").write_text('{"version":1,"enabled":true,"x":1}')
        os.chmod(Path(self.tmp.name) / "meridian-clipboard-history.json", 0o600)
        self.assertFalse(clip.autostart_enabled())

    def test_start_is_skipped_when_a_watcher_runs_or_wl_paste_is_missing(self):
        with mock.patch.object(clip, "is_running", return_value=True), \
             mock.patch.object(clip.subprocess, "Popen") as popen:
            self.assertFalse(clip.start_detached())
            popen.assert_not_called()
        with mock.patch.object(clip, "is_running", return_value=False), \
             mock.patch.object(clip.shutil, "which", return_value=None):
            self.assertFalse(clip.start_detached())


class ShortcutTests(unittest.TestCase):
    def test_meridian_binds_the_history_shortcut(self):
        keys = dict(window_chrome._meridian_execute_keybinds({}, include_custom=False))
        self.assertIn("W-S-v", keys)
        self.assertIn("clip --clip-op gui", keys["W-S-v"])


if __name__ == "__main__":
    unittest.main()
