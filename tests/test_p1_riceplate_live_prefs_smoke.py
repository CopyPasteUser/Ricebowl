"""P1-4: runs scripts/smoke_riceplate_live_prefs.sh (real labwc, real RicePlate).

Skips unless labwc, grim, wlr-randr, dbus-run-session and a built
``riceplate-native`` (release or debug) exist.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/smoke_riceplate_live_prefs.sh"
BUILD = ROOT / "components/riceplate-wayland/target"
NATIVE = next((p for p in (BUILD / "release/riceplate-native", BUILD / "debug/riceplate-native")
               if p.is_file()), None)


@unittest.skipUnless(NATIVE is not None and all(shutil.which(c) for c in (
    "labwc", "grim", "wlr-randr", "dbus-run-session")), "labwc smoke tools or build missing")
class RicePlateLivePrefsTests(unittest.TestCase):
    def test_clock_quick_launch_and_autohide_apply_without_restart(self):
        result = subprocess.run(["sh", str(SCRIPT), str(NATIVE)], capture_output=True,
                                text=True, timeout=150, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 0, result.stdout[-1500:] + result.stderr[-1500:])
        self.assertIn("PASS: RicePlate applied", result.stdout)


if __name__ == "__main__":
    unittest.main()
