"""scripts/measure_luna_perf.py: statistics, window maths, labelling and refusal paths.

The real measurement needs labwc (headless in the clean container, or a nested X11
window on a laptop); these tests cover the pure parts, that no run can lose its
"not bare metal" label, and that the read-only XFCE sampler never signals anything.
"""

import importlib.util
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "measure_luna_perf", ROOT / "scripts" / "measure_luna_perf.py")
perf = importlib.util.module_from_spec(SPEC)
sys.modules["measure_luna_perf"] = perf
SPEC.loader.exec_module(perf)


class StatisticsTests(unittest.TestCase):
    def test_quantile_interpolates_and_handles_one_value(self):
        self.assertEqual(perf.quantile([5.0], 0.9), 5.0)
        self.assertEqual(perf.quantile([1, 2, 3, 4], 0.5), 2.5)
        self.assertEqual(perf.quantile([4, 1, 3, 2], 0.0), 1)
        self.assertEqual(perf.quantile([4, 1, 3, 2], 1.0), 4)

    def test_spread_reports_range_and_flags_noise(self):
        steady = perf.spread([10, 10.5, 11, 10.2, 10.8])
        self.assertEqual((steady["n"], steady["min"], steady["max"]), (5, 10, 11))
        self.assertFalse(steady["noisy"])
        noisy = perf.spread([1, 1, 1, 9, 12])
        self.assertTrue(noisy["noisy"])
        self.assertIsNone(perf.spread([]))
        self.assertIsNone(perf.spread([None, None]))
        self.assertFalse(perf.spread([3])["noisy"])


class WindowTests(unittest.TestCase):
    def test_window_stats_uses_nanosecond_cpu_and_pss_medians(self):
        def sample(ns_a, ns_b, pss_a, pss_b):
            return {1: {"comm": "labwc", "ns": ns_a, "ticks": 0, "threads": 2,
                        "Pss": pss_a, "Pss_Anon": pss_a // 2},
                    2: {"comm": "mako", "ns": ns_b, "ticks": 0, "threads": 1,
                        "Pss": pss_b, "Pss_Anon": pss_b // 2}}

        samples = [sample(0, 0, 1000, 100), sample(50_000_000, 0, 1100, 100),
                   sample(100_000_000, 10_000_000, 1200, 120)]
        rows, summary = perf.window_stats(samples, 10.0)
        by_name = {row["comm"]: row for row in rows}
        self.assertEqual(by_name["labwc"]["cpu_percent_of_one_core"], 1.0)
        self.assertEqual(by_name["mako"]["cpu_percent_of_one_core"], 0.1)
        self.assertEqual(by_name["labwc"]["pss_kib_median"], 1100)
        self.assertEqual(summary["cpu_percent_of_one_core_schedstat"], 1.1)
        self.assertEqual(summary["processes"], 2)
        self.assertEqual(rows[0]["comm"], "labwc")  # largest PSS first

    def test_window_stats_counts_voluntary_switches_as_wakeups(self):
        first = {1: {"comm": "a", "ns": 0, "ticks": 0, "threads": 1, "Pss": 10, "vcs": 100}}
        last = {1: {"comm": "a", "ns": 1_000_000, "ticks": 0, "threads": 1, "Pss": 10, "vcs": 160}}
        rows, summary = perf.window_stats([first, last], 10.0)
        self.assertEqual(rows[0]["wakeups_per_s"], 6.0)
        self.assertEqual(summary["wakeups_per_s_total"], 6.0)

    def test_voluntary_switches_reads_this_process(self):
        time.sleep(0.01)  # give up the CPU at least once, however quiet the host is
        self.assertGreaterEqual(perf.voluntary_switches(os.getpid()) or 0, 1)
        self.assertIsNone(perf.voluntary_switches(2 ** 22 + 12345))

    def test_processes_that_start_in_the_window_are_not_counted_for_cpu(self):
        first = {1: {"comm": "a", "ns": 0, "ticks": 0, "threads": 1, "Pss": 10}}
        last = {1: {"comm": "a", "ns": 10_000_000, "ticks": 1, "threads": 1, "Pss": 10},
                9: {"comm": "late", "ns": 5_000_000_000, "ticks": 500, "threads": 1,
                    "Pss": 10}}
        _rows, summary = perf.window_stats([first, last], 10.0)
        self.assertEqual(summary["cpu_percent_of_one_core_schedstat"], 0.1)

    def test_cpu_ns_reads_this_process_and_misses_cleanly(self):
        self.assertGreater(perf.cpu_ns(os.getpid()) or 0, 0)
        self.assertIsNone(perf.cpu_ns(2 ** 22 + 12345))
        self.assertIn("Pss", perf.smaps_rollup(os.getpid()))


class SummaryTests(unittest.TestCase):
    def run_record(self, frame, cpu, pss, latency):
        trials = [{"ok": True, "latency_ms": value, "complete_ms": value + 1,
                   "baseline_stable": True, "closed_after": True} for value in latency]
        trials.append({"ok": False, "baseline_stable": False, "closed_after": False})
        return {
            "ready": True, "labwc_socket_s": 0.2, "panel_ipc_s": frame - 0.05,
            "first_frame_s": frame,
            "idle": {"cpu_percent_of_one_core_schedstat": cpu, "pss_total_kib_median": pss,
                     "pss_anon_total_kib_median": pss // 2, "processes": 3,
                     "per_process": [{"comm": "labwc", "pss_kib_median": pss // 2,
                                      "cpu_percent_of_one_core": cpu}]},
            "interaction": {"start": {"trials": trials,
                                      "summary": {"capture_interval_median_ms": 16.7}}},
        }

    def test_summary_pools_trials_and_counts_failures(self):
        runs = [self.run_record(1.2, 0.1, 60000, [30, 32, 34]),
                self.run_record(1.3, 0.2, 61000, [31, 33, 90]),
                {"ready": False, "error": "x"}]
        out = perf.summarize(runs)
        self.assertEqual(out["first_frame_s"]["n"], 2)
        self.assertEqual(out["idle_pss_total_kib"]["median"], 60500)
        latency = out["latency_start_ms"]
        self.assertEqual((latency["trials"], latency["ok"]), (8, 6))
        self.assertEqual(latency["unstable_baselines"], 2)
        self.assertEqual(latency["not_closed_after"], 2)
        self.assertEqual(latency["pooled"]["max"], 90)
        self.assertEqual(latency["per_run_medians"]["n"], 2)
        self.assertEqual(out["per_process_by_name"]["labwc"]["runs_present"], 2)
        # Actions with no data stay present but empty rather than invented.
        self.assertIsNone(out["latency_tray_volume_ms"]["pooled"])


class RefusalAndLabelTests(unittest.TestCase):
    def test_labels_say_what_the_numbers_are_not(self):
        self.assertIn("Not laptop numbers", perf.LABELS["headless"])
        self.assertIn("not DRM scanout", perf.LABELS["x11"])
        self.assertIn("Not a bare-metal", perf.LABELS["x11"])
        joined = " ".join(perf.NOT_COVERED)
        for word in ("battery", "photon", "scanout", "warm"):
            self.assertIn(word, joined)

    def test_refuses_root_and_bad_arguments(self):
        with mock.patch.object(perf.os, "geteuid", return_value=0):
            self.assertEqual(perf.main(["--runs", "1"]), 2)
        with self.assertRaises(SystemExit):
            perf.main(["--runs", "0"])

    def test_headless_refuses_a_display_in_the_environment(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":0"}), \
                mock.patch.object(perf.shutil, "which", return_value="/usr/bin/x"), \
                mock.patch.object(Path, "is_file", return_value=True):
            self.assertEqual(perf.main(["--backend", "headless"]), 2)

    def test_x11_cannot_run_the_full_login_path(self):
        self.assertEqual(perf.main(["--backend", "x11", "--session", "full"]), 2)

    def test_xfce_sampler_is_read_only_and_names_the_process_set(self):
        self.assertIn("xfwm4", perf.XFCE_SHELL)
        self.assertNotIn("claude", perf.XFCE_SHELL)
        source = (ROOT / "scripts" / "measure_luna_perf.py").read_text(encoding="utf-8")
        body = source.split("def xfce_readonly", 1)[1].split("def main", 1)[0]
        for forbidden in ("os.kill", "killpg", "subprocess", "terminate"):
            self.assertNotIn(forbidden, body)


if __name__ == "__main__":
    unittest.main()
