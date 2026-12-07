"""Event-driven wait for the Wayland session supervisor (no resident polling).

The supervisor used to wake every 0.2 s (5 wakeups per second) to look at its
children, its control socket and a few deadlines. Everything it looks at is
either a child process, a file descriptor or a point in time, so one
``epoll`` set can sleep until one of them changes:

* each child (panel, idle/lock watcher, optional services, autostart and other
  background children) through a **pidfd** (``os.pidfd_open``, Linux 5.3);
* POSIX **signals** (SIGTERM/SIGINT/logout) through ``signal.set_wakeup_fd``:
  the C-level handler writes one byte into a self-pipe, so a signal that
  arrives just before the sleep cannot be lost;
* the live-control socket and the output-watcher pipe, as plain readable fds;
* suspend/resume (and any other discontinuous realtime clock set) through a
  ``timerfd`` on ``CLOCK_REALTIME`` armed with ``TFD_TIMER_CANCEL_ON_SET``;
* the next deadline (output debounce, resume settle) as the select timeout.

A long ``BACKSTOP`` timeout exists only so that a missed notification is
repaired eventually; it is not a poll (one wakeup a minute).

Every wake runs the supervisor's complete, idempotent check (the same code the
timer tick used to run), so a spurious or coalesced wake is harmless and no
check depends on *which* source fired.

Safe fallback: if pidfd is missing, a wakeup fd is already owned, the caller is
not the main thread, or ``RICEBOWL_DE_SUPERVISOR_POLL=1`` is set, ``enabled``
is False and the callers keep the previous 0.2 s polling code unchanged. A
child that cannot be watched (no pid, ``pidfd_open`` failed) makes the wait
degrade to the old 0.2 s tick while it is present.
"""

from __future__ import annotations

import errno
import os
import selectors
import signal
from typing import Iterable

TICK = 0.2        # the previous polling interval, kept as the degraded cap
BACKSTOP = 60.0   # safety net for a missed notification; not a poll
POLL_ENV = "RICEBOWL_DE_SUPERVISOR_POLL"

_TFD_CLOEXEC, _TFD_NONBLOCK = 0o2000000, 0o4000
_TFD_TIMER_ABSTIME, _TFD_TIMER_CANCEL_ON_SET = 1, 2
_CLOCK_REALTIME = 0


class _ClockWatch:
    """A timerfd that turns readable when CLOCK_REALTIME is set discontinuously.

    The kernel cancels such timers on ``settimeofday``/``clock_settime`` and
    treats a resume from suspend as a clock set (``timerfd_resume``), which is
    what systemd's own clock-change detection relies on. The timer itself is
    armed at TIME_T_MAX and never expires. Needs a 64-bit ``time_t`` ABI
    (checked); anything unusual raises OSError and the caller falls back to
    the 0.2 s tick for resume detection.
    """

    def __init__(self) -> None:
        import ctypes
        if ctypes.sizeof(ctypes.c_long) != 8:
            raise OSError(errno.ENOSYS, "clock watch needs a 64-bit time_t")

        class Timespec(ctypes.Structure):
            _fields_ = [("tv_sec", ctypes.c_long), ("tv_nsec", ctypes.c_long)]

        class Itimerspec(ctypes.Structure):
            _fields_ = [("it_interval", Timespec), ("it_value", Timespec)]

        libc = ctypes.CDLL(None, use_errno=True)
        create, settime = libc.timerfd_create, libc.timerfd_settime
        create.argtypes, create.restype = [ctypes.c_int, ctypes.c_int], ctypes.c_int
        settime.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(Itimerspec),
                            ctypes.POINTER(Itimerspec)]
        settime.restype = ctypes.c_int
        self._ctypes, self._settime = ctypes, settime
        self._spec = Itimerspec(Timespec(0, 0), Timespec((1 << 63) - 1, 0))
        fd = create(_CLOCK_REALTIME, _TFD_CLOEXEC | _TFD_NONBLOCK)
        if fd < 0:
            raise OSError(ctypes.get_errno(), "timerfd_create failed")
        self.fd = fd
        try:
            self.rearm()
        except OSError:
            os.close(fd)
            raise

    def rearm(self) -> None:
        ctypes = self._ctypes
        for _ in range(3):
            if self._settime(self.fd, _TFD_TIMER_ABSTIME | _TFD_TIMER_CANCEL_ON_SET,
                             ctypes.byref(self._spec), None) == 0:
                return
            if ctypes.get_errno() != errno.ECANCELED:
                break
        raise OSError(ctypes.get_errno() or errno.EIO, "timerfd_settime failed")

    def acknowledge(self) -> None:
        """Consume the cancellation (the read fails with ECANCELED) and re-arm."""
        try:
            os.read(self.fd, 8)
        except OSError:
            pass  # ECANCELED is the expected outcome; EAGAIN is a spurious wake.
        self.rearm()

    def close(self) -> None:
        try:
            os.close(self.fd)
        except OSError:
            pass


class SupervisorWait:
    """One epoll set for children, signals, descriptors and a deadline."""

    def __init__(self, *, force_poll: bool | None = None) -> None:
        if force_poll is None:
            force_poll = os.environ.get(POLL_ENV) == "1"
        self._force_poll = force_poll
        self.enabled = False
        self.clock_watched = False
        self._selector: selectors.BaseSelector | None = None
        self._pipe: tuple[int, int] | None = None
        self._clock: _ClockWatch | None = None
        self._pidfds: dict[int, tuple[object, int]] = {}   # id(process) -> (process, pidfd)
        self._unwatched: set[int] = set()
        self._fds: dict[str, int] = {}                      # tag -> registered fd

    # -- lifecycle ---------------------------------------------------------
    def __enter__(self) -> "SupervisorWait":
        if self._force_poll or not hasattr(os, "pidfd_open"):
            return self
        try:
            os.close(os.pidfd_open(os.getpid()))
            selector = selectors.DefaultSelector()
        except (OSError, ValueError):
            return self
        read_end, write_end = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            previous = signal.set_wakeup_fd(write_end, warn_on_full_buffer=False)
        except (ValueError, OSError):  # not the main thread
            previous = None
        if previous != -1:
            if previous is not None:   # another owner: put it back, do not share
                signal.set_wakeup_fd(previous)
            os.close(read_end), os.close(write_end), selector.close()
            return self
        self._selector, self._pipe = selector, (read_end, write_end)
        selector.register(read_end, selectors.EVENT_READ, "signal")
        self.enabled = True
        return self

    def watch_clock(self) -> bool:
        """Also wake on suspend/resume and realtime clock steps (idempotent)."""
        if self.enabled and self._clock is None:
            try:
                self._clock = _ClockWatch()
                self._selector.register(self._clock.fd, selectors.EVENT_READ, "clock")
            except (OSError, ValueError, AttributeError, TypeError):
                if self._clock is not None:
                    self._clock.close()
                self._clock = None
        self.clock_watched = self._clock is not None
        return self.clock_watched

    def __exit__(self, *_exc: object) -> None:
        if self._pipe is not None:
            try:
                signal.set_wakeup_fd(-1)
            except (ValueError, OSError):
                pass
        for process, descriptor in list(self._pidfds.values()):
            self._drop_descriptor(descriptor)
        self._pidfds.clear()
        if self._clock is not None:
            self._clock.close()
            self._clock = None
        if self._pipe is not None:
            for descriptor in self._pipe:
                os.close(descriptor)
            self._pipe = None
        if self._selector is not None:
            self._selector.close()
            self._selector = None
        self.enabled = self.clock_watched = False

    # -- registration ------------------------------------------------------
    def _drop_descriptor(self, descriptor: int) -> None:
        try:
            self._selector.unregister(descriptor)
        except (KeyError, ValueError, OSError):
            pass
        try:
            os.close(descriptor)
        except OSError:
            pass

    @property
    def degraded(self) -> bool:
        """A child that cannot be watched is still polled at the old tick."""
        return bool(self._unwatched)

    def sync_processes(self, processes: Iterable[object | None]) -> bool:
        """Make the pidfd set equal to the unreaped children in *processes*.

        Returns True when every one of them is watched. Called before each
        sleep, so a child spawned or replaced since the last sleep is covered;
        a child that was already reaped is dropped.
        """
        wanted: dict[int, object] = {}
        for process in processes:
            if process is not None and getattr(process, "returncode", None) is None:
                wanted.setdefault(id(process), process)
        for key in [key for key in self._pidfds if key not in wanted]:
            self._drop_descriptor(self._pidfds.pop(key)[1])
        self._unwatched &= wanted.keys()
        for key, process in wanted.items():
            if key in self._pidfds or key in self._unwatched:
                continue
            descriptor = self._open_pidfd(process)
            if descriptor is None:
                self._unwatched.add(key)
                continue
            self._pidfds[key] = (process, descriptor)
            self._selector.register(descriptor, selectors.EVENT_READ, ("process", key))
        return not self._unwatched

    @staticmethod
    def _open_pidfd(process: object) -> int | None:
        pid = getattr(process, "pid", None)
        if type(pid) is not int or pid <= 0:
            return None
        try:
            descriptor = os.pidfd_open(pid)
        except OSError:
            return None
        # The pid may have been reaped (and reused) between the returncode
        # check and the open: only a still-unreaped child owns this pidfd.
        if getattr(process, "returncode", None) is not None:
            os.close(descriptor)
            return None
        return descriptor

    def sync_fd(self, tag: str, stream: object | None) -> bool:
        """Watch *stream* for readability under *tag*; None or a bad stream unwatches."""
        try:
            descriptor = stream.fileno() if stream is not None else None
        except (AttributeError, ValueError, OSError, TypeError):
            descriptor = None
        if type(descriptor) is not int:
            descriptor = None
        current = self._fds.get(tag)
        if current == descriptor:
            return descriptor is not None
        if current is not None:
            del self._fds[tag]
            try:
                self._selector.unregister(current)
            except (KeyError, ValueError, OSError):
                pass
        if descriptor is None:
            return False
        try:
            self._selector.register(descriptor, selectors.EVENT_READ, tag)
        except (KeyError, ValueError, OSError):
            return False
        self._fds[tag] = descriptor
        return True

    # -- waiting -----------------------------------------------------------
    def wait(self, timeout: float | None = None, *, tick: bool = False) -> set[str]:
        """Sleep until a watched source fires or *timeout* elapses.

        Returns the tags that fired ("signal", "clock", "process" and the tags
        given to ``sync_fd``); an empty set is a timeout or an interrupted
        sleep. ``tick=True`` or a degraded child set caps the sleep at the old
        0.2 s. A fired child is reaped here, so the next sync drops it.
        """
        limit = BACKSTOP if timeout is None else min(max(timeout, 0.0), BACKSTOP)
        if tick or self.degraded:
            limit = min(limit, TICK)
        fired: set[str] = set()
        for key, _events in self._selector.select(limit):
            data = key.data
            if data == "signal":
                self._drain_signals()
                fired.add("signal")
            elif data == "clock":
                self._clock.acknowledge()
                fired.add("clock")
            elif isinstance(data, tuple):
                self._reap(data[1])
                fired.add("process")
            else:
                fired.add(data)
        return fired

    def _drain_signals(self) -> None:
        try:
            while os.read(self._pipe[0], 512):
                pass
        except OSError:
            pass

    def _reap(self, key: int) -> None:
        process, descriptor = self._pidfds[key]
        try:
            process.poll()
        except OSError:
            pass
        if getattr(process, "returncode", None) is None:
            # Readable but not collectable: never spin on it, poll it at the tick.
            self._unwatched.add(key)
        del self._pidfds[key]
        self._drop_descriptor(descriptor)
