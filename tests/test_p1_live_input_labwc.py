"""P1-4 / P1-11 labwc smoke: real labwc, real GTK Control Panel, real key repeat.

Starts its own headless labwc 0.7.x with a private session config directory and
a temporary HOME/XDG/runtime, drives the Control Panel with
scripts/p1_live_input_driver.py and ends only the processes it started. Skips
when labwc, wtype, wayland-info, dbus-run-session or PyGObject are missing. Nothing under the
real ~/.config is read or written.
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
sys.path.insert(0, str(ROOT))
DRIVER = ROOT / "scripts/p1_live_input_driver.py"
# A headless HOST labwc and the labwc under test NESTED in it. The nested one
# gets a real (non-virtual) wl_keyboard from the host, which is the only way a
# sandbox without /dev/uinput can show the repeat_info labwc applies from rc.xml.
INNER = """
labwc --config-dir "$P1_HOSTCFG" --startup true >"$P1_TMP/host.log" 2>&1 &
host=$!
n=0
while [ $n -lt 50 ] && [ ! -S "$XDG_RUNTIME_DIR/wayland-0" ]; do n=$((n+1)); sleep 0.2; done
WAYLAND_DISPLAY=wayland-0 wtype -P F24 -s 150000 -p F24 &
keep=$!
sleep 0.5
WAYLAND_DISPLAY=wayland-0 WLR_BACKENDS=wayland labwc --config-dir "$P1_CONFIG" --startup true \
    >"$P1_TMP/labwc.log" 2>&1 &
compositor=$!
n=0
while [ $n -lt 50 ] && [ ! -S "$XDG_RUNTIME_DIR/wayland-1" ]; do n=$((n+1)); sleep 0.2; done
export WAYLAND_DISPLAY=wayland-1 LABWC_PID=$compositor
timeout 120 /usr/bin/python3 "$P1_DRIVER"
status=$?
kill $compositor $keep $host 2>/dev/null
wait 2>/dev/null
exit $status
"""


def _gi_ok() -> bool:
    return subprocess.run(["/usr/bin/python3", "-c", "import gi; gi.require_version('Gtk','3.0')"],
                          capture_output=True).returncode == 0


@unittest.skipUnless(all(shutil.which(c) for c in ("labwc", "wtype", "wayland-info", "dbus-run-session"))
                     and os.path.exists("/usr/bin/python3") and _gi_ok(),
                     "labwc, wtype, wayland-info, dbus-run-session or PyGObject unavailable")
class LiveInputUnderLabwcTests(unittest.TestCase):
    def test_repeat_rate_changes_without_relogin_and_second_launch_repoints(self):
        from ricebowl.de import preferences, session
        with tempfile.TemporaryDirectory(prefix="ricebowl-p1-") as tmp:
            os.chmod(tmp, 0o700)
            for name in ("run", "home", "hostcfg"):
                os.mkdir(os.path.join(tmp, name), 0o700)
            Path(tmp, "hostcfg/rc.xml").write_text(
                '<?xml version="1.0"?><labwc_config></labwc_config>')
            saved = {**preferences.DEFAULTS, "input_enabled": True,
                     "repeat_rate": 15, "repeat_delay": 300}
            config = session._custom_labwc_config(None, tmp + "/run", saved)
            env = {**os.environ, "P1_TMP": tmp, "P1_CONFIG": str(config), "P1_HOSTCFG": tmp + "/hostcfg",
                   "P1_DRIVER": str(DRIVER), "LANES_ROOT": str(ROOT),
                   "RICEBOWL_DE_SESSION_CONFIG": str(config),
                   "XDG_RUNTIME_DIR": tmp + "/run", "HOME": tmp + "/home",
                   "XDG_CONFIG_HOME": tmp + "/home/c", "XDG_STATE_HOME": tmp + "/home/s",
                   "XDG_DATA_HOME": tmp + "/home/d", "WLR_BACKENDS": "headless",
                   "WLR_HEADLESS_OUTPUTS": "1", "WLR_RENDERER": "pixman",
                   "GDK_BACKEND": "wayland",
                   "RICEBOWL_DE_NESTED": "1"}
            with open(tmp + "/out.txt", "w") as out, open(tmp + "/err.txt", "w") as err:
                child = subprocess.Popen(["dbus-run-session", "--", "sh", "-c", INNER],
                                         env=env, stdout=out, stderr=err,
                                         stdin=subprocess.DEVNULL, start_new_session=True)
                try:
                    child.wait(timeout=170)
                except subprocess.TimeoutExpired:
                    pass
                finally:
                    try:
                        os.killpg(child.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    child.wait()
            stdout, stderr = Path(tmp, "out.txt").read_text(), Path(tmp, "err.txt").read_text()
            log = Path(tmp, "labwc.log").read_text() if Path(tmp, "labwc.log").exists() else ""
        if os.environ.get("P1_VERBOSE"):
            print(stdout, stderr[-1500:], log[-800:])
        if child.returncode == 77:
            self.skipTest("no GTK display under labwc")
        self.assertEqual(child.returncode, 0, stdout[-3000:] + stderr[-2000:] + log[-1500:])
        for label in ("second launch exits by itself", "open window re-pointed to the second page",
                      "still exactly one Control Panel", "page reports the change applied to the session",
                      "compositor now reports the new repeat; same session, no re-login",
                      "restore removes our input section again", "restore reaches the compositor too"):
            self.assertIn("PASS: " + label, stdout)


if __name__ == "__main__":
    unittest.main()
