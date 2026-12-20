import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import capture, screenshot_panel, window_chrome
from ricebowl.de.capture import CaptureError

ENGLISH = {"LC_ALL": "en_US.UTF-8"}


class TakeTests(unittest.TestCase):
    def _take(self, **options):
        sent, modes = [], []
        with tempfile.TemporaryDirectory() as home:
            def fake_capture(path, mode="full", monitor=None):
                modes.append(mode)
                path.write_bytes(b"png")
                return {"path": str(path), "width": 4, "height": 3, "mode": mode}

            def fake_clipboard(mode="full", monitor=None):
                modes.append(("clipboard", mode))
                return {"width": 4, "height": 3}

            with mock.patch.object(capture, "capture", fake_capture), \
                    mock.patch.object(capture, "copy_to_clipboard", fake_clipboard), \
                    mock.patch.object(capture, "_copy_file", return_value=True) as copy, \
                    mock.patch.object(capture.time, "sleep") as sleep, \
                    mock.patch.object(capture, "balloon", lambda *a, **k: sent.append((a, k))):
                code = capture.take_screenshot(environ={"HOME": home, **ENGLISH}, **options)
            files = sorted(str(p.relative_to(home)) for p in Path(home).rglob("*.png"))
        return code, sent, files, modes, copy, sleep

    def test_defaults_match_the_print_key(self):
        code, sent, files, modes, copy, sleep = self._take()
        self.assertEqual(code, 0)
        self.assertEqual(modes, ["full"])
        self.assertTrue(files[0].startswith("Pictures/Screenshots/"))
        copy.assert_called_once()
        sleep.assert_not_called()
        self.assertTrue(sent[0][1]["icon"].endswith(".png"))  # thumbnail: the picture itself

    def test_selection_timer_and_destination(self):
        code, sent, files, modes, copy, sleep = self._take(
            window=True, delay=5, place="desktop", copy=False, thumbnail=False)
        self.assertEqual(code, 0)
        self.assertEqual(modes, ["region"])
        sleep.assert_called_once_with(5)
        self.assertTrue(files[0].startswith("Desktop/Screenshot "))
        copy.assert_not_called()
        self.assertEqual(sent[0][0][0], "Screenshot in 5 seconds")
        self.assertEqual(sent[-1][1]["icon"], "camera-photo")
        self.assertNotIn("clipboard", sent[-1][0][1])

    def test_clipboard_only_saves_no_file(self):
        code, sent, files, modes, *_ = self._take(place="clipboard", window=True)
        self.assertEqual((code, files), (0, []))
        self.assertEqual(modes, [("clipboard", "region")])
        self.assertEqual(sent[-1][0][0], "Screenshot copied to clipboard")

    def test_clipboard_failure_is_reported(self):
        sent = []
        with mock.patch.object(capture, "copy_to_clipboard",
                               side_effect=CaptureError("clipboard_unavailable")), \
                mock.patch.object(capture, "balloon", lambda *a, **k: sent.append(a)):
            code = capture.take_screenshot(place="clipboard", environ={"HOME": "/tmp", **ENGLISH})
        self.assertEqual(code, 2)
        self.assertIn("could not be copied", sent[-1][1])

    def test_cancelled_selection_is_silent(self):
        with mock.patch.object(capture, "copy_to_clipboard",
                               side_effect=CaptureError("selection_cancelled")), \
                mock.patch.object(capture, "balloon") as balloon:
            self.assertEqual(capture.take_screenshot(window=True, place="clipboard",
                                                     environ={"HOME": "/tmp"}), 3)
        balloon.assert_not_called()

    def test_bad_options_are_refused_before_anything_happens(self):
        for bad in ({"delay": 31}, {"delay": -1}, {"delay": True}, {"place": "elsewhere"}):
            with mock.patch.object(capture, "capture") as grab:
                self.assertEqual(capture.take_screenshot(environ={"HOME": "/tmp"}, **bad), 2)
            grab.assert_not_called()

    def test_user_dirs_for_desktop_and_documents(self):
        with tempfile.TemporaryDirectory() as home:
            env = {"HOME": home}
            self.assertEqual(capture.place_folder("desktop", env), Path(home) / "Desktop")
            Path(home, ".config").mkdir()
            Path(home, ".config/user-dirs.dirs").write_text(
                'XDG_DOCUMENTS_DIR="$HOME/Dokumente"\nXDG_DESKTOP_DIR="$HOME/Schreibtisch"\n')
            self.assertEqual(capture.place_folder("documents", env), Path(home) / "Dokumente")
            self.assertEqual(capture.place_folder("desktop", env), Path(home) / "Schreibtisch")
            self.assertIsNone(capture.place_folder("screenshots", env))


class PanelChoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_defaults_then_saved_choices(self):
        self.assertEqual(screenshot_panel.load(), screenshot_panel.DEFAULTS)
        screenshot_panel.save({"mode": "region", "timer": 10, "place": "clipboard",
                               "copy": False, "thumbnail": False})
        self.assertEqual(screenshot_panel.load()["timer"], 10)
        self.assertFalse(screenshot_panel.load()["copy"])

    def test_invalid_choices_are_refused(self):
        for bad in ({"mode": "x"}, {"timer": 7}, {"timer": True}, {"place": "/etc"},
                    {"copy": "yes"}, {"unknown": 1}):
            with self.assertRaises(ValueError, msg=bad):
                screenshot_panel.save({**screenshot_panel.DEFAULTS, **bad})

    def test_corrupt_file_falls_back_to_defaults(self):
        directory = Path(self.tmp.name) / "ricebowl"
        directory.mkdir(mode=0o700)
        target = directory / screenshot_panel.PREFS_FILE
        target.write_text('{"version": 1, "timer": 99}', encoding="utf-8")
        target.chmod(0o600)
        self.assertEqual(screenshot_panel.load(), screenshot_panel.DEFAULTS)

    def test_run_maps_window_and_selection_to_a_dragged_rectangle(self):
        calls = []
        take = lambda **kw: calls.append(kw) or 0
        screenshot_panel.run({"mode": "window", "timer": 5, "place": "documents"}, take=take)
        screenshot_panel.run({"mode": "full"}, take=take)
        self.assertEqual(calls[0], {"window": True, "delay": 5, "place": "documents",
                                    "copy": True, "thumbnail": True})
        self.assertFalse(calls[1]["window"])


class ShortcutTests(unittest.TestCase):
    def test_meridian_binds_the_panel(self):
        keys = dict(window_chrome._meridian_execute_keybinds({}, include_custom=False))
        self.assertIn("de screenshot --shot-ui", keys["W-S-5"])


if __name__ == "__main__":
    unittest.main()
