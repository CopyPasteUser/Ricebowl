"""Lane C: Appearance and Power pages in a real GTK window under headless labwc.

Skips when labwc, dbus-run-session or PyGObject are missing. Uses a temporary
HOME/XDG/runtime dir, a private D-Bus session and a private labwc that this test
starts and stops itself; only the system-service boundary is faked.
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "scripts/lane_c_pages_driver.py"
INNER = """
labwc --config-dir "$LANES_TMP/labwc" --startup true >"$LANES_TMP/labwc.log" 2>&1 &
compositor=$!
n=0
while [ $n -lt 50 ] && [ ! -S "$XDG_RUNTIME_DIR/wayland-0" ]; do n=$((n+1)); sleep 0.2; done
/usr/bin/python3 "$LANES_DRIVER"
status=$?
kill $compositor 2>/dev/null
wait $compositor 2>/dev/null
exit $status
"""


def _gi_ok() -> bool:
    return subprocess.run(["/usr/bin/python3", "-c", "import gi; gi.require_version('Gtk','3.0')"],
                          capture_output=True).returncode == 0


@unittest.skipUnless(all(shutil.which(c) for c in ("labwc", "dbus-run-session"))
                     and os.path.exists("/usr/bin/python3") and _gi_ok(),
                     "labwc, dbus-run-session or PyGObject unavailable")
class AppearancePowerUnderLabwcTests(unittest.TestCase):
    def run_state(self, state):
        with tempfile.TemporaryDirectory(prefix="ricebowl-lane-s-") as tmp:
            os.chmod(tmp, 0o700)
            for name in ("run", "home", "labwc"):
                os.mkdir(os.path.join(tmp, name), 0o700)
            env = {**os.environ, "LANES_TMP": tmp, "LANES_ROOT": str(ROOT),
                   "LANES_DRIVER": str(DRIVER), "LANEC_WLOPM": state,
                   "XDG_RUNTIME_DIR": tmp + "/run", "HOME": tmp + "/home",
                   "XDG_CONFIG_HOME": tmp + "/home/c", "XDG_STATE_HOME": tmp + "/home/s",
                   "XDG_DATA_HOME": tmp + "/home/d", "WLR_BACKENDS": "headless",
                   "WLR_HEADLESS_OUTPUTS": "1", "WLR_RENDERER": "pixman",
                   "GDK_BACKEND": "wayland", "WAYLAND_DISPLAY": "wayland-0",
                   "RICEBOWL_DE_NESTED": "1"}
            # Output goes to files, not pipes, so no helper the session starts
            # can keep this test waiting; the whole group is ended afterwards.
            with open(tmp + "/out.txt", "w") as out, open(tmp + "/err.txt", "w") as err:
                child = subprocess.Popen(["dbus-run-session", "--", "sh", "-c", INNER],
                                         env=env, stdout=out, stderr=err,
                                         stdin=subprocess.DEVNULL, start_new_session=True)
                try:
                    child.wait(timeout=150)
                except subprocess.TimeoutExpired:
                    pass
                finally:
                    try:
                        os.killpg(child.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    child.wait()
            result = subprocess.CompletedProcess(
                [], child.returncode, Path(tmp, "out.txt").read_text(),
                Path(tmp, "err.txt").read_text())
        if result.returncode == 77:
            self.skipTest("no GTK display under labwc")
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr[-1500:])
        return result.stdout

    def test_wlopm_present(self):
        out = self.run_state("1")
        for label in ("appearance running separate", "appearance round trip",
                      "power screen off enabled with wlopm", "power lock saved"):
            self.assertIn(f"PASS: {label}", out)

    def test_wlopm_missing_disables_screen_off_with_reason(self):
        out = self.run_state("0")
        for label in ("appearance offers xp-luna-columns", "power screen off disabled with reason",
                      "power lock stays editable", "power screen off untouched when disabled"):
            self.assertIn(f"PASS: {label}", out)
        self.assertNotIn("FAIL", out)


if __name__ == "__main__":
    unittest.main()
