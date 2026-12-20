"""P1-7 Print screenshots and P1-6 USB drive balloons (fake udisks bus, no hardware)."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import capture, drive_view, luna_hotkeys, session_services, udisks_watch
from ricebowl.de.capture import CaptureError

# The session language comes from LC_ALL > LC_MESSAGES > LANGUAGE > LANG; pin it so
# the German balloon wording is asserted under a German session and the English
# msgids under an English one, whatever the machine running the tests uses.
GERMAN = {"LC_ALL": "de_DE.UTF-8"}
ENGLISH = {"LC_ALL": "en_US.UTF-8"}

PATH = "/org/freedesktop/UDisks2/block_devices/sdb1"
DRIVE = "/org/freedesktop/UDisks2/drives/Vendor_Stick"
SIGNAL = ("/org/freedesktop/UDisks2: org.freedesktop.DBus.ObjectManager.InterfacesAdded "
          f"(objectpath '{PATH}', {{'org.freedesktop.UDisks2.Block': {{'Id': <'x'>}}, "
          "'org.freedesktop.UDisks2.Filesystem': {'MountPoints': <@aay []>}})")


class ScreenshotTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, GERMAN)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_folder_comes_from_user_dirs_with_pictures_fallback(self):
        with tempfile.TemporaryDirectory() as home:
            env = {"HOME": home, "XDG_CONFIG_HOME": home + "/cfg"}
            self.assertEqual(capture.pictures_dir(env), Path(home) / "Pictures")
            Path(home, "cfg").mkdir()
            Path(home, "cfg/user-dirs.dirs").write_text(
                'XDG_PICTURES_DIR="$HOME/Bilder"\n')
            self.assertEqual(capture.pictures_dir(env), Path(home) / "Bilder")
            Path(home, "cfg/user-dirs.dirs").write_text('XDG_PICTURES_DIR="$HOME/"\n')
            self.assertEqual(capture.pictures_dir(env), Path(home) / "Pictures")
        self.assertIsNone(capture.pictures_dir({"HOME": "relative"}))

    def test_names_are_dated_and_never_collide(self):
        with tempfile.TemporaryDirectory() as home:
            env = {"HOME": home, **GERMAN}
            moment = time.strptime("2026-12-01 09:08:07", "%Y-%m-%d %H:%M:%S")
            english = capture.screenshot_path(moment, {"HOME": home, **ENGLISH})
            self.assertEqual(english, Path(home) / "Pictures/Screenshots"
                             / "Screenshot 2026-12-01 09.08.07.png")
            first = capture.screenshot_path(moment, env)
            self.assertEqual(first, Path(home) / "Pictures/Bildschirmfotos"
                             / "Bildschirmfoto 2026-12-01 09.08.07.png")
            first.write_bytes(b"x")
            second = capture.screenshot_path(moment, env)
            self.assertEqual(second.name, "Bildschirmfoto 2026-12-01 09.08.07 (2).png")

    def _take(self, window=False, clipboard=True, error=None, language=GERMAN):
        sent = []
        with tempfile.TemporaryDirectory() as home:
            def fake_capture(path, mode="full", monitor=None):
                if error:
                    raise CaptureError(error)
                path.write_bytes(b"png")
                return {"path": str(path), "width": 4, "height": 3, "mode": mode}
            with mock.patch.object(capture, "capture", fake_capture), \
                    mock.patch.object(capture, "_copy_file", return_value=clipboard) as copy, \
                    mock.patch.object(capture, "balloon",
                                      lambda *a, **k: sent.append((a, k))):
                code = capture.take_screenshot(window=window, environ={"HOME": home, **language})
            files = sorted(Path(home).rglob("*.png"))
        return code, sent, files, copy

    def test_print_saves_copies_and_balloons_with_open(self):
        code, sent, files, copy = self._take()
        self.assertEqual(code, 0)
        self.assertEqual(len(files), 1)
        copy.assert_called_once()
        (title, body), kwargs = sent[0]
        self.assertEqual(title, "Bildschirmfoto gespeichert")
        self.assertIn("Zwischenablage", body)
        self.assertEqual(kwargs["open_file"].name, files[0].name)

    def test_english_session_gets_english_balloons(self):
        _code, sent, files, _copy = self._take(language=ENGLISH)
        (title, body), _kwargs = sent[0]
        self.assertEqual(title, "Screenshot saved")
        self.assertIn("Folder:", body)
        self.assertIn("Also copied to the clipboard.", body)
        self.assertEqual(files[0].parent.name, "Screenshots")
        _code, failed, _files, _copy = self._take(error="selection_unavailable",
                                                  language=ENGLISH)
        self.assertEqual(failed[0][0][0], "Screenshot not saved")
        self.assertIn("needs slurp", failed[0][0][1])

    def test_clipboard_failure_is_stated_not_hidden(self):
        _code, sent, _files, _copy = self._take(clipboard=False)
        self.assertIn("Nicht in die Zwischenablage", sent[0][0][1])

    def test_alt_print_selects_a_region_and_cancel_is_silent(self):
        with mock.patch.object(capture, "capture", side_effect=CaptureError("selection_cancelled")) \
                as shot, mock.patch.object(capture, "balloon") as bubble, \
                tempfile.TemporaryDirectory() as home:
            self.assertEqual(capture.take_screenshot(window=True, environ={"HOME": home}), 3)
        self.assertEqual(shot.call_args.kwargs["mode"], "region")
        bubble.assert_not_called()

    def test_failure_gets_a_critical_balloon_and_no_file(self):
        code, sent, files, _copy = self._take(error="selection_unavailable")
        self.assertEqual(code, 2)
        self.assertEqual(files, [])
        self.assertIn("slurp", sent[0][0][1])
        self.assertEqual(sent[0][1]["urgency"], "critical")

    def test_balloon_open_action_is_a_detached_notify_send_wait(self):
        calls = []
        with mock.patch("shutil.which", return_value="/usr/bin/notify-send"):
            self.assertTrue(capture.balloon("T", "B", open_file=Path("/tmp/a b.png"),
                                            popen=lambda argv, **k: calls.append((argv, k))))
        argv, kwargs = calls[0]
        self.assertEqual(argv[:2], ["sh", "-c"])
        self.assertEqual(argv[4], "/tmp/a b.png")
        self.assertIn("--wait", argv)
        self.assertIn('timeout 3600 "$@"', argv[2])  # never waits forever
        self.assertIn("--action=open=Öffnen", argv)
        self.assertTrue(kwargs["start_new_session"])
        calls.clear()
        with mock.patch("shutil.which", return_value="/usr/bin/notify-send"), \
                mock.patch.dict(os.environ, ENGLISH):
            capture.balloon("T", "B", open_file=Path("/tmp/a.png"),
                            popen=lambda argv, **k: calls.append((argv, k)))
        self.assertIn("--action=open=Open", calls[0][0])

    def test_luna_binds_print_keys(self):
        commands = luna_hotkeys.commands(luna_hotkeys.render(
            "<labwc_config><keyboard/></labwc_config>", True, which=lambda _n: None))
        self.assertEqual(commands["Print"], "ricebowl de screenshot")
        self.assertEqual(commands["A-Print"], "ricebowl de screenshot --window")
        plain = luna_hotkeys.render(
            luna_hotkeys.render("<labwc_config><keyboard/></labwc_config>", True,
                                which=lambda _n: None), False)
        restored = luna_hotkeys.commands(plain)
        self.assertEqual(restored["Print"], "ricebowl de shot --clipboard")  # base bind back
        self.assertNotIn("A-Print", restored)


class FakeBus:
    def __init__(self, events, props, fail=None):
        self._events, self.props, self.fail, self.calls = events, props, fail, []

    def signals(self):
        yield from self._events

    def get_all(self, path, interface):
        return dict(self.props.get((path, interface.rsplit(".", 1)[1]), {}))

    def call(self, path, interface, method):
        self.calls.append((path, method))
        if self.fail == method:
            raise udisks_watch.BusError("Das Gerät ist ausgelastet")
        return ["/media/user/STICK"]


def stick(**block):
    return {(PATH, "Block"): {"IdUsage": "filesystem", "IdLabel": "STICK", "Size": 16_000_000_000,
                              "Drive": DRIVE, **block},
            (DRIVE, "Drive"): {"Removable": True, "Ejectable": True, "ConnectionBus": "usb"},
            (PATH, "Filesystem"): {"MountPoints": []}}


def run_watch(bus, choice):
    shown, opened = [], []

    def notify(title, body, actions):
        shown.append((title, body, actions))
        return choice if actions else None
    udisks_watch.watch(bus, notify, opened.append, spawn=lambda target: target())
    return shown, opened


class UdisksTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, GERMAN)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_english_session_gets_english_balloons_and_decimal_point(self):
        props = stick()
        props[(PATH, "Block")]["Size"] = 12_500_000_000
        props[(PATH, "Filesystem")] = {"MountPoints": ["/media/user/STICK"]}
        with mock.patch.dict(os.environ, ENGLISH):
            bus = FakeBus([("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])], props)
            shown, _opened = run_watch(bus, "eject")
            self.assertEqual(shown[0], ("Removable drive detected", "STICK (12.5 GB)",
                                        ["open=Open", "eject=Eject"]))
            self.assertEqual(shown[-1][1], "STICK can now be removed.")
            self.assertEqual(udisks_watch.size_text(5), "5 B")
        self.assertEqual(udisks_watch.size_text(12_500_000_000), "12,5 GB")
    def test_gdbus_lines_become_events_without_polling(self):
        events = list(udisks_watch.parse_signals(["noise", SIGNAL, SIGNAL.replace(
            "InterfacesAdded", "InterfacesRemoved")]))
        self.assertEqual(events[0], ("added", PATH, ["org.freedesktop.UDisks2.Block",
                                                     "org.freedesktop.UDisks2.Filesystem"]))
        self.assertEqual(events[1][0], "removed")
        self.assertEqual(len(events), 2)

    def test_busctl_json_is_flattened(self):
        raw = {"IdLabel": {"type": "s", "data": "STICK"},
               "Device": {"type": "ay", "data": [47, 100, 0]},
               "MountPoints": {"type": "aay", "data": [[47, 109, 0]]},
               "Size": {"type": "t", "data": 5}}
        self.assertEqual(udisks_watch._plain(raw), {"IdLabel": "STICK", "Device": "/d",
                                                    "MountPoints": ["/m"], "Size": 5})

    def test_plugging_a_stick_shows_one_balloon_with_open_and_eject(self):
        bus = FakeBus([("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])], stick())
        shown, _opened = run_watch(bus, None)
        self.assertEqual(shown, [("Wechseldatenträger erkannt", "STICK (16 GB)",
                                  ["open=Öffnen", "eject=Auswerfen"])])

    def test_system_hidden_and_non_removable_volumes_stay_silent(self):
        fs = [("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])]
        for extra in ({"HintSystem": True}, {"HintIgnore": True}, {"IdUsage": "crypto"}):
            self.assertEqual(run_watch(FakeBus(fs, stick(**extra)), None)[0], [])
        internal = stick()
        internal[(DRIVE, "Drive")] = {"Removable": False, "ConnectionBus": "sata"}
        self.assertEqual(run_watch(FakeBus(fs, internal), None)[0], [])
        block_only = [("added", PATH, [udisks_watch.SERVICE + ".Block"])]
        self.assertEqual(run_watch(FakeBus(block_only, stick()), None)[0], [])

    def test_repeated_add_is_one_balloon_until_removed(self):
        event = ("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])
        bus = FakeBus([event, event, ("removed", PATH, []), event], stick())
        self.assertEqual(len(run_watch(bus, None)[0]), 2)

    def test_open_mounts_through_udisks_then_opens_the_folder(self):
        bus = FakeBus([("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])], stick())
        _shown, opened = run_watch(bus, "open")
        self.assertEqual(bus.calls, [(PATH, "Mount")])
        self.assertEqual(opened, ["/media/user/STICK"])

    def test_open_of_an_already_mounted_stick_does_not_mount_again(self):
        props = stick()
        props[(PATH, "Filesystem")] = {"MountPoints": ["/media/user/STICK"]}
        bus = FakeBus([("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])], props)
        _shown, opened = run_watch(bus, "open")
        self.assertEqual((bus.calls, opened), ([], ["/media/user/STICK"]))

    def test_eject_unmounts_then_ejects_and_confirms(self):
        props = stick()
        props[(PATH, "Filesystem")] = {"MountPoints": ["/media/user/STICK"]}
        bus = FakeBus([("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])], props)
        shown, _opened = run_watch(bus, "eject")
        self.assertEqual(bus.calls, [(PATH, "Unmount"), (DRIVE, "Eject")])
        self.assertEqual(shown[-1][1], "STICK kann jetzt entfernt werden.")

    def test_eject_failure_is_reported_honestly(self):
        props = stick()
        props[(PATH, "Filesystem")] = {"MountPoints": ["/media/user/STICK"]}
        bus = FakeBus([("added", PATH, [udisks_watch.SERVICE + ".Filesystem"])], props,
                      fail="Unmount")
        shown, _opened = run_watch(bus, "eject")
        self.assertEqual(shown[-1][1], "Auswerfen fehlgeschlagen: Das Gerät ist ausgelastet")
        self.assertEqual(bus.calls, [(PATH, "Unmount")])

    def test_missing_tools_exit_with_a_message(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(udisks_watch.run(which=lambda name: None), 3)

    def test_session_starts_the_watcher_only_when_it_can_run(self):
        everything = lambda name: "/usr/bin/" + name
        self.assertEqual(session_services.drive_watch(everything), (True, None))
        start, notice = session_services.drive_watch(
            lambda name: None if name == "busctl" else "/usr/bin/" + name)
        self.assertFalse(start)
        self.assertIn("busctl", notice)
        start, notice = session_services.drive_watch(
            lambda name: None if name == "udisksctl" else "/usr/bin/" + name,
            is_exec=lambda _path: False)
        self.assertIn("udisks2", notice)

    def test_no_polling_primitives_in_the_watcher(self):
        source = Path(udisks_watch.__file__).read_text()
        self.assertNotIn("sleep(", source)


class DriveViewTests(unittest.TestCase):
    def _open(self, probe_code):
        launched, notes = [], []
        code = drive_view.open_computer(
            which=lambda name: "/usr/bin/gio",
            run=lambda *a, **k: subprocess.CompletedProcess(a, probe_code),
            popen=lambda argv, **k: launched.append(argv),
            notify=lambda title, body: notes.append(body))
        return code, launched, notes

    def test_gvfs_computer_view_when_available(self):
        self.assertEqual(self._open(0), (0, [["/usr/bin/gio", "open", "computer:///"]], []))

    def test_honest_fallback_without_gvfs_backend(self):
        code, launched, notes = self._open(1)
        self.assertEqual((code, launched), (0, [["/usr/bin/gio", "open", "/"]]))
        self.assertIn("nicht verfügbar", notes[0])

    def test_without_gio_nothing_opens(self):
        launched = []
        code = drive_view.open_computer(which=lambda name: None, popen=launched.append)
        self.assertEqual((code, launched), (3, []))


if __name__ == "__main__":
    unittest.main()
