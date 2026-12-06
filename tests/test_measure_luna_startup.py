"""scripts/measure_luna_startup.py: helpers, honest labelling and refusal paths.

The real measurement needs a headless labwc and runs in the clean container
(docs/evidence/luna-startup-*); these tests cover the pure parts and that the
JSON can never lose its "headless, not laptop" label.
"""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "measure_luna_startup", ROOT / "scripts" / "measure_luna_startup.py")
measure = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(measure)


class HelperTests(unittest.TestCase):
    def test_session_tree_takes_descendants_session_and_runtime_members(self):
        # (ppid, comm, session id). 12/13 are the double-forked panel and wallpaper:
        # re-parented to init and in a new session, found by their runtime dir.
        table = {1: (0, "init", 1), 10: (1, "dbus-run-session", 10),
                 11: (10, "labwc", 10), 12: (1, "riceplate-native", 50),
                 13: (1, "swaybg", 50), 14: (12, "helper", 50), 15: (14, "grandchild", 99),
                 20: (1, "other", 20), 21: (20, "child-of-other", 20), 30: (1, "setsid", 30)}
        self.assertEqual(measure.session_tree(10, table), {10, 11})
        self.assertEqual(measure.session_tree(10, table, {12, 13, 777}),
                         {10, 11, 12, 13, 14, 15})
        self.assertEqual(measure.session_tree(77, table), set())

    def test_runtime_members_match_only_the_exact_private_runtime_dir(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            runtime = str(Path(tmp) / "run")
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                env={"XDG_RUNTIME_DIR": runtime, "PATH": os.environ.get("PATH", "")})
            other = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                env={"XDG_RUNTIME_DIR": runtime + "2", "PATH": os.environ.get("PATH", "")})
            try:
                table = measure.process_table()
                found = measure.runtime_members(runtime, table)
                self.assertIn(child.pid, found)
                self.assertNotIn(other.pid, found)
                self.assertNotIn(os.getpid(), found)
            finally:
                for proc in (child, other):
                    proc.kill()
                    proc.wait()

    def test_process_table_reads_this_process_with_odd_comm_names(self):
        table = measure.process_table()
        self.assertIn(os.getpid(), table)
        self.assertEqual(table[os.getpid()][0], os.getppid())
        self.assertEqual(table[os.getpid()][2], os.getsid(0))
        stat_text = f"123 (we ird) name)) S 77 1 1 0 -1 0 0 0 0 0 5 6 0 0 20 0 1 0 1 1 1"
        with mock.patch.object(measure, "_read", return_value=stat_text):
            self.assertEqual(measure.cpu_ticks(123), 11)  # utime 5 + stime 6

    def test_self_sample_has_cpu_and_pss(self):
        info = measure.sample_tree(os.getpid())[os.getpid()]
        self.assertGreaterEqual(info["ticks"], 0)
        self.assertTrue(info["pss_kib"] is None or info["pss_kib"] > 0)  # None without smaps

    def test_summary_ignores_failed_runs_and_missing_values(self):
        runs = [{"ready": True, "panel_ipc_s": 2.0}, {"ready": True, "panel_ipc_s": 4.0},
                {"ready": False, "panel_ipc_s": 99.0}, {"ready": True, "panel_ipc_s": None}]
        self.assertEqual(measure.summarize(runs, "panel_ipc_s"),
                         {"n": 2, "min": 2.0, "median": 3.0, "max": 4.0})
        self.assertIsNone(measure.summarize([{"ready": False}], "panel_ipc_s"))

    def test_taskbar_colour_test_is_blue_not_wallpaper(self):
        self.assertTrue(measure._is_taskbar_blue(36, 100, 225))
        for rgb in ((0, 0, 0), (96, 160, 60), (240, 240, 240), (36, 100, 140)):
            self.assertFalse(measure._is_taskbar_blue(*rgb), rgb)

    def test_taskbar_painted_parses_ppm_and_needs_mostly_blue(self):
        def ppm(pixels):
            return b"P6\n%d 1\n255\n" % len(pixels) + b"".join(bytes(p) for p in pixels)

        def fake(data, code=0):
            return mock.Mock(stdout=data, returncode=code)

        blue = [(36, 100, 225)] * 10
        with mock.patch.object(measure.subprocess, "run", return_value=fake(ppm(blue))):
            self.assertTrue(measure.taskbar_painted({}, (1280, 720)))
        mixed = blue[:5] + [(0, 0, 0)] * 5
        with mock.patch.object(measure.subprocess, "run", return_value=fake(ppm(mixed))):
            self.assertFalse(measure.taskbar_painted({}, (1280, 720)))
        for bad in (b"", b"P6\n", b"not ppm", b"P6\nx y\n255\n"):
            with mock.patch.object(measure.subprocess, "run", return_value=fake(bad)):
                self.assertFalse(measure.taskbar_painted({}, (1280, 720)))
        with mock.patch.object(measure.subprocess, "run", return_value=fake(ppm(blue), 1)):
            self.assertFalse(measure.taskbar_painted({}, (1280, 720)))
        self.assertFalse(measure.taskbar_painted({}, None))

    def test_output_size_is_read_from_the_current_mode(self):
        text = "HEADLESS-1 ...\n  1280x720 px, 60.000000 Hz (preferred, current)\n"
        with mock.patch.object(measure, "run_text", return_value=text):
            self.assertEqual(measure.output_size({}), (1280, 720))
        with mock.patch.object(measure, "run_text", return_value=None):
            self.assertIsNone(measure.output_size({}))


class CommandLineTests(unittest.TestCase):
    def test_missing_tools_exit_77_and_display_or_root_is_refused(self):
        with mock.patch.object(measure.shutil, "which", return_value=None):
            self.assertEqual(measure.main(["--runs", "1"]), 77)
        with mock.patch.object(measure.shutil, "which", return_value="/usr/bin/x"), \
                mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0"}):
            self.assertEqual(measure.main(["--runs", "1"]), 2)
        with mock.patch.object(measure.os, "geteuid", return_value=0):
            self.assertEqual(measure.main(["--runs", "1"]), 2)
        with self.assertRaises(SystemExit):
            measure.main(["--runs", "0"])
        with self.assertRaises(SystemExit):
            measure.main(["--window", "1"])

    def test_json_always_carries_the_headless_label_and_host_facts(self):
        fake_run = {"run": 1, "ready": True, "labwc_socket_s": 1.0, "panel_ipc_s": 2.5,
                    "panel_pixels_s": 2.6, "idle_cpu_percent_of_one_core": 0.4,
                    "pss_total_kib_median": 123456}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "nested" / "m.json"
            env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY")}
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(measure.shutil, "which", return_value="/usr/bin/true"), \
                    mock.patch.object(measure, "one_run", return_value=fake_run), \
                    mock.patch.object(measure.os, "geteuid", return_value=1000):
                self.assertEqual(measure.main(["--runs", "2", "--out", str(out)]), 0)
            data = json.loads(out.read_text())
        self.assertEqual(data["schema"], measure.SCHEMA)
        self.assertIn("NOT numbers for the owner's laptop", data["label"])
        self.assertIn("HEADLESS", data["label"])
        self.assertFalse(data["host"]["measured_on_laptop"])
        self.assertFalse(data["host"]["real_display"])
        self.assertEqual(len(data["runs"]), 2)
        self.assertEqual(data["summary"]["panel_ipc_s"]["median"], 2.5)
        self.assertIn("the owner's laptop", data["method"]["not_covered"])

    def test_a_run_that_never_becomes_ready_makes_the_exit_status_nonzero(self):
        bad = {"run": 1, "ready": False, "error": "not ready within 60 s"}
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY")}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(measure.shutil, "which", return_value="/usr/bin/true"), \
                mock.patch.object(measure, "one_run", return_value=bad), \
                mock.patch.object(measure.os, "geteuid", return_value=1000):
            self.assertEqual(measure.main(["--runs", "1", "--out", str(Path(tmp) / "m.json")]), 1)


if __name__ == "__main__":
    unittest.main()
