"""Event-driven supervisor wait: wake sources, fallbacks and the live loop.

The wake sources are exercised with real child processes, real signals and
real descriptors; nothing here sleeps in a polling loop to "see" an event.
Not covered (needs a suspend or a clock step on a real machine): that the
kernel really cancels the CLOCK_REALTIME timerfd on resume.
"""

import errno
import os
import select
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from ricebowl.de import live, session, supervisor_wait
from ricebowl.de.supervisor_wait import SupervisorWait


def _sleeper(seconds):
    return subprocess.Popen(["sleep", str(seconds)], stdin=subprocess.DEVNULL)


def _reap(*processes):
    for process in processes:
        if process is not None and process.poll() is None:
            process.kill()
        if process is not None:
            process.wait()


class WakeSourceTests(unittest.TestCase):
    def setUp(self):
        self.wake = SupervisorWait()
        self.wake.__enter__()
        self.addCleanup(self.wake.__exit__, None, None, None)
        if not self.wake.enabled:
            self.skipTest("pidfd or the main thread is unavailable here")

    def test_a_quiet_wait_times_out_with_no_events(self):
        started = time.monotonic()
        self.assertEqual(self.wake.wait(0.15), set())
        self.assertGreaterEqual(time.monotonic() - started, 0.14)

    def test_child_exit_wakes_the_wait_and_reaps_the_child(self):
        child = _sleeper(0.3)
        self.addCleanup(_reap, child)
        self.assertTrue(self.wake.sync_processes([child]))
        started = time.monotonic()
        self.assertEqual(self.wake.wait(20), {"process"})
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(child.returncode, 0)      # reaped by the wake itself
        # A reaped child is dropped and never wakes the next wait again.
        self.assertTrue(self.wake.sync_processes([child]))
        self.assertEqual(self.wake.wait(0.05), set())

    def test_a_child_that_exited_before_the_sleep_wakes_immediately(self):
        child = subprocess.Popen(["true"])
        self.addCleanup(_reap, child)
        time.sleep(0.2)   # exited, still a zombie: not yet polled
        self.assertTrue(self.wake.sync_processes([child]))
        started = time.monotonic()
        self.assertEqual(self.wake.wait(20), {"process"})
        self.assertLess(time.monotonic() - started, 1)

    def test_replaced_and_new_children_are_picked_up_by_the_next_sync(self):
        first, second = _sleeper(30), _sleeper(0.2)
        self.addCleanup(_reap, first, second)
        self.wake.sync_processes([first])
        self.wake.sync_processes([first, second])
        self.assertEqual(self.wake.wait(20), {"process"})
        self.assertIsNone(first.returncode)
        self.assertEqual(second.returncode, 0)

    def test_signal_wakes_the_wait_and_a_signal_just_before_it_is_not_lost(self):
        seen = []
        previous = signal.signal(signal.SIGUSR1, lambda number, _frame: seen.append(number))
        self.addCleanup(signal.signal, signal.SIGUSR1, previous)
        # Arrives before the sleep starts: the self-pipe holds it.
        os.kill(os.getpid(), signal.SIGUSR1)
        started = time.monotonic()
        self.assertEqual(self.wake.wait(20), {"signal"})
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(seen, [signal.SIGUSR1])
        # Arrives while sleeping, from another thread of control.
        timer = threading.Timer(0.15, os.kill, (os.getpid(), signal.SIGUSR1))
        timer.start()
        self.addCleanup(timer.join)
        started = time.monotonic()
        self.assertEqual(self.wake.wait(20), {"signal"})
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(seen, [signal.SIGUSR1] * 2)

    def test_descriptors_are_watched_by_tag_and_unwatched_when_closed(self):
        left, right = socket.socketpair()
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        self.assertTrue(self.wake.sync_fd("listener", left))
        self.assertEqual(self.wake.wait(0.05), set())
        right.send(b"x")
        self.assertEqual(self.wake.wait(5), {"listener"})
        self.assertTrue(self.wake.sync_fd("listener", None) is False)
        self.assertEqual(self.wake.wait(0.05), set())   # unwatched, still readable
        # A stream that is closed behind our back (an output watcher at EOF).
        self.assertTrue(self.wake.sync_fd("output", left))
        left.close()
        self.assertFalse(self.wake.sync_fd("output", left))
        self.assertFalse(self.wake.sync_fd("output", object()))   # no fileno: unwatched

    def test_the_backstop_is_a_long_safety_net_not_a_poll(self):
        self.assertGreaterEqual(supervisor_wait.BACKSTOP, 30)
        with mock.patch.object(supervisor_wait, "BACKSTOP", 0.1):
            started = time.monotonic()
            self.assertEqual(self.wake.wait(None), set())
            self.assertLess(time.monotonic() - started, 2)

    def test_an_unwatchable_child_degrades_to_the_old_tick_and_recovers(self):
        child = _sleeper(30)
        self.addCleanup(_reap, child)
        stub = SimpleNamespace(returncode=None, poll=lambda: None)   # no pid
        self.assertFalse(self.wake.sync_processes([child, stub]))
        self.assertTrue(self.wake.degraded)
        started = time.monotonic()
        self.assertEqual(self.wake.wait(20), set())
        self.assertLess(time.monotonic() - started, 1)
        self.assertTrue(self.wake.sync_processes([child]))
        self.assertFalse(self.wake.degraded)
        started = time.monotonic()
        with mock.patch.object(supervisor_wait, "BACKSTOP", 0.5):
            self.wake.wait(None)
        self.assertGreaterEqual(time.monotonic() - started, 0.45)

    def test_tick_flag_caps_the_sleep_at_the_old_interval(self):
        started = time.monotonic()
        self.assertEqual(self.wake.wait(20, tick=True), set())
        self.assertLess(time.monotonic() - started, 1)

    def test_clock_watch_is_a_wake_source_and_failure_leaves_it_off(self):
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, write_end)

        class FakeClock:
            fd = read_end
            acknowledged = 0

            def acknowledge(self):
                FakeClock.acknowledged += 1
                os.read(read_end, 8)

            def close(self):
                os.close(read_end)

        with mock.patch.object(supervisor_wait, "_ClockWatch", FakeClock):
            self.assertTrue(self.wake.watch_clock())
        self.assertTrue(self.wake.clock_watched)
        os.write(write_end, b"x")
        self.assertEqual(self.wake.wait(5), {"clock"})
        self.assertEqual(FakeClock.acknowledged, 1)

    def test_clock_watch_failure_reports_unwatched_so_callers_keep_the_tick(self):
        wake = SupervisorWait()
        with wake:
            with mock.patch.object(supervisor_wait, "_ClockWatch",
                                   side_effect=OSError(errno.ENOSYS, "no timerfd")):
                self.assertFalse(wake.watch_clock())
            self.assertFalse(wake.clock_watched)

    def test_real_clock_watch_arms_and_stays_quiet(self):
        try:
            clock = supervisor_wait._ClockWatch()
        except OSError as error:
            self.skipTest(f"timerfd unavailable: {error}")
        self.addCleanup(clock.close)
        self.assertEqual(select.select([clock.fd], [], [], 0.05)[0], [])
        clock.acknowledge()    # EAGAIN on a quiet timer is tolerated and re-armed
        self.assertEqual(select.select([clock.fd], [], [], 0.05)[0], [])


class FallbackTests(unittest.TestCase):
    def test_fallback_triggers_leave_no_signal_wakeup_fd_installed(self):
        with mock.patch.dict(os.environ, {supervisor_wait.POLL_ENV: "1"}):
            with SupervisorWait() as wake:
                self.assertFalse(wake.enabled)
        with SupervisorWait(force_poll=True) as wake:
            self.assertFalse(wake.enabled)
        with mock.patch.object(supervisor_wait.os, "pidfd_open",
                               side_effect=OSError(errno.ENOSYS, "old kernel")):
            with SupervisorWait() as wake:
                self.assertFalse(wake.enabled)
        self.assertEqual(signal.set_wakeup_fd(-1), -1)

    def test_a_missing_pidfd_api_selects_the_old_polling_code(self):
        real = supervisor_wait.os
        fake_os = SimpleNamespace(**{name: getattr(real, name) for name in dir(real)
                                     if name != "pidfd_open"})
        with mock.patch.object(supervisor_wait, "os", fake_os):
            with SupervisorWait() as wake:
                self.assertFalse(wake.enabled)

    def test_another_owner_of_the_wakeup_fd_is_left_alone(self):
        read_end, write_end = os.pipe2(os.O_NONBLOCK)
        self.addCleanup(os.close, read_end)
        self.addCleanup(os.close, write_end)
        signal.set_wakeup_fd(write_end)
        self.addCleanup(signal.set_wakeup_fd, -1)
        with SupervisorWait() as wake:
            self.assertFalse(wake.enabled)
        self.assertEqual(signal.set_wakeup_fd(write_end), write_end)

    def test_not_the_main_thread_falls_back_instead_of_failing(self):
        result = []

        def worker():
            with SupervisorWait() as wake:
                result.append(wake.enabled)

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        self.assertEqual(result, [False])

    def test_exit_restores_the_wakeup_fd_and_closes_everything(self):
        before = set(os.listdir("/proc/self/fd"))
        child = _sleeper(30)
        self.addCleanup(_reap, child)
        with SupervisorWait() as wake:
            if not wake.enabled:
                self.skipTest("pidfd unavailable")
            wake.sync_processes([child])
            wake.watch_clock()
        self.assertEqual(signal.set_wakeup_fd(-1), -1)
        self.assertEqual(set(os.listdir("/proc/self/fd")) - before, set())


class IdleGuardWaitTests(unittest.TestCase):
    """``_wait_with_idle_guard`` with real children: same results, no ticking."""

    def test_panel_exit_returns_its_status_with_one_health_check_per_wake(self):
        panel = subprocess.Popen(["sh", "-c", "sleep 1; exit 5"])
        self.addCleanup(_reap, panel)
        calls = []
        started = time.monotonic()
        result = session._wait_with_idle_guard(
            panel, None, lambda: calls.append(time.monotonic()), lambda: [])
        self.assertEqual(result, (5, False))
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(len(calls), 2)   # before the sleep and once at the exit

    def test_polling_remains_when_the_caller_cannot_name_its_children(self):
        panel = subprocess.Popen(["sh", "-c", "sleep 1; exit 5"])
        self.addCleanup(_reap, panel)
        calls = []
        result = session._wait_with_idle_guard(panel, None, lambda: calls.append(1))
        self.assertEqual(result, (5, False))
        self.assertGreaterEqual(len(calls), 4)   # the old 0.2 s tick

    def test_idle_watcher_death_stops_the_panel_and_reports_the_guard_failure(self):
        panel, idle = _sleeper(30), subprocess.Popen(["sh", "-c", "sleep 0.4; exit 3"])
        self.addCleanup(_reap, panel, idle)
        calls = []
        started = time.monotonic()
        with mock.patch("sys.stderr"):
            result = session._wait_with_idle_guard(
                panel, idle, lambda: calls.append(1), lambda: [])
        self.assertEqual(result, (1, True))
        self.assertLess(time.monotonic() - started, 4)
        self.assertIsNotNone(panel.poll())
        self.assertLessEqual(len(calls), 2)

    def test_a_background_child_exit_runs_the_health_check_when_it_happens(self):
        panel, helper = _sleeper(1.2), _sleeper(0.3)
        self.addCleanup(_reap, panel, helper)
        stamps = []
        started = time.monotonic()

        def health():
            stamps.append(time.monotonic() - started)
            helper.poll()

        result = session._wait_with_idle_guard(panel, None, health, lambda: [helper])
        self.assertEqual(result[1], False)
        self.assertEqual(len(stamps), 3)    # start, helper exit, panel exit
        self.assertTrue(0.25 < stamps[1] < 1.0, stamps)

    def test_sigterm_style_stop_from_a_signal_handler_ends_the_wait(self):
        panel = _sleeper(30)
        self.addCleanup(_reap, panel)
        previous = signal.signal(signal.SIGUSR2, lambda *_: session._stop_process(panel))
        self.addCleanup(signal.signal, signal.SIGUSR2, previous)
        timer = threading.Timer(0.2, os.kill, (os.getpid(), signal.SIGUSR2))
        timer.start()
        self.addCleanup(timer.join)
        started = time.monotonic()
        code, failed = session._wait_with_idle_guard(panel, None, lambda: None, lambda: [])
        self.assertEqual((code, failed), (-signal.SIGTERM, False))
        self.assertLess(time.monotonic() - started, 4)


class LiveLoopTests(unittest.TestCase):
    """The real ``shell()`` live loop with real children and a real control socket."""

    def setUp(self):
        self.runtime = tempfile.TemporaryDirectory(prefix="rbw")
        os.chmod(self.runtime.name, 0o700)
        self.addCleanup(self.runtime.cleanup)
        for patcher in (mock.patch("ricebowl.de.autostart.plan", return_value=([], [])),
                        mock.patch("ricebowl.de.session_services.POLKIT_DIRS", ()),
                        mock.patch("ricebowl.de.energy_policy.on_battery",
                                   return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)
        for number in (signal.SIGTERM, signal.SIGINT):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        self.spawned, self.by_command = [], {}
        self.addCleanup(lambda: _reap(*self.spawned))
        self.requests = []
        self.waits = []
        real_wait = SupervisorWait.wait

        def recording_wait(wake, timeout=None, **kwargs):
            started = time.monotonic()
            fired = real_wait(wake, timeout, **kwargs)
            self.waits.append((time.monotonic() - started, fired))
            return fired

        patcher = mock.patch.object(SupervisorWait, "wait", recording_wait)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tools = {name: f"/usr/bin/{name}" for name in
                      (*session.REQUIRED_TOOLS, "swayidle")}

    def _env(self, **extra):
        return {"RICEBOWL_DE_SHELL_CHILD": "1", "RICEBOWL_DE_NESTED": "1",
                "RICEBOWL_DE_PANEL": "waybar", "RICEBOWL_DE_LIVE": "1",
                "RICEBOWL_DE_RECIPE": "classic", "WAYLAND_DISPLAY": "wayland-0",
                "XDG_RUNTIME_DIR": self.runtime.name,
                "RICEBOWL_DE_SESSION_CONFIG": self.runtime.name, **extra}

    def _spawn(self, panel_script="exec sleep 30", idle_script="exec sleep 30",
               watcher_script="exec sleep 30"):
        def spawn(command, **kwargs):
            script = {"/usr/bin/waybar": panel_script,
                      "/usr/bin/swayidle": idle_script,
                      "/usr/bin/riceplate-native": watcher_script}.get(
                          command[0], "exec sleep 30")
            process = subprocess.Popen(["sh", "-c", script], stdin=subprocess.DEVNULL,
                                       stdout=kwargs.get("stdout"))
            self.spawned.append(process)
            self.by_command[command[0]] = process
            return process
        return spawn

    def _live_switch(self):
        def controller(**kwargs):
            def handle(request):
                self.requests.append(request)
                return {"version": live.LIVE_VERSION, "ok": True}
            return SimpleNamespace(panel=kwargs["initial_panel"], handle=handle,
                                   active="classic", fallback=False, previous=None)
        return mock.patch("ricebowl.de.session._LiveSwitch", side_effect=controller)

    def _run(self, env, spawn, *, scenario=None):
        outcome = {}

        def watchdog():   # a hung loop must fail the test, not the whole suite
            outcome["hung"] = True
            _reap(*self.spawned)
        guard = threading.Timer(25, watchdog)
        guard.start()
        thread = threading.Thread(target=scenario) if scenario else None
        started = time.monotonic()
        try:
            if thread:
                thread.start()
            with self._live_switch(), mock.patch("sys.stderr"):
                code = session.shell(environment=env, which=self.tools.get, spawn=spawn)
        finally:
            guard.cancel()
            if thread:
                thread.join()
        self.assertNotIn("hung", outcome)
        return code, time.monotonic() - started

    def test_an_idle_session_sleeps_until_the_panel_exits(self):
        code, elapsed = self._run(self._env(), self._spawn("sleep 1.5"))
        self.assertEqual(code, 0)
        self.assertLess(elapsed, 4)
        # The old loop woke 5 times per second: about 7 wakes in 1.5 s.
        self.assertLessEqual(len(self.waits), 3, self.waits)
        self.assertIn("process", self.waits[-1][1])
        self.assertGreater(self.waits[-1][0], 1.0)   # slept through, not ticked

    def test_sigterm_during_the_sleep_ends_the_session_promptly(self):
        def scenario():
            time.sleep(0.6)
            os.kill(os.getpid(), signal.SIGTERM)
        code, elapsed = self._run(self._env(), self._spawn(), scenario=scenario)
        self.assertEqual(code, -signal.SIGTERM)
        self.assertLess(elapsed, 5)
        self.assertTrue(any("signal" in fired or "process" in fired
                            for _slept, fired in self.waits), self.waits)
        self.assertIsNotNone(self.by_command["/usr/bin/waybar"].poll())

    def test_sigint_is_handled_like_sigterm(self):
        def scenario():
            time.sleep(0.4)
            os.kill(os.getpid(), signal.SIGINT)
        code, elapsed = self._run(self._env(), self._spawn(), scenario=scenario)
        self.assertEqual(code, -signal.SIGTERM)
        self.assertLess(elapsed, 5)

    def test_a_control_request_wakes_the_loop_and_is_answered(self):
        answers = []

        def scenario():
            time.sleep(0.5)
            answers.append(live.request("status", environment=self._env()))
            time.sleep(0.2)
            os.kill(os.getpid(), signal.SIGTERM)
        code, elapsed = self._run(self._env(), self._spawn(), scenario=scenario)
        self.assertEqual(answers, [{"version": live.LIVE_VERSION, "ok": True}])
        self.assertEqual([request["action"] for request in self.requests], ["status"])
        self.assertTrue(any("listener" in fired for _slept, fired in self.waits))
        self.assertLess(elapsed, 5)

    def test_idle_watcher_death_ends_a_full_session_with_the_guard_failure(self):
        env = self._env(RICEBOWL_DE_NESTED="0")
        spawn = self._spawn(idle_script="sleep 0.8; exit 4")
        with mock.patch.object(SupervisorWait, "watch_clock", autospec=True,
                               side_effect=SupervisorWait.watch_clock) as clock:
            code, elapsed = self._run(env, spawn)
        self.assertEqual(code, 1)
        self.assertLess(elapsed, 5)
        clock.assert_called_once()       # resume detection is armed for full sessions
        self.assertIsNotNone(self.by_command["/usr/bin/waybar"].poll())    # panel stopped
        self.assertLessEqual(len(self.waits), 3, self.waits)

    def test_output_change_event_runs_one_debounced_refresh_without_ticking(self):
        refreshed = []

        def refresh(_controller, previous, _env, _which):
            refreshed.append(time.monotonic())
            return previous

        self.tools.update({"riceplate-native": "/usr/bin/riceplate-native",
                           "wlr-randr": "/usr/bin/wlr-randr"})
        spawn = self._spawn(panel_script="sleep 2.6",
                            watcher_script="sleep 0.5; echo changed; exec sleep 30")
        started = time.monotonic()
        with mock.patch("ricebowl.de.session._refresh_changed_outputs", refresh):
            code, _elapsed = self._run(self._env(), spawn)
        self.assertEqual(code, 0)
        self.assertEqual(len(refreshed), 1)
        # Debounce is 0.65 s after the event at about 0.5 s: due near 1.15 s.
        self.assertTrue(1.0 < refreshed[0] - started < 2.0, refreshed[0] - started)
        self.assertLessEqual(len(self.waits), 6, self.waits)   # old loop: about 13
        self.assertTrue(any("output" in fired for _slept, fired in self.waits))

    def test_resume_wake_runs_the_settled_waybar_refresh_without_ticking(self):
        refreshed, state = [], {"resumed": False}
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, write_end)

        class FakeClock:      # stands in for the kernel's clock-set notification
            fd = read_end

            def acknowledge(self):
                os.read(read_end, 8)

            def close(self):
                os.close(read_end)

        class Gap:
            def resumed(self):
                if state["resumed"]:
                    state["resumed"] = False
                    return True
                return False

        def refresh(_controller, previous, _env, _which):
            refreshed.append(time.monotonic())
            return previous

        def scenario():
            time.sleep(0.5)
            state["resumed"] = True
            state["at"] = time.monotonic()
            os.write(write_end, b"x")

        with mock.patch("ricebowl.de.session._refresh_changed_outputs", refresh), \
                mock.patch("ricebowl.de.session._ResumeGap", Gap), \
                mock.patch.object(supervisor_wait, "_ClockWatch", FakeClock):
            code, _elapsed = self._run(self._env(RICEBOWL_DE_NESTED="0"),
                                       self._spawn(panel_script="sleep 3"),
                                       scenario=scenario)
        self.assertEqual(code, 0)
        self.assertEqual(len(refreshed), 1)
        self.assertTrue(1.4 < refreshed[0] - state["at"] < 2.5, refreshed[0] - state["at"])
        self.assertLessEqual(len(self.waits), 5, self.waits)   # old loop: about 15
        self.assertTrue(any("clock" in fired for _slept, fired in self.waits))

    def test_old_polling_is_selected_by_the_environment_switch(self):
        served = []
        real = live.serve_once

        def counting(listener, handler, timeout=0.2):
            served.append(timeout)
            return real(listener, handler, timeout)

        with mock.patch.dict(os.environ, {supervisor_wait.POLL_ENV: "1"}), \
                mock.patch("ricebowl.de.live.serve_once", counting):
            code, _elapsed = self._run(self._env(), self._spawn("sleep 1.2"))
        self.assertEqual(code, 0)
        self.assertGreaterEqual(len(served), 4)       # the 0.2 s tick
        self.assertEqual(set(served), {0.2})
        self.assertEqual(self.waits, [])


if __name__ == "__main__":
    unittest.main()
