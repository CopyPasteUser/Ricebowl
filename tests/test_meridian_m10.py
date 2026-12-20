"""Phase M10: Meridian quality pass, rice switching/rollback, and asset integrity."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ricebowl import cli  # noqa: E402
from ricebowl.de import meridian_appearance, recipes, session  # noqa: E402


class MeridianM10QualityTests(unittest.TestCase):
    def test_first_login_recipe_remains_xp_luna_o_m6(self) -> None:
        self.assertEqual(session.FIRST_LOGIN_RECIPE, "xp-luna-columns")

    def test_recipe_select_meridian_and_rollback_to_xp_luna(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ricebowl-m10-switch-") as tmp:
            root = Path(tmp)
            env = {
                **os.environ,
                "HOME": str(root),
                "XDG_CONFIG_HOME": str(root / ".config"),
                "XDG_STATE_HOME": str(root / ".local/state"),
                "XDG_DATA_HOME": str(root / ".local/share"),
            }
            with mock.patch.dict(os.environ, env, clear=True):
                rc_m = cli.main(["de", "recipe-select", "--recipe", "meridian"])
                self.assertEqual(rc_m, 0)
                self.assertEqual(recipes.current_selection()[0], "meridian")

                rc_l = cli.main(["de", "recipe-select", "--recipe", "xp-luna-columns"])
                self.assertEqual(rc_l, 0)
                self.assertEqual(recipes.current_selection()[0], "xp-luna-columns")

                rc_r = cli.main(["de", "recipe-restore"])
                self.assertEqual(rc_r, 0)
                self.assertEqual(recipes.current_selection()[0], "meridian")

    def test_meridian_assets_generator_check_passes(self) -> None:
        done = subprocess.run(
            [sys.executable, str(ROOT / "scripts/build_meridian_assets.py"), "--check"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_meridian_icon_theme_and_inter_font_defaults(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ricebowl-m10-env-") as tmp:
            env = {"HOME": tmp, "XDG_CONFIG_HOME": str(Path(tmp) / ".config")}
            self.assertTrue(meridian_appearance.prefers_inter_app_font(env))
            icons_dir = ROOT / "assets/icons/RiceBowl-Meridian-Icons"
            self.assertTrue((icons_dir / "index.theme").is_file())
            self.assertTrue((icons_dir / "scalable/apps/system-file-manager.svg").is_file())
            self.assertTrue((icons_dir / "scalable/apps/utilities-terminal.svg").is_file())
            self.assertTrue((icons_dir / "scalable/places/folder.svg").is_file())


if __name__ == "__main__":
    unittest.main()
