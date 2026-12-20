import subprocess
import tempfile
import unittest
from pathlib import Path

from ricebowl.de import share_nearby


def _which(*present):
    return lambda name: f"/usr/bin/{name}" if name in present else None


class StatusTests(unittest.TestCase):
    def test_native_install_is_found(self):
        state = share_nearby.status(which=_which("localsend_app"))
        self.assertTrue(state["available"])
        self.assertEqual(state["launcher"], ["/usr/bin/localsend_app"])
        self.assertFalse(state["flatpak"])

    def test_flatpak_install_is_found_through_flatpak_info(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0)

        state = share_nearby.status(which=_which("flatpak"), run=run)
        self.assertTrue(state["available"] and state["flatpak"])
        self.assertEqual(calls, [["/usr/bin/flatpak", "info", share_nearby.FLATPAK_ID]])
        self.assertEqual(state["launcher"][-1], share_nearby.FLATPAK_ID)

    def test_missing_tool_is_an_honest_state_with_a_hint(self):
        for which, run in ((_which(), None),
                           (_which("flatpak"), lambda argv, **kw: subprocess.CompletedProcess(argv, 1)),
                           (_which("flatpak"), lambda argv, **kw: (_ for _ in ()).throw(OSError()))):
            state = share_nearby.status(which=which, run=run or subprocess.run)
            self.assertFalse(state["available"])
            self.assertIn("not installed", state["reason"])
            self.assertIn("flathub", state["hint"])


class OpenTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = Path(self.dir.name, "a.txt")
        self.file.write_text("x")
        self.native = {"available": True, "launcher": ["/usr/bin/localsend_app"], "flatpak": False,
                       "reason": "", "hint": ""}

    def test_native_gets_the_files(self):
        calls = []
        result = share_nearby.open_app([self.file], popen=lambda argv, **kw: calls.append(argv),
                                       state=self.native)
        self.assertEqual(result, "opened-with-files")
        self.assertEqual(calls, [["/usr/bin/localsend_app", str(self.file)]])

    def test_flatpak_and_no_files_just_open_the_app(self):
        calls = []
        flat = {**self.native, "launcher": ["flatpak", "run", "x"], "flatpak": True}
        self.assertEqual(share_nearby.open_app([self.file], popen=lambda a, **k: calls.append(a),
                                               state=flat), "opened")
        self.assertEqual(share_nearby.open_app([], popen=lambda a, **k: calls.append(a),
                                               state=self.native), "opened")
        self.assertEqual(calls, [["flatpak", "run", "x"], ["/usr/bin/localsend_app"]])

    def test_unavailable_raises_the_reason(self):
        gone = {"available": False, "launcher": None, "flatpak": False,
                "reason": "LocalSend is not installed.", "hint": "x"}
        with self.assertRaisesRegex(RuntimeError, "not installed"):
            share_nearby.open_app([], state=gone, popen=lambda *a, **k: self.fail("started"))

    def test_bad_paths_are_refused(self):
        link = Path(self.dir.name, "link")
        link.symlink_to(self.file)
        for bad in ("relative.txt", self.dir.name, Path(self.dir.name, "missing"), link):
            with self.assertRaises(ValueError, msg=str(bad)):
                share_nearby.open_app([bad], state=self.native,
                                      popen=lambda *a, **k: self.fail("started"))
        with self.assertRaises(ValueError):
            share_nearby.open_app([self.file] * 65, state=self.native,
                                  popen=lambda *a, **k: self.fail("started"))

    def test_start_failure_is_reported(self):
        def boom(*a, **k):
            raise OSError("no")

        with self.assertRaises(RuntimeError):
            share_nearby.open_app([], popen=boom, state=self.native)


if __name__ == "__main__":
    unittest.main()
