"""M2-2: Meridian original wallpapers, system glyphs and labwc traffic-light chrome."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from ricebowl.de.window_chrome import LABWC_THEMERC_KEYS, LUNA_BUTTON_IMAGES, themerc_keys

ROOT = Path(__file__).resolve().parents[1]
WALLPAPER_DIR = ROOT / "assets/wallpapers"
GLYPH_DIR = ROOT / "assets/status/meridian"
LIGHT_THEME = ROOT / "assets/themes/RiceBowl-Meridian/openbox-3"
DARK_THEME = ROOT / "assets/themes/RiceBowl-Meridian-Dark/openbox-3"

REQUIRED_GLYPHS = (
    "wifi.svg",
    "bluetooth.svg",
    "battery.svg",
    "volume.svg",
    "brightness.svg",
    "control-center.svg",
    "search.svg",
    "trash-empty.svg",
    "trash-full.svg",
    "launchpad.svg",
    "files.svg",
    "settings.svg",
)


class MeridianAssetsTests(unittest.TestCase):
    def setUp(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is a dev-only asset-generation dependency")
        self.Image = Image

    def test_generator_check_matches_tracked_assets(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/build_meridian_assets.py"), "--check"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wallpapers_are_valid_light_and_dark_jpegs(self):
        means = {}
        for name in ("meridian-day.jpg", "meridian-night.jpg"):
            path = WALLPAPER_DIR / name
            self.assertTrue(path.is_file(), name)
            with self.Image.open(path) as img:
                self.assertEqual(img.format, "JPEG")
                self.assertEqual(img.size, (1920, 1080))
                gray = img.convert("L")
                means[name] = sum(gray.getdata()) / (1920 * 1080)
        self.assertGreater(means["meridian-day.jpg"], means["meridian-night.jpg"] + 60)

    def test_system_glyphs_are_complete_original_svgs(self):
        present = sorted(p.name for p in GLYPH_DIR.glob("*.svg"))
        self.assertEqual(present, sorted(REQUIRED_GLYPHS))
        for name in REQUIRED_GLYPHS:
            text = (GLYPH_DIR / name).read_text(encoding="utf-8")
            self.assertIn("<svg ", text)
            self.assertIn("<title>RiceBowl Meridian ", text)
            self.assertNotIn("Apple", text)
            self.assertNotIn("macOS", text)
            self.assertNotIn("#0a84ff", text.lower())

    def test_labwc_themes_use_only_shared_071_072_keys_and_valid_buttons(self):
        for folder in (LIGHT_THEME, DARK_THEME):
            with self.subTest(theme=folder.parent.name):
                text = (folder / "themerc").read_text(encoding="utf-8")
                keys = themerc_keys(text)
                self.assertTrue(keys)
                self.assertEqual([k for k in keys if k not in LABWC_THEMERC_KEYS], [])
                self.assertEqual(len(keys), len(set(keys)))
                self.assertIn("window.label.text.justify: Center", text)

                names = sorted(p.name for p in folder.glob("*.png"))
                self.assertEqual(names, sorted(LUNA_BUTTON_IMAGES))
                for name in names:
                    with self.Image.open(folder / name) as img:
                        self.assertEqual(img.format, "PNG")
                        self.assertEqual(img.mode, "RGBA")
                        self.assertEqual(img.size, (21, 21))
                        px = img.load()
                        for corner in ((0, 0), (20, 0), (0, 20), (20, 20)):
                            self.assertEqual(px[corner][3], 0, (name, corner))
                # Active, hover, and inactive images must be distinct.
                for button in ("close", "iconify", "max", "max_toggled", "menu"):
                    bytes_list = [
                        self.Image.open(folder / f"{button}{suffix}.png").tobytes()
                        for suffix in ("-active", "_hover-active", "-inactive")
                    ]
                    self.assertEqual(len(set(bytes_list)), 3, button)


if __name__ == "__main__":
    unittest.main()
