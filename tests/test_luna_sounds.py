"""LX9: optional original Luna sounds are off by default and never required."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from ricebowl.de import luna_sounds, notification_prefs, session

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_luna_sounds",
                                              ROOT / "scripts/build_luna_sounds.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

PLAYERS = {"pw-play": "/usr/bin/pw-play", "paplay": "/usr/bin/paplay"}


class _Config(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self._dir.name})
        patcher.start()
        self.addCleanup(patcher.stop)


class LunaSoundPreferenceTests(_Config):
    def test_off_by_default_and_toggles(self):
        self.assertFalse(luna_sounds.enabled())
        luna_sounds.save(True)
        path = Path(self._dir.name) / "ricebowl" / "luna-sounds.json"
        self.assertEqual(json.loads(path.read_text()), {"enabled": True, "version": 1})
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertTrue(luna_sounds.enabled())
        luna_sounds.save(False)
        self.assertFalse(luna_sounds.enabled())
        with self.assertRaises(ValueError):
            luna_sounds.save("yes")

    def test_malformed_or_unsafe_preference_is_off(self):
        directory = Path(self._dir.name) / "ricebowl"
        directory.mkdir(mode=0o700)
        path = directory / "luna-sounds.json"
        for payload in ('{"version": 1, "enabled": "true"}', "{bad", '{"enabled": true}',
                        '{"version": 2, "enabled": true}',
                        '{"version": 1, "enabled": true, "x": 1}'):
            with self.subTest(payload=payload):
                path.write_text(payload)
                path.chmod(0o600)
                self.assertFalse(luna_sounds.enabled())
        path.write_text('{"version": 1, "enabled": true}')
        path.chmod(0o644)  # readable by others: refused
        self.assertFalse(luna_sounds.enabled())


class LunaSoundPlaybackTests(unittest.TestCase):
    def test_disabled_never_spawns(self):
        spawn = mock.Mock()
        self.assertFalse(luna_sounds.play("startup", which=PLAYERS.get, spawn=spawn,
                                          is_enabled=lambda: False))
        spawn.assert_not_called()

    def test_absent_player_never_spawns(self):
        spawn = mock.Mock()
        self.assertFalse(luna_sounds.play("notify", which=lambda _n: None, spawn=spawn,
                                          is_enabled=lambda: True))
        spawn.assert_not_called()
        self.assertIsNone(luna_sounds.mako_on_notify(lambda _n: None, lambda: True))

    def test_enabled_plays_fixed_asset_detached_with_preferred_player(self):
        spawn = mock.Mock()
        self.assertTrue(luna_sounds.play("logoff", which=PLAYERS.get, spawn=spawn,
                                         is_enabled=lambda: True))
        argv = spawn.call_args.args[0]
        self.assertEqual(argv, ["/usr/bin/pw-play", str(luna_sounds.SOUNDS / "logoff.wav")])
        self.assertTrue(spawn.call_args.kwargs["start_new_session"])
        self.assertEqual(spawn.call_args.kwargs["stdin"], subprocess.DEVNULL)
        only_pa = {"paplay": "/usr/bin/paplay"}.get
        self.assertEqual(luna_sounds.command("notify", only_pa)[0], "/usr/bin/paplay")
        with self.assertRaises(ValueError):
            luna_sounds.command("../x", PLAYERS.get)
        failing = mock.Mock(side_effect=OSError)
        self.assertFalse(luna_sounds.play("startup", which=PLAYERS.get, spawn=failing,
                                          is_enabled=lambda: True))

    def test_mako_chime_line_only_when_enabled(self):
        chime = luna_sounds.mako_on_notify(PLAYERS.get, lambda: True)
        self.assertEqual(chime, f"exec /usr/bin/pw-play {luna_sounds.SOUNDS / 'notify.wav'}")
        self.assertIsNone(luna_sounds.mako_on_notify(PLAYERS.get, lambda: False))
        text = notification_prefs.render_session(None, luna=True, on_notify=chime)
        self.assertIn(
            f"format=<b>%s</b>\\n%b\nlayer=top\ndefault-timeout=10000\n"
            f"icons=1\nicon-location=left\nmax-icon-size=32\non-button-left=dismiss\n"
            f"on-notify={chime}\nfont=Tahoma 9\n",
            text,
        )
        self.assertLessEqual(len(text.encode()), 2048)
        self.assertNotIn("on-notify", notification_prefs.render_session(None, luna=True))
        for bad in ("exec sh -c 'rm -rf ~'", "exec /usr/bin/pw-play /x.wav; true"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                notification_prefs.render_session(None, luna=True, on_notify=bad)


class LunaSoundAssetTests(unittest.TestCase):
    def test_generator_reproduces_tracked_original_assets(self):
        for name, notes in builder.SOUNDS.items():
            with self.subTest(sound=name):
                path = luna_sounds.SOUNDS / f"{name}.wav"
                self.assertEqual(path.read_bytes(), builder.render(notes))
                with wave.open(str(path)) as audio:
                    self.assertEqual((audio.getnchannels(), audio.getsampwidth(),
                                      audio.getframerate()), (1, 2, 22_050))
                    self.assertLess(audio.getnframes() / 22_050, 2.0)
        self.assertEqual(set(builder.SOUNDS), set(luna_sounds.EVENTS))


class _Finished:
    def poll(self):
        return 0

    def wait(self, **_kwargs):
        return 0

    def terminate(self):
        pass


class _Running(_Finished):
    def poll(self):
        return None


class LunaSoundSessionTests(_Config):
    def _shell(self, recipe, *, nested="0"):
        runtime = Path(self._dir.name) / "runtime"
        runtime.mkdir(mode=0o700, exist_ok=True)
        captured = []

        def spawn(command, **kwargs):
            if command[0] == "/usr/bin/mako":
                captured.append(Path(command[2]).read_text())
            return _Running() if command[0] == "/usr/bin/swayidle" else _Finished()

        choices = {"mako": "/usr/bin/mako", "waybar": "/usr/bin/waybar",
                   "swayidle": "/usr/bin/swayidle", "swaylock": "/usr/bin/swaylock",
                   "pw-play": "/usr/bin/pw-play"}
        env = {"XDG_RUNTIME_DIR": str(runtime), "RICEBOWL_DE_SHELL_CHILD": "1",
               "WAYLAND_DISPLAY": "wayland-0", "RICEBOWL_DE_NESTED": nested,
               "RICEBOWL_DE_RECIPE": recipe, "RICEBOWL_DE_PRIVATE_BUS": "1"}
        with mock.patch.object(session.signal, "signal"), \
                mock.patch.object(session, "_start_auto_monitor_trial", return_value=None), \
                mock.patch.object(luna_sounds.subprocess, "Popen") as player:
            session.shell(environment=env, which=choices.get, spawn=spawn)
        return captured, [call.args[0] for call in player.call_args_list]

    def test_switched_off_luna_login_is_silent(self):
        luna_sounds.save(False)
        mako, played = self._shell("xp-luna-columns")
        self.assertEqual(played, [])

    def test_enabled_luna_login_plays_startup_and_configures_balloon_chime(self):
        luna_sounds.save(True)
        mako, played = self._shell("xp-luna-columns")
        # Luna's own set (rice_sounds), at the default volume.
        from ricebowl.de import rice_sounds
        self.assertEqual(played, [rice_sounds.wait_for_audio(
            ["/usr/bin/pw-play", "--volume=0.50",
             str(rice_sounds.sound_path("luna", "login"))])])
        # The notification hook needs the installed `ricebowl` CLI (see test_rice_sounds).

    def test_other_rices_and_nested_previews_stay_silent(self):
        luna_sounds.save(True)
        for recipe, nested in (("classic", "0"), ("xp-luna-columns", "1")):
            with self.subTest(recipe=recipe, nested=nested):
                mako, played = self._shell(recipe, nested=nested)
                self.assertEqual(played, [])
                self.assertFalse(any("on-notify" in text for text in mako))


class LunaSoundCliTests(_Config):
    def test_cli_toggle(self):
        from ricebowl.cli import main as cli
        with mock.patch("sys.stdout"):
            self.assertEqual(cli(["de", "luna-sounds-on"]), 0)
        self.assertTrue(luna_sounds.enabled())
        with mock.patch("sys.stdout"):
            self.assertEqual(cli(["de", "luna-sounds-off"]), 0)
        self.assertFalse(luna_sounds.enabled())


if __name__ == "__main__":
    unittest.main()
