"""RiceClip browser: revision-safe copy and a nonresident GTK entrypoint."""

import io
import json
import socket
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from ricebowl.cli import main as cli
from ricebowl.de import clip, clip_ui


class ClipRevisionTests(unittest.TestCase):
    def test_copy_rejects_reordered_history_before_wl_copy(self):
        history = clip.History()
        history.handle({"op": "ingest", "state": "data", "text": "first"})
        history.handle({"op": "ingest", "state": "data", "text": "second"})
        snapshot = history.handle({"op": "list"})
        self.assertEqual(snapshot["revision"], 2)
        self.assertEqual(snapshot["items"][1]["preview"], "first")

        history.handle({"op": "ingest", "state": "data", "text": "third"})
        with mock.patch.object(clip.shutil, "which") as which, \
             mock.patch.object(clip.subprocess, "run") as run:
            with self.assertRaises(clip.ClipError) as raised:
                history.handle({"op": "copy", "index": 1,
                                "revision": snapshot["revision"]})
            self.assertEqual(raised.exception.code, "stale_history")
            which.assert_not_called()
            run.assert_not_called()

        with mock.patch.object(clip.shutil, "which", return_value="/usr/bin/wl-copy"), \
             mock.patch.object(clip.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)) as run:
            history.handle({"op": "copy", "index": 1,
                            "revision": history.revision})
        self.assertEqual(run.call_args.kwargs["input"], b"second")

    def test_revision_moves_only_when_list_changes(self):
        history = clip.History()
        self.assertEqual(history.handle({"op": "list"})["revision"], 0)
        history.handle({"op": "ingest", "state": "data", "text": "a"})
        self.assertEqual(history.revision, 1)
        history.handle({"op": "ingest", "state": "data", "text": "a"})
        self.assertEqual(history.revision, 1)
        history.handle({"op": "pause"})
        history.handle({"op": "resume"})
        self.assertEqual(history.revision, 1)
        history.handle({"op": "clear"})
        self.assertEqual(history.revision, 2)
        history.handle({"op": "clear"})
        self.assertEqual(history.revision, 2)

    def test_copy_rejects_restarted_watcher_with_same_revision(self):
        old = clip.History()
        new = clip.History()
        old.handle({"op": "ingest", "state": "data", "text": "old secret"})
        new.handle({"op": "ingest", "state": "data", "text": "new secret"})
        self.assertEqual(old.revision, new.revision)
        self.assertNotEqual(old.session_id, new.session_id)
        with mock.patch.object(clip.shutil, "which") as which:
            with self.assertRaises(clip.ClipError) as raised:
                new.handle({"op": "copy", "index": 0, "revision": old.revision,
                            "session_id": old.session_id})
            self.assertEqual(raised.exception.code, "stale_history")
            which.assert_not_called()

    def test_bogus_revision_never_runs_clipboard_process(self):
        history = clip.History()
        history.handle({"op": "ingest", "state": "data", "text": "private"})
        with mock.patch.object(clip.shutil, "which") as which:
            for revision in (True, "1", -1, 0):
                with self.subTest(revision=revision):
                    with self.assertRaises(clip.ClipError):
                        history.handle({"op": "copy", "index": 0,
                                        "revision": revision})
            which.assert_not_called()
        # Older explicit CLI index-only clients are intentionally compatible.
        with mock.patch.object(clip.shutil, "which", return_value="/usr/bin/wl-copy"), \
             mock.patch.object(clip.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)):
            self.assertTrue(history.handle({"op": "copy", "index": 0})["ok"])

    def test_revision_is_roundtripped_through_socket_protocol(self):
        left, right = socket.socketpair()
        history = clip.History()
        history.handle({"op": "ingest", "state": "data", "text": "private"})
        with left, right:
            right.sendall(b'{"op":"copy","index":0,"revision":0}\n')
            clip._transact(left, history)
            payload = json.loads(right.recv(256))
        self.assertEqual(payload, {"ok": False, "error": "stale_history"})


class ClipBrowserModelTests(unittest.TestCase):
    @staticmethod
    def _status(revision=5, count=2):
        return {"ok": True, "revision": revision, "session_id": "a" * 32,
                "paused": False,
                "count": count, "persistent": False, "pinned_count": 0, "max_pins": 5}

    @staticmethod
    def _listing(revision=5):
        return {"ok": True, "revision": revision, "session_id": "a" * 32,
                "items": [
            {"index": 0, "preview": "Hello world", "characters": 11, "pinned": False},
            {"index": 1, "preview": "Grüße ☀", "characters": 7, "pinned": False},
        ]}

    def test_snapshot_is_bounded_and_searches_only_safe_previews(self):
        with mock.patch.object(clip_ui.clip, "request",
                               side_effect=[self._status(), self._listing()]) as request:
            snapshot = clip_ui.read_snapshot()
        self.assertEqual(request.call_args_list,
                         [mock.call("status"), mock.call("list")])
        self.assertEqual(snapshot.revision, 5)
        self.assertEqual([row.index for row in
                          clip_ui.visible_rows(snapshot, "GRÜßE")], [1])
        self.assertEqual(clip_ui.visible_rows(snapshot, "not in previews"), ())

    def test_empty_and_filtered_history_have_explicit_ui_states(self):
        empty = clip_ui.ClipSnapshot(0, "a" * 32, False, ())
        self.assertIn("No clipboard text", clip_ui.snapshot_message(empty, ""))
        paused = clip_ui.ClipSnapshot(
            4, "a" * 32, True, (clip_ui.ClipRow(0, "hello", 5),))
        self.assertIn("previews hidden", clip_ui.snapshot_message(paused, "not here"))
        self.assertIn("Paused", clip_ui.snapshot_message(paused, "hello"))
        self.assertNotIn("1 item", clip_ui.snapshot_message(paused, "hello"))

    def test_paused_snapshot_never_fetches_clipboard_previews(self):
        status = self._status()
        status["paused"] = True
        status["count"] = 2  # pause-before-clear lock window
        with mock.patch.object(clip_ui.clip, "request", return_value=status) as request:
            snapshot = clip_ui.read_snapshot()
        self.assertTrue(snapshot.paused)
        self.assertEqual(snapshot.rows, ())
        self.assertEqual(snapshot.hidden_count, 2)
        request.assert_called_once_with("status")
        self.assertIn("previews hidden", clip_ui.snapshot_message(snapshot, ""))

    def test_privacy_event_drops_snapshot_search_and_visible_gtk_rows(self):
        # Exercise the actual callbacks without importing GTK on headless CI.
        window = clip_ui.RiceClipWindow.__new__(clip_ui.RiceClipWindow)
        window.closed = False
        window.busy = True
        window.events_epoch = 0
        window.pending_event_refresh = False
        window.snapshot = clip_ui.ClipSnapshot(
            7, "a" * 32, False, (clip_ui.ClipRow(0, "private-preview", 15),))
        window.store = mock.Mock()
        window.search = mock.Mock()
        window.status = mock.Mock()
        window._buttons = mock.Mock()
        window.refresh = mock.Mock()
        event = {"event": "privacy", "session_id": "a" * 32,
                 "revision": 8, "paused": True, "count": 1}
        self.assertFalse(window._history_event(event))
        self.assertIsNone(window.snapshot)
        window.store.clear.assert_called_once_with()
        window.search.set_text.assert_called_once_with("")
        window.status.set_text.assert_called_once()
        self.assertEqual(window.events_epoch, 1)
        self.assertTrue(window.pending_event_refresh)
        window.refresh.assert_not_called()

    def test_pending_async_snapshot_cannot_repopulate_after_privacy_event(self):
        from concurrent.futures import Future

        window = clip_ui.RiceClipWindow.__new__(clip_ui.RiceClipWindow)
        window.closed = False
        window.busy = False
        window.events_epoch = 4
        window.pending_event_refresh = False
        window.snapshot = None
        window._buttons = mock.Mock()
        window.refresh = mock.Mock()
        future = Future()
        window.executor = mock.Mock()
        window.executor.submit.return_value = future
        window.GLib = mock.Mock()
        window.GLib.idle_add.side_effect = lambda callback: callback()
        finished = mock.Mock()

        window._work(lambda: None, finished)
        self.assertTrue(window.busy)
        window.events_epoch += 1
        window.pending_event_refresh = True  # external clear while worker busy
        future.set_result(clip_ui.ClipSnapshot(
            12, "a" * 32, False, (clip_ui.ClipRow(0, "secret", 6),)))
        finished.assert_not_called()
        self.assertIsNone(window.snapshot)
        window.refresh.assert_called_once_with()
        self.assertFalse(window.busy)

    def test_watcher_exit_discards_stale_rows_without_implicit_reconnect(self):
        window = clip_ui.RiceClipWindow.__new__(clip_ui.RiceClipWindow)
        window.closed = False
        window.busy = False
        window.events_epoch = 3
        window.pending_event_refresh = False
        window.snapshot = clip_ui.ClipSnapshot(
            9, "a" * 32, False, (clip_ui.ClipRow(0, "password-like", 13),))
        window.store = mock.Mock()
        window.search = mock.Mock()
        window.status = mock.Mock()
        window._buttons = mock.Mock()
        window.refresh = mock.Mock()
        self.assertFalse(window._events_disconnected())
        self.assertIsNone(window.snapshot)
        self.assertEqual(window.events_epoch, 4)
        window.refresh.assert_not_called()
        self.assertFalse(window.pending_event_refresh)

    def test_status_list_race_retries_then_fails_closed(self):
        with mock.patch.object(clip_ui.clip, "request",
                               side_effect=[self._status(5), self._listing(6),
                                            self._status(6), self._listing(6)]):
            self.assertEqual(clip_ui.read_snapshot().revision, 6)
        with mock.patch.object(clip_ui.clip, "request",
                               side_effect=[self._status(5), self._listing(6),
                                            self._status(6), self._listing(7)]):
            with self.assertRaises(clip.ClipError) as raised:
                clip_ui.read_snapshot()
        self.assertEqual(raised.exception.code, "stale_history")

    def test_watcher_identity_change_during_snapshot_fails_closed(self):
        old = self._status()
        changed = self._listing()
        changed["session_id"] = "b" * 32
        with mock.patch.object(clip_ui.clip, "request",
                               side_effect=[old, changed, old, changed]):
            with self.assertRaises(clip.ClipError) as raised:
                clip_ui.read_snapshot()
        self.assertEqual(raised.exception.code, "stale_history")

    def test_snapshot_rejects_malformed_or_oversized_untrusted_results(self):
        invalid = [
            {"ok": True, "revision": 5, "session_id": "a" * 32, "items": [
                {"index": True, "preview": "abc", "characters": 3, "pinned": False}]},
            {"ok": True, "revision": 5, "session_id": "a" * 32, "items": [
                {"index": 0, "preview": "x" * 81, "characters": 81, "pinned": False}]},
            {"ok": True, "revision": 5, "session_id": "a" * 32, "items": [
                {"index": 0, "preview": "abc", "characters": -1, "pinned": False}]},
            {"ok": True, "revision": 5, "session_id": "a" * 32, "items": []},
        ]
        for listing in invalid:
            with self.subTest(listing=listing):
                with mock.patch.object(clip_ui.clip, "request",
                                       side_effect=[self._status(count=1), listing]):
                    with self.assertRaises(clip.ClipError):
                        clip_ui.read_snapshot()

    def test_pinned_snapshot_and_local_preview_search(self):
        status = self._status()
        status["pinned_count"] = 1
        listing = self._listing()
        listing["items"][0]["pinned"] = True
        with mock.patch.object(clip_ui.clip, "request",
                               side_effect=[status, listing]):
            snapshot = clip_ui.read_snapshot()
        self.assertTrue(snapshot.rows[0].pinned)
        self.assertFalse(snapshot.rows[1].pinned)
        self.assertEqual([row.index for row in
                          clip_ui.visible_rows(snapshot, "grüße")], [1])
        self.assertIn("1 pinned", clip_ui.snapshot_message(snapshot, ""))

    def test_reject_inconsistent_pinned_metadata(self):
        for malformed in ("true", 1, None, [], {}):
            status = self._status()
            status["pinned_count"] = 1
            listing = self._listing()
            listing["items"][0]["pinned"] = malformed
            with self.subTest(malformed=malformed):
                with mock.patch.object(clip_ui.clip, "request",
                                       side_effect=[status, listing]):
                    with self.assertRaises(clip.ClipError):
                        clip_ui.read_snapshot()
        status = self._status()
        status["pinned_count"] = 1
        listing = self._listing()  # zero pinned entries
        with mock.patch.object(clip_ui.clip, "request",
                               side_effect=[status, listing]):
            with self.assertRaises(clip.ClipError):
                clip_ui.read_snapshot()

    def test_restore_always_supplies_snapshot_revision(self):
        snapshot = clip_ui.ClipSnapshot(27, "a" * 32, False,
                                       (clip_ui.ClipRow(3, "sample", 6),))
        with mock.patch.object(clip_ui.clip, "request") as request:
            clip_ui.restore_row(snapshot.rows[0], snapshot)
        request.assert_called_once_with("copy", index=3, revision=27,
                                        session_id="a" * 32)

    def test_gui_cli_is_explicit_and_never_starts_watcher(self):
        with mock.patch.object(clip_ui, "launch") as launch, \
             mock.patch.object(clip, "watch") as watcher:
            self.assertEqual(cli(["de", "clip", "--clip-op", "gui"]), 0)
            launch.assert_called_once_with()
            watcher.assert_not_called()
        with mock.patch.object(clip_ui, "launch") as launch, \
             mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(cli(["de", "clip", "--clip-op", "gui", "--json"]), 1)
            self.assertEqual(cli(["de", "clip", "--clip-op", "gui",
                                  "--clip-index", "0"]), 1)
            launch.assert_not_called()

    def test_launch_pins_gdk3_before_import_when_gtk4_typelibs_exist(self):
        # With GTK 4 typelibs installed an unpinned Gdk import loads Gdk 4,
        # which conflicts with Gtk 3 and made the real GUI exit at startup.
        import sys
        import types
        calls = []
        gi = types.ModuleType("gi")
        gi.require_version = lambda name, version: calls.append((name, version))
        repo = types.ModuleType("gi.repository")

        def getattr_(name):
            self.assertIn(("Gdk", "3.0"), calls)
            self.assertIn(("Gtk", "3.0"), calls)
            if name == "Gdk":
                return mock.Mock(**{"Display.get_default.return_value": None})
            return mock.Mock()

        repo.__getattr__ = getattr_
        with mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repo}):
            with self.assertRaisesRegex(RuntimeError, "graphical Wayland display"):
                clip_ui.launch()
        self.assertEqual(calls, [("Gdk", "3.0"), ("Gtk", "3.0")])


if __name__ == "__main__":
    unittest.main()
