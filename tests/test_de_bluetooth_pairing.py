"""Pairing with PIN, passkey, confirmation and shown codes, over a real private D-Bus."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from ricebowl.de import bluetooth_pairing as pairing

ROOT = Path(__file__).resolve().parents[1]
CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd"><busconfig>
<listen>unix:path={}</listen><auth>EXTERNAL</auth><policy context="default">
<allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/>
</policy></busconfig>"""
CLIENT = textwrap.dedent("""
    import json, sys, threading
    from ricebowl import bluetooth_dbus
    from ricebowl.de import bluetooth_pairing as pairing
    answers, limit = json.loads(sys.argv[1]), float(sys.argv[2])
    seen, closed = [], []
    class Prompt:
        def ask(self, question):
            seen.append([question.kind, question.code])
            if answers:
                value = answers.pop(0)
                threading.Timer(0.1, question.answer, (value,)).start()
        def close(self):
            closed.append(True)
    error = None
    try:
        pairing.pair("AA:BB:CC:00:11:22", Prompt(), adapter="/org/bluez/hci0", limit=limit)
    except pairing.SettingsError as exc:
        error = str(exc)
    paired, connected = bluetooth_dbus.snapshot()[2][0][2:]
    print(json.dumps([seen, error, paired, connected, bool(closed)]))
""")


@unittest.skipUnless(shutil.which("dbus-daemon"), "dbus-daemon is not installed")
class PairingTests(unittest.TestCase):
    def pair(self, mode, *answers, limit=15):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder, "bus.conf")
            config.write_text(CONFIG.format(Path(folder, "bus")))
            env = {**os.environ, "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={folder}/bus",
                   "PYTHONPATH": str(ROOT)}
            started = []
            try:
                for command in (("dbus-daemon", f"--config-file={config}", "--nofork",
                                 "--print-address"),
                                (sys.executable, str(ROOT / "tests/fake_bluez.py"), mode)):
                    started.append(subprocess.Popen(command, env=env, text=True,
                                                    stdout=subprocess.PIPE))
                    self.assertTrue(started[-1].stdout.readline())
                answer = subprocess.run(
                    (sys.executable, "-c", CLIENT, json.dumps(answers), str(limit)),
                    env=env, capture_output=True, text=True, timeout=40, check=False)
                self.assertEqual(answer.returncode, 0, answer.stderr)
                return json.loads(answer.stdout)
            finally:
                for process in reversed(started):
                    process.terminate()
                    process.wait(5)
                    process.stdout.close()

    def test_every_kind_of_code_pairs_trusts_and_connects(self):
        for mode, answers, seen in (("pin", ["1234"], [["pin", ""]]),
                                    ("passkey", ["004711"], [["passkey", ""]]),
                                    ("confirm", [True], [["confirm", "042042"]]),
                                    ("show", [], [["show", "000987"]]),
                                    ("plain", [], [])):
            with self.subTest(mode):
                self.assertEqual(self.pair(mode, *answers), [seen, None, True, True, True])

    def test_wrong_refused_and_missing_answers_leave_it_unpaired(self):
        for mode, answers, limit, message in (
                ("pin", ["9999"], 15, "did not accept the code"),
                ("pin", [None], 15, "was cancelled"),
                ("confirm", [None], 15, "was cancelled"),
                ("show-wait", [None], 15, "was cancelled"),
                ("confirm", [], 1, "in time"),
                ("stranger", [True], 15, "refused to pair"),
                ("away", [], 15, "does not answer")):
            with self.subTest(mode=mode, answers=answers):
                seen, error, paired, connected, closed = self.pair(mode, *answers, limit=limit)
                self.assertIn(message, error)
                self.assertEqual((paired, connected, closed), (False, False, True))
                self.assertEqual(seen == [], mode in ("stranger", "away"))

    def test_only_sensible_codes_are_sent(self):
        for kind, good, bad in (("pin", ("0000", "abc-9"), ("", "x" * 17, "a\n", None, 1234)),
                                ("passkey", ("0", "123456"), ("", "1234567", "12a", "²", None)),
                                ("confirm", (True,), (False, None, "yes"))):
            self.assertTrue(all(pairing.valid_answer(kind, value) for value in good), kind)
            self.assertFalse(any(pairing.valid_answer(kind, value) for value in bad), kind)


if __name__ == "__main__":
    unittest.main()
