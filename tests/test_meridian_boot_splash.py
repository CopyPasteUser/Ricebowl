import configparser
import re
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEME = ROOT / "assets" / "plymouth" / "ricebowl-meridian"
SWITCH = ROOT / "packaging" / "wayland" / "ricebowl-plymouth"


def png_size(path):
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", header[16:24])


class ThemeFileTests(unittest.TestCase):
    def test_theme_descriptor_points_at_the_installed_script(self):
        parser = configparser.ConfigParser()
        parser.read(THEME / "ricebowl-meridian.plymouth", encoding="utf-8")
        self.assertEqual(parser["Plymouth Theme"]["ModuleName"], "script")
        self.assertEqual(parser["script"]["ImageDir"], "/usr/share/plymouth/themes/ricebowl-meridian")
        self.assertTrue(parser["script"]["ScriptFile"].endswith("/ricebowl-meridian.script"))

    def test_script_uses_only_files_that_exist_and_balances_braces(self):
        text = (THEME / "ricebowl-meridian.script").read_text(encoding="utf-8")
        for name in re.findall(r'Image\("([^"]+)"\)', text):
            self.assertTrue((THEME / name).is_file(), name)
        code = re.sub(r"#.*", "", text)
        self.assertEqual(code.count("{"), code.count("}"))
        self.assertEqual(code.count("("), code.count(")"))

    def test_script_handles_the_prompts_a_boot_can_need(self):
        text = (THEME / "ricebowl-meridian.script").read_text(encoding="utf-8")
        for hook in ("SetBootProgressFunction", "SetDisplayPasswordFunction",
                     "SetDisplayQuestionFunction", "SetDisplayNormalFunction",
                     "SetDisplayMessageFunction"):
            self.assertIn(f"Plymouth.{hook}(", text)

    def test_images_have_the_sizes_the_script_expects(self):
        self.assertEqual(png_size(THEME / "logo.png"), (192, 192))
        self.assertEqual(png_size(THEME / "track.png"), png_size(THEME / "fill.png"))

    def test_images_are_reproducible_from_the_generator(self):
        done = subprocess.run(["python3", str(ROOT / "scripts" / "gen_meridian_boot_assets.py"),
                               "--check"])
        self.assertEqual(done.returncode, 0)

    def test_provenance_is_stated(self):
        text = (THEME / "PROVENANCE.md").read_text(encoding="utf-8")
        self.assertIn("original", text)
        self.assertIn("NOT active by default", text)


class SwitchScriptTests(unittest.TestCase):
    def test_script_is_valid_shell_status_is_read_only_and_bad_arg_refused(self):
        self.assertEqual(subprocess.run(["sh", "-n", str(SWITCH)]).returncode, 0)
        status = subprocess.run(["sh", str(SWITCH), "status"], capture_output=True, text=True)
        self.assertEqual(status.returncode, 0)
        self.assertIn("boot splash:", status.stdout)
        self.assertEqual(subprocess.run(["sh", str(SWITCH), "bogus"],
                                        capture_output=True).returncode, 2)

    @unittest.skipUnless(shutil.which("update-alternatives") and shutil.which("update-initramfs")
                         and Path("/usr/share/plymouth/themes/default.plymouth").exists(),
                         "needs a Debian-style Plymouth setup")
    def test_dry_run_changes_nothing_and_lists_the_steps(self):
        import os
        env = {**os.environ, "RICEBOWL_PLYMOUTH_SRC": str(THEME)}
        done = subprocess.run(["sh", str(SWITCH), "enable", "--dry-run"], capture_output=True,
                              text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("would run: update-alternatives --set default.plymouth", done.stdout)
        self.assertIn("would run: update-initramfs -u", done.stdout)
        self.assertIn("nothing was changed", done.stdout)


if __name__ == "__main__":
    unittest.main()
