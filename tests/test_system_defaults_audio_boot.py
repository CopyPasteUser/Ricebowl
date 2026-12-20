import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import rice_sounds as rs

ROOT = Path(__file__).resolve().parents[1]
BT = ROOT / "packaging" / "wayland" / "ricebowl-bluetooth-default"
SCRIPT = ROOT / "assets" / "plymouth" / "ricebowl-meridian" / "ricebowl-meridian.script"


class BluetoothDefaultTests(unittest.TestCase):
    def run_bt(self, conf, *args):
        env = {**os.environ, "RICEBOWL_BLUETOOTH_CONF": str(conf)}
        return subprocess.run([str(BT), *args], env=env, text=True, capture_output=True)

    def test_off_backs_up_sets_false_and_restore_roundtrips(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Path(d) / "main.conf"
            original = "[General]\n#x=1\n\n[Policy]\n#AutoEnable=true\nAutoEnable=true\n"
            conf.write_text(original)
            dry = self.run_bt(conf, "off", "--dry-run")
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertEqual(conf.read_text(), original)
            self.assertEqual(self.run_bt(conf, "status").stdout.count("boots ON"), 1)
            if os.getuid() != 0:
                self.assertEqual(self.run_bt(conf, "off").returncode, 1)  # needs root
                return
            self.assertEqual(self.run_bt(conf, "off").returncode, 0)
            self.assertIn("AutoEnable=false", conf.read_text())
            self.assertNotIn("AutoEnable=true\n", conf.read_text().replace("#AutoEnable=true", ""))
            self.assertEqual((Path(d) / "main.conf.ricebowl-bak").read_text(), original)
            self.assertIn("boots OFF", self.run_bt(conf, "status").stdout)
            self.assertEqual(self.run_bt(conf, "restore").returncode, 0)
            self.assertEqual(conf.read_text(), original)

    def test_no_riceBowl_code_powers_bluetooth_at_session_start(self):
        for rel in ("ricebowl/de/session.py", "ricebowl/de/rust_supervisor.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"set_bluetooth_power|bluetooth_power|power on")


class LoginSoundTests(unittest.TestCase):
    def test_login_waits_for_audio_and_retries(self):
        seen = []
        ok = lambda look: {"enabled": True, "volume": 60}
        started = rs.play("login", "meridian", wait_audio=True, settings=ok,
                          which=lambda n: f"/usr/bin/{n}" if n == "pw-play" else None,
                          spawn=lambda argv, **kw: seen.append(argv))
        self.assertTrue(started)
        argv = seen[0]
        self.assertEqual(argv[:2], ["/bin/sh", "-c"])
        self.assertIn("pipewire-0", argv[2])
        self.assertIn('"$@" && exit 0', argv[2])
        self.assertEqual(argv[4], "/usr/bin/pw-play")
        self.assertTrue(argv[-1].endswith("meridian/login.ogg"))

    def test_plain_play_is_unwrapped(self):
        seen = []
        rs.play("login", "meridian", settings=lambda look: {"enabled": True, "volume": 60},
                which=lambda n: "/usr/bin/pw-play", spawn=lambda argv, **kw: seen.append(argv))
        self.assertEqual(seen[0][0], "/usr/bin/pw-play")

    def test_wrapper_runs_player_after_socket_appears(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "ran"
            sock = Path(d) / "pipewire-0"
            import socket
            server = socket.socket(socket.AF_UNIX)
            server.bind(str(sock))
            argv = rs.wait_for_audio(["/bin/sh", "-c", f"echo ok > {marker}"])
            done = subprocess.run(argv, env={"XDG_RUNTIME_DIR": d, "PATH": "/usr/bin:/bin"}, timeout=10)
            server.close()
            self.assertEqual(done.returncode, 0)
            self.assertTrue(marker.exists())

    def test_login_callers_request_the_wait(self):
        for rel in ("ricebowl/de/session.py", "ricebowl/de/rust_supervisor.py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertRegex(text, r'rice_sounds\.play\("login",[^)]*wait_audio=True')


class MeridianBootProgressTests(unittest.TestCase):
    text = SCRIPT.read_text(encoding="utf-8")

    def test_progress_is_monotonic(self):
        body = re.search(r"fun boot_progress\(duration, progress\) \{(.*?)\n\}", self.text, re.S).group(1)
        self.assertIn("if (progress > shown_progress)", body)
        self.assertNotRegex(body, r"shown_progress\s*=\s*0")
        # the only assignment of a lower value is the initial one
        self.assertEqual(len(re.findall(r"^shown_progress = 0;", self.text, re.M)), 1)

    def test_logo_is_never_hidden_and_quit_handoff_is_handled(self):
        self.assertIn("Plymouth.SetQuitFunction(quit_splash)", self.text)
        self.assertNotRegex(self.text, r"logo_sprite\.SetOpacity\(0\);\s*\n(?!.*logo_sprite\.SetOpacity\(0\);)[^\n]*quit")


if __name__ == "__main__":
    unittest.main()
