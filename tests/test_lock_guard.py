"""P0-8: a swaylock that dies while locked is relaunched (bounded), never bypassed."""

import os
import signal
import subprocess
import unittest
from unittest import mock

from ricebowl.de import lock

KILLED = signal.SIGKILL  # raw wait status of a signal death is the signal number
CLEAN = 0
ABORT = 1 << 8  # exit(1)


def run_guard(launches, batches, *, step=1.0, lingering=()):
    """Drive guard_main with scripted launch results and bursts of exit statuses.

    Each batch is the statuses of one locker end (daemon + PAM helper); a batch
    index in ``lingering`` leaves one child running afterwards.
    """
    reported, calls, pending, now = [], [], [], [0.0]
    queue = list(batches)
    state = {"index": -1}

    def launch(argv):
        calls.append(list(argv))
        return launches.pop(0) if launches else 0

    def reap():
        if not queue:
            raise ChildProcessError
        state["index"] += 1
        batch = queue.pop(0)
        pending[:] = list(batch[1:])
        return 4242, batch[0]

    def poll():
        if pending:
            return 4243, pending.pop(0)
        if state["index"] in lingering:
            return None
        raise ChildProcessError

    def clock():
        now[0] += step
        return now[0]

    with mock.patch.object(os, "write", lambda fd, data: reported.append(data)):
        result = lock.guard_main(["swaylock", "-f"], launch=launch, reap=reap, poll=poll,
                                 clock=clock, sleep=lambda _s: None, subreaper=lambda: True)
    return result, calls, reported


class LockGuardTests(unittest.TestCase):
    def test_unlock_exit_zero_is_never_relaunched(self):
        result, calls, reported = run_guard([0], [[CLEAN, CLEAN]])
        self.assertEqual((result, len(calls), reported), (0, 1, [b"locked\n"]))

    def test_killed_locker_is_relaunched_once_then_unlock_ends_the_guard(self):
        # SIGKILLed daemon and the PAM helper's clean EOF exit, in either order.
        for burst in ([KILLED, CLEAN], [CLEAN, KILLED]):
            result, calls, reported = run_guard([0, 0], [burst, [CLEAN, CLEAN]])
            self.assertEqual(result, 0)
            self.assertEqual(calls, [["swaylock", "-f"]] * 2)
            self.assertEqual(reported, [b"locked\n"])  # only the first lock is reported

    def test_nonzero_exit_counts_as_a_crash(self):
        result, calls, _ = run_guard([0, 0], [[ABORT, CLEAN], [CLEAN, CLEAN]])
        self.assertEqual((result, len(calls)), (0, 2))

    def test_a_lone_pam_helper_exit_does_not_relaunch_a_running_daemon(self):
        result, calls, _ = run_guard([0], [[ABORT], [CLEAN, CLEAN]], lingering={0})
        self.assertEqual((result, len(calls)), (0, 1))

    def test_relaunch_is_bounded(self):
        result, calls, _ = run_guard([0] * 20, [[KILLED, CLEAN]] * 20, step=0.01)
        self.assertEqual(result, 1)
        self.assertEqual(len(calls), 1 + lock.MAX_RELAUNCHES)

    def test_a_relaunch_that_cannot_lock_is_retried_inside_the_same_bound(self):
        result, calls, _ = run_guard([0] + [1] * 20, [[KILLED, CLEAN]], step=0.01)
        self.assertEqual(result, 1)
        self.assertEqual(len(calls), 1 + lock.MAX_RELAUNCHES)

    def test_old_crashes_age_out_of_the_window(self):
        # step makes each crash ~100 s after the previous one (window is 60 s).
        result, calls, _ = run_guard([0] * 12, [[KILLED, CLEAN]] * 8 + [[CLEAN, CLEAN]],
                                     step=100.0)
        self.assertEqual(result, 0)
        self.assertEqual(len(calls), 9)

    def test_failed_first_lock_is_reported_and_nothing_is_watched(self):
        result, calls, reported = run_guard([1], [[KILLED]])
        self.assertEqual((result, len(calls), reported), (1, 1, [b"failed\n"]))

    def test_no_subreaper_means_no_relaunch_but_the_lock_stands(self):
        with mock.patch.object(os, "write"):
            self.assertEqual(lock.guard_main(
                ["swaylock", "-f"], launch=lambda _a: 0, subreaper=lambda: False), 0)

    def test_supervised_lock_reports_failure_when_the_guard_cannot_confirm(self):
        guard = mock.Mock()
        guard.poll.return_value = None
        with mock.patch.object(subprocess, "Popen", return_value=guard), \
                mock.patch.object(lock.select, "select", return_value=([], [], [])):
            with self.assertRaises(subprocess.SubprocessError):
                lock.supervised_lock(["swaylock", "-f"], timeout=0.01)
        guard.terminate.assert_called_once()

    def test_guard_process_is_detached_and_gets_the_exact_locker_argv(self):
        captured = {}

        def popen(argv, **kwargs):
            captured.update(argv=argv, **kwargs)
            os.write(kwargs["stdout"], b"locked\n")
            return mock.Mock()

        with mock.patch.object(subprocess, "Popen", popen):
            lock.supervised_lock(["/usr/bin/swaylock", "-f", "--color", "5a7edc"])
        self.assertTrue(captured["start_new_session"])
        self.assertEqual(captured["argv"][-4:], ["/usr/bin/swaylock", "-f", "--color", "5a7edc"])
        self.assertNotIn("shell", captured)


if __name__ == "__main__":
    unittest.main()
