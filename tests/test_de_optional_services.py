"""Recovery contracts for optional Wayland integrations.

These tests never start labwc or alter the system/user login session.
"""

from __future__ import annotations

import unittest
from unittest import mock

from ricebowl.de import session, session_services


class FakeProcess:
    def __init__(self, exit_code: int | None = None):
        self.exit_code = exit_code
        self.terminated = False

    def poll(self):
        return 0 if self.terminated else self.exit_code

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0 if self.terminated or self.exit_code is None else self.exit_code


class OptionalWaylandServiceTests(unittest.TestCase):
    def setUp(self):
        self.nested = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
                       "WAYLAND_DISPLAY": "wayland-0"}
        self.tools = {tool: "/usr/bin/" + tool for tool in (
            "waybar", "swaybg", "mako", "lxpolkit", "mate-polkit",
            "riceplate-native", "swayidle", "swaylock")}
        # Only the agents named above exist, whatever this computer has installed.
        patcher = mock.patch("ricebowl.de.session_services.POLKIT_DIRS", ())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_mate_agent_is_preferred_and_lxpolkit_stays_a_fallback(self):
        self.assertEqual(session_services.polkit_agents(self.tools.get),
                         ["/usr/bin/mate-polkit", "/usr/bin/lxpolkit"])

    def test_optional_spawn_failure_falls_through_to_next_polkit_agent(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            if command[0] in ("/usr/bin/swaybg", "/usr/bin/mako", "/usr/bin/mate-polkit"):
                raise OSError("executable failed after PATH lookup")
            return FakeProcess()

        # Polkit and Mako are owned only by a separately selected full login.
        env = {**self.nested, "RICEBOWL_DE_NESTED": "0",
               "RICEBOWL_DE_PANEL": "native"}
        with mock.patch("ricebowl.de.session.signal.signal"), mock.patch("sys.stderr"), \
             mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None):
            result = session.shell(environment=env, which=self.tools.get, spawn=spawn)
        self.assertEqual(result, 0)
        self.assertIn("/usr/bin/mako", attempts)
        self.assertIn("/usr/bin/lxpolkit", attempts)
        self.assertIn("/usr/bin/mate-polkit", attempts)
        self.assertIn("/usr/bin/riceplate-native", attempts)
        # The first Mako exec fails, and one bounded supervised retry may
        # occur after the native panel starts (never on the inherited bus).
        self.assertEqual(attempts.count("/usr/bin/mako"), 2)
        self.assertNotIn("/usr/bin/waybar", attempts)

    def test_initial_spawn_failure_recovers_once_without_restart_storm(self):
        for recovery_succeeds in (True, False):
            with self.subTest(recovery_succeeds=recovery_succeeds):
                attempts, background = [], []
                recovered = FakeProcess()

                def spawn(command, **_kwargs):
                    attempts.append(command)
                    if len(attempts) == 1 or not recovery_succeeds:
                        raise OSError("transient exec failure")
                    return recovered

                with mock.patch("sys.stderr"):
                    service = session._OptionalService(
                        "RicePop notifications", ["/usr/bin/mako", "--config", "safe"],
                        env=self.nested, spawn=spawn, background=background)
                    self.assertIsNone(service.process)
                    for _ in range(12):
                        service.check()
                self.assertEqual(len(attempts), 2)
                self.assertTrue(service.retried)
                self.assertIs(service.process, recovered if recovery_succeeds else None)
                self.assertEqual(background, [recovered] if recovery_succeeds else [])

    def test_full_login_recovers_initial_mako_and_opt_in_orca_exec_failures(self):
        attempts, children = [], []
        optional_names = {"/usr/bin/mako", "/usr/bin/orca"}

        def spawn(command, **_kwargs):
            binary = command[0]
            attempts.append(binary)
            if binary in optional_names and attempts.count(binary) == 1:
                raise OSError("temporary executable startup failure")
            process = FakeProcess()
            children.append(process)
            return process

        tools = {**self.tools, "orca": "/usr/bin/orca"}
        env = {**self.nested, "RICEBOWL_DE_NESTED": "0",
               "RICEBOWL_DE_SCREEN_READER": "1"}
        with (mock.patch("ricebowl.de.session.signal.signal"),
              mock.patch("sys.stderr"),
              mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None)):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), 0)
        self.assertEqual(attempts.count("/usr/bin/mako"), 2)
        self.assertEqual(attempts.count("/usr/bin/orca"), 2)
        self.assertEqual(attempts.count("/usr/bin/mate-polkit"), 1)
        self.assertTrue(all(child.terminated for child in children))

    def test_one_crash_retry_and_no_restart_storm(self):
        attempts = []
        background = []

        def spawn(command, **kwargs):
            attempts.append(command)
            return FakeProcess(exit_code=17)

        with mock.patch("sys.stderr"):
            service = session._OptionalService(
                "RicePop", ["/usr/bin/mako"], env=self.nested, spawn=spawn,
                background=background)
            for _ in range(10):
                service.check()
        self.assertEqual(attempts, [["/usr/bin/mako"], ["/usr/bin/mako"]])
        self.assertEqual(len(background), 2)
        self.assertTrue(service.retried)

    def test_polkit_crash_switches_to_next_provider_without_duplicate_agent(self):
        attempts = []
        background = []
        alive = FakeProcess()

        def spawn(command, **kwargs):
            attempts.append(tuple(command))
            return FakeProcess(exit_code=9) if command[0].endswith("lxpolkit") else alive

        service = session._OptionalService(
            "polkit authentication agent", ["/usr/bin/lxpolkit"],
            env=self.nested, spawn=spawn, background=background,
            fallbacks=(["/usr/bin/mate-polkit"],
                       ["/usr/bin/polkit-gnome-authentication-agent-1"]))
        with mock.patch("sys.stderr"):
            service.check()
            for _ in range(10):
                service.check()
        self.assertEqual(attempts, [("/usr/bin/lxpolkit",),
                                    ("/usr/bin/mate-polkit",)])
        self.assertIs(service.process, alive)
        self.assertEqual(service.command, ["/usr/bin/mate-polkit"])
        self.assertEqual(len(background), 2)
        self.assertTrue(service.retried)

    def test_polkit_all_alternatives_fail_without_repeated_start_storm(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            if command[0] == "/usr/bin/lxpolkit":
                return FakeProcess(exit_code=1)
            raise OSError("cannot acquire authorization bus name")

        service = session._OptionalService(
            "polkit authentication agent", ["/usr/bin/lxpolkit"],
            env=self.nested, spawn=spawn, background=[],
            fallbacks=(["/usr/bin/mate-polkit"],
                       ["/usr/bin/polkit-gnome-authentication-agent-1"]))
        with mock.patch("sys.stderr"):
            for _ in range(10):
                service.check()
        self.assertIsNone(service.process)
        self.assertEqual(attempts, ["/usr/bin/lxpolkit", "/usr/bin/mate-polkit",
                                    "/usr/bin/polkit-gnome-authentication-agent-1"])

    def test_full_session_dead_idle_guard_never_launches_desktop_clients(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            if command[0] == "/usr/bin/swayidle":
                return FakeProcess(exit_code=11)
            return FakeProcess()

        env = {**self.nested, "RICEBOWL_DE_NESTED": "0"}
        with self.assertRaisesRegex(session.SessionError,
                                    "idle/lock watcher exited at startup"):
            session.shell(environment=env, which=self.tools.get, spawn=spawn)
        self.assertEqual(attempts, ["/usr/bin/swayidle"])

    def test_full_login_polkit_failover_is_supervised_by_the_shell(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            if command[0] == "/usr/bin/mate-polkit":
                return FakeProcess(exit_code=7)
            return FakeProcess()

        env = {**self.nested, "RICEBOWL_DE_NESTED": "0"}
        with (mock.patch("ricebowl.de.session.signal.signal"),
              mock.patch("sys.stderr"),
              mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None)):
            self.assertEqual(session.shell(environment=env, which=self.tools.get,
                                           spawn=spawn), 0)
        self.assertEqual(attempts.count("/usr/bin/lxpolkit"), 1)
        self.assertEqual(attempts.count("/usr/bin/mate-polkit"), 1)
        self.assertEqual(attempts.count("/usr/bin/waybar"), 1)

    def test_successful_optional_exit_is_not_respawned(self):
        attempts = []
        def spawn(command, **kwargs):
            attempts.append(command)
            return FakeProcess(exit_code=0)
        service = session._OptionalService(
            "agent", ["/usr/bin/lxpolkit"], env=self.nested, spawn=spawn,
            background=[])
        service.check()
        service.check()
        self.assertEqual(len(attempts), 1)

    def test_optional_retry_spawn_failure_preserves_shell(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            if command[0] == "/usr/bin/mako":
                if attempts.count("/usr/bin/mako") > 1:
                    raise OSError("temporary failure")
                return FakeProcess(exit_code=1)
            return FakeProcess()

        choices = {"waybar": "/usr/bin/waybar", "mako": "/usr/bin/mako",
                   "swayidle": "/usr/bin/swayidle", "swaylock": "/usr/bin/swaylock"}
        with mock.patch("ricebowl.de.session.signal.signal"), mock.patch("sys.stderr"), \
             mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None):
            self.assertEqual(session.shell(environment={**self.nested,
                                           "RICEBOWL_DE_NESTED": "0"},
                                           which=choices.get, spawn=spawn), 0)
        self.assertEqual(attempts.count("/usr/bin/mako"), 2)
        self.assertEqual(attempts.count("/usr/bin/waybar"), 1)

    def test_nonlive_session_retries_crashed_notifications(self):
        attempts = []
        restarted = FakeProcess()

        def spawn(command, **kwargs):
            attempts.append(command[0])
            if command[0] == "/usr/bin/mako":
                return FakeProcess(exit_code=9) if attempts.count("/usr/bin/mako") == 1 else restarted
            return FakeProcess()

        choices = {"waybar": "/usr/bin/waybar", "mako": "/usr/bin/mako",
                   "swayidle": "/usr/bin/swayidle", "swaylock": "/usr/bin/swaylock"}
        with mock.patch("ricebowl.de.session.signal.signal"), mock.patch("sys.stderr"), \
             mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None):
            self.assertEqual(session.shell(environment={**self.nested,
                                           "RICEBOWL_DE_NESTED": "0"},
                                           which=choices.get, spawn=spawn), 0)
        self.assertEqual(attempts.count("/usr/bin/mako"), 2)
        self.assertTrue(restarted.terminated)

    def test_nested_preview_does_not_compete_for_optional_parent_bus_names(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            return FakeProcess()

        with mock.patch("ricebowl.de.session.signal.signal"):
            self.assertEqual(session.shell(environment=self.nested,
                                           which=self.tools.get, spawn=spawn), 0)
        self.assertNotIn("/usr/bin/mako", attempts)
        self.assertNotIn("/usr/bin/lxpolkit", attempts)
        self.assertNotIn("/usr/bin/mate-polkit", attempts)
        self.assertNotIn("/usr/bin/swayidle", attempts)
        self.assertIn("/usr/bin/waybar", attempts)

    def test_explicit_private_nested_bus_runs_own_mako_but_no_polkit(self):
        attempts = []
        def spawn(command, **kwargs):
            attempts.append(command[0])
            return FakeProcess()
        # Same marker the headless smoke sets only *inside* dbus-run-session.
        env = {**self.nested, "RICEBOWL_DE_PRIVATE_BUS": "1"}
        with mock.patch("ricebowl.de.session.signal.signal"):
            self.assertEqual(session.shell(environment=env, which=self.tools.get,
                                           spawn=spawn), 0)
        self.assertIn("/usr/bin/mako", attempts)
        self.assertIn("/usr/bin/waybar", attempts)
        self.assertNotIn("/usr/bin/lxpolkit", attempts)
        self.assertNotIn("/usr/bin/mate-polkit", attempts)
        self.assertNotIn("/usr/bin/swayidle", attempts)

    def test_lock_watcher_starts_before_optional_full_session_clients(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            return FakeProcess()

        env = {**self.nested, "RICEBOWL_DE_NESTED": "0"}
        choices = {"waybar": "/usr/bin/waybar", "mako": "/usr/bin/mako",
                   "swayidle": "/usr/bin/swayidle", "swaylock": "/usr/bin/swaylock"}
        with (mock.patch("ricebowl.de.session.signal.signal"),
              mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None),
              mock.patch("ricebowl.de.session._start_auto_monitor_trial", return_value=None)):
            self.assertEqual(session.shell(environment=env,
                                           which=choices.get, spawn=spawn), 0)
        self.assertEqual(attempts[0], "/usr/bin/swayidle")
        self.assertLess(attempts.index("/usr/bin/swayidle"),
                        attempts.index("/usr/bin/mako"))
        self.assertLess(attempts.index("/usr/bin/swayidle"),
                        attempts.index("/usr/bin/waybar"))

    def test_security_critical_idle_guard_failure_still_aborts_full_session(self):
        attempts = []

        def spawn(command, **kwargs):
            attempts.append(command[0])
            if command[0] == "/usr/bin/swayidle":
                raise OSError("swayidle cannot start")
            return FakeProcess()

        env = {**self.nested, "RICEBOWL_DE_NESTED": "0"}
        choices = {"waybar": "/usr/bin/waybar", "swayidle": "/usr/bin/swayidle",
                   "swaylock": "/usr/bin/swaylock"}
        with self.assertRaisesRegex(OSError, "swayidle cannot start"):
            session.shell(environment=env, which=choices.get, spawn=spawn)
        self.assertIn("/usr/bin/swayidle", attempts)
        self.assertNotIn("/usr/bin/waybar", attempts)


if __name__ == "__main__":
    unittest.main()
