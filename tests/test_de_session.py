"""Session safety: login, nested mode, sandboxed config and supervised clients."""

import os
import io
import json
import shlex
import signal
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

from ricebowl.de import session
from ricebowl.de import live_recovery, recipes, staging


class _ExecCalled(Exception):
    def __init__(self, program, argv, env):
        self.program = program
        self.argv = argv
        self.env = env


def _record_exec(program, argv, env):
    raise _ExecCalled(program, argv, env)


class _FakeProcess:
    def __init__(self):
        self.terminated = False
        self.killed = False

    def poll(self):
        return 0 if self.terminated else None

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True
        self.terminated = True

    def wait(self, timeout=None):
        return 0


class NestedXwaylandDisplayTests(unittest.TestCase):
    def test_scan_finds_abstract_socket_and_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp) / "unix"
            table.write_text("0: 1 2 3 4 5 6 @/tmp/.X11-unix/X0\n")
            (Path(tmp) / ".X1-lock").write_text("1")
            self.assertEqual(session.x11_displays_in_use(str(table), tmp), {0, 1})

    def test_busy_display_zero_warns_with_free_number(self):
        err = io.StringIO()
        with mock.patch("sys.stderr", err):
            session.check_nested_xwayland_display({0, 1})
        self.assertIn(":2", err.getvalue())
        self.assertIn("X0", err.getvalue())

    def test_no_free_display_fails_clearly(self):
        with self.assertRaisesRegex(session.SessionError, "No free X display"):
            session.check_nested_xwayland_display(set(range(33)))


class WaylandSessionTests(unittest.TestCase):
    def setUp(self):
        self.runtime = tempfile.TemporaryDirectory()
        os.chmod(self.runtime.name, 0o700)
        self.addCleanup(self.runtime.cleanup)
        # Never start the host's real XDG autostart entries from a unit test.
        patcher = mock.patch("ricebowl.de.autostart.plan", return_value=([], []))
        patcher.start()
        self.addCleanup(patcher.stop)
        # Nor the update check, which is due or not depending on the day.
        patcher = mock.patch("ricebowl.de.ricecooker.check_due", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Nor let the host's installed polkit agents (libexec fallback) leak in.
        patcher = mock.patch("ricebowl.de.session_services.POLKIT_DIRS", ())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.env = {"XDG_RUNTIME_DIR": self.runtime.name, "DBUS_SESSION_BUS_ADDRESS": "unix:path=test"}
        self.tools = {name: f"/usr/bin/{name}" for name in
                      (*session.REQUIRED_TOOLS, "dbus-run-session", "swayidle")}

    def which(self, command):
        return self.tools.get(command)

    def test_luna_window_chrome_is_private_and_other_rices_unmodified(self):
        luna = recipes.parse((Path(__file__).resolve().parents[1] /
                              "examples/wayland/xp-luna-columns.json").read_bytes())
        directory = session._custom_labwc_config(luna, self.runtime.name)
        self.addCleanup(session._cleanup_labwc_config,
                        {"RICEBOWL_DE_SESSION_CONFIG": str(directory),
                         "XDG_RUNTIME_DIR": self.runtime.name})
        override = directory / "themerc-override"
        self.assertEqual(override.stat().st_uid, os.geteuid())
        self.assertEqual(override.stat().st_mode & 0o777, 0o600)
        text = override.read_text(encoding="utf-8")
        from ricebowl.de import window_chrome
        self.assertEqual(text, window_chrome.luna_themerc())
        self.assertNotIn("Gradient", text)
        self.assertIn("window.active.title.bg.color: #2259d6", text)
        self.assertIn("titlebar.height: 28", text)
        self.assertTrue((directory / ".ricebowl-managed").is_file())
        # The named theme is private to this session directory.
        theme = directory / "share/themes/RiceBowl-Luna/openbox-3"
        self.assertTrue(window_chrome.private_theme_installed(directory))
        self.assertEqual((theme / "close-active.png").stat().st_mode & 0o777, 0o600)
        self.assertEqual((directory / "share").stat().st_mode & 0o777, 0o700)
        rc = ET.parse(directory / "rc.xml").getroot()
        self.assertEqual(rc.findtext("theme/name"), "RiceBowl-Luna")
        self.assertEqual(rc.findtext("theme/cornerRadius"), "7")
        classic = session._custom_labwc_config(None, self.runtime.name)
        self.addCleanup(session._cleanup_labwc_config,
                        {"RICEBOWL_DE_SESSION_CONFIG": str(classic),
                         "XDG_RUNTIME_DIR": self.runtime.name})
        self.assertFalse((classic / "themerc-override").exists())
        self.assertFalse((classic / "share/themes").exists())
        self.assertEqual((classic / "rc.xml").read_bytes(),
                         (session.resources() / "labwc/rc.xml").read_bytes())

    def test_nested_luna_background_context_never_advertises_file_writes(self):
        luna = recipes.parse((Path(__file__).resolve().parents[1] /
                              "examples/wayland/xp-luna-columns.json").read_bytes())
        commands = {}
        for nested in (True, False):
            config = session._custom_labwc_config(
                luna, self.runtime.name, nested=nested)
            self.addCleanup(session._cleanup_labwc_config,
                            {"RICEBOWL_DE_SESSION_CONFIG": str(config),
                             "XDG_RUNTIME_DIR": self.runtime.name})
            root = ET.parse(config / "menu.xml").getroot()
            commands[nested] = [element.get("command") for element
                                in root.iter("action") if element.get("command")]
        for operation in ("arrange", "refresh", "properties"):
            self.assertIn(f"riceplate-native --desktop-command {operation}",
                          commands[True])
        self.assertNotIn("riceplate-native --desktop-command new-folder",
                         commands[True])
        self.assertIn("riceplate-native --desktop-command new-folder",
                      commands[False])

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=1000)
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_nested_exec_uses_isolated_config_and_preserves_parent_bus(self, _runtime, _uid):
        env = {**self.env, "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "XFCE"}
        with self.assertRaises(_ExecCalled) as caught:
            session.start(nested=True, environment=env, which=self.which, execute=_record_exec)
        call = caught.exception
        self.assertEqual(call.program, "/usr/bin/labwc")
        self.assertIn("--config-dir", call.argv)
        active_config = Path(call.argv[call.argv.index("--config-dir") + 1])
        self.assertEqual(active_config.parent, Path(self.runtime.name))
        self.assertTrue((active_config / ".ricebowl-managed").is_file())
        self.assertEqual(call.env["RICEBOWL_DE_LIVE"], "1")
        self.assertEqual(call.env["LABWC_UPDATE_ACTIVATION_ENV"], "0")
        self.assertEqual(call.env["XDG_CURRENT_DESKTOP"], session.DESKTOP_NAME)
        self.assertEqual(env["XDG_CURRENT_DESKTOP"], "XFCE")
        self.assertIn("de shell", call.argv[-1])
        wrapper = shlex.split(call.argv[-1])
        self.assertEqual(wrapper[:2], ["sh", "-c"])
        self.assertIn("labwc --exit", wrapper[2])

    def test_existing_desktop_requires_nested_or_login_wrapper(self):
        with self.assertRaisesRegex(session.SessionError, "already active"):
            session.start(environment={**self.env, "DISPLAY": ":0"}, which=self.which,
                          execute=_record_exec)

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=1000)
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_login_manager_does_not_inherit_greeter_display(self, _runtime, _uid):
        env = {**self.env, "RICEBOWL_DM_SESSION": "1", "DISPLAY": ":10",
               "WAYLAND_DISPLAY": "wayland-greeter", "LABWC_UPDATE_ACTIVATION_ENV": "0"}
        with self.assertRaises(_ExecCalled) as caught:
            session.start(environment=env, which=self.which, execute=_record_exec)
        self.assertNotIn("DISPLAY", caught.exception.env)
        self.assertNotIn("WAYLAND_DISPLAY", caught.exception.env)
        self.assertNotIn("LABWC_UPDATE_ACTIVATION_ENV", caught.exception.env)

    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_start_works_with_mint_22_labwc_071_options(self, _runtime):
        with self.assertRaises(_ExecCalled) as caught:
            session.start(environment=self.env, which=self.which, execute=_record_exec)
        self.assertIn("--startup", caught.exception.argv)
        self.assertNotIn("--session", caught.exception.argv)

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=1000)
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_unsafe_interrupted_switch_uses_classic_for_next_login(self, _runtime, _uid):
        warnings = io.StringIO()
        with mock.patch("ricebowl.de.live_recovery.reconcile", return_value={
                "status": "unsafe", "use_saved_selection": False}), \
                mock.patch("sys.stderr", warnings):
            with self.assertRaises(_ExecCalled) as caught:
                session.start(environment=self.env, which=self.which, execute=_record_exec)
        self.assertIn(".live-switch.pending", warnings.getvalue())  # operator hint
        self.assertEqual(caught.exception.env["RICEBOWL_DE_RECIPE"], "classic")
        self.assertEqual(caught.exception.program, "/usr/bin/labwc")

    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_full_login_recovers_just_the_interrupted_next_login_selection(self, _runtime):
        config = Path(self.runtime.name) / "config"
        config.mkdir(mode=0o700)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}):
            digest = staging._hash("chrome")
            live_recovery.begin("chrome", digest, None)
            recipes.change_selection("chrome", expected_active="classic",
                                     expected_semantic_sha256=digest)
            with mock.patch.object(live_recovery, "_owner_running", return_value=False):
                with self.assertRaises(_ExecCalled) as caught:
                    session.start(environment=self.env, which=self.which, execute=_record_exec)
            self.assertEqual(caught.exception.env.get("RICEBOWL_DE_RECIPE"), None)
            self.assertIsNone(recipes._selection_snapshot())
            self.assertIsNone(live_recovery.read())

    def test_corrupt_selection_and_ricespice_preferences_keep_owner_data_untouched(self):
        config = Path(self.runtime.name) / "config"
        private = config / "ricebowl"
        selections = private / "recipes"
        selections.mkdir(parents=True, mode=0o700)
        config.chmod(0o700)
        private.chmod(0o700)
        selection = selections / ".active-recipe"
        preferences = private / "ricespice.json"
        selection.write_bytes(b"{broken-selection\n")
        preferences.write_bytes(b"{broken-preferences\n")
        selection.chmod(0o600)
        preferences.chmod(0o600)
        original = (selection.read_bytes(), preferences.read_bytes())
        def native_which(name):
            return "/usr/bin/riceplate-native" if name == "riceplate-native" else self.which(name)

        warnings = io.StringIO()

        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}), \
             mock.patch("sys.stderr", warnings), \
             self.assertRaises(_ExecCalled) as caught:
            session.start(panel="native", environment=self.env, which=native_which,
                          execute=_record_exec)

        self.assertEqual(caught.exception.program, "/usr/bin/labwc")
        # One of the finished rices, never the plain fallback panel.
        self.assertEqual(caught.exception.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")
        self.assertNotIn("RICEBOWL_DE_SCREEN_READER", caught.exception.env)
        self.assertIn("ignoring invalid saved recipe selection", warnings.getvalue())
        self.assertIn("ignoring unsafe RiceSpice preferences", warnings.getvalue())
        # The content is kept, but no longer in the way of the next choice.
        damaged = selection.with_name(".active-recipe.damaged")
        self.assertEqual((damaged.read_bytes(), preferences.read_bytes()), original)
        self.assertFalse(selection.exists())
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}):
            recipes.change_selection("phantom")
            self.assertEqual(recipes.selected_recipe(), "phantom")

    def test_missing_tool_fails_before_starting_compositor(self):
        with self.assertRaisesRegex(session.SessionError, "Missing Wayland preview dependencies: waybar"):
            session.start(environment=self.env, which=lambda name: None if name == "waybar"
                          else self.which(name), execute=_record_exec)

    def test_missing_terminal_and_launcher_do_not_block_the_session(self):
        # They come from the helper table and are reported unavailable instead.
        with self.assertRaises(_ExecCalled):
            session.start(environment=self.env, which=lambda name: None
                          if name in ("foot", "fuzzel") else self.which(name),
                          execute=_record_exec)

    def test_full_login_requires_idle_lock_but_nested_preview_does_not(self):
        missing_idle = lambda name: None if name == "swayidle" else self.which(name)
        with self.assertRaisesRegex(session.SessionError, "swayidle"):
            session.start(environment=self.env, which=missing_idle,
                          execute=_record_exec)
        with self.assertRaises(_ExecCalled) as caught:
            session.start(nested=True, environment=self.env,
                          which=missing_idle, execute=_record_exec)
        self.assertEqual(caught.exception.program, "/usr/bin/labwc")

    def test_missing_bus_reexecs_at_most_once(self):
        env = {"XDG_RUNTIME_DIR": self.runtime.name}
        with self.assertRaises(_ExecCalled) as caught:
            session.start(environment=env, which=self.which, execute=_record_exec)
        self.assertEqual(caught.exception.program, "/usr/bin/dbus-run-session")
        self.assertEqual(caught.exception.argv[1], "--")
        self.assertEqual(caught.exception.env["RICEBOWL_DE_BUS_REEXEC"], "1")
        with self.assertRaisesRegex(session.SessionError, "unbounded restart"):
            session.start(environment={**env, "RICEBOWL_DE_BUS_REEXEC": "1"},
                          which=self.which, execute=_record_exec)

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=1000)
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_selected_recipe_survives_one_time_dbus_reexec(self, _runtime, _uid):
        with self.assertRaises(_ExecCalled) as caught:
            session.start(nested=True, recipe="chrome",
                          environment={"XDG_RUNTIME_DIR": self.runtime.name},
                          which=self.which, execute=_record_exec)
        self.assertEqual(caught.exception.program, "/usr/bin/dbus-run-session")
        self.assertEqual(caught.exception.argv[-2:], ["--recipe", "chrome"])

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=os.getuid())
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_named_luna_recipe_can_start_native_nested_with_isolated_config(
            self, _runtime, _uid):
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        env = {**self.env, "DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "XFCE"}
        with self.assertRaises(_ExecCalled) as caught:
            session.start(nested=True, panel="native", recipe="xp-luna-columns",
                          environment=env, which=tools.get, execute=_record_exec)
        call = caught.exception
        self.assertEqual(call.program, "/usr/bin/labwc")
        self.assertEqual(call.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")
        self.assertEqual(call.env["RICEBOWL_DE_PANEL"], "native")
        self.assertEqual(call.env["LABWC_UPDATE_ACTIVATION_ENV"], "0")
        self.assertEqual(env["XDG_CURRENT_DESKTOP"], "XFCE")
        directory = Path(call.argv[call.argv.index("--config-dir") + 1])
        self.addCleanup(session._cleanup_labwc_config,
                        {"RICEBOWL_DE_SESSION_CONFIG": str(directory),
                         "XDG_RUNTIME_DIR": self.runtime.name})
        self.assertTrue((directory / ".ricebowl-managed").is_file())
        self.assertTrue((directory / "themerc-override").is_file())
        self.assertEqual(call.env["XDG_DATA_DIRS"].split(":")[0], str(directory / "share"))
        self.assertTrue((directory / "share/themes/RiceBowl-Luna/openbox-3/themerc").is_file())

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=os.getuid())
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_imported_recipe_id_is_resolved_for_native_and_dbus_reexec(self, _runtime, _uid):
        from ricebowl.de import recipes
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config"
            config.mkdir(mode=0o700)
            source = Path(folder) / "portable.json"
            data = json.loads(recipes.BUILTINS["chrome"].read_text())
            data["id"] = "portable-rice"
            source.write_text(json.dumps(data), encoding="utf-8")
            source.chmod(0o600)
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}):
                _, installed = recipes.import_recipe(source)
                tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
                with self.assertRaises(_ExecCalled) as caught:
                    session.start(nested=True, panel="native", recipe="portable-rice",
                                  environment={"XDG_RUNTIME_DIR": self.runtime.name},
                                  which=tools.get, execute=_record_exec)
            call = caught.exception
            self.assertEqual(call.program, "/usr/bin/dbus-run-session")
            self.assertEqual(call.argv[-4:], ["--recipe", str(installed), "--panel", "native"])
            self.assertEqual(call.env["RICEBOWL_DE_RECIPE"], str(installed))

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=1000)
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_native_panel_requires_installed_binary_and_survives_dbus_reexec(self, _runtime, _uid):
        with self.assertRaisesRegex(session.SessionError, "not installed"):
            session.start(nested=True, panel="native", environment=self.env,
                          which=self.which, execute=_record_exec)
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with self.assertRaises(_ExecCalled) as caught:
            session.start(nested=True, panel="native", recipe="chrome",
                          environment={"XDG_RUNTIME_DIR": self.runtime.name},
                          which=tools.get, execute=_record_exec)
        self.assertEqual(caught.exception.argv[-4:], ["--recipe", "chrome", "--panel", "native"])
        self.assertEqual(caught.exception.env["RICEBOWL_DE_PANEL"], "native")

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=1000)
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_native_panel_opt_in_not_inherited_from_parent(self, _runtime, _uid):
        with self.assertRaises(_ExecCalled) as caught:
            session.start(nested=True, environment={**self.env, "RICEBOWL_DE_PANEL": "native"},
                          which=self.which, execute=_record_exec)
        self.assertEqual(caught.exception.env["RICEBOWL_DE_PANEL"], "waybar")

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=os.getuid())
    @mock.patch("ricebowl.de.session._check_runtime_dir")
    def test_bad_recipe_fails_before_labwc_exec(self, _runtime, _uid):
        # Bare imported IDs are now valid tokens, but an unknown ID must be
        # rejected before the compositor is launched.
        with self.assertRaisesRegex(ValueError, "safely"):
            session.start(nested=True, recipe="unknown-nonabsolute-recipe",
                          environment=self.env, which=self.which, execute=_record_exec)

    def test_wrong_runtime_directory_is_rejected(self):
        os.chmod(self.runtime.name, 0o755)
        with self.assertRaisesRegex(session.SessionError, "owner-only"):
            session.start(environment=self.env, which=self.which, execute=_record_exec)

    def test_symlinked_runtime_is_rejected_by_preflight(self):
        actual = Path(self.runtime.name)
        alias = actual.parent / (actual.name + "-ricebowl-alias")
        alias.symlink_to(actual, target_is_directory=True)
        self.addCleanup(alias.unlink)
        # Directly exercise the preflight; unlike start(), this is also safe
        # to run under root-owned disposable build/test containers.
        with self.assertRaisesRegex(session.SessionError, "owner-only"):
            session._check_runtime_dir({**self.env, "XDG_RUNTIME_DIR": str(alias)})

    @mock.patch("ricebowl.de.session.os.geteuid", return_value=0)
    def test_no_root_session(self, _uid):
        with self.assertRaisesRegex(session.SessionError, "unprivileged"):
            session.start(environment=self.env, which=self.which, execute=_record_exec)

    def test_shell_rejects_calls_outside_its_labwc_session(self):
        with self.assertRaisesRegex(session.SessionError, "only run inside"):
            session.shell(environment={"WAYLAND_DISPLAY": "wayland-0"}, which=self.which)

    def test_suspend_gap_detects_kernel_wake_not_normal_idle(self):
        # A clock step on BOOTTIME alone is a real sleep interval, not an
        # NTP/wallclock correction or ordinary scheduling latency.
        samples = iter([(10.0, 100.0), (11.0, 101.2), (12.0, 102.2),
                        (13.0, 107.2), (14.0, 108.2)])
        detector = session._ResumeGap(reader=lambda: next(samples))
        self.assertEqual([detector.resumed() for _ in range(5)],
                         [False, False, False, True, False])

    def test_suspend_gap_disables_cleanly_if_clock_is_unavailable(self):
        def failed_clock():
            raise OSError("CLOCK_BOOTTIME not supported")
        self.assertFalse(session._ResumeGap(reader=failed_clock).resumed())
        with mock.patch.object(session.time, "CLOCK_BOOTTIME", create=True):
            detector = session._ResumeGap(reader=lambda: (1.0, 1.0))
            self.assertFalse(detector.resumed())

    def test_idle_guard_failure_ends_nonlive_supervision(self):
        class RunningPanel(_FakeProcess):
            def wait(self, timeout=None):
                if self.terminated:
                    return -15
                raise session.subprocess.TimeoutExpired("waybar", timeout)
        class LostIdle(_FakeProcess):
            def __init__(self):
                super().__init__()
                self.calls = 0
            def poll(self):
                self.calls += 1
                return 7 if self.calls > 1 else None
        panel = RunningPanel()
        self.assertEqual(session._wait_with_idle_guard(panel, LostIdle()), (1, True))
        self.assertTrue(panel.terminated)

    def test_nonlive_shell_does_not_block_when_idle_watcher_dies(self):
        commands = []
        class RunningPanel(_FakeProcess):
            def wait(self, timeout=None):
                if self.terminated:
                    return -15
                raise session.subprocess.TimeoutExpired("waybar", timeout)
        class CrashedIdle(_FakeProcess):
            calls = 0
            def poll(self):
                self.calls += 1
                return 4 if self.calls >= 2 else None
        panel = RunningPanel()
        def spawn(command, **_kwargs):
            commands.append(command)
            return CrashedIdle() if command[0] == "/usr/bin/swayidle" else panel
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "RICEBOWL_DE_LIVE": "0", "WAYLAND_DISPLAY": "wayland-0"}
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch("sys.stderr"):
            self.assertEqual(session.shell(environment=env, which=self.which,
                                           spawn=spawn), 1)
        self.assertTrue(panel.terminated)
        self.assertEqual([cmd[0] for cmd in commands],
                         ["/usr/bin/swayidle", "/usr/bin/waybar"])

    def test_supervisor_cleanup_is_bounded_even_if_killed_child_never_reaps(self):
        class StuckChild:
            def __init__(self):
                self.signals = []
                self.timeouts = []
            def poll(self):
                return None
            def terminate(self):
                self.signals.append("TERM")
            def kill(self):
                self.signals.append("KILL")
            def wait(self, timeout=None):
                self.timeouts.append(timeout)
                raise session.subprocess.TimeoutExpired("owned-child", timeout)

        stuck = StuckChild()
        with mock.patch("sys.stderr") as log:
            session._stop_process(stuck)
        self.assertEqual(stuck.signals, ["TERM", "KILL"])
        self.assertEqual(stuck.timeouts, [3, 2])
        self.assertTrue(log.write.called)
        # Teardown must continue to later independent children after failure.
        sibling = _FakeProcess()
        session._stop_process(sibling)
        self.assertTrue(sibling.terminated)

    def test_supervisor_cleanup_tolerates_exit_races_during_term_and_kill(self):
        class ExitDuringTerm:
            def poll(self):
                return None
            def terminate(self):
                raise ProcessLookupError("gone")
            def wait(self, timeout=None):
                self.fail("must not wait for nonexisting child")
        class ExitDuringKill:
            def __init__(self):
                self.timeouts = []
            def poll(self):
                return None
            def terminate(self):
                pass
            def wait(self, timeout=None):
                self.timeouts.append(timeout)
                raise session.subprocess.TimeoutExpired("owned-child", timeout)
            def kill(self):
                raise ProcessLookupError("child already reaped")
        session._stop_process(ExitDuringTerm())
        child = ExitDuringKill()
        session._stop_process(child)
        self.assertEqual(child.timeouts, [3])

    def test_no_idle_guard_keeps_nested_immediate_wait(self):
        proc = _FakeProcess()
        self.assertEqual(session._wait_with_idle_guard(proc, None), (0, False))

    def test_wayland_output_event_debounce_is_event_driven_and_bounded(self):
        reading, writing = os.pipe()
        self.addCleanup(lambda: os.close(writing))
        with os.fdopen(reading, "rb", buffering=0) as stream:
            observer = session._OutputEvents(stream)
            self.assertFalse(observer.ready(10.0))  # No event, no inventory poll.
            os.write(writing, b"unrecognized\n")
            self.assertFalse(observer.ready(10.1))
            os.write(writing, b"changed\nchanged\n")
            self.assertFalse(observer.ready(10.2))
            self.assertFalse(observer.ready(10.7))
            os.write(writing, b"chan")
            self.assertFalse(observer.ready(10.71))
            os.write(writing, b"ged\n")
            self.assertFalse(observer.ready(10.75))  # Split event extends debounce.
            self.assertTrue(observer.ready(11.41))
            self.assertFalse(observer.ready(11.42))

    def test_nested_shell_preserves_parent_bus_and_uses_private_panel_config(self):
        commands = []
        processes = []

        def spawn(command, **_kwargs):
            commands.append(command)
            process = _FakeProcess()
            processes.append(process)
            return process

        choices = {**self.tools, "swaybg": "/usr/bin/swaybg", "mako": "/usr/bin/mako",
                   "lxpolkit": "/usr/bin/lxpolkit", "swayidle": "/usr/bin/swayidle",
                   "orca": "/usr/bin/orca"}
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_SCREEN_READER": "1",
               "RICEBOWL_DE_MAKO_CONFIG": "/tmp/untrusted-parent-config",
               "WAYLAND_DISPLAY": "wayland-0", "DBUS_SESSION_BUS_ADDRESS": "unix:path=parent"}
        with mock.patch("ricebowl.de.session.signal.signal"):
            result = session.shell(environment=env, which=choices.get, spawn=spawn)
        self.assertEqual(result, 0)
        self.assertTrue(any(cmd[0] == "/usr/bin/waybar" for cmd in commands))
        self.assertIn("--config", commands[-1])
        self.assertIn(str(session.resources() / "waybar/config.jsonc"), commands[-1])
        self.assertFalse(any(command[0] in ("/usr/bin/mako", "/usr/bin/lxpolkit",
                                            "/usr/bin/orca", "/usr/bin/swayidle")
                             for command in commands))
        self.assertTrue(all(proc.terminated for proc in processes[:-1]))

    def test_wallpaper_renderer_returns_freed_image_buffers(self):
        # swaybg otherwise keeps ~14 MiB of freed image heap after output changes.
        calls = []

        def spawn(command, **kwargs):
            calls.append((command, kwargs.get("env") or {}))
            return _FakeProcess()

        choices = {**self.tools, "swaybg": "/usr/bin/swaybg"}
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "WAYLAND_DISPLAY": "wayland-0", "DBUS_SESSION_BUS_ADDRESS": "unix:path=parent"}
        with mock.patch("ricebowl.de.session.signal.signal"):
            self.assertEqual(session.shell(environment=env, which=choices.get, spawn=spawn), 0)
        wallpaper = [kw for command, kw in calls if command[0] == "/usr/bin/swaybg"]
        self.assertEqual(len(wallpaper), 1)
        self.assertEqual(wallpaper[0].get("MALLOC_MMAP_THRESHOLD_"), "131072")
        self.assertEqual(wallpaper[0].get("WAYLAND_DISPLAY"), "wayland-0")
        others = [kw for command, kw in calls if command[0] != "/usr/bin/swaybg"]
        self.assertTrue(others)
        self.assertFalse(any("MALLOC_MMAP_THRESHOLD_" in kw for kw in others))

    def test_full_session_supervises_notifications_and_polkit_without_root(self):
        commands = []
        processes = []

        def spawn(command, **_kwargs):
            commands.append(command)
            proc = _FakeProcess()
            processes.append(proc)
            return proc

        choices = {**self.tools, "mako": "/usr/bin/mako",
                   "lxpolkit": "/usr/bin/lxpolkit", "swayidle": "/usr/bin/swayidle"}
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": self.runtime.name}
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None):
            self.assertEqual(session.shell(environment=env, which=choices.get,
                                           spawn=spawn), 0)
        self.assertEqual(commands[0][0], "/usr/bin/swayidle")
        self.assertIn(["/usr/bin/mako", "--config",
                       str(session.resources() / "mako.conf")], commands)
        self.assertIn(["/usr/bin/lxpolkit"], commands)
        self.assertEqual(commands[-1][0], "/usr/bin/waybar")
        self.assertTrue(all(process.terminated for process in processes))

    def test_meridian_login_owns_a_wayland_mode_accessibility_registry(self):
        registry = "/usr/libexec/at-spi2-registryd"
        for recipe, nested, expect in (("meridian", "0", True), (None, "0", False),
                                       ("meridian", "1", False)):
            calls = []

            def spawn(command, **kwargs):
                calls.append((command, kwargs.get("env") or {}))
                return _FakeProcess()

            choices = {**self.tools, "swayidle": "/usr/bin/swayidle"}
            env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": nested,
                   "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0",
                   "XDG_RUNTIME_DIR": self.runtime.name,
                   "DBUS_SESSION_BUS_ADDRESS": "unix:path=parent"}
            if recipe:
                env["RICEBOWL_DE_RECIPE"] = recipe
            with mock.patch("ricebowl.de.session.signal.signal"), \
                 mock.patch("ricebowl.de.session_services._is_exec",
                            side_effect=lambda path: path == registry), \
                 mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None):
                self.assertEqual(session.shell(environment=env, which=choices.get,
                                               spawn=spawn), 0)
            commands = [command for command, _env in calls]
            self.assertEqual([registry, "--use-gnome-session"] in commands, expect,
                             (recipe, nested))
            if expect:
                # Before any GTK client could activate an X11-mode registry,
                # and with this session's Wayland display.
                index = commands.index([registry, "--use-gnome-session"])
                self.assertEqual(commands[index - 1][0], "/usr/bin/swayidle")
                self.assertEqual(calls[index][1].get("WAYLAND_DISPLAY"), "wayland-0")

    def test_accessibility_registry_needs_wayland_and_an_installed_daemon(self):
        from ricebowl.de import session_services
        found = session_services.wayland_accessibility_registry(
            {"WAYLAND_DISPLAY": "wayland-0"},
            is_exec=lambda path: path == "/usr/libexec/at-spi2-registryd")
        self.assertEqual(found, ["/usr/libexec/at-spi2-registryd", "--use-gnome-session"])
        self.assertIsNone(session_services.wayland_accessibility_registry(
            {"DISPLAY": ":0"}, is_exec=lambda _path: True))
        self.assertIsNone(session_services.wayland_accessibility_registry(
            {"WAYLAND_DISPLAY": "wayland-0"}, is_exec=lambda _path: False))

    def test_accessibility_registry_wait_is_bounded_and_best_effort(self):
        replies = []

        def run(command, **_kwargs):
            replies.append(command)
            if "GetAddress" in command:
                return subprocess.CompletedProcess(
                    command, 0, 's "unix:path=/run/user/1000/at-spi/bus_0,guid=ab"\n', "")
            owned = len(replies) >= 3
            return subprocess.CompletedProcess(command, 0, "b true\n" if owned else "b false\n", "")

        which = {"busctl": "/usr/bin/busctl"}.get
        with mock.patch("ricebowl.de.session.time.sleep"):
            self.assertTrue(session._await_accessibility_registry({}, which, run=run))
            self.assertIn("--address=unix:path=/run/user/1000/at-spi/bus_0,guid=ab", replies[1])
            replies.clear()
            never = lambda command, **_kw: subprocess.CompletedProcess(
                command, 0, 's "unix:path=/x"\n' if "GetAddress" in command else "b false\n", "")
            self.assertFalse(session._await_accessibility_registry({}, which, run=never, ticks=3))
        self.assertFalse(session._await_accessibility_registry({}, {}.get))
        failing = lambda command, **_kw: subprocess.CompletedProcess(command, 1, "", "no bus")
        self.assertFalse(session._await_accessibility_registry({}, which, run=failing))

    def test_full_session_starts_the_input_method_daemon_only_when_planned(self):
        from ricebowl.de import input_method
        for marker, expect in (({input_method.MARKER: "ibus",
                                 input_method.MARKER_START: "1"}, True),
                               ({input_method.MARKER: "ibus"}, False), ({}, False)):
            commands = []

            def spawn(command, **_kwargs):
                commands.append(command)
                return _FakeProcess()

            choices = {**self.tools, "ibus-daemon": "/usr/bin/ibus-daemon",
                       "swayidle": "/usr/bin/swayidle"}
            env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
                   "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": self.runtime.name,
                   **marker}
            with mock.patch("ricebowl.de.session.signal.signal"), \
                 mock.patch("ricebowl.de.notification_prefs.load_optional", return_value=None):
                self.assertEqual(session.shell(environment=env, which=choices.get,
                                               spawn=spawn), 0)
            self.assertEqual(["/usr/bin/ibus-daemon", "--xim"] in commands, expect, marker)

    def test_full_session_starts_before_sleep_lock_listener(self):
        commands = []
        def spawn(command, **_kwargs):
            commands.append(command)
            return _FakeProcess()
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "WAYLAND_DISPLAY": "wayland-0"}
        # The default policy is asserted, so never read the host's saved energy.json.
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.runtime.name}), \
             mock.patch("ricebowl.de.energy_policy.on_battery", return_value=False):
            self.assertEqual(session.shell(environment=env, which=self.which,
                                           spawn=spawn), 0)
        idle = next(command for command in commands if command[0] == "/usr/bin/swayidle")
        lock = shlex.join([session.sys.executable,
                           str(session.project_root() / "launcher.py"), "de", "lock"])
        suspend = shlex.join([session.sys.executable,
                              str(session.project_root() / "launcher.py"),
                              "de", "power", "--action", "suspend"])
        # Default energy policy on AC (O-12: standby never); the fixture has no
        # wlopm, so no screen-off timer.
        restore = shlex.join([session.sys.executable,
                              str(session.project_root() / "ricebowl/de/display_restore.py"),
                              "--apply", "--delay", "1"])
        self.assertEqual(idle, ["/usr/bin/swayidle", "-w", "timeout", "600", lock,
                                "after-resume", restore, "before-sleep", lock, "lock", lock])
        self.assertNotIn(suspend, idle)

    def test_idle_lock_watcher_crash_stops_live_session_instead_of_rescuing(self):
        commands = []
        panel = _FakeProcess()
        class DeadIdle(_FakeProcess):
            calls = 0
            def poll(self):
                self.calls += 1
                return None if self.calls == 1 else 6
        def spawn(command, **_kwargs):
            commands.append(command)
            return DeadIdle() if command[0] == "/usr/bin/swayidle" else panel
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "RICEBOWL_DE_LIVE": "1", "WAYLAND_DISPLAY": "wayland-0"}
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch("ricebowl.de.live.listen", return_value=nullcontext(object())), \
             mock.patch("ricebowl.de.session._LiveSwitch") as live, \
             mock.patch("sys.stderr"):
            live.return_value.panel = panel
            self.assertEqual(session.shell(environment=env, which=self.which,
                                           spawn=spawn), 1)
        self.assertTrue(panel.terminated)
        self.assertEqual(sum(command[0] == "/usr/bin/waybar" for command in commands), 1)

    def test_native_idle_guard_failure_never_starts_insecure_waybar_rescue(self):
        commands = []
        panel = _FakeProcess()
        class DeadIdle(_FakeProcess):
            calls = 0
            def poll(self):
                self.calls += 1
                return None if self.calls == 1 else 9
        def spawn(command, **_kwargs):
            commands.append(command)
            return DeadIdle() if command[0] == "/usr/bin/swayidle" else panel
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "RICEBOWL_DE_PANEL": "native", "RICEBOWL_DE_LIVE": "1",
               "WAYLAND_DISPLAY": "wayland-0"}
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch("ricebowl.de.live.listen", return_value=nullcontext(object())), \
             mock.patch("ricebowl.de.session._LiveSwitch") as live, \
             mock.patch("sys.stderr"):
            live.return_value.panel = panel
            self.assertEqual(session.shell(environment=env, which=tools.get,
                                           spawn=spawn), 1)
        self.assertTrue(panel.terminated)
        self.assertEqual([cmd[0] for cmd in commands if cmd[1:] != ["--controller"]],
                         ["/usr/bin/swayidle", "/usr/bin/riceplate-native"])

    def test_resume_rechecks_waybar_outputs_once_without_restarting_unmodified_panel(self):
        commands = []
        class MultipleTicks(_FakeProcess):
            calls = 0
            def poll(self):
                self.calls += 1
                return 0 if self.calls >= 5 else None
        panel = MultipleTicks()
        def spawn(command, **_kwargs):
            commands.append(command)
            return _FakeProcess() if command[0] == "/usr/bin/swayidle" else panel
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "RICEBOWL_DE_LIVE": "1", "WAYLAND_DISPLAY": "wayland-0"}
        times = iter([float(t) for t in range(20)])
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch("ricebowl.de.live.listen", return_value=nullcontext(object())), \
             mock.patch("ricebowl.de.live.serve_once"), \
             mock.patch("ricebowl.de.session._LiveSwitch") as live, \
             mock.patch("ricebowl.de.session._ResumeGap") as gap, \
             mock.patch("ricebowl.de.session._refresh_changed_outputs",
                        return_value=("classic", "new-layout")) as refresh, \
             mock.patch("ricebowl.de.session.time.monotonic",
                        side_effect=lambda: next(times)):
            live.return_value.panel = panel
            live.return_value.active = "classic"
            live.return_value.fallback = False
            gap.return_value.resumed.side_effect = [True] + [False] * 19
            self.assertEqual(session.shell(environment=env, which=self.which,
                                           spawn=spawn), 0)
        refresh.assert_called_once()
        self.assertEqual(refresh.call_args.args[1][0], "classic")
        self.assertEqual([cmd[0] for cmd in commands],
                         ["/usr/bin/swayidle", "/usr/bin/waybar"])

    def test_orca_is_opt_in_only_for_full_ricebowl_sessions(self):
        commands = []
        def spawn(command, **_kwargs):
            commands.append(command)
            return _FakeProcess()

        tools = {**self.tools, "orca": "/usr/bin/orca"}
        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "WAYLAND_DISPLAY": "wayland-0",
               "RICEBOWL_DE_SCREEN_READER": "1", "RICEBOWL_DE_NESTED": "0"}
        with mock.patch("ricebowl.de.session.signal.signal"):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), 0)
        self.assertIn(["/usr/bin/orca"], commands)
        commands.clear()
        with mock.patch("ricebowl.de.session.signal.signal"):
            self.assertEqual(session.shell(environment={**env, "RICEBOWL_DE_NESTED": "1"},
                                           which=tools.get, spawn=spawn), 0)
        self.assertNotIn(["/usr/bin/orca"], commands)

    def test_native_panel_runs_without_waybar_when_it_exits_cleanly(self):
        commands = []

        def spawn(command, **_kwargs):
            commands.append(command)
            return _FakeProcess()

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "native", "RICEBOWL_DE_RECIPE": "chrome",
               "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": self.runtime.name}
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with mock.patch("ricebowl.de.session.signal.signal"):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), 0)
        self.assertEqual(commands, [["/usr/bin/riceplate-native", "--recipe", "chrome"]])

    def test_native_crash_restores_waybar_instead_of_exiting_the_session(self):
        commands = []
        child_envs = []

        class FailedNative(_FakeProcess):
            def wait(self, timeout=None):
                return -11

        def spawn(command, **kwargs):
            commands.append(command)
            child_envs.append(kwargs["env"])
            if command[0] == "/usr/bin/riceplate-native":
                return FailedNative()
            return _FakeProcess()

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "native", "WAYLAND_DISPLAY": "wayland-0",
               "GDK_BACKEND": "x11"}
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch("sys.stderr"):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), 0)
        self.assertEqual(commands[0], ["/usr/bin/riceplate-native", "--recipe", "classic"])
        self.assertEqual(commands[1][0], "/usr/bin/waybar")
        self.assertEqual(child_envs[0]["GDK_BACKEND"], "x11")
        self.assertEqual(child_envs[1]["GDK_BACKEND"], "wayland")
        self.assertEqual(env["GDK_BACKEND"], "x11")

    def test_live_waybar_crash_rescues_once_without_touching_saved_selection(self):
        from ricebowl.de import recipes

        commands = []
        child_envs = []
        handlers = {}
        panels = 0

        class FailedWaybar(_FakeProcess):
            def poll(self):
                return 9

            def wait(self, timeout=None):
                return 9

        def spawn(command, **kwargs):
            nonlocal panels
            commands.append(command)
            child_envs.append(kwargs["env"])
            if command[0] == "/usr/bin/waybar":
                panels += 1
                return FailedWaybar() if panels == 1 else _FakeProcess()
            return _FakeProcess()

        def stop_after_rescue(listener, handler):
            handlers[signal.SIGTERM](signal.SIGTERM, None)

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "waybar", "RICEBOWL_DE_LIVE": "1",
               "RICEBOWL_DE_RECIPE": "classic", "WAYLAND_DISPLAY": "wayland-0",
               "XDG_RUNTIME_DIR": self.runtime.name,
               "RICEBOWL_DE_SESSION_CONFIG": self.runtime.name,
               "GDK_BACKEND": "x11"}
        with mock.patch("ricebowl.de.session.signal.signal", side_effect=handlers.__setitem__), \
             mock.patch("ricebowl.de.live.listen", return_value=nullcontext(object())), \
             mock.patch("ricebowl.de.live.serve_once", side_effect=stop_after_rescue), \
             mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.runtime.name}), \
             mock.patch("ricebowl.de.session.time.sleep"):
            self.assertEqual(session.shell(environment=env, which=self.which, spawn=spawn), 0)
            self.assertEqual(recipes.current_selection()[0], "classic")
        self.assertEqual(panels, 2)
        for command, child_env in zip(commands, child_envs):
            if command[0] == "/usr/bin/waybar":
                self.assertEqual(child_env["GDK_BACKEND"], "wayland")
        self.assertEqual(env["GDK_BACKEND"], "x11")

    def test_failed_waybar_rescue_does_not_restart_forever(self):
        commands = []

        class FailedWaybar(_FakeProcess):
            def poll(self):
                return 9

            def wait(self, timeout=None):
                return 9

        def spawn(command, **_kwargs):
            commands.append(command)
            return FailedWaybar()

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "waybar", "RICEBOWL_DE_LIVE": "1",
               "RICEBOWL_DE_RECIPE": "classic", "WAYLAND_DISPLAY": "wayland-0",
               "XDG_RUNTIME_DIR": self.runtime.name,
               "RICEBOWL_DE_SESSION_CONFIG": self.runtime.name}
        with mock.patch("ricebowl.de.live.listen", return_value=nullcontext(object())), \
             mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.runtime.name}), \
             mock.patch("ricebowl.de.session.time.sleep"):
            self.assertEqual(session.shell(environment=env, which=self.which, spawn=spawn), 9)
        self.assertEqual(len([cmd for cmd in commands if cmd[0] == "/usr/bin/waybar"]), 2)

    def test_native_live_rescue_attempt_is_not_repeated_by_outer_fallback(self):
        commands = []
        child_envs = []

        class FailedPanel(_FakeProcess):
            def poll(self):
                return 9

            def wait(self, timeout=None):
                return 9

        def spawn(command, **kwargs):
            commands.append(command)
            child_envs.append(kwargs["env"])
            return FailedPanel()

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "native", "RICEBOWL_DE_LIVE": "1",
               "RICEBOWL_DE_RECIPE": "classic", "WAYLAND_DISPLAY": "wayland-0",
               "XDG_RUNTIME_DIR": self.runtime.name,
               "RICEBOWL_DE_SESSION_CONFIG": self.runtime.name,
               "GDK_BACKEND": "x11"}
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with mock.patch("ricebowl.de.live.listen", return_value=nullcontext(object())), \
             mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.runtime.name}), \
             mock.patch("ricebowl.de.session.time.sleep"):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), 9)
        self.assertEqual([command[0] for command in commands],
                         ["/usr/bin/riceplate-native", "/usr/bin/waybar"])
        self.assertEqual(child_envs[0]["GDK_BACKEND"], "x11")
        self.assertEqual(child_envs[1]["GDK_BACKEND"], "wayland")
        self.assertEqual(env["GDK_BACKEND"], "x11")

    def test_native_launch_failure_restores_waybar(self):
        commands = []

        def spawn(command, **_kwargs):
            commands.append(command)
            if command[0] == "/usr/bin/riceplate-native":
                raise OSError("missing library")
            return _FakeProcess()

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "native", "WAYLAND_DISPLAY": "wayland-0"}
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with mock.patch("ricebowl.de.session.signal.signal"), \
             mock.patch("sys.stderr"):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), 0)
        self.assertEqual(commands[-1][0], "/usr/bin/waybar")

    def test_native_user_shutdown_never_restarts_waybar(self):
        handlers = {}
        commands = []

        class StoppingNative(_FakeProcess):
            def wait(self, timeout=None):
                if self.terminated:
                    return -15
                handlers[signal.SIGTERM](signal.SIGTERM, None)
                return -15

        def spawn(command, **_kwargs):
            commands.append(command)
            return StoppingNative()

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "native", "WAYLAND_DISPLAY": "wayland-0"}
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with mock.patch("ricebowl.de.session.signal.signal", side_effect=handlers.__setitem__):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), -15)
        self.assertEqual(len(commands), 1)

    def test_shutdown_during_native_spawn_cleans_up_without_starting_waybar(self):
        handlers = {}
        commands = []
        process = _FakeProcess()

        def spawn(command, **_kwargs):
            commands.append(command)
            handlers[signal.SIGINT](signal.SIGINT, None)
            return process

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
               "RICEBOWL_DE_PANEL": "native", "WAYLAND_DISPLAY": "wayland-0"}
        tools = {**self.tools, "riceplate-native": "/usr/bin/riceplate-native"}
        with mock.patch("ricebowl.de.session.signal.signal", side_effect=handlers.__setitem__):
            self.assertEqual(session.shell(environment=env, which=tools.get, spawn=spawn), 130)
        self.assertEqual(len(commands), 1)
        self.assertTrue(process.terminated)

    def test_failed_panel_start_cleans_up_background_services(self):
        processes = []

        def spawn(command, **_kwargs):
            if command[0] == "/usr/bin/waybar":
                raise OSError("panel unavailable")
            process = _FakeProcess()
            processes.append(process)
            return process

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "WAYLAND_DISPLAY": "wayland-0"}
        choices = {**self.tools, "swaybg": "/usr/bin/swaybg", "swayidle": "/usr/bin/swayidle"}
        with self.assertRaisesRegex(OSError, "panel unavailable"):
            session.shell(environment=env, which=choices.get, spawn=spawn)
        self.assertTrue(processes)
        self.assertTrue(all(process.terminated for process in processes))

    def test_bundled_labwc_keybindings_are_valid_xml(self):
        config = ET.parse(session.resources() / "labwc/rc.xml")
        self.assertEqual(config.getroot().tag, "labwc_config")
        commands = [item.get("command") for item in config.findall(".//action")]
        self.assertIn("ricebowl de lock", commands)
        self.assertIn("ricebowl de terminal", commands)
        keybindings = {
            key.get("key"): key.find("action").get("command")
            for key in config.findall(".//keyboard/keybind")
        }
        self.assertEqual(keybindings["XF86AudioRaiseVolume"],
                         "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+ --limit 1.0")
        self.assertEqual(keybindings["XF86AudioLowerVolume"],
                         "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-")
        self.assertEqual(keybindings["XF86AudioMute"],
                         "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle")
        self.assertEqual(keybindings["XF86MonBrightnessUp"],
                         "brightnessctl --class=backlight set 5%+")
        self.assertEqual(keybindings["XF86MonBrightnessDown"],
                         "brightnessctl --class=backlight set 5%-")
        self.assertEqual(keybindings["Print"], "ricebowl de shot --clipboard")
        self.assertEqual(keybindings["S-Print"],
                         "ricebowl de shot --shot-mode region --clipboard")
        self.assertEqual(len(keybindings), len(config.findall(".//keyboard/keybind")))

    def test_root_menu_has_terminal_and_safe_logout(self):
        menu = ET.parse(session.resources() / "labwc/menu.xml").getroot()
        self.assertEqual(menu.tag, "openbox_menu")
        self.assertEqual(menu.find(".//menu").get("id"), "root-menu")
        self.assertIsNotNone(menu.find(".//action[@name='Exit']"))
        self.assertIsNotNone(menu.find(".//action[@command='ricebowl de terminal']"))


class LogoutThenLoginTests(unittest.TestCase):
    """A logout followed by a login in the same boot must restart the saved rice."""

    def setUp(self):
        self.runtime = tempfile.TemporaryDirectory()
        os.chmod(self.runtime.name, 0o700)
        self.addCleanup(self.runtime.cleanup)
        self.config = Path(self.runtime.name) / "config"
        self.config.mkdir(mode=0o700)
        self.tools = {name: f"/usr/bin/{name}" for name in
                      (*session.REQUIRED_TOOLS, "dbus-run-session", "swayidle", "swaylock",
                       "swaybg", "riceplate-native")}
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config)})
        patcher.start()
        self.addCleanup(patcher.stop)
        digest = staging._hash("xp-luna-columns")
        # Saved selection: Luna, with classic as its undo target (a live
        # restore target, exactly what the supervisor would auto-restore to).
        recipes.change_selection("xp-luna-columns", expected_active="classic",
                                 expected_semantic_sha256=digest)
        self.saved = recipes._selection_snapshot()

    def _login(self):
        env = {"XDG_RUNTIME_DIR": self.runtime.name, "RICEBOWL_DM_SESSION": "1",
               "DBUS_SESSION_BUS_ADDRESS": "unix:path=test"}
        real_euid, first = os.geteuid, []

        def euid():  # Only start()'s "not root" guard sees an unprivileged user.
            return real_euid() if first else (first.append(1) or 1000)

        with mock.patch("ricebowl.de.session._check_runtime_dir"), \
                mock.patch("ricebowl.de.session.os.geteuid", side_effect=euid), \
                self.assertRaises(_ExecCalled) as caught:
            session.start(panel="native", environment=env, which=self.tools.get,
                          execute=_record_exec)
        directory = Path(caught.exception.env["RICEBOWL_DE_SESSION_CONFIG"])
        self.addCleanup(session._cleanup_labwc_config,
                        {"RICEBOWL_DE_SESSION_CONFIG": str(directory),
                         "XDG_RUNTIME_DIR": self.runtime.name})
        return caught.exception

    def _logout(self):
        """Run the supervisor until the panel dies because labwc is exiting."""
        handlers, commands = {}, []

        class LoggedOutPanel(_FakeProcess):
            def poll(self):
                return 1  # Wayland connection lost before SIGTERM reaches us.

            def wait(self, timeout=None):
                return 1

        def spawn(command, **_kwargs):
            commands.append(command)
            return LoggedOutPanel() if command[0].endswith("riceplate-native") else _FakeProcess()

        def sigterm_arrives(_seconds):
            # session.time.sleep patches the shared time module, so other
            # threads' sleeps can land here before the handler is installed.
            if signal.SIGTERM in handlers:
                handlers[signal.SIGTERM](signal.SIGTERM, None)

        env = {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "0",
               "RICEBOWL_DE_PANEL": "native", "RICEBOWL_DE_LIVE": "1",
               "RICEBOWL_DE_RECIPE": "xp-luna-columns", "WAYLAND_DISPLAY": "wayland-0",
               "XDG_RUNTIME_DIR": self.runtime.name,
               "RICEBOWL_DE_SESSION_CONFIG": self.runtime.name}
        with mock.patch("ricebowl.de.session.signal.signal", side_effect=handlers.__setitem__), \
                mock.patch("ricebowl.de.live.listen", return_value=nullcontext(object())), \
                mock.patch("ricebowl.de.session.time.sleep", side_effect=sigterm_arrives), \
                mock.patch("ricebowl.de.session._LiveSwitch._reconfigure"), \
                mock.patch("sys.stderr"):
            code = session.shell(environment=env, which=self.tools.get, spawn=spawn)
        return code, commands

    def test_logout_then_login_starts_saved_luna_again(self):
        first = self._login()
        self.assertEqual(first.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")
        _code, commands = self._logout()
        # The dying compositor must not trigger a restore/rescue panel...
        self.assertEqual([c for c in commands if c[0].endswith("riceplate-native")
                          and c[1:] != ["--controller"]],
                         [["/usr/bin/riceplate-native", "--recipe", "xp-luna-columns"]])
        self.assertFalse([c for c in commands if c[0].endswith("waybar")])
        # ...and leaves the saved selection and journal exactly as they were.
        self.assertEqual(recipes._selection_snapshot(), self.saved)
        self.assertIsNone(live_recovery.read())
        second = self._login()
        self.assertEqual(second.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")
        self.assertEqual(recipes.selected_recipe(), "xp-luna-columns")

    def test_login_waits_for_previous_supervisor_before_falling_back(self):
        states = iter([{"status": "in_progress", "use_saved_selection": False},
                       {"status": "in_progress", "use_saved_selection": False},
                       {"status": "clean", "use_saved_selection": True}])
        sleeps = []
        with mock.patch("ricebowl.de.live_recovery.reconcile", side_effect=lambda: next(states)), \
                mock.patch("ricebowl.de.session.time.sleep", side_effect=sleeps.append):
            call = self._login()
        self.assertEqual(call.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")
        # Only the recovery wait is under test; the supervisor loop also sleeps in
        # short polls whose count depends on host load, so count the wait step only.
        waits = [value for value in sleeps if value == session._RECOVERY_WAIT_STEP]
        self.assertEqual(len(waits), 2)


class CompositorReachableTests(unittest.TestCase):
    def test_reachable_gone_and_unknown(self):
        import socket
        with tempfile.TemporaryDirectory() as runtime:
            env = {"XDG_RUNTIME_DIR": runtime, "WAYLAND_DISPLAY": "wayland-0"}
            self.assertIs(session._compositor_reachable({}), None)
            self.assertIs(session._compositor_reachable(env), False)  # no socket yet
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            listener.bind(os.path.join(runtime, "wayland-0"))
            listener.listen(1)
            self.assertIs(session._compositor_reachable(env), True)
            listener.close()  # socket file left behind, nobody listening
            self.assertIs(session._compositor_reachable(env), False)


if __name__ == "__main__":
    unittest.main()
