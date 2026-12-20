import io
import subprocess
import unittest

from ricebowl.de import fingerprint


def _which(*names):
    return lambda name: f"/usr/bin/{name}" if name in names else None


def _done(out="", code=0):
    return lambda argv, **kw: subprocess.CompletedProcess(argv, code, stdout=out, stderr="")


LISTED = """found 1 devices
Device at /net/reactivated/Fprint/Device/0
Using device /net/reactivated/Fprint/Device/0
Fingerprints for user simon on Goodix MOC (press):
 - #0: right-index-finger
 - #1: left-thumb
"""


class StatusTests(unittest.TestCase):
    def test_reader_with_fingers(self):
        state = fingerprint.status(user="simon", which=_which("fprintd-list"), run=_done(LISTED))
        self.assertEqual(state["state"], "ready")
        self.assertEqual(state["device"], "Goodix MOC")
        self.assertEqual(state["fingers"], ["right-index-finger", "left-thumb"])

    def test_reader_without_fingers(self):
        text = "User simon has no fingerprints enrolled for Goodix MOC (press).\n"
        state = fingerprint.status(user="simon", which=_which("fprintd-list"), run=_done(text))
        self.assertEqual((state["state"], state["fingers"]), ("ready", []))

    def test_no_device_matches_this_machine(self):
        state = fingerprint.status(user="simon", which=_which("fprintd-list"),
                                   run=_done("No devices available\n"))
        self.assertEqual(state["state"], "no_device")

    def test_missing_tool_and_broken_service_are_distinct(self):
        self.assertEqual(fingerprint.status(which=_which())["state"], "not_installed")
        self.assertEqual(fingerprint.status(which=_which("fprintd-list"),
                                            run=_done("Failed to connect", 1))["state"], "unavailable")

        def boom(*a, **k):
            raise OSError

        self.assertEqual(fingerprint.status(which=_which("fprintd-list"), run=boom)["state"],
                         "unavailable")

    def test_unknown_finger_names_are_ignored(self):
        text = LISTED + " - #2: evil-finger\n"
        state = fingerprint.status(user="s", which=_which("fprintd-list"), run=_done(text))
        self.assertEqual(len(state["fingers"]), 2)


class _Proc:
    def __init__(self, lines):
        self.stdout = io.StringIO("".join(lines))
        self.killed = False

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0

    def kill(self):
        self.killed = True


class EnrollTests(unittest.TestCase):
    def test_progress_and_completion(self):
        events = []
        proc = _Proc(["Using device x\n", "Enroll result: enroll-stage-passed\n",
                      "Enroll result: enroll-retry-scan\n", "Enroll result: enroll-completed\n"])
        self.assertTrue(fingerprint.enroll(
            "right-index-finger", lambda *e: events.append(e), which=_which("fprintd-enroll"),
            popen=lambda argv, **kw: (events.append(argv), proc)[1]))
        self.assertEqual(events[0], ["/usr/bin/fprintd-enroll", "-f", "right-index-finger"])
        self.assertEqual([e[0] for e in events[1:]], [False, False, True])

    def test_failure_is_an_error_with_the_reason(self):
        proc = _Proc(["Enroll result: enroll-data-full\n"])
        with self.assertRaisesRegex(fingerprint.FingerprintError, "cannot store"):
            fingerprint.enroll("left-thumb", which=_which("fprintd-enroll"),
                               popen=lambda *a, **k: proc)

    def test_no_answer_is_an_error(self):
        with self.assertRaises(fingerprint.FingerprintError):
            fingerprint.enroll("left-thumb", which=_which("fprintd-enroll"),
                               popen=lambda *a, **k: _Proc(["nothing useful\n"]))

    def test_bad_finger_and_missing_tool(self):
        with self.assertRaises(ValueError):
            fingerprint.enroll("tail", which=_which("fprintd-enroll"))
        with self.assertRaises(fingerprint.FingerprintError):
            fingerprint.enroll("left-thumb", which=_which())


class RemoveTests(unittest.TestCase):
    def test_remove_runs_delete_for_the_user(self):
        calls = []
        fingerprint.remove_all(user="simon", which=_which("fprintd-delete"),
                               run=lambda argv, **kw: (calls.append(argv), subprocess.CompletedProcess(argv, 0))[1])
        self.assertEqual(calls, [["/usr/bin/fprintd-delete", "simon"]])
        with self.assertRaises(fingerprint.FingerprintError):
            fingerprint.remove_all(user="s", which=_which("fprintd-delete"), run=_done("", 1))


class PamScriptTests(unittest.TestCase):
    SCRIPT = str(__import__("pathlib").Path(__file__).resolve().parents[1]
                 / "packaging" / "wayland" / "ricebowl-fingerprint-pam")

    def test_script_is_valid_shell_and_status_is_read_only(self):
        self.assertEqual(subprocess.run(["sh", "-n", self.SCRIPT]).returncode, 0)
        done = subprocess.run(["sh", self.SCRIPT, "status"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        self.assertIn("Fingerprint unlocking through PAM", done.stdout)

    def test_unknown_command_is_refused(self):
        self.assertEqual(subprocess.run(["sh", self.SCRIPT, "bogus"],
                                        capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
