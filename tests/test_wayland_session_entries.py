"""Deterministic unit tests for the untrusted packaged login entry parser."""
from __future__ import annotations

import configparser
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.verify_wayland_session_entries import (
    UnsafeSessionEntry,
    verify_session_entry,
)


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "packaging" / "wayland"
CHECKER = ROOT / "scripts" / "verify_wayland_session_entries.py"


class WaylandSessionEntryTests(unittest.TestCase):
    def test_packaged_templates_have_reviewed_entrypoints(self):
        verify_session_entry(TEMPLATES / "ricebowl.desktop")

    def test_the_login_screen_offers_ricebowl_and_its_recovery_entry(self):
        entries = sorted(path.name for path in TEMPLATES.glob("*.desktop")
                         if "ricebowl-wayland-session" in path.read_text(encoding="utf-8"))
        self.assertEqual(entries, ["ricebowl-recovery.desktop", "ricebowl.desktop"])

    def test_wrapper_accepts_no_fixed_rice_and_survives_a_missing_native_shell(self):
        wrapper = TEMPLATES / "ricebowl-wayland-session"
        refused = subprocess.run(["sh", str(wrapper), "--native", "--recipe", "win10"],
                                 text=True, capture_output=True, check=False)
        self.assertEqual(refused.returncode, 2)
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / ".local/bin/ricebowl"
            app.parent.mkdir(parents=True)
            app.write_text('#!/bin/sh\necho "$@"\n', encoding="utf-8")
            app.chmod(0o755)
            # A copy that cannot see an installed RiceBowl.
            copy = Path(tmp) / "session"
            copy.write_text(wrapper.read_text(encoding="utf-8").replace(
                "app=/usr/bin/ricebowl-wayland-app", "app=/nonexistent"), encoding="utf-8")
            for present in (False, True):
                tools = Path(tmp) / "tools"
                tools.mkdir(exist_ok=True)
                if present:
                    (tools / "riceplate-native").write_text("#!/bin/sh\n", encoding="utf-8")
                    (tools / "riceplate-native").chmod(0o755)
                started = subprocess.run(["/bin/sh", str(copy), "--native"], text=True,
                                         env={"HOME": tmp, "PATH": str(tools)},
                                         capture_output=True, check=False)
                self.assertEqual(started.stdout.split(),
                                 ["de", "start", *(["--panel", "native"] if present else [])],
                                 started.stderr)

    def test_parser_rejects_drift_and_ambiguous_desktop_commands(self):
        regular = (TEMPLATES / "ricebowl.desktop").read_text(encoding="utf-8")
        cases = (
            ("shell execution", regular.replace(
                "\nExec=/usr/bin/ricebowl-wayland-session",
                "\nExec=/bin/sh -c arbitrary")),
            ("duplicate Exec", regular + "Exec=/bin/true\n"),
            ("spaced duplicate Exec", regular + " Exec = /bin/true\n"),
            ("redirect TryExec", regular.replace(
                "TryExec=/usr/bin/ricebowl-wayland-session", "TryExec=/usr/bin/true")),
            ("fixed rice", regular.replace("--native", "--native --recipe win10")),
            ("wrong desktop names", regular.replace(
                "DesktopNames=RiceBowl;labwc;wlroots;",
                "DesktopNames=XFCE;")),
            ("non-application type", regular.replace(
                "Type=Application", "Type=Link")),
            ("unsupported activation", regular + "DBusActivatable=true\n"),
            ("hidden session", regular + "Hidden=true\n"),
            ("second section", regular + "[Desktop Action Inject]\nExec=/bin/true\n"),
            ("missing Exec", regular.replace(
                "\nExec=/usr/bin/ricebowl-wayland-session --native\n", "\n")),
        )
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "session.desktop"
            for label, candidate in cases:
                with self.subTest(case=label):
                    entry.write_text(candidate, encoding="utf-8")
                    with self.assertRaises((UnsafeSessionEntry, configparser.Error)):
                        verify_session_entry(entry)

    def test_cli_fails_closed_before_reporting_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            regular = Path(tmp) / "regular.desktop"
            regular.write_text(
                (TEMPLATES / "ricebowl.desktop").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            passed = subprocess.run(
                [sys.executable, str(CHECKER), str(regular)],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(passed.returncode, 0, passed.stderr)
            regular.write_text(
                regular.read_text(encoding="utf-8").replace(
                    "\nExec=/usr/bin/ricebowl-wayland-session",
                    "\nExec=/bin/sh -c arbitrary",
                ),
                encoding="utf-8",
            )
            failed = subprocess.run(
                [sys.executable, str(CHECKER), str(regular)],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(failed.returncode, 1)
            self.assertIn("Unsafe Wayland session entry", failed.stderr)


if __name__ == "__main__":
    unittest.main()
