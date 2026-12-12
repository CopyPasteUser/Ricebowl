"""Profile picture: only a decodable image becomes ~/.face, always re-encoded square."""

import io
import os
import stat
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from macrice.de import lock_scene, profile_picture


class ProfilePictureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.env = {"HOME": str(self.home)}

    def image(self, name, size=(400, 200), fmt="PNG"):
        path = self.home / name
        Image.new("RGB", size, (200, 30, 30)).save(path, fmt)
        return path

    def test_wide_image_is_cropped_square_reencoded_and_private(self):
        target = profile_picture.set_picture(self.env, self.image("wide.png"))
        self.assertEqual(target, self.home / ".face")
        with Image.open(target) as saved:
            self.assertEqual((saved.format, saved.size), ("PNG", (256, 256)))
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        found = profile_picture.current_picture(self.env, "nobody-here")
        self.assertIsNotNone(found)
        self.assertIsNotNone(lock_scene.decode_avatar(found[0]))

    def test_jpeg_is_accepted(self):
        profile_picture.set_picture(self.env, self.image("p.jpg", (300, 300), "JPEG"))
        self.assertTrue((self.home / ".face").is_file())

    def test_rejects_non_images_tiny_images_and_relative_paths(self):
        junk = self.home / "junk.png"
        junk.write_bytes(b"not an image")
        tiny = self.image("tiny.png", (8, 8))
        for source in (junk, tiny, "relative.png", self.home / "missing.png"):
            with self.assertRaises(profile_picture.PictureError):
                profile_picture.set_picture(self.env, source)
        self.assertFalse((self.home / ".face").exists())

    def test_symlinked_face_is_never_followed(self):
        outside = self.home / "outside"
        outside.write_text("keep")
        os.symlink(outside, self.home / ".face")
        with self.assertRaises(profile_picture.PictureError):
            profile_picture.set_picture(self.env, self.image("a.png"))
        with self.assertRaises(profile_picture.PictureError):
            profile_picture.remove_picture(self.env)
        self.assertEqual(outside.read_text(), "keep")

    def test_remove_picture(self):
        profile_picture.set_picture(self.env, self.image("a.png"))
        profile_picture.remove_picture(self.env)
        profile_picture.remove_picture(self.env)  # already gone is fine
        self.assertFalse((self.home / ".face").exists())


if __name__ == "__main__":
    unittest.main()
