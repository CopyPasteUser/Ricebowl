"""Resident ``gdbus monitor`` children die with the RiceBowl supervisor.

Regression for the orphaned monitors: the low-battery and removable-drive
watchers start ``gdbus monitor`` from supervisor threads; when the supervisor
was killed, the monitors stayed behind forever.
"""
from __future__ import annotations

import os
import subprocess
import time
import unittest

from ricebowl.de import battery_watch, child_lifetime, udisks_watch


def _gone(pid: int, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with open(f"/proc/{pid}/stat", encoding="ascii") as handle:
                state = handle.read().rsplit(") ", 1)[1][0]
        except (FileNotFoundError, ProcessLookupError):
            return True
        if state in "ZX":
            return True
        time.sleep(0.02)
    return False


def _spawn_in_dying_parent(bound: bool) -> int:
    """Fork a stand-in supervisor that starts ``sleep`` and is then killed."""
    read_end, write_end = os.pipe()
    pid = os.fork()
    if pid == 0:  # pragma: no cover - child process
        os.close(read_end)
        child = subprocess.Popen(
            ["sleep", "30"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            preexec_fn=child_lifetime.die_with_parent() if bound else None)
        os.write(write_end, str(child.pid).encode())
        os.close(write_end)
        time.sleep(30)
        os._exit(0)
    os.close(write_end)
    with os.fdopen(read_end) as handle:
        sleeper = int(handle.read())
    os.kill(pid, 9)  # SIGKILL: no finally, no atexit, exactly the orphan case
    os.waitpid(pid, 0)
    return sleeper


class ChildLifetimeTests(unittest.TestCase):
    def test_bound_child_is_terminated_when_the_supervisor_is_killed(self):
        sleeper = _spawn_in_dying_parent(bound=True)
        self.assertTrue(_gone(sleeper), "monitor child outlived its killed parent")

    def test_unbound_child_would_be_orphaned(self):
        # Control: proves the test above measures the death signal, not luck.
        sleeper = _spawn_in_dying_parent(bound=False)
        try:
            self.assertFalse(_gone(sleeper, timeout=0.4))
        finally:
            try:
                os.kill(sleeper, 9)
            except ProcessLookupError:
                pass

    def test_battery_and_drive_monitors_request_the_binding(self):
        seen = []

        class Proc:
            stdout = iter(())

            def terminate(self):
                pass

        def popen(argv, **kwargs):
            seen.append((argv, kwargs))
            return Proc()

        battery_watch.run(which=lambda n: f"/usr/bin/{n}", popen=popen, notify=lambda _a: None)
        bus = udisks_watch.GdbusBus("/usr/bin/gdbus", "/usr/bin/busctl", popen=popen)
        list(bus.signals())
        self.assertEqual([argv[1] for argv, _k in seen], ["monitor", "monitor"])
        for _argv, kwargs in seen:
            self.assertTrue(callable(kwargs.get("preexec_fn")), kwargs)


if __name__ == "__main__":
    unittest.main()
