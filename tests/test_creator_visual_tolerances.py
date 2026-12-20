"""SG4 WP4.4: the approved visual tolerances are real, measured and enforced.

The positive cases load the committed reference captures (real labwc/RicePlate
output) as "current" captures; the negative cases deliberately shift, clip or
resize those real pixels, or corrupt the layout, and must fail with a precise
message. Nothing here starts a compositor: the compositor path itself is the
`creator-handoff-render` local-CI step, which runs the same checker.
"""

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from ricebowl.de import visual_tolerances as vt
from scripts import check_creator_visual_tolerances as cli

DATA = json.loads(vt.TOLERANCE_FILE.read_text())


def capture_dir(parent: Path, mutate=None, layout_mutate=None) -> Path:
    """A handoff-shaped directory made of the references (optionally damaged)."""
    directory = parent / "captures"
    directory.mkdir()
    records = []
    for key, entry in sorted(DATA["references"].items()):
        template = key.split("/")[0]
        source = vt.REFERENCE_DIR / entry["reference_file"]
        name = f"creator-0123456789ab-{entry['reference_file']}"
        if mutate is not None:
            with Image.open(source) as image:
                changed = mutate(key, image.convert("RGB"), entry)
            changed.save(directory / name)
        else:
            shutil.copyfile(source, directory / name)
        visual = {"logical_size": entry["logical_size"], "panel_top": entry["panel_top"],
                  "panel_height": entry["panel_height"],
                  "components": copy.deepcopy(entry["components"])}
        if layout_mutate is not None:
            layout_mutate(key, visual)
        records.append({"file": name, "recipe": "creator-0123456789ab", "template": template,
                        "width": entry["width"], "height": entry["height"],
                        "scale": entry["scale"], "visual": visual})
    (directory / "manifest.json").write_text(json.dumps({"captures": records}))
    return directory


class ApprovedFileTests(unittest.TestCase):
    def test_approval_record_and_every_tolerance_carries_its_measured_basis(self):
        approval = DATA["approval"]
        self.assertEqual(approval["approved_by"],
                         "repository owner (delegated to Claude Code, 28 Nov 2026)")
        self.assertEqual(approval["date"], "2026-11-28")
        self.assertRegex(approval["measured_at_commit"], r"^[0-9a-f]{40}$")
        self.assertGreaterEqual(approval["runs"], 6)  # 5 or more repeat measurements
        for name, tolerance in DATA["tolerances"].items():
            with self.subTest(name):
                self.assertGreaterEqual(tolerance["value"], tolerance["measured_max"])
                self.assertAlmostEqual(tolerance["value"],
                                       tolerance["measured_max"] + tolerance["margin"], places=6)
                self.assertTrue(tolerance["basis"] and tolerance["unit"])
        self.assertEqual(DATA["invariants"]["min_hit_target_logical_px"], [24, 24])

    def test_all_rice_and_size_classes_have_a_hashed_real_reference(self):
        expected = {f"{rice}/{w}x{h}@{s}" for rice in ("heritage-composer", "orbit-composer")
                    for w, h, s in ((640, 480, "1.00"), (1366, 768, "1.00"),
                                    (1920, 1080, "1.00"), (1366, 768, "1.25"))}
        self.assertEqual(set(DATA["references"]), expected)
        for key, entry in DATA["references"].items():
            path = vt.REFERENCE_DIR / entry["reference_file"]
            self.assertEqual(vt.sha256_file(path), entry["reference_sha256"], key)
            with Image.open(path) as image:
                self.assertEqual(image.size, (entry["width"], entry["height"]), key)
            self.assertEqual(entry["invariant_violations"], [], key)

    def test_approved_baseline_has_no_clipped_label_and_meets_the_hit_target_minimum(self):
        for key, entry in DATA["references"].items():
            for item in entry["components"]:
                text = item.get("text")
                if text:
                    self.assertLessEqual(text["ink_width"], text["plate_width"], (key, item["id"]))
                if item["interactive"]:
                    self.assertGreaterEqual(item["rect"][2] / entry["scale"], 23.5, (key, item["id"]))
                    self.assertGreaterEqual(item["rect"][3] / entry["scale"], 23.5, (key, item["id"]))
        # Orbit's large font ends long shortcut labels in an ellipsis instead of clipping.
        orbit = DATA["references"]["orbit-composer/640x480@1.00"]["components"]
        shown = {item["id"]: item["text"]["shown"] for item in orbit if item.get("text")}
        self.assertEqual(shown["icon/Console"], "Conso…")


class EnforcementTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def check(self, **kwargs):
        return vt.check_directory(capture_dir(self.temp, **kwargs))

    def test_the_approved_references_pass_as_current_captures(self):
        report = self.check()
        self.assertEqual(report["problems"], [])
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["checked"]), 8)

    def test_cli_exit_codes_and_precise_message(self):
        good = capture_dir(self.temp)
        self.assertEqual(cli.main(["--captures", str(good)]), 0)
        bad_root = self.temp / "bad"
        bad_root.mkdir()

        def shift(key, image, entry):
            if key != "heritage-composer/1366x768@1.00":
                return image
            x, y, w, h = [c for c in entry["components"] if c["id"] == "icon/Programs"][0]["rect"]
            tile = image.crop((x, y, x + w, y + h))
            image.paste(image.getpixel((x - 2, y - 2)), (x, y, x + w, y + h))
            image.paste(tile, (x + 9, y + 7))
            return image
        bad = capture_dir(bad_root, mutate=shift)
        self.assertEqual(cli.main(["--captures", str(bad)]), 1)
        self.assertEqual(cli.main(["--captures", str(self.temp / "missing")]), 2)

    def test_a_deliberately_shifted_component_fails(self):
        def shift(key, image, entry):
            if key != "heritage-composer/1366x768@1.00":
                return image
            x, y, w, h = [c for c in entry["components"] if c["id"] == "icon/Programs"][0]["rect"]
            tile = image.crop((x, y, x + w, y + h))
            image.paste(image.getpixel((x - 2, y - 2)), (x, y, x + w, y + h))
            image.paste(tile, (x + 9, y + 7))
            return image
        problems = self.check(mutate=shift)["problems"]
        joined = "\n".join(problems)
        self.assertIn("heritage-composer/1366x768@1.00: icon/Programs ink box moved 9px", joined)
        self.assertIn("pixels", joined)  # the frame diff outside the clock also trips
        self.assertTrue(all(p.startswith("heritage-composer/1366x768@1.00") for p in problems))

    def test_a_clipped_control_fails(self):
        def clip(key, image, entry):
            if key != "orbit-composer/1366x768@1.00":
                return image
            x, y, w, h = [c for c in entry["components"] if c["id"] == "panel/launcher#0"][0]["rect"]
            # Cut the Apps label off at the launcher's right edge: ink now reaches it.
            fill = image.getpixel((x + 2, y + 6))
            image.paste(fill, (x + 20, y + 6, x + w, y + h - 6))
            from PIL import ImageDraw
            ImageDraw.Draw(image).rectangle((x + w - 12, y + 24, x + w - 1, y + 30), fill=(255, 255, 255))
            return image
        joined = "\n".join(self.check(mutate=clip)["problems"])
        self.assertIn("orbit-composer/1366x768@1.00: panel/launcher#0 ink", joined)
        self.assertIn("touches/clips at its right edge", joined)

    def test_a_resized_capture_and_a_wrong_panel_fail(self):
        def resize(key, image, entry):
            return image.resize((image.width - 8, image.height)) if "640x480" in key else image
        self.assertIn("capture size differs", "\n".join(self.check(mutate=resize)["problems"]))

    def test_panel_thickness_regression_fails(self):
        def shrink(key, image, entry):
            if key == "orbit-composer/640x480@1.00":
                image.paste(image.getpixel((300, 200)), (0, 40, image.width, 56))
            return image
        joined = "\n".join(self.check(mutate=shrink)["problems"])
        self.assertIn("panel thickness 40px differs from approved 56px", joined)

    def test_layout_regressions_fail_with_the_component_named(self):
        def hit_target(key, visual):
            if key == "heritage-composer/640x480@1.00":
                for item in visual["components"]:
                    if item["id"] == "panel/launcher#0":
                        item["rect"] = [0, 432, 20, 48]
        joined = "\n".join(vt.check_directory(capture_dir(self.temp, layout_mutate=hit_target))["problems"])
        self.assertIn("panel/launcher#0: hit target 20x48 logical px is below 24x24", joined)
        self.assertIn("panel/launcher#0 rectangle moved 68px", joined)

        other = self.temp / "other"
        other.mkdir()

        def off_screen(key, visual):
            if key == "orbit-composer/1366x768@1.00":
                for item in visual["components"]:
                    if item["id"] == "icon/Secure":
                        item["rect"][0] = 1300
                    if item["id"] == "icon/Console":
                        item["text"]["ink_width"] = 140
        joined = "\n".join(vt.check_directory(capture_dir(other, layout_mutate=off_screen))["problems"])
        self.assertIn("icon/Secure: rectangle [1300, 256, 104, 88] leaves the 1366x768 output", joined)
        self.assertIn("icon/Console: label 'Conso…' is 140px wide, wider than its 100px plate", joined)

    def test_new_truncation_and_unapproved_components_fail(self):
        def truncate(key, visual):
            if key == "heritage-composer/1366x768@1.00":
                for item in visual["components"]:
                    if item["id"] == "icon/Console":
                        item["text"].update(shown="Con…", truncated=True)
                visual["components"].append({
                    "id": "icon/Extra", "kind": "icon", "interactive": True, "hit": "x",
                    "rect": [900, 100, 104, 88],
                    "text": {"shown": "E", "truncated": False, "ink_width": 8, "plate_width": 100}})
        joined = "\n".join(vt.check_directory(capture_dir(self.temp, layout_mutate=truncate))["problems"])
        self.assertIn("icon/Console label 'Con…' is newly truncated", joined)
        self.assertIn("unapproved component icon/Extra", joined)

    def test_missing_manifest_or_references_are_refused(self):
        with self.assertRaises(ValueError):
            vt.check_directory(self.temp)
        directory = capture_dir(self.temp)
        manifest = json.loads((directory / "manifest.json").read_text())
        manifest["captures"] = manifest["captures"][:7]
        (directory / "manifest.json").write_text(json.dumps(manifest))
        problems = vt.check_directory(directory)["problems"]
        self.assertTrue(any("approved reference was not captured" in p for p in problems))
        with self.assertRaises(ValueError):
            vt.check_directory(directory, tolerance_file=self.temp / "nope.json")


if __name__ == "__main__":
    unittest.main()
