import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import capture, shot_preview


class ShotPreviewTests(unittest.TestCase):
    def test_fit_size_keeps_the_ratio_and_never_enlarges(self):
        self.assertEqual(shot_preview.fit_size(1600, 900), (260, 146))
        self.assertEqual(shot_preview.fit_size(100, 60), (100, 60))
        self.assertEqual(shot_preview.fit_size(400, 2000), (34, 170))
        for bad in ((0, 10), (10, 0), (-1, 5)):
            with self.assertRaises(ValueError):
                shot_preview.fit_size(*bad)

    def test_open_argv_prefers_xdg_open_then_gio(self):
        path = Path("/tmp/x.png")
        with mock.patch("shutil.which", side_effect=lambda t: f"/usr/bin/{t}" if t == "gio" else None):
            self.assertEqual(shot_preview.open_argv(path), ["/usr/bin/gio", "open", "/tmp/x.png"])
        with mock.patch("shutil.which", side_effect=lambda t: f"/usr/bin/{t}"):
            self.assertEqual(shot_preview.open_argv(path), ["/usr/bin/xdg-open", "/tmp/x.png"])
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(shot_preview.open_argv(path))

    def test_spawn_needs_an_existing_absolute_file_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            picture = Path(tmp) / "a.png"
            picture.write_bytes(b"x")
            seen = []
            self.assertTrue(shot_preview.spawn(picture, popen=lambda argv, **kw: seen.append(argv)))
            self.assertEqual(seen[0][-3:-1], ["screenshot-preview", "--share-path"])
            self.assertEqual(seen[0][-1], str(picture))

            def broken(*_a, **_k):
                raise OSError("no")
            self.assertFalse(shot_preview.spawn(picture, popen=broken))
            self.assertFalse(shot_preview.spawn(Path(tmp) / "absent.png", popen=lambda *a, **k: None))
            self.assertFalse(shot_preview.spawn(Path("relative.png"), popen=lambda *a, **k: None))

            with mock.patch.object(Path, "is_file", return_value=True):
                self.assertEqual(
                    shot_preview._preview_argv(picture),
                    ["/usr/bin/ricebowl-wayland-app", "de", "screenshot-preview", "--share-path", str(picture)],
                )
            with mock.patch.object(Path, "is_file", return_value=False):
                argv = shot_preview._preview_argv(picture)
                self.assertEqual(argv[-4:], ["-m", "ricebowl", "de", "screenshot-preview", "--share-path", str(picture)][-4:])
                self.assertIn("-m", argv)

    def test_show_refuses_a_missing_file(self):
        self.assertEqual(shot_preview.show(Path("/nonexistent/a.png")), 2)

    def test_capture_keeps_the_balloon_when_no_preview_can_be_drawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "Screenshot.png"
            target.write_bytes(b"png")
            with mock.patch.object(capture, "screenshot_path", return_value=target), \
                    mock.patch.object(capture, "capture", return_value={"path": str(target), "width": 1, "height": 1}), \
                    mock.patch.object(capture, "_copy_file", return_value=True), \
                    mock.patch.object(capture, "_screenshot_sound"), \
                    mock.patch.object(shot_preview, "available", return_value=False), \
                    mock.patch.object(capture, "balloon") as balloon:
                self.assertEqual(capture.take_screenshot(), 0)
            balloon.assert_called_once()

    def test_capture_shows_the_corner_preview_instead_of_the_balloon(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "Screenshot.png"
            target.write_bytes(b"png")
            with mock.patch.object(capture, "screenshot_path", return_value=target), \
                    mock.patch.object(capture, "capture", return_value={"path": str(target), "width": 1, "height": 1}), \
                    mock.patch.object(capture, "_copy_file", return_value=True), \
                    mock.patch.object(capture, "_screenshot_sound"), \
                    mock.patch.object(shot_preview, "available", return_value=True), \
                    mock.patch.object(shot_preview, "spawn", return_value=True) as spawn, \
                    mock.patch.object(capture, "balloon") as balloon:
                self.assertEqual(capture.take_screenshot(), 0)
            spawn.assert_called_once_with(target)
            balloon.assert_not_called()


if __name__ == "__main__":
    unittest.main()
