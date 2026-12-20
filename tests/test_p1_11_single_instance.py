"""P1-11 Single-instance Control Panel: private socket guard and the GTK window."""
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import settings, settings_instance

ROOT = Path(__file__).resolve().parents[1]


class _Runtime(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ricebowl-si-")
        os.chmod(self.tmp.name, 0o700)
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.tmp.name})
        patch.start()
        self.addCleanup(patch.stop)

    def owner(self):
        guard = settings_instance.acquire()
        self.assertIsNotNone(guard)
        self.addCleanup(guard.release)
        return guard


class GuardTests(_Runtime):
    def test_first_owns_second_forwards_and_page_arrives_validated(self):
        first = self.owner()
        self.assertTrue(first.try_own())
        socket_path = Path(first.socket_path)
        self.assertEqual(stat.S_IMODE(socket_path.stat().st_mode), 0o600)
        seen = []

        def serve():
            deadline = time.monotonic() + 5
            while not seen and time.monotonic() < deadline:
                first.handle_ready(lambda page: seen.append(page) or True)
                time.sleep(0.01)
        thread = threading.Thread(target=serve)
        thread.start()
        second = settings_instance.acquire()
        self.assertFalse(second.try_own(), "one window only")
        self.assertEqual(second.forward("audio"), "ok")
        thread.join()
        self.assertEqual(seen, ["audio"])

    def test_owner_can_refuse_a_page_and_the_forwarder_is_told(self):
        first = self.owner()
        first.try_own()
        thread = threading.Thread(target=lambda: [
            first.handle_ready(lambda page: False) or time.sleep(0.01) for _ in range(300)])
        thread.start()
        self.assertEqual(settings_instance.acquire().forward("printers"), "unavailable")
        thread.join()

    def test_stale_socket_of_a_crashed_owner_is_replaced(self):
        directory = Path(self.tmp.name)
        stale = directory / "ricebowl-control-panel.sock"
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(str(stale))
        listener.close()  # the file remains, nobody listens, nobody holds the lock
        guard = self.owner()
        self.assertTrue(guard.try_own())
        self.assertTrue(stale.exists())

    def test_release_frees_the_slot_for_the_next_panel(self):
        first = self.owner()
        first.try_own()
        first.release()
        second = settings_instance.acquire()
        self.addCleanup(second.release)
        self.assertTrue(second.try_own())

    def test_forward_without_any_owner_returns_none_quickly(self):
        guard = settings_instance.acquire()
        started = time.monotonic()
        self.assertIsNone(guard.forward("network", wait=0.2))
        self.assertLess(time.monotonic() - started, 2)

    def test_hostile_payloads_never_reach_the_handler(self):
        first = self.owner()
        first.try_own()
        calls = []
        for payload in (b"not json", b'{"page": 5}', b'{"page": "a b; rm -rf"}',
                        b'{"page": "' + b"x" * 400 + b'"}', b"[]", b'{"cmd": "x"}'):
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(1)
                client.connect(str(first.socket_path))
                client.sendall(payload)
                time.sleep(0.02)
                first.handle_ready(lambda page: calls.append(page) or True)
                self.assertEqual(client.recv(32), b"unavailable", payload)
        self.assertEqual(calls, [])

    def test_no_guard_without_a_safe_runtime_directory(self):
        for value in (None, "relative/dir", "/nonexistent-dir-for-test"):
            env = {"XDG_RUNTIME_DIR": value} if value else {}
            with mock.patch.dict(os.environ, env, clear=value is None):
                self.assertIsNone(settings_instance.acquire())
        os.chmod(self.tmp.name, 0o755)
        self.assertIsNone(settings_instance.acquire(), "group/world accessible runtime dir")


class SecondProcessTests(_Runtime):
    def test_second_launch_hands_over_and_exits_without_a_display(self):
        first = self.owner()
        first.try_own()
        seen = []
        stop = threading.Event()

        def serve():
            while not stop.is_set():
                first.handle_ready(lambda page: seen.append(page) or True)
                time.sleep(0.01)
        thread = threading.Thread(target=serve)
        thread.start()
        try:
            env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
            result = subprocess.run(
                [sys.executable, "-I", "-c",
                 f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
                 "from ricebowl.de import settings; settings.launch(page='audio')"],
                env=env, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        finally:
            stop.set()
            thread.join()
        self.assertEqual(result.returncode, 0, result.stderr.decode()[-600:])
        self.assertEqual(seen, ["audio"])

    def test_unknown_page_is_refused_before_any_forwarding(self):
        first = self.owner()
        first.try_own()
        with self.assertRaises(settings.backend.SettingsError):
            settings.launch(page="not-a-page")


class WindowTests(_Runtime):
    def setUp(self):
        super().setUp()
        try:
            self.Gtk, Gdk, self.GLib = settings._gtk_modules()
        except (ImportError, ValueError):
            self.skipTest("GTK introspection typelib is not installed")
        if not self.Gtk.init_check([])[0]:
            self.skipTest("GTK display is unavailable")
        self.window = settings.RiceSpiceWindow(self.Gtk, Gdk, self.GLib, page="network", luna=True)
        self.addCleanup(self.close)

    def close(self):
        with mock.patch.object(self.Gtk, "main_quit"):
            self.window.window.destroy()

    def test_open_page_repoints_the_one_window_and_refuses_unknown_pages(self):
        self.assertTrue(self.window.open_page("audio"))
        self.assertEqual(self.window.page, "audio")
        self.assertTrue(self.window.open_page("home"))
        self.assertFalse(self.window.open_page("../../etc/passwd"))
        self.assertFalse(self.window.open_page("input; rm"))
        self.assertTrue(self.window.open_page("input"))
        self.assertEqual(self.window.page, "input")

    def test_socket_request_reaches_the_gtk_window_through_the_main_loop(self):
        guard = self.owner()
        guard.try_own()
        self.GLib.io_add_watch(guard.server.fileno(), self.GLib.PRIORITY_DEFAULT, self.GLib.IO_IN,
                               lambda _fd, _cond: (guard.handle_ready(self.window.open_page), True)[1])
        result = []
        second = settings_instance.acquire()
        thread = threading.Thread(target=lambda: result.append(second.forward("timezone")))
        thread.start()
        context = self.GLib.MainContext.default()
        deadline = time.monotonic() + 8
        while thread.is_alive() and time.monotonic() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(0.01)
        thread.join()
        self.assertEqual(result, ["ok"])
        self.assertEqual(self.window.page, "timezone")


if __name__ == "__main__":
    unittest.main()
