"""Input-method environment: set only for an installed, chosen or autostarted fcitx5/ibus."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import input_method, session


def _which(*installed):
    return lambda name: f"/usr/bin/{name}" if name in installed else None


class _Home:
    """A temp XDG config home with optional autostart entries and saved choice."""

    def __init__(self, testcase):
        self.dir = tempfile.TemporaryDirectory()
        testcase.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        self.env = {"XDG_CONFIG_HOME": str(self.root / "cfg"),
                    "XDG_CONFIG_DIRS": str(self.root / "etc-xdg"),
                    "XDG_CURRENT_DESKTOP": "RiceBowl"}

    def choose(self, text):
        path = input_method.settings_path(self.env)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def autostart(self, filename, exec_line, extra=""):
        directory = self.root / "cfg" / "autostart"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_text(
            f"[Desktop Entry]\nType=Application\nName=IM\nExec={exec_line}\n{extra}",
            encoding="utf-8")


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.home = _Home(self)

    def test_nothing_set_without_a_daemon_even_when_chosen(self):
        for choice in ("fcitx5", "ibus", "auto"):
            self.home.choose(json.dumps({"choice": choice}))
            plan = input_method.resolve(self.home.env, _which())
            self.assertIsNone(plan.framework, choice)
            self.assertEqual(plan.variables, {})
            self.assertFalse(plan.start_daemon)
        self.home.choose(json.dumps({"choice": "fcitx5"}))
        self.assertIn("not installed", input_method.resolve(self.home.env, _which()).notice)
        env = dict(self.home.env)
        plan = input_method.apply(env, _which())
        self.assertFalse(set(input_method.VARIABLES) & set(env))
        self.assertNotIn(input_method.MARKER, env)

    def test_installed_but_neither_chosen_nor_autostarted_sets_nothing(self):
        plan = input_method.resolve(self.home.env, _which("fcitx5", "ibus-daemon"))
        self.assertEqual(plan, input_method.Plan())

    def test_chosen_and_installed_exports_variables_and_starts_the_daemon(self):
        self.home.choose('{"choice": "fcitx5"}')
        plan = input_method.resolve(self.home.env, _which("fcitx5"))
        self.assertEqual(plan.framework, "fcitx5")
        self.assertEqual(plan.variables, {"GTK_IM_MODULE": "fcitx", "QT_IM_MODULE": "fcitx",
                                          "XMODIFIERS": "@im=fcitx"})
        self.assertTrue(plan.start_daemon)
        self.assertEqual(plan.argv, ("/usr/bin/fcitx5",))
        self.home.choose('{"choice": "ibus"}')
        plan = input_method.resolve(self.home.env, _which("ibus-daemon"))
        self.assertEqual(plan.variables["XMODIFIERS"], "@im=ibus")
        self.assertEqual(plan.argv, ("/usr/bin/ibus-daemon", "--xim"))

    def test_autostart_entry_alone_selects_the_framework_without_a_second_daemon(self):
        self.home.autostart("fcitx5.desktop", "fcitx5 -d")
        plan = input_method.resolve(self.home.env, _which("fcitx5"))
        self.assertEqual(plan.framework, "fcitx5")
        self.assertFalse(plan.start_daemon)
        self.assertEqual(plan.argv, ())
        # The same through env(1), and a chosen framework that is autostarted.
        self.home.autostart("fcitx5.desktop", "env GTK_THEME=x fcitx5")
        self.assertEqual(input_method.resolve(self.home.env, _which("fcitx5")).framework,
                         "fcitx5")
        self.home.choose('{"choice": "fcitx5"}')
        self.assertFalse(input_method.resolve(self.home.env, _which("fcitx5")).start_daemon)

    def test_autostart_entry_for_an_uninstalled_or_hidden_daemon_is_ignored(self):
        self.home.autostart("fcitx5.desktop", "fcitx5 -d")
        self.assertIsNone(input_method.resolve(self.home.env, _which()).framework)
        self.home.autostart("fcitx5.desktop", "fcitx5 -d", "Hidden=true\n")
        self.assertIsNone(input_method.resolve(self.home.env, _which("fcitx5")).framework)
        self.home.autostart("fcitx5.desktop", "fcitx5 -d", "TryExec=/nonexistent/fcitx5\n")
        self.assertIsNone(input_method.resolve(self.home.env, _which("fcitx5")).framework)
        # An unrelated program is never taken for an input method.
        self.home.autostart("fcitx5.desktop", "fcitx5-configtool")
        self.assertIsNone(input_method.resolve(self.home.env, _which("fcitx5")).framework)

    def test_none_wins_over_autostart(self):
        self.home.autostart("ibus.desktop", "ibus-daemon -drx")
        self.home.choose('{"choice": "none"}')
        self.assertEqual(input_method.resolve(self.home.env, _which("ibus-daemon")),
                         input_method.Plan())

    def test_user_exported_variables_win_and_marker_is_cleared_when_unused(self):
        self.home.choose('{"choice": "fcitx5"}')
        env = {**self.home.env, "GTK_IM_MODULE": "simple", "input_method_stale": "x",
               input_method.MARKER: "ibus", input_method.MARKER_START: "1"}
        input_method.apply(env, _which("fcitx5"))
        self.assertEqual(env["GTK_IM_MODULE"], "simple")
        self.assertEqual(env["QT_IM_MODULE"], "fcitx")
        self.assertEqual(env[input_method.MARKER], "fcitx5")
        self.home.choose('{"choice": "none"}')
        input_method.apply(env, _which("fcitx5"))
        self.assertNotIn(input_method.MARKER, env)
        self.assertNotIn(input_method.MARKER_START, env)
        self.assertIsNone(input_method.daemon_to_start(env, _which("fcitx5")))

    def test_daemon_to_start_follows_the_marker_and_the_installed_binary(self):
        env = {input_method.MARKER: "ibus", input_method.MARKER_START: "1"}
        self.assertEqual(input_method.daemon_to_start(env, _which("ibus-daemon")),
                         ("input method (ibus)", ["/usr/bin/ibus-daemon", "--xim"]))
        self.assertIsNone(input_method.daemon_to_start(env, _which()))
        # A forged marker never names an arbitrary program.
        for forged in ("../../bin/sh", "sh", "", "fcitx5; rm"):
            self.assertIsNone(input_method.daemon_to_start(
                {input_method.MARKER: forged, input_method.MARKER_START: "1"}, _which(forged)))
        self.assertIsNone(input_method.daemon_to_start(
            {input_method.MARKER: "ibus"}, _which("ibus-daemon")))


class SettingsFileTests(unittest.TestCase):
    def setUp(self):
        self.home = _Home(self)

    def test_missing_malformed_oversized_or_unknown_choice_is_auto(self):
        self.assertEqual(input_method.load_choice(self.home.env), "auto")
        for body in ("", "{", "[]", "null", '{"choice": 7}', '{"choice": "sh"}',
                     '{"choice": ["fcitx5"]}', '{"choice": "fcitx5 "}',
                     '{"choice": "fcitx5"}' + " " * 2000, "\x00\xff"):
            self.home.choose(body)
            self.assertEqual(input_method.load_choice(self.home.env), "auto", repr(body[:20]))

    def test_directory_and_symlink_are_not_read(self):
        path = input_method.settings_path(self.home.env)
        path.parent.mkdir(parents=True)
        path.mkdir()
        self.assertEqual(input_method.load_choice(self.home.env), "auto")
        path.rmdir()
        target = self.home.root / "elsewhere.json"
        target.write_text('{"choice": "ibus"}')
        path.symlink_to(target)
        self.assertEqual(input_method.load_choice(self.home.env), "auto")

    def test_save_round_trip_is_private_and_validated(self):
        saved = input_method.save_choice("ibus", self.home.env)
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(input_method.load_choice(self.home.env), "ibus")
        for bad in ("", "sh", "fcitx", "FCITX5", None):
            with self.assertRaises(ValueError):
                input_method.save_choice(bad, self.home.env)
        self.assertEqual(input_method.load_choice(self.home.env), "ibus")
        self.assertEqual([p.name for p in saved.parent.iterdir()], ["input-method.json"])

    def test_snapshot_reports_only_read_facts(self):
        self.home.choose('{"choice": "ibus"}')
        facts = input_method.snapshot(self.home.env, _which("fcitx5"),
                                      session_env={input_method.MARKER: "fcitx5",
                                                   "GTK_IM_MODULE": "fcitx"})
        self.assertEqual(facts["choice"], "ibus")
        self.assertEqual(facts["installed"], {"fcitx5": True, "ibus": False})
        self.assertEqual(facts["active"], "fcitx5")
        self.assertEqual(facts["variables"]["GTK_IM_MODULE"], "fcitx")
        self.assertEqual(facts["variables"]["QT_IM_MODULE"], "")
        self.assertIsNone(facts["next_login"])
        self.assertIn("not installed", facts["notice"])


class SessionWiringTests(unittest.TestCase):
    """The real session.start(): login exports, nested preview and no-daemon cases."""

    def setUp(self):
        self.home = _Home(self)
        self.runtime = tempfile.TemporaryDirectory()
        os.chmod(self.runtime.name, 0o700)
        self.addCleanup(self.runtime.cleanup)
        for target, value in (("ricebowl.de.session.os.geteuid", 1000),):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in ("ricebowl.de.session._check_runtime_dir",):
            patcher = mock.patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.names = (*session.REQUIRED_TOOLS, "dbus-run-session", "swayidle")

    def start(self, installed=(), nested=False, extra=None):
        env = {"XDG_RUNTIME_DIR": self.runtime.name, "DBUS_SESSION_BUS_ADDRESS": "unix:path=t",
               **self.home.env, **(extra or {})}
        if nested:
            env["DISPLAY"] = ":0"
        tools = {name: f"/usr/bin/{name}" for name in (*self.names, *installed)}
        calls = []

        def record(program, argv, environment):
            calls.append(dict(environment))
            raise SystemExit

        with mock.patch("ricebowl.de.session.check_nested_xwayland_display"), \
                self.assertRaises(SystemExit):
            session.start(nested=nested, environment=env, which=tools.get, execute=record)
        self.addCleanup(session._cleanup_labwc_config,
                        {"RICEBOWL_DE_SESSION_CONFIG": calls[0]["RICEBOWL_DE_SESSION_CONFIG"],
                         "XDG_RUNTIME_DIR": self.runtime.name})
        return calls[0]

    def test_login_with_chosen_installed_daemon_exports_the_variables(self):
        self.home.choose('{"choice": "fcitx5"}')
        env = self.start(installed=("fcitx5",))
        self.assertEqual(env["GTK_IM_MODULE"], "fcitx")
        self.assertEqual(env["QT_IM_MODULE"], "fcitx")
        self.assertEqual(env["XMODIFIERS"], "@im=fcitx")
        self.assertEqual(env[input_method.MARKER_START], "1")

    def test_login_without_any_daemon_exports_nothing(self):
        self.home.choose('{"choice": "fcitx5"}')
        env = self.start()
        for key in (*input_method.VARIABLES, input_method.MARKER, input_method.MARKER_START):
            self.assertNotIn(key, env)
        self.home.choose('{"choice": "none"}')
        env = self.start(installed=("fcitx5", "ibus-daemon"))
        self.assertFalse(set(input_method.VARIABLES) & set(env))

    def test_nested_preview_never_sets_input_method_variables(self):
        self.home.choose('{"choice": "ibus"}')
        env = self.start(installed=("ibus-daemon",), nested=True,
                         extra={input_method.MARKER: "ibus", input_method.MARKER_START: "1"})
        self.assertFalse(set(input_method.VARIABLES) & set(env))
        self.assertNotIn(input_method.MARKER, env)
        self.assertNotIn(input_method.MARKER_START, env)


if __name__ == "__main__":
    unittest.main()
