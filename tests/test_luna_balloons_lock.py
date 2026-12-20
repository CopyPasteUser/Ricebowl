"""LX7: XP Luna Mako balloons and the one shared, Luna-aware swaylock argv."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import lock, notification_prefs, notifications, recipes, session
from ricebowl.de import settings_backend, window_chrome

ROOT = Path(__file__).resolve().parents[1]
LUNA = recipes.parse((ROOT / "examples/wayland/xp-luna-columns.json").read_bytes())

LUNA_MAKO = (
    "# RiceBowl Wayland RicePop: private per-login notification host\n"
    "# XP Luna balloon style (session-only)\n"
    "background-color=#ffffe1\n"
    "text-color=#000000\n"
    "border-size=1\n"
    "border-color=#000000\n"
    "border-radius=6\n"
    "padding=8,10\n"
    "margin=6,10\n"
    "width=320\n"
    "anchor=bottom-right\n"
    "format=<b>%s</b>\\n%b\n"
    "layer=top\n"
    "default-timeout=10000\n"
    "icons=1\n"
    "icon-location=left\n"
    "max-icon-size=32\n"
    "on-button-left=dismiss\n"
    "font=Tahoma 9\n"
    "[urgency=critical]\n"
    "default-timeout=0\n"
    "border-color=#cc0000\n"
    "border-size=2\n"
    "[mode=ricebowl-do-not-disturb]\n"
    "invisible=1\n"
)

LUNA_SWAYLOCK = [
    "/usr/bin/swaylock", "-f", "--indicator-idle-visible",
    "--color", "5a7edc", "--inside-color", "2b55c0", "--ring-color", "ffffff",
    "--line-color", "1c3f94", "--separator-color", "00000000",
    "--key-hl-color", "f7a933", "--bs-hl-color", "c4402b", "--text-color", "ffffff",
    "--inside-clear-color", "2b55c0", "--ring-clear-color", "ffffff",
    "--line-clear-color", "1c3f94", "--text-clear-color", "ffffff",
    "--inside-ver-color", "2f7d22", "--ring-ver-color", "ffffff",
    "--line-ver-color", "1c3f94", "--text-ver-color", "ffffff",
    "--inside-wrong-color", "c4402b", "--ring-wrong-color", "ffffff",
    "--line-wrong-color", "1c3f94", "--text-wrong-color", "ffffff",
    "--indicator-caps-lock", "--inside-caps-lock-color", "b45309",
    "--ring-caps-lock-color", "f7a933", "--line-caps-lock-color", "1c3f94",
    "--text-caps-lock-color", "ffffff", "--caps-lock-key-hl-color", "ffd27a",
    "--caps-lock-bs-hl-color", "c4402b",
    "--font", "Tahoma",
]


def _luminance(hex_color: str) -> float:
    channels = [int(hex_color[index:index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class LunaMakoBalloonTests(unittest.TestCase):
    PREFS = {"font_family": "DejaVu Sans", "font_size": 14,
             "default_timeout": 7000, "max_visible": 3}

    def test_exact_luna_balloon_config(self):
        self.assertEqual(notification_prefs.render_session(None, luna=True), LUNA_MAKO)

    def test_saved_user_choices_override_luna_and_dnd_stays_last(self):
        text = notification_prefs.render_session(self.PREFS, luna=True)
        expected = LUNA_MAKO.replace("default-timeout=10000\n", "").replace(
            "font=Tahoma 9\n",
            "font=DejaVu Sans 14\ndefault-timeout=7000\nmax-visible=3\n")
        self.assertEqual(text, expected)
        # One value per key: no reliance on Mako's last-assignment-wins.
        global_part = text.split("[urgency=critical]")[0]
        keys = [line.split("=", 1)[0] for line in global_part.splitlines()
                if "=" in line and not line.startswith("#")]
        self.assertEqual(len(keys), len(set(keys)))
        # Critical balloons never time out, even with a saved timeout.
        self.assertIn("[urgency=critical]\ndefault-timeout=0\nborder-color=#cc0000\nborder-size=2\n[mode=", text)
        self.assertTrue(text.endswith("[mode=ricebowl-do-not-disturb]\ninvisible=1\n"))
        with self.assertRaises(ValueError):
            notification_prefs.render_session({**self.PREFS, "font_size": 11}, luna=True)

    def test_p06_timeout_layer_and_critical_keys_parse_on_mako_1_8_and_1_11(self):
        """Every key is in the subset both Mako 1.8 and 1.11 know (see mako(5))."""
        text = notification_prefs.render_session(None, luna=True)
        keys = {line.split("=", 1)[0] for line in text.splitlines()
                if "=" in line and not line.startswith(("#", "["))}
        self.assertLessEqual(keys, {
            "background-color", "text-color", "border-size", "border-color", "border-radius",
            "padding", "margin", "width", "anchor", "format", "layer", "default-timeout",
            "font", "invisible", "icons", "icon-location", "max-icon-size", "on-button-left"})
        self.assertIn("default-timeout=10000\n", text)
        self.assertIn("layer=top\n", text)
        self.assertEqual(text.count("[urgency=critical]\ndefault-timeout=0\n"), 1)
        self.assertIn("icons=1\n", text)
        if shutil.which("mako"):  # the real parser, whichever version is installed
            with tempfile.TemporaryDirectory() as directory:
                config = Path(directory) / "mako.conf"
                config.write_text(text)
                result = subprocess.run(["mako", "--config", str(config)], capture_output=True,
                                        text=True, timeout=3, env={"PATH": os.environ["PATH"]},
                                        check=False)
            self.assertNotIn("Failed to parse", result.stderr)
            self.assertNotIn("Unknown option", result.stderr)

    def test_other_rices_are_byte_identical(self):
        self.assertIsNone(notification_prefs.render_session(None, luna=False))
        self.assertEqual(notification_prefs.render_session(self.PREFS, luna=False),
                         notification_prefs.render(self.PREFS))
        self.assertNotIn("ffffe1", notification_prefs.render(self.PREFS))

    def test_balloon_text_is_readable_and_owner_proof_accepts_it(self):
        self.assertGreater(_contrast("000000", "ffffe1"), 15)
        with tempfile.TemporaryDirectory() as runtime:
            Path(runtime).chmod(0o700)
            private = Path(runtime) / "ricebowl-pop-luna"
            private.mkdir(mode=0o700)
            config = private / "mako.conf"
            config.write_text(notification_prefs.render_session(self.PREFS, luna=True))
            config.chmod(0o600)
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": runtime}), \
                    mock.patch.dict(os.environ):
                # A live host session exports the config path of its own Mako.
                os.environ.pop("RICEBOWL_DE_MAKO_CONFIG", None)
                self.assertEqual(notifications._expected_mako_config(os.fsencode(config)),
                                 os.fsencode(config))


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


class LunaMakoSessionTests(unittest.TestCase):
    CHOICES = {"mako": "/usr/bin/mako", "waybar": "/usr/bin/waybar",
               "swayidle": "/usr/bin/swayidle", "swaylock": "/usr/bin/swaylock"}

    def _shell(self, env):
        captured = []

        def spawn(command, **kwargs):
            if command[0] == "/usr/bin/mako":
                path = Path(command[2])
                captured.append((path, path.read_text(), dict(kwargs["env"])))
            return _Running() if command[0] == "/usr/bin/swayidle" else _Finished()

        with mock.patch.object(session.signal, "signal"), \
                mock.patch.object(session, "_start_auto_monitor_trial", return_value=None):
            session.shell(environment=env, which=self.CHOICES.get, spawn=spawn)
        self.assertEqual(len(captured), 1)
        return captured[0]

    def _run(self, *, nested: str, prefs: str | None):
        with tempfile.TemporaryDirectory() as config, \
                tempfile.TemporaryDirectory() as runtime, \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": config}):
            Path(runtime).chmod(0o700)
            if prefs is not None:
                directory = Path(config) / "ricebowl"
                directory.mkdir(mode=0o700)
                (directory / "ricepop-appearance.json").write_text(prefs)
                (directory / "ricepop-appearance.json").chmod(0o600)
            env = {"XDG_RUNTIME_DIR": runtime, "RICEBOWL_DE_SHELL_CHILD": "1",
                   "WAYLAND_DISPLAY": "wayland-0", "RICEBOWL_DE_NESTED": nested,
                   "RICEBOWL_DE_RECIPE": "xp-luna-columns"}
            if nested == "1":
                env["RICEBOWL_DE_PRIVATE_BUS"] = "1"
            path, content, child_env = self._shell(env)
            self.assertTrue(path.parent.name.startswith("ricebowl-pop-"))
            self.assertEqual(child_env["RICEBOWL_DE_MAKO_CONFIG"], str(path))
            self.assertFalse(path.exists(), "The private config must die with the session")
            return content

    def test_full_login_luna_without_prefs(self):
        self.assertEqual(self._run(nested="0", prefs=None), LUNA_MAKO)

    def test_full_login_luna_with_saved_prefs_keeps_user_font(self):
        content = self._run(nested="0", prefs=(
            '{"version": 1, "font_family": "DejaVu Sans", "font_size": 14, '
            '"default_timeout": 4000, "max_visible": 2}'))
        self.assertIn("background-color=#ffffe1\n", content)
        self.assertIn("font=DejaVu Sans 14\ndefault-timeout=4000\nmax-visible=2\n", content)
        self.assertNotIn("Tahoma", content)

    def test_damaged_prefs_do_not_cost_the_luna_style(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(self._run(nested="0", prefs="{not json"), LUNA_MAKO)

    def test_isolated_nested_luna_gets_style_but_never_saved_prefs(self):
        content = self._run(nested="1", prefs=(
            '{"version": 1, "font_family": "DejaVu Sans", "font_size": 14, '
            '"default_timeout": 4000, "max_visible": 2}'))
        self.assertEqual(content, LUNA_MAKO)


class SharedSwaylockArgvTests(unittest.TestCase):
    def setUp(self):
        self._runtime = tempfile.TemporaryDirectory()
        self.runtime = Path(self._runtime.name)
        self.runtime.chmod(0o700)
        self.addCleanup(self._runtime.cleanup)
        # These tests pin the static-backdrop argv; the welcome scene has its own tests.
        patcher = mock.patch.object(lock.lock_scene, "prepare", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _config(self, recipe):
        return session._custom_labwc_config(recipe, str(self.runtime))

    def _expected_luna(self, config: Path) -> list[str]:
        return [
            *LUNA_SWAYLOCK[:3],
            "--image", str(config / "luna-lock.png"), "--scaling", "stretch",
            *LUNA_SWAYLOCK[3:],
        ]

    def test_luna_session_argv_is_exact(self):
        config = self._config(LUNA)
        env = {"RICEBOWL_DE_SESSION_CONFIG": str(config)}
        self.assertEqual(lock.swaylock_argv("/usr/bin/swaylock", env), self._expected_luna(config))

    def test_other_rices_and_doubtful_sessions_keep_default(self):
        classic = self._config(None)
        default = ["/usr/bin/swaylock", "-f"]
        self.assertEqual(lock.swaylock_argv("/usr/bin/swaylock", {}), default)
        self.assertEqual(lock.swaylock_argv(
            "/usr/bin/swaylock", {"RICEBOWL_DE_SESSION_CONFIG": str(classic)}), default)
        luna = self._config(LUNA)
        # Not a RiceBowl session dir, relative, symlinked rc or broken XML.
        foreign = self.runtime / "other"
        shutil.copytree(luna, foreign)
        relative = os.path.relpath(luna)
        for value in (str(foreign), relative, ""):
            with self.subTest(value=value):
                self.assertEqual(lock.swaylock_argv(
                    "/usr/bin/swaylock", {"RICEBOWL_DE_SESSION_CONFIG": value}), default)
        linked = self._config(None)
        (linked / "rc.xml").unlink()
        (linked / "rc.xml").symlink_to(luna / "rc.xml")
        broken = self._config(None)
        (broken / "rc.xml").write_text("<labwc_config><theme>")
        for config in (linked, broken):
            with self.subTest(config=config.name):
                self.assertEqual(lock.swaylock_argv(
                    "/usr/bin/swaylock", {"RICEBOWL_DE_SESSION_CONFIG": str(config)}), default)

    def test_live_switch_away_from_luna_restores_default_lock(self):
        config = self._config(LUNA)
        env = {"RICEBOWL_DE_SESSION_CONFIG": str(config)}
        self.assertTrue(window_chrome.session_shows_luna(env))
        base = (config / session._BASE_RC).read_text()
        (config / "rc.xml").write_text(window_chrome.labwc_rc(base, recipes.load("classic")))
        self.assertEqual(lock.swaylock_argv("/usr/bin/swaylock", env),
                         ["/usr/bin/swaylock", "-f"])

    def test_detection_errors_never_block_locking(self):
        with mock.patch.object(window_chrome, "session_shows_luna",
                               side_effect=RuntimeError("boom")):
            self.assertEqual(lock.swaylock_argv("/usr/bin/swaylock", {}),
                             ["/usr/bin/swaylock", "-f"])

    def test_luna_lock_colours_are_readable(self):
        colours = dict(lock.LUNA_SWAYLOCK_OPTIONS)
        for inside, text in (("inside-color", "text-color"),
                             ("inside-ver-color", "text-ver-color"),
                             ("inside-wrong-color", "text-wrong-color"),
                             ("inside-clear-color", "text-clear-color"),
                             ("inside-caps-lock-color", "text-caps-lock-color")):
            with self.subTest(state=inside):
                self.assertGreaterEqual(_contrast(colours["--" + inside],
                                                  colours["--" + text]), 4.5)
        self.assertGreaterEqual(_contrast(colours["--ring-color"], colours["--color"]), 3)

    def test_lock_py_and_settings_backend_both_use_the_builder(self):
        config = self._config(LUNA)
        env = {"RICEBOWL_DE_NESTED": "0", "RICEBOWL_DE_SHELL_CHILD": "1",
               "WAYLAND_DISPLAY": "wayland-test",
               "RICEBOWL_DE_SESSION_CONFIG": str(config)}
        expected = self._expected_luna(config)
        commands = []
        lock.lock_screen(environment=env, which=lambda _name: "/usr/bin/swaylock",
                         run=lambda command, **_kw: commands.append(list(command))
                         or subprocess.CompletedProcess(command, 0),
                         clear=lambda _op: {"ok": True, "paused": True})
        self.assertEqual(commands, [expected])
        with mock.patch.object(settings_backend.shutil, "which",
                               side_effect=lambda name: "/usr/bin/" + name), \
                mock.patch.object(settings_backend.subprocess, "run",
                                  return_value=mock.Mock(returncode=0)) as run, \
                mock.patch.dict(os.environ, env):
            settings_backend.power_action("lock")
        self.assertEqual(run.call_args.args[0], expected)


if __name__ == "__main__":
    unittest.main()
