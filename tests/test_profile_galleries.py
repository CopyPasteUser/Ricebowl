"""Profile-picture folders are remembered apart from the wallpaper galleries."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import profile_galleries, wallpaper_galleries


class ProfileGalleriesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.config = root / "config"
        self.config.mkdir(mode=0o700)
        patcher = mock.patch("ricebowl.de.preferences._directory", return_value=self.config)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.pictures = root / "faces"
        self.pictures.mkdir()
        for index in range(profile_galleries.MAX_SHOWN + 2):
            (self.pictures / f"face{index:03}.png").write_bytes(b"x")
        (self.pictures / "notes.txt").write_text("no")

    def test_folders_are_kept_apart_from_wallpaper_galleries(self):
        self.assertEqual(profile_galleries.add(self.pictures), [str(self.pictures)])
        self.assertEqual(wallpaper_galleries.folders(), [])
        self.assertTrue((self.config / profile_galleries.FILE).is_file())
        self.assertEqual(profile_galleries.remove(str(self.pictures)), [])
        self.assertTrue(self.pictures.is_dir())

    def test_scan_offers_a_bounded_number_of_pictures(self):
        gallery = profile_galleries.scan(str(self.pictures))
        self.assertTrue(gallery.reachable)
        self.assertEqual(len(gallery.pictures), profile_galleries.MAX_SHOWN)
        self.assertTrue(gallery.more)
        self.assertTrue(all(path.endswith(".png") for path in gallery.pictures))

    def test_a_missing_folder_is_refused_and_an_absent_one_is_unreachable(self):
        with self.assertRaises(ValueError):
            profile_galleries.add(self.pictures / "missing")
        self.assertFalse(profile_galleries.scan(os.path.join(self.tmp.name, "gone")).reachable)


if __name__ == "__main__":
    unittest.main()
