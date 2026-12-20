import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import system_sounds as ss
from ricebowl.de import preferences


def _which(found):
    return lambda name: f"/usr/bin/{name}" if name in found else None


class SoundFilesTests(unittest.TestCase):
    def test_files_exist_and_are_wav(self):
        for event in ss.EVENTS:
            wav_name = ss._EVENT_TO_WAV.get(event, event)
            data = (ss.SOUNDS / f"{wav_name}.wav").read_bytes()
            self.assertEqual(data[:4], b"RIFF")
            self.assertEqual(data[8:12], b"WAVE")

    def test_generator_reproduces_committed_bytes(self):
        import subprocess, sys
        root = Path(__file__).resolve().parents[1]
        done = subprocess.run([sys.executable, str(root / "scripts/gen_meridian_sounds.py"), "--check"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


class CommandTests(unittest.TestCase):
    def test_pw_play_volume_is_a_fraction(self):
        argv = ss.command("alert", 50, _which({"pw-play", "paplay"}))
        self.assertEqual(argv[:2], ["/usr/bin/pw-play", "--volume=0.50"])
        self.assertTrue(argv[2].endswith("alert.wav"))

    def test_paplay_volume_is_scaled(self):
        self.assertEqual(ss.command("volume", 100, _which({"paplay"}))[1], "--volume=65536")

    def test_no_player_gives_none(self):
        self.assertIsNone(ss.command("alert", 70, _which(set())))

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            ss.command("../etc/passwd")
        with self.assertRaises(ValueError):
            ss.command("alert", 101)
        with self.assertRaises(ValueError):
            ss.command("alert", True * 1.5)


class PlayTests(unittest.TestCase):
    def setUp(self):
        self.calls = []

    def spawn(self, argv, **_kw):
        self.calls.append(argv)

    def test_screenshot_follows_switch(self):
        on = lambda: {**ss.DEFAULTS, "screenshot": True}
        off = lambda: {**ss.DEFAULTS, "screenshot": False}
        self.assertTrue(ss.play("screenshot", which=_which({"paplay"}), spawn=self.spawn, settings=on))
        self.assertFalse(ss.play("screenshot", which=_which({"paplay"}), spawn=self.spawn, settings=off))
        self.assertEqual(len(self.calls), 1)

    def test_volume_feedback_off_by_default(self):
        self.assertFalse(ss.play("volume", which=_which({"paplay"}), spawn=self.spawn,
                                 settings=lambda: dict(ss.DEFAULTS)))

    def test_alert_only_on_request_and_muted_at_zero(self):
        s = lambda: {**ss.DEFAULTS}
        self.assertFalse(ss.play("alert", which=_which({"paplay"}), spawn=self.spawn, settings=s))
        self.assertTrue(ss.play("alert", force=True, which=_which({"paplay"}), spawn=self.spawn, settings=s))
        z = lambda: {**ss.DEFAULTS, "alert_volume": 0}
        self.assertFalse(ss.play("alert", force=True, which=_which({"paplay"}), spawn=self.spawn, settings=z))

    def test_spawn_failure_is_false(self):
        def boom(*_a, **_k):
            raise OSError("no")
        self.assertFalse(ss.play("alert", force=True, which=_which({"paplay"}), spawn=boom,
                                 settings=lambda: dict(ss.DEFAULTS)))


class PrefsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.chmod(self.tmp.name, 0o700)
        patcher = mock.patch.object(preferences, "_directory", return_value=Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_defaults_then_roundtrip(self):
        self.assertEqual(ss.load(), ss.DEFAULTS)
        ss.save({"alert_volume": 30, "volume_feedback": True})
        self.assertEqual(
            ss.load(),
            {**ss.DEFAULTS, "alert_volume": 30, "volume_feedback": True},
        )

    def test_invalid_values_are_rejected(self):
        for bad in ({"alert_volume": 101}, {"alert_volume": "5"}, {"screenshot": 1}, {"nope": 1}):
            with self.assertRaises(ValueError):
                ss.save(bad)

    def test_malformed_file_gives_defaults(self):
        (Path(self.tmp.name) / "meridian-sound-effects.json").write_text('{"version": 1, "alert_volume": 500}')
        self.assertEqual(ss.load(), ss.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
