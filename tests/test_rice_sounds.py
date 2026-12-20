import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import notification_prefs, preferences, rice_sounds as rs


def _which(found):
    return lambda name: f"/usr/bin/{name}" if name in found else None


class _Config(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        config = Path(self.tmp.name) / "cfg"
        config.mkdir(mode=0o700)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)})
        patch.start()
        self.addCleanup(patch.stop)
        self.file = config / "ricebowl" / "rice-sounds.json"


class SoundFilesTests(unittest.TestCase):
    def test_every_look_has_every_event_as_ogg(self):
        for look in rs.LOOKS:
            for event in rs.EVENTS:
                path = rs.sound_path(look, event)
                self.assertTrue(path.is_file(), path)
                data = path.read_bytes()
                self.assertEqual(data[:4], b"OggS", path)
                self.assertIn(b"vorbis", data[:100], path)
                self.assertLess(len(data), 40_000, path)

    def test_total_size_is_small(self):
        total = sum(rs.sound_path(look, event).stat().st_size
                    for look in rs.LOOKS for event in rs.EVENTS)
        self.assertLess(total, 400_000)

    def test_sets_are_distinct(self):
        blobs = {look: b"".join(rs.sound_path(look, e).read_bytes() for e in rs.EVENTS)
                 for look in rs.LOOKS}
        self.assertEqual(len(set(blobs.values())), len(rs.LOOKS))

    def test_aliases_and_unknown_events(self):
        self.assertEqual(rs.canonical("startup"), "login")
        self.assertEqual(rs.canonical("logoff"), "logout")
        self.assertEqual(rs.canonical("trash"), "empty-trash")
        with self.assertRaises(ValueError):
            rs.canonical("boom")

    def test_look_from_token(self):
        self.assertEqual(rs.look_from_token("win10"), "win10")
        self.assertEqual(rs.look_from_token("xp-luna-columns"), "luna")
        self.assertEqual(rs.look_from_token("/home/a/.config/x/meridian.json"), "meridian")
        self.assertIsNone(rs.look_from_token("classic"))
        self.assertIsNone(rs.look_from_token(None))


class SettingsTests(_Config):
    def test_defaults_without_file(self):
        with mock.patch.object(rs, "_legacy_enabled", return_value=False):
            self.assertEqual(rs.load("win10"), {"enabled": False, "volume": 50})

    def test_round_trip_is_private_and_atomic(self):
        saved = rs.save("luna", enabled=True, volume=35)
        self.assertEqual(saved, {"enabled": True, "volume": 35})
        self.assertEqual(rs.load("luna"), saved)
        rs.save("win10", volume=10)
        self.assertEqual(rs.load("luna"), saved)  # another look is untouched
        mode = stat.S_IMODE(self.file.stat().st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(json.loads(self.file.read_text())["version"], 1)
        self.assertEqual([p.name for p in self.file.parent.iterdir()], ["rice-sounds.json"])

    def test_validation(self):
        for bad in ({"volume": 101}, {"volume": -1}, {"volume": True}, {"volume": 5.0},
                    {"enabled": 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rs.save("meridian", **bad)
        with self.assertRaises(ValueError):
            rs.save("classic", enabled=True)
        self.assertFalse(self.file.exists())

    def test_malformed_files_fall_back(self):
        self.file.parent.mkdir(mode=0o700, exist_ok=True)
        with mock.patch.object(rs, "_legacy_enabled", return_value=False):
            for text in ("{", "[]", '{"version": 2}', '{"version":1,"luna":{"enabled":"yes","volume":5}}',
                         '{"version":1,"luna":{"enabled":true,"volume":500}}',
                         '{"version":1,"luna":{"enabled":true}}', "x" * 5000):
                with self.subTest(text=text[:30]):
                    self.file.write_text(text)
                    self.file.chmod(0o600)
                    self.assertEqual(rs.load("luna"), {"enabled": False, "volume": 50})

    def test_world_readable_file_is_ignored(self):
        rs.save("luna", enabled=True, volume=20)
        self.file.chmod(0o644)
        with mock.patch.object(rs, "_legacy_enabled", return_value=False):
            self.assertEqual(rs.load("luna"), {"enabled": False, "volume": 50})

    def test_legacy_luna_switch_is_migrated(self):
        with mock.patch("ricebowl.de.luna_sounds.enabled", return_value=True):
            self.assertTrue(rs.load("luna")["enabled"])
        rs.save("luna", enabled=False)
        with mock.patch("ricebowl.de.luna_sounds.enabled", return_value=True):
            self.assertFalse(rs.load("luna")["enabled"])


class PlayTests(_Config):
    def test_command_volume_for_each_player(self):
        argv = rs.command("luna", "login", 40, _which({"pw-play"}))
        self.assertEqual(argv, ["/usr/bin/pw-play", "--volume=0.40", str(rs.sound_path("luna", "login"))])
        argv = rs.command("luna", "login", 50, _which({"paplay"}))
        self.assertEqual(argv[:2], ["/usr/bin/paplay", "--volume=32768"])
        self.assertIsNone(rs.command("luna", "login", 50, _which(set())))
        for bad in (-1, 101, 1.5, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rs.command("luna", "login", bad, _which({"pw-play"}))

    def test_play_spawns_only_when_enabled(self):
        spawn = mock.Mock()
        on = lambda _look: {"enabled": True, "volume": 60}
        off = lambda _look: {"enabled": False, "volume": 60}
        which = _which({"pw-play"})
        self.assertTrue(rs.play("error", "win10", which=which, spawn=spawn, settings=on))
        argv = spawn.call_args.args[0]
        self.assertIn("--volume=0.60", argv)
        self.assertTrue(argv[-1].endswith("cobalt/error.ogg"))
        self.assertTrue(spawn.call_args.kwargs["start_new_session"])
        spawn.reset_mock()
        self.assertFalse(rs.play("error", "win10", which=which, spawn=spawn, settings=off))
        spawn.assert_not_called()
        self.assertTrue(rs.play("error", "win10", force=True, which=which, spawn=spawn, settings=off))

    def test_noops(self):
        spawn = mock.Mock()
        on = lambda _look: {"enabled": True, "volume": 60}
        self.assertFalse(rs.play("login", "luna", which=_which(set()), spawn=spawn, settings=on))
        self.assertFalse(rs.play("login", "luna", which=_which({"pw-play"}), spawn=spawn,
                                 settings=lambda _l: {"enabled": True, "volume": 0}, force=True))
        self.assertFalse(rs.play("nope", "luna", which=_which({"pw-play"}), spawn=spawn, settings=on))
        self.assertFalse(rs.play("login", "classic", which=_which({"pw-play"}), spawn=spawn, settings=on))
        self.assertFalse(rs.play("login", None, which=_which({"pw-play"}), spawn=spawn, settings=on,
                                 env={}))
        failing = mock.Mock(side_effect=OSError("no exec"))
        self.assertFalse(rs.play("login", "luna", which=_which({"pw-play"}), spawn=failing, settings=on))
        spawn.assert_not_called()

    def test_running_look_comes_from_the_environment(self):
        spawn = mock.Mock()
        on = lambda _look: {"enabled": True, "volume": 100}
        self.assertTrue(rs.play("login", which=_which({"pw-play"}), spawn=spawn, settings=on,
                                env={"RICEBOWL_DE_RECIPE": "meridian"}))
        self.assertIn("/meridian/login.ogg", spawn.call_args.args[0][-1])

    def test_recipe_token_is_normalized(self):
        spawn = mock.Mock()
        on = lambda _look: {"enabled": True, "volume": 100}
        self.assertTrue(rs.play("login", "xp-luna-columns", which=_which({"pw-play"}),
                                spawn=spawn, settings=on))
        self.assertTrue(spawn.call_args.args[0][-1].endswith("luna/login.ogg"))

    def test_missing_file_is_silent(self):
        with mock.patch.object(rs, "ASSETS", Path(self.tmp.name) / "none"):
            self.assertFalse(rs.play("login", "luna", force=True, which=_which({"pw-play"}),
                                     spawn=mock.Mock(), settings=lambda _l: {"enabled": True, "volume": 50}))


class NotifyHookTests(_Config):
    def test_mako_hook_per_look(self):
        which = _which({"pw-play", "ricebowl"})
        on = lambda _look: {"enabled": True, "volume": 50}
        off = lambda _look: {"enabled": False, "volume": 50}
        for look in rs.LOOKS:
            hook = rs.mako_on_notify(look, which, on)
            self.assertEqual(hook, "exec /usr/bin/ricebowl de sound --event notification")
            # Off at login still installs the hook; `de sound` checks the switch.
            self.assertEqual(rs.mako_on_notify(look, which, off), hook)
        self.assertIsNone(rs.mako_on_notify(None, which, on))
        self.assertIsNone(rs.mako_on_notify("luna", _which({"ricebowl"}), on))
        self.assertIsNone(rs.mako_on_notify("luna", _which({"pw-play"}), on))

    def test_rendered_for_every_rice_and_unsafe_commands_refused(self):
        hook = "exec /usr/bin/ricebowl de sound --event notification --look meridian"
        text = notification_prefs.render_session(None, luna=False, meridian=True, on_notify=hook)
        self.assertIn(f"on-notify={hook}\n", text)
        text = notification_prefs.render_session(None, luna=False, win10_dark=True,
                                                 on_notify=hook.replace("meridian", "win10"))
        self.assertIn("on-notify=exec /usr/bin/ricebowl de sound", text)
        for bad in ("exec sh -c 'x'", hook + "; rm -rf ~", "exec /usr/bin/ricebowl de sound --event error --look luna"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                notification_prefs.render_session(None, luna=False, meridian=True, on_notify=bad)


class DriveWatchSoundTests(unittest.TestCase):
    def test_plug_and_unplug_play_sounds(self):
        from ricebowl.de import udisks_watch as uw
        volume = uw.Volume if hasattr(uw, "Volume") else None
        self.assertIsNotNone(volume)
        events = []
        signals = [("added", "/p1", [uw.SERVICE + ".Filesystem"]), ("removed", "/p1", [])]

        class Bus:
            def signals(self):
                return iter(signals)

            def get_all(self, *_a):
                return {}

        fake = mock.Mock()
        with mock.patch.object(uw, "describe", return_value=mock.Mock(mountpoints=[], label="X", size=0)):
            uw.watch(Bus(), lambda *_a: None, lambda _p: None, spawn=lambda f: None,
                     on_sound=events.append)
        self.assertEqual(events, ["device-in", "device-out"])


class CliTests(_Config):
    def test_de_sound_is_silent_and_succeeds_without_a_rice(self):
        from ricebowl import cli
        with mock.patch.dict(os.environ, {"RICEBOWL_DE_RECIPE": ""}), \
                mock.patch("subprocess.Popen") as popen:
            self.assertEqual(cli.main(["de", "sound", "--event", "error"]), 0)
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
