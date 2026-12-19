"""Prevent regression from distinctive icons back into identical generic placeholders."""
import tempfile
import unittest
from pathlib import Path

from macrice.installer import project_root
from scripts.ricebowl_artwork import CURATED_ICONS, CURATED_HERITAGE_ICONS, write_generated_icon


class RiceBowlArtworkGenerationTests(unittest.TestCase):
    def test_curated_icons_survive_asset_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            for relative in CURATED_ICONS:
                asset = Path(tmp) / relative
                asset.parent.mkdir(parents=True, exist_ok=True)
                asset.write_text("<svg>user-reviewed artwork</svg>\n", encoding="utf-8")
                self.assertFalse(write_generated_icon(asset, relative, "<svg>generic placeholder</svg>"))
                self.assertEqual(asset.read_text(), "<svg>user-reviewed artwork</svg>\n")

    def test_missing_curated_icon_fails_instead_of_faking_art(self):
        with tempfile.TemporaryDirectory() as tmp:
            for relative in CURATED_ICONS:
                target = Path(tmp) / relative
                with self.assertRaisesRegex(FileNotFoundError, "hand-curated"):
                    write_generated_icon(target, relative, "<svg/>")
                self.assertFalse(target.exists())

    def test_non_curated_art_is_reproducibly_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps/accessories-calculator.svg"
            self.assertTrue(write_generated_icon(path, "apps/accessories-calculator.svg", "<svg/>"))
            self.assertTrue(write_generated_icon(path, "apps/accessories-calculator.svg", "<svg>new</svg>"))
            self.assertEqual(path.read_text(), "<svg>new</svg>")

    def test_build_scripts_use_preserving_helper(self):
        scripts = project_root() / "scripts"
        for name in ("build_aero_assets.py", "build_ten_assets.py", "build_heritage_assets.py"):
            with self.subTest(script=name):
                content = (scripts / name).read_text(encoding="utf-8")
                self.assertIn("from ricebowl_artwork import write_generated_icon", content)
                self.assertIn("write_generated_icon(", content)

    def test_heritage_start_art_matches_icon_theme(self):
        root = project_root() / "assets"
        designs = {
            "Luna-Icons": "ricebowl-xp-start.svg",
            "Classic-Icons": "ricebowl-classic-start.svg",
            "Chrome-Icons": "ricebowl-chrome-start.svg",
            "Frutiger-Icons": "ricebowl-frutiger-start.svg",
        }
        observed = []
        for theme, artwork in designs.items():
            original = (root / artwork).read_bytes()
            observed.append(original)
            for alias in ("start-here", "xfce4-menu", "ricehub-start", "ricebowl-start"):
                with self.subTest(theme=theme, alias=alias):
                    target = root / "icons" / ("RiceHub-" + theme) / "scalable/apps" / (alias + ".svg")
                    self.assertEqual(target.read_bytes(), original)
        self.assertEqual(len(observed), len(set(observed)))


class HeritageArtworkRegressionTests(unittest.TestCase):
    def test_unique_named_folder_and_device_icons_for_all_four(self):
        import hashlib
        import xml.etree.ElementTree as ET
        root = project_root() / "assets/icons"
        families = ("Luna-Icons", "Classic-Icons", "Chrome-Icons", "Frutiger-Icons")
        for relative in CURATED_HERITAGE_ICONS:
            hashes = []
            for family in families:
                with self.subTest(relative=relative, family=family):
                    icon = root / ("RiceHub-" + family) / "scalable" / relative
                    self.assertTrue(icon.is_file(), str(icon))
                    ET.parse(icon)
                    hashes.append(hashlib.sha256(icon.read_bytes()).hexdigest())
            self.assertEqual(len(set(hashes)), 4, relative)

    def test_generator_cannot_replace_specific_heritage_icons(self):
        with tempfile.TemporaryDirectory() as tmp:
            for relative in CURATED_HERITAGE_ICONS:
                target = Path(tmp) / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("<svg>specialized</svg>")
                self.assertFalse(write_generated_icon(
                    target, relative, "<svg>generic</svg>", heritage=True))
                self.assertEqual(target.read_text(), "<svg>specialized</svg>")
                with self.assertRaises(FileNotFoundError):
                    write_generated_icon(
                        Path(tmp) / "missing" / relative, relative,
                        "<svg>generic</svg>", heritage=True)
                self.assertTrue(write_generated_icon(
                    target, relative, "<svg>generic</svg>", heritage=False))

    def test_icon_theme_declares_device_directory(self):
        root = project_root() / "assets/icons"
        for family in ("Luna-Icons", "Classic-Icons", "Chrome-Icons", "Frutiger-Icons"):
            css = (root / ("RiceHub-" + family) / "index.theme").read_text()
            self.assertIn("scalable/devices", css)
            self.assertIn("[scalable/devices]", css)

class PerThemeHeritageProtectionTests(unittest.TestCase):
    LUNA_REDRAWN_FROM_17A78246 = {
        "apps/accessories-calculator.svg", "apps/accessories-text-editor.svg",
        "apps/applications-other.svg", "apps/help-browser.svg",
        "apps/system-file-manager.svg", "apps/utilities-terminal.svg",
        "apps/web-browser.svg", "devices/computer.svg", "devices/drive-harddisk.svg",
        "places/computer.svg", "places/folder.svg", "places/folder-documents.svg",
        "places/folder-download.svg", "places/folder-music.svg",
        "places/folder-pictures.svg", "places/folder-videos.svg",
        "places/network-workgroup.svg", "places/user-desktop.svg",
        "places/user-home.svg", "places/user-trash.svg",
    }
    OTHER_THEMES = ("Classic", "Chrome", "Frutiger")

    # Luna redraws that are neither in the shared heritage set nor the flat CURATED_ICONS.
    LUNA_ONLY = {
        "apps/accessories-calculator.svg", "apps/accessories-text-editor.svg",
        "apps/applications-other.svg", "apps/help-browser.svg", "places/computer.svg",
    }

    def test_luna_selection_excludes_hand_redrawn_icons(self):
        from scripts.ricebowl_artwork import protected_heritage_icons
        self.assertTrue(self.LUNA_REDRAWN_FROM_17A78246 <= protected_heritage_icons("Luna"))
        with tempfile.TemporaryDirectory() as tmp:
            for relative in sorted(self.LUNA_REDRAWN_FROM_17A78246):
                with self.subTest(relative=relative):
                    target = Path(tmp) / "Luna" / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text("<svg>hand-redrawn</svg>")
                    self.assertFalse(write_generated_icon(
                        target, relative, "<svg>generic</svg>", heritage=True, theme="Luna"))
                    self.assertEqual(target.read_text(), "<svg>hand-redrawn</svg>")

    def test_other_themes_still_regenerate_luna_only_icons(self):
        from scripts.ricebowl_artwork import protected_heritage_icons
        with tempfile.TemporaryDirectory() as tmp:
            for theme in self.OTHER_THEMES:
                self.assertFalse(self.LUNA_ONLY & protected_heritage_icons(theme))
                for relative in sorted(self.LUNA_ONLY):
                    with self.subTest(theme=theme, relative=relative):
                        target = Path(tmp) / theme / relative
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text("<svg>old</svg>")
                        self.assertTrue(write_generated_icon(
                            target, relative, "<svg>generic</svg>", heritage=True, theme=theme))
                        self.assertEqual(target.read_text(), "<svg>generic</svg>")

    def test_shared_heritage_set_unchanged_for_every_theme(self):
        from scripts.ricebowl_artwork import CURATED_HERITAGE_ICONS, protected_heritage_icons
        for theme in ("Luna",) + self.OTHER_THEMES:
            with self.subTest(theme=theme):
                self.assertTrue(CURATED_HERITAGE_ICONS <= protected_heritage_icons(theme))
        self.assertEqual(protected_heritage_icons("Classic"), CURATED_HERITAGE_ICONS)


if __name__ == "__main__":
    unittest.main()
