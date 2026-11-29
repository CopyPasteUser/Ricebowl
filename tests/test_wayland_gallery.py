"""The native Wayland screenshot gallery must stay truthful and reproducible.

Offline and fast. Checks that screenshots/wayland/README.md, the WebP files, the
provenance JSON and scripts/publish_wayland_gallery.py agree, that every published
frame is non-blank and that the provenance carries script, command, SHA, labwc
version, size, scale and time for each image. The pixels themselves come only from
real headless labwc runs (see the README's Regenerate section).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "screenshots" / "wayland"
SCRIPT = ROOT / "scripts" / "publish_wayland_gallery.py"
spec = importlib.util.spec_from_file_location("publish_wayland_gallery", SCRIPT)
publisher = importlib.util.module_from_spec(spec)
sys.modules["publish_wayland_gallery"] = publisher
spec.loader.exec_module(publisher)


class WaylandGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.provenance = json.loads(
            (GALLERY / publisher.PROVENANCE).read_text(encoding="utf-8"))
        cls.lx10 = json.loads(
            (GALLERY / publisher.LX10_PROVENANCE).read_text(encoding="utf-8"))
        cls.sets = ((cls.provenance, "20261128"), (cls.lx10, "20261129"))
        cls.readme = (GALLERY / "README.md").read_text(encoding="utf-8")
        cls.files = sorted(path.name for path in GALLERY.glob("*.webp"))

    def test_files_provenance_publisher_and_readme_agree(self):
        listed = sorted(item["preview"] for data, _ in self.sets for item in data["images"])
        self.assertEqual(self.files, listed, "a WebP has no provenance entry (or the reverse)")
        self.assertEqual(self.files, sorted(publisher.NAMES),
                         "scripts/publish_wayland_gallery.py GALLERY differs from the files")
        linked = set(re.findall(r"\]\(([^)/]+\.webp)\)", self.readme))
        self.assertEqual(set(self.files), linked,
                         "README.md must show every gallery image and none that is missing")
        for name in self.files:
            self.assertRegex(name, r"^[a-z0-9-]+-2026112[89]\.webp$")
        old_luna = {name for name in publisher.NAMES_20261128 if "luna-" in name}
        for superseded in ("luna-desktop", "luna-start-menu", "luna-all-programs",
                           "luna-taskbar-windows", "luna-window-frame-luna"):
            self.assertNotIn(f"{superseded}-20261128.webp", old_luna, "retired frame is back")

    def test_readme_states_scope_honestly(self):
        self.assertRegex(self.readme, r"## Gallery \(28 Nov 2026 set, main@[0-9a-f]{7,40}")
        self.assertRegex(self.readme, r"## Luna re-capture \(29 Nov 2026, main@[0-9a-f]{7,40}\)")
        for phrase in ("flat titlebar colour", "26 px button slots", "text-only", "GTK4/libadwaita"):
            self.assertIn(phrase, self.readme)
        for phrase in ("headless labwc", "not physical-hardware evidence", "Regenerate"):
            self.assertIn(phrase, self.readme)
        self.assertNotIn("mockup of", self.readme.lower())

    def test_provenance_is_complete_and_hash_exact(self):
        for data, _ in self.sets:
            self.assertRegex(data["source_commit"], r"^[0-9a-f]{40}$")
            environment = data["environment"]
            self.assertEqual(environment["compositor"], "labwc")
            self.assertEqual(environment["backend"], "headless")
            self.assertRegex(environment["labwc"], r"^labwc \d")
        items = [(item, day) for data, day in self.sets for item in data["images"]]
        for item, day in items:
            name = item["preview"]
            data = (GALLERY / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), item["preview_sha256"], name)
            for field in ("script", "command", "source", "source_sha256", "rice", "shows"):
                self.assertTrue(item[field], f"{name}: empty {field}")
            self.assertRegex(item["source_sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(item["captured_utc"],
                             rf"^2026-11-{day[-2:]}T\d\d:\d\d:\d\dZ$")
            self.assertTrue(name.endswith(f"-{day}.webp"), name)
            self.assertIn(item["scale"], (1.0, 1.25))
            self.assertTrue((ROOT / item["script"]).is_file(), f"{name}: unknown script")
            self.assertIs(item["downscaled"], False, name)
            with Image.open(GALLERY / name) as image:
                self.assertEqual(list(image.size), item["size"], name)
                self.assertEqual(image.format, "WEBP")

    def test_every_frame_is_non_blank(self):
        for name in self.files:
            with Image.open(GALLERY / name) as image:
                small = image.convert("RGB").resize((32, 18))
            self.assertGreater(max(ImageStat.Stat(small).stddev), 8, f"{name} looks blank")


if __name__ == "__main__":
    unittest.main()
