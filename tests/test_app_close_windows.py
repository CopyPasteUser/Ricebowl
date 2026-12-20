"""P0-4: app_close asks RicePlate to close windows; SIGTERM only after End Now."""
from __future__ import annotations

import os
import shutil
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import app_close, settings_backend


class FakePanel:
    """A stand-in for the RicePlate desktop socket that answers close-windows."""

    def __init__(self, answer: str | None):
        # AF_UNIX paths are short; keep the temp dir name tiny.
        self.runtime = tempfile.mkdtemp(prefix="rbc")
        os.chmod(self.runtime, 0o700)
        self.path = os.path.join(self.runtime, "riceplate-luna-desktop.sock")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(self.path)
        self.sock.settimeout(5)
        self.answer = answer
        self.received: list[tuple[bytes, str]] = []
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            data, sender = self.sock.recvfrom(64)
        except OSError:
            return
        self.received.append((data, sender))
        if self.answer is not None:
            self.sock.sendto(self.answer.encode(), sender)

    def close(self):
        self.thread.join(timeout=6)
        self.sock.close()
        shutil.rmtree(self.runtime, ignore_errors=True)


class VerbTests(unittest.TestCase):
    def ask(self, answer):
        panel = FakePanel(answer)
        self.addCleanup(panel.close)
        result = app_close.request_close_windows(runtime=panel.runtime, timeout=2)
        panel.thread.join(timeout=3)
        return panel, result

    def test_sends_the_close_windows_verb_from_a_private_reply_socket(self):
        panel, result = self.ask("closed")
        self.assertEqual(result, "closed")
        (data, sender), = panel.received
        self.assertEqual(data, b"close-windows")
        self.assertEqual(sender, os.path.join(panel.runtime, f"ricebowl-close-{os.getpid()}.sock"))
        # The reply socket does not outlive the request.
        self.assertFalse(os.path.exists(sender))

    def test_every_answer_is_passed_through_and_garbage_is_unavailable(self):
        for answer in ("cancelled", "end-now", "unavailable"):
            self.assertEqual(self.ask(answer)[1], answer)
        self.assertEqual(self.ask("rm -rf /")[1], "unavailable")

    def test_no_panel_or_no_answer_is_unavailable_never_closed(self):
        runtime = tempfile.mkdtemp(prefix="rbc")
        self.addCleanup(shutil.rmtree, runtime, True)
        self.assertEqual(app_close.request_close_windows(runtime=runtime, timeout=0.2),
                         "unavailable")
        panel, result = self.ask(None)  # panel receives but never answers
        self.assertEqual(result, "unavailable")
        self.assertEqual(app_close.request_close_windows(runtime="", timeout=0.2), "unavailable")
        self.assertEqual(app_close.request_close_windows(runtime="relative", timeout=0.2),
                         "unavailable")


class CloseAppsTests(unittest.TestCase):
    def run_close(self, answer, listing=lambda: []):
        calls = {"terminate": 0}

        def terminate():
            calls["terminate"] += 1
            return []
        now = [0.0]
        result = app_close.close_apps(
            ask=lambda: answer, listing=listing, terminate=terminate,
            sleep=lambda d: now.__setitem__(0, now[0] + d), clock=lambda: now[0], settle=1.0)
        return result, calls

    def test_closed_means_nothing_is_signalled(self):
        result, calls = self.run_close("closed")
        self.assertEqual(result, [])
        self.assertEqual(calls["terminate"], 0)

    def test_closed_waits_briefly_for_processes_to_exit_but_never_kills(self):
        left, calls = self.run_close("closed", listing=lambda: [(7, "helper")])
        self.assertEqual(left, [])
        self.assertEqual(calls["terminate"], 0)

    def test_cancel_aborts_and_signals_nothing(self):
        with self.assertRaises(app_close.CloseCancelled):
            self.run_close("cancelled", listing=lambda: [(1, "gedit")])
        # Nothing was terminated: run again and count.
        calls = {"n": 0}
        with self.assertRaises(app_close.CloseCancelled):
            app_close.close_apps(ask=lambda: "cancelled",
                                 terminate=lambda: calls.__setitem__("n", 1) or [])
        self.assertEqual(calls["n"], 0)

    def test_sigterm_only_after_end_now(self):
        result, calls = self.run_close("end-now", listing=lambda: [(1, "gedit")])
        self.assertEqual(result, [])
        self.assertEqual(calls["terminate"], 1)

    def test_unavailable_reports_open_programs_without_signalling(self):
        killed = []
        left = app_close.close_apps(
            ask=lambda: "unavailable", listing=lambda: [(5, "gedit"), (6, "gedit"), (8, "foot")],
            terminate=lambda: killed.append(1) or [])
        self.assertEqual(left, ["foot", "gedit"])
        self.assertEqual(killed, [])

    def test_the_module_no_longer_sends_sigterm_from_close_apps(self):
        with mock.patch.object(app_close.os, "kill") as kill:
            self.run_close("closed")
            self.run_close("unavailable")
        kill.assert_not_called()


class PowerBackendTests(unittest.TestCase):
    def test_cancel_becomes_a_power_error_with_its_own_class(self):
        def cancelled():
            raise app_close.CloseCancelled()
        with self.assertRaises(settings_backend.AppsCancelled):
            settings_backend._close_open_apps(False, cancelled)
        # Even force does not override the owner's Cancel.
        with self.assertRaises(settings_backend.AppsCancelled):
            settings_backend._close_open_apps(True, cancelled)

    def test_open_programs_still_block_unless_forced(self):
        with self.assertRaises(settings_backend.AppsOpen):
            settings_backend._close_open_apps(False, lambda: ["Text Editor"])
        settings_backend._close_open_apps(True, lambda: ["Text Editor"])


class InfrastructureTests(unittest.TestCase):
    def test_the_panel_is_never_a_program_to_end_even_with_a_truncated_comm(self):
        # /proc/<pid>/comm is cut to 15 characters: "riceplate-nativ".
        for name in ("riceplate-native", "riceplate-nativ", "labwc"):
            self.assertTrue(app_close._is_infrastructure(name), name)


class HeaderCommentTests(unittest.TestCase):
    def test_header_no_longer_claims_sigterm_makes_editors_ask_to_save(self):
        text = Path(app_close.__file__).read_text()
        head = text.split('"""')[1]
        self.assertNotIn("may ask to save", head)
        self.assertIn("zwlr_foreign_toplevel_handle_v1", head)
        self.assertIn("install no SIGTERM", head)


if __name__ == "__main__":
    unittest.main()
