"""Tests for the original 4-style RiceBowl utility & Riceware app icon suite."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "gen_ricebowl_app_icons.py"
SVG_NS = "{http://www.w3.org/2000/svg}"


def _load_gen():
    spec = importlib.util.spec_from_file_location("gen_ricebowl_app_icons_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


gen = _load_gen()


class RiceBowlAppIconsTests(unittest.TestCase):
    def test_generator_check_is_clean(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--check"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_all_15_icons_exist_in_all_4_styles_and_luna_pngs(self) -> None:
        icons_root = ROOT / "assets" / "icons"
        for stem in gen.ALL_STEMS:
            for theme_dir in (
                "RiceBowl-Meridian-Icons",
                "RiceHub-Ten-Penguin",
                "RiceHub-Luna-Icons",
                "RiceBowl-Phantom-Icons",
            ):
                svg = icons_root / theme_dir / "scalable" / "apps" / f"{stem}.svg"
                self.assertTrue(svg.is_file(), f"missing {svg}")
            for size in (16, 24, 32, 48):
                png = icons_root / "RiceHub-Luna-Icons" / f"{size}x{size}" / "apps" / f"{stem}.png"
                self.assertTrue(png.is_file(), f"missing {png}")

    def test_generated_svgs_are_pure_self_contained_geometry(self) -> None:
        for path in sorted(gen.build_outputs()):
            with self.subTest(icon=str(path.relative_to(ROOT))):
                root = ET.parse(path).getroot()
                self.assertEqual(root.tag, f"{SVG_NS}svg")
                self.assertEqual(root.get("viewBox"), "0 0 64 64")
                tags = {el.tag.removeprefix(SVG_NS) for el in root.iter()}
                self.assertFalse(tags & {"image", "script", "foreignObject", "text", "use"}, tags)
                raw = path.read_text(encoding="utf-8").lower()
                for forbidden in ("href", "data:", "base64", "apple"):
                    self.assertNotIn(forbidden, raw)

    @unittest.skipUnless(shutil.which("rsvg-convert"), "rsvg-convert not installed")
    def test_meridian_and_phantom_icons_render_with_transparent_corners(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory(prefix="rb-app-icons-") as tmp:
            for theme_dir in ("RiceBowl-Meridian-Icons", "RiceBowl-Phantom-Icons"):
                for stem in ("ricebowl-clock", "ricebowl-color-picker", "ricebowl-welcome", "ricefield"):
                    svg = ROOT / "assets" / "icons" / theme_dir / "scalable" / "apps" / f"{stem}.svg"
                    png = Path(tmp) / f"{theme_dir}-{stem}.png"
                    subprocess.run(
                        ["rsvg-convert", "-w", "64", "-h", "64", "-o", str(png), str(svg)],
                        check=True,
                    )
                    img = Image.open(png).convert("RGBA")
                    self.assertEqual(img.size, (64, 64))
                    self.assertEqual(img.getpixel((0, 0))[3], 0, f"{theme_dir}/{stem} corner not transparent")
                    self.assertGreater(img.getpixel((32, 32))[3], 200, f"{theme_dir}/{stem} center empty")


if __name__ == "__main__":
    unittest.main()
