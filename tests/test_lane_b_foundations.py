"""Lane B system foundations for the native Luna session (tmp config, no real ~/.config)."""
import os
import shutil
import signal
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ricebowl.de import (app_close, battery_watch, energy_policy, luna_hotkeys, recipes,
                        session, session_services, settings_backend)


class _Home(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "config"
        self.config.mkdir(mode=0o700)
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config)})
        patch.start()
        self.addCleanup(patch.stop)


class _Proc:
    returncode = 0

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


class EnergyPolicyTests(_Home):
    def test_defaults_and_save_roundtrip_are_private(self):
        policy, problem = energy_policy.load()
        self.assertIsNone(problem)
        self.assertEqual(policy["power_button"], "ask")
        saved = energy_policy.save({"screen_off_s": 120, "lid": "nothing"})
        self.assertEqual(energy_policy.load()[0], saved)
        mode = (self.config / "ricebowl" / "energy.json").stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_power_button_can_never_be_an_immediate_poweroff(self):
        for bad in ("poweroff", "shutdown", ""):
            with self.assertRaises(energy_policy.EnergyError):
                energy_policy.validate({"power_button": bad})
        for bad in (-1, 10, True, "5", 10**9):
            with self.assertRaises(energy_policy.EnergyError):
                energy_policy.validate({"screen_off_s": bad})

    def test_damaged_file_falls_back_with_reason(self):
        directory = self.config / "ricebowl"
        directory.mkdir(mode=0o700)
        (directory / "energy.json").write_text("{nope", encoding="utf-8")
        (directory / "energy.json").chmod(0o600)
        policy, problem = energy_policy.load()
        self.assertEqual(policy, energy_policy.DEFAULTS)
        self.assertIn("ignored", problem)

    def test_idle_arguments_and_honest_missing_wlopm(self):
        policy = dict(energy_policy.DEFAULTS, screen_off_s=60, suspend_idle_s=300)
        args, notices = energy_policy.idle_arguments(policy, wlopm="/usr/bin/wlopm",
                                                     suspend_command="S")
        self.assertEqual(args, ["timeout", "60", "/usr/bin/wlopm --off '*'",
                                "resume", "/usr/bin/wlopm --on '*'", "timeout", "300", "S"])
        self.assertEqual(notices, [])
        args, notices = energy_policy.idle_arguments(policy, wlopm=None, suspend_command="S")
        self.assertEqual(args, ["timeout", "300", "S"])
        self.assertIn("wlopm", notices[0])
        never = dict(policy, screen_off_s=0, suspend_idle_s=0)
        self.assertEqual(energy_policy.idle_arguments(never, wlopm="w", suspend_command="S"),
                         ([], []))

    def test_inhibitor_takes_power_key_always_lid_only_when_nothing(self):
        argv, _ = energy_policy.inhibitor_argv(energy_policy.DEFAULTS, systemd_inhibit="/x/si")
        self.assertIn("--what=handle-power-key", argv)
        argv, _ = energy_policy.inhibitor_argv(dict(energy_policy.DEFAULTS, lid="nothing"),
                                               systemd_inhibit="/x/si")
        self.assertIn("--what=handle-power-key:handle-lid-switch", argv)
        self.assertIsNone(energy_policy.inhibitor_argv(energy_policy.DEFAULTS,
                                                       systemd_inhibit=None)[0])

    def test_power_key_binding_follows_policy(self):
        for choice, expected in (("ask", "riceplate-native --desktop-command turn-off"),
                                 ("suspend", "ricebowl de power --action suspend"),
                                 ("nothing", None)):
            rc = luna_hotkeys.render("<labwc_config/>", True, power_button=choice)
            self.assertEqual(luna_hotkeys.commands(rc).get("XF86PowerOff"), expected)
            # Switching away removes every variant again.
            self.assertNotIn("XF86PowerOff",
                             luna_hotkeys.commands(luna_hotkeys.render(rc, False)))

    def test_session_idle_watcher_carries_policy(self):
        energy_policy.save({"screen_off_s": 60, "suspend_idle_s": 0})
        commands = []

        def spawn(command, **_):
            commands.append(command)
            return _Proc()
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "WAYLAND_DISPLAY": "wayland-0"}
        with mock.patch("ricebowl.de.session.signal.signal"), \
                mock.patch("ricebowl.de.session._wait_with_idle_guard", return_value=(0, False)):
            session.shell(environment=env, which=lambda name: f"/usr/bin/{name}", spawn=spawn)
        idle = next(c for c in commands if c[0] == "/usr/bin/swayidle")
        self.assertIn("/usr/bin/wlopm --off '*'", idle)
        self.assertNotIn("1800", idle)
        self.assertTrue(any(c[0] == "/usr/bin/systemd-inhibit"
                            and "--what=handle-power-key" in c for c in commands))
        self.assertTrue(any(c[-2:] == ["de", "battery-watch"] for c in commands))
        self.assertTrue(any(c[0] == "/usr/bin/nm-applet" for c in commands))


class BatteryWatchTests(unittest.TestCase):
    def test_one_notification_per_escalation_and_rearm(self):
        lines = ["(<'WarningLevel': <uint32 1>>)", "'WarningLevel': <uint32 3>",
                 "'WarningLevel': <uint32 3>", "'WarningLevel': <uint32 4>",
                 "'Percentage': <5.0>", "'WarningLevel': <uint32 1>", "'WarningLevel': <uint32 3>"]
        titles = [t for _u, t, _b in battery_watch.notifications(lines)]
        self.assertEqual(titles, ["Battery low", "Battery critically low", "Battery low"])

    def test_missing_tools_exit_honestly(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(battery_watch.run(which=lambda _n: None), 3)

    def test_run_notifies_from_event_stream(self):
        class Proc:
            stdout = iter(["'WarningLevel': <uint32 4>\n"])

            def terminate(self):
                pass
        sent = []
        with mock.patch("sys.stderr"):
            battery_watch.run(which=lambda n: f"/usr/bin/{n}", popen=lambda *a, **k: Proc(),
                              notify=sent.append)
        self.assertEqual(len(sent), 1)
        self.assertIn("--urgency=critical", sent[0])


class SessionServicesTests(unittest.TestCase):
    def test_only_installed_tools_start_and_missing_are_named(self):
        services, notices = session_services.plan(
            lambda n: f"/usr/bin/{n}" if n == "nm-applet" else None, bluetooth=True,
            is_exec=lambda _p: False)
        self.assertEqual(services, [("network applet", ["/usr/bin/nm-applet", "--indicator"])])
        text = " ".join(notices)
        self.assertIn("polkit", text)
        self.assertIn("blueman", text)
        self.assertNotIn("update", text)  # an absent update notifier is not a problem

    def test_no_bluetooth_hardware_no_bluetooth_notice(self):
        _s, notices = session_services.plan(
            lambda n: f"/usr/bin/{n}" if n == "lxpolkit" else None,
            bluetooth=False, is_exec=lambda _p: False)
        self.assertFalse(any("Bluetooth" in n for n in notices))
        self.assertTrue(any("network" in n for n in notices))

    def test_polkit_found_in_distribution_libexec(self):
        path = "/usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1"
        self.assertEqual(session_services.polkit_agents(lambda _n: None,
                                                        is_exec=lambda p: p == path), [path])

    def test_everything_installed_has_no_notice(self):
        services, notices = session_services.plan(lambda n: f"/usr/bin/{n}", bluetooth=True)
        self.assertEqual(notices, [])
        self.assertEqual([s[0] for s in services],
                         ["game controller and touchpad gestures", "network applet", "Bluetooth applet", "update notifier"])

    def test_native_luna_skips_heavy_legacy_applets(self):
        services, notices = session_services.plan(
            lambda n: f"/usr/bin/{n}", bluetooth=True, native_luna=True)
        self.assertEqual(notices, [])
        self.assertEqual([s[0] for s in services], ["game controller and touchpad gestures"])


class SafeLogOffTests(unittest.TestCase):
    def test_closers_ask_wait_and_never_kill_silently(self):
        killed = []
        now = [0.0]
        left = app_close.terminate_apps(
            listing=lambda: [(11, "gedit"), (12, "gedit"), (13, "foot")],
            kill=lambda p, s: killed.append((p, s)),
            sleep=lambda d: now.__setitem__(0, now[0] + d),
            clock=lambda: now[0], wait=1.0)
        self.assertEqual(left, ["foot", "gedit"])
        self.assertEqual({s for _p, s in killed}, {signal.SIGTERM})  # never SIGKILL
        self.assertEqual(len(killed), 3)

    def test_apps_that_quit_are_not_reported(self):
        state = [[(5, "gedit")]]

        def listing():
            result = state[0]
            state[0] = []
            return result
        self.assertEqual(app_close.terminate_apps(listing=listing, kill=lambda *_: None,
                                              sleep=lambda _d: None, wait=5), [])

    def test_open_apps_scans_only_own_display_and_skips_infrastructure(self):
        proc = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, proc)

        def make(pid, name, env):
            d = proc / str(pid)
            d.mkdir()
            (d / "comm").write_text(name + "\n")
            (d / "environ").write_bytes(b"\0".join(item.encode() for item in env) + b"\0")
        mine = ["WAYLAND_DISPLAY=wayland-0", "XDG_RUNTIME_DIR=/run/user/x"]
        make(101, "gedit", mine)
        make(102, "waybar", mine)
        make(103, "gvfsd-fuse", mine)
        make(104, "other", ["WAYLAND_DISPLAY=wayland-1", "XDG_RUNTIME_DIR=/run/user/x"])
        make(105, "elsewhere", ["WAYLAND_DISPLAY=wayland-0", "XDG_RUNTIME_DIR=/run/user/y"])
        make(106, "self", mine)
        with mock.patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0",
                                          "XDG_RUNTIME_DIR": "/run/user/x"}):
            apps = app_close.open_apps(str(proc), uid=os.getuid(), own=frozenset({106}))
        self.assertEqual(apps, [(101, "gedit")])

    def test_log_off_refuses_with_names_unless_forced(self):
        env = {"LABWC_PID": "4242", "RICEBOWL_DE_NESTED": "0"}
        with mock.patch.dict(os.environ, env):
            with self.assertRaises(settings_backend.AppsOpen) as caught:
                settings_backend.log_off(which=lambda _n: "/bin/true",
                                         play=lambda *a, **k: None,
                                         close_apps=lambda: ["Text Editor"])
            self.assertIn("Waiting for: Text Editor", str(caught.exception))
            self.assertIn("unsaved", str(caught.exception))
            with mock.patch("subprocess.run") as run:
                run.return_value.returncode = 0
                settings_backend.log_off(which=lambda _n: "/bin/true",
                                         play=lambda *a, **k: None,
                                         close_apps=lambda: ["Text Editor"], force=True)
                self.assertEqual(run.call_args.args[0], ["/bin/true", "--exit"])

    def test_suspend_never_closes_apps(self):
        def boom():
            raise AssertionError("apps must stay open for suspend")
        with mock.patch.object(settings_backend, "_can", return_value="yes"), \
                mock.patch.object(settings_backend, "_logind_call"), \
                mock.patch("shutil.which", return_value="/bin/true"), \
                mock.patch("subprocess.run") as run:
            run.return_value.returncode = 0
            settings_backend.power_action("suspend", close_apps=boom)

    def test_poweroff_and_reboot_ask_apps_first(self):
        with mock.patch.object(settings_backend, "_can", return_value="yes"), \
                mock.patch.object(settings_backend, "_logind_call") as call, \
                mock.patch("shutil.which", return_value="/bin/true"):
            with self.assertRaises(settings_backend.AppsOpen):
                settings_backend.power_action("poweroff", close_apps=lambda: ["foot"])
            call.assert_not_called()
            settings_backend.power_action("reboot", close_apps=lambda: [])
            call.assert_called_once()


class FirstLoginTests(_Home):
    def test_luna_default_only_for_full_native_login(self):
        self.assertTrue(session.default_luna_applies("native", False))
        self.assertFalse(session.default_luna_applies("native", True))
        self.assertFalse(session.default_luna_applies("waybar", False))

    def _start(self):
        runtime = self.root / "runtime"
        runtime.mkdir(mode=0o700, exist_ok=True)
        env = {"XDG_RUNTIME_DIR": str(runtime)}

        class Done(Exception):
            pass

        def capture(_program, arguments, environment):
            raise Done(arguments)
        real = os.geteuid
        calls = []

        def euid():  # only start()'s root refusal sees a non-root uid (CI may run as root)
            calls.append(1)
            return real() or 1000 if len(calls) == 1 else real()
        with mock.patch("os.geteuid", side_effect=euid), \
                mock.patch("ricebowl.de.session._check_runtime_dir"), \
                self.assertRaises(Done) as caught:
            session.start(panel="native", environment=env, execute=capture,
                          which=lambda n: f"/usr/bin/{n}")
        return caught.exception.args[0]

    def test_no_selection_starts_luna_and_saved_classic_is_kept(self):
        self.assertIn("xp-luna-columns", self._start())
        recipes.change_selection("chrome")
        recipes.change_selection("classic")
        self.assertNotIn("xp-luna-columns", self._start())


if __name__ == "__main__":
    unittest.main()
