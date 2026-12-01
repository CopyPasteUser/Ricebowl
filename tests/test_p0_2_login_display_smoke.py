"""P0-2 smoke: a saved 2560x1440@1.5 layout is applied at full-login start.

Real labwc (headless, two outputs, pixman) and real wlr-randr; temporary HOME and
runtime dir; the driver calls the session's login hook. Skips without labwc,
wlr-randr or dbus-run-session. Nothing outside the temp dir is touched.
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
DRIVER = ROOT / "scripts/p0_2_login_display_driver.py"
INNER = """
labwc --config-dir "$P02_TMP/labwc" --startup true >"$P02_TMP/labwc.log" 2>&1 &
compositor=$!
n=0
while [ $n -lt 50 ] && [ ! -S "$XDG_RUNTIME_DIR/wayland-0" ]; do n=$((n+1)); sleep 0.2; done
timeout 60 "$P02_PYTHON" "$P02_DRIVER"
status=$?
kill $compositor 2>/dev/null
wait $compositor 2>/dev/null
exit $status
"""


@unittest.skipUnless(all(shutil.which(c) for c in ("labwc", "wlr-randr", "dbus-run-session")),
                     "labwc, wlr-randr or dbus-run-session unavailable")
class SavedLayoutAtLoginSmoke(unittest.TestCase):
    def test_saved_scale_applied_before_panel_and_mismatch_untouched(self):
        with tempfile.TemporaryDirectory(prefix="ricebowl-p02-") as tmp:
            os.chmod(tmp, 0o700)
            for name in ("run", "home", "labwc"):
                os.mkdir(os.path.join(tmp, name), 0o700)
            env = {**os.environ, "P02_TMP": tmp, "P02_ROOT": str(ROOT),
                   "P02_DRIVER": str(DRIVER), "P02_PYTHON": sys.executable,
                   "XDG_RUNTIME_DIR": tmp + "/run", "HOME": tmp + "/home",
                   "XDG_CONFIG_HOME": tmp + "/home/c", "XDG_STATE_HOME": tmp + "/home/s",
                   "XDG_DATA_HOME": tmp + "/home/d", "WLR_BACKENDS": "headless",
                   "WLR_HEADLESS_OUTPUTS": "2", "WLR_RENDERER": "pixman",
                   "WAYLAND_DISPLAY": "wayland-0"}
            with open(tmp + "/out.txt", "w") as out, open(tmp + "/err.txt", "w") as err:
                child = subprocess.Popen(["dbus-run-session", "--", "sh", "-c", INNER],
                                         env=env, stdout=out, stderr=err,
                                         stdin=subprocess.DEVNULL, start_new_session=True)
                try:
                    child.wait(timeout=120)
                except subprocess.TimeoutExpired:
                    pass
                finally:
                    try:
                        os.killpg(child.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    child.wait()
            stdout, stderr = Path(tmp, "out.txt").read_text(), Path(tmp, "err.txt").read_text()
        self.assertEqual(child.returncode, 0, stdout[-3000:] + stderr[-1500:])
        for label in ("exact match applied", "2560x1440 at 1.5 on every output",
                      "no guarded trial or prompt was started", "mismatched outputs untouched",
                      "nothing saved is untouched"):
            self.assertIn(f"PASS: {label}", stdout)
        self.assertNotIn("FAIL", stdout)


if __name__ == "__main__":
    unittest.main()
