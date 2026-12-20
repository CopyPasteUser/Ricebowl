"""Bind resident helper children to the RiceBowl supervisor's lifetime.

The supervisor runs the low-battery and removable-drive watchers as daemon
threads that block on ``gdbus monitor``. When the supervisor is ended by a
signal (logout, crash) the threads' ``finally: terminate()`` never runs and the
monitor keeps blocking on a quiet bus forever: 27 orphans had piled up over
several logins. ``PR_SET_PDEATHSIG`` makes the kernel send SIGTERM to the child
as soon as its parent thread is gone, whatever the reason.

Linux ties the death signal to the *thread* that started the child, so only
use this for children owned by a thread that lives as long as the child should
(the watcher threads run until the supervisor exits). Never use it for
applications the user launches. ``setpriv --pdeathsig`` is not used: on this
util-linux it did not deliver the signal in testing.
"""
from __future__ import annotations

import ctypes
import os
import signal
from collections.abc import Callable

PR_SET_PDEATHSIG = 1

try:
    _PRCTL = ctypes.CDLL(None, use_errno=True).prctl
    _PRCTL.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    _PRCTL.restype = ctypes.c_int
except (OSError, AttributeError):  # pragma: no cover - non-glibc platforms
    _PRCTL = None


def die_with_parent() -> Callable[[], None] | None:
    """``preexec_fn`` that makes the child get SIGTERM when this process dies.

    Returns ``None`` (no binding, the child still starts) when ``prctl`` is
    unavailable. The callable runs in the forked child before ``exec``: it only
    calls the pre-resolved ``prctl``, ``getppid`` and ``_exit``.
    """
    if _PRCTL is None:
        return None
    parent = os.getpid()
    prctl = _PRCTL

    def bind() -> None:
        prctl(PR_SET_PDEATHSIG, int(signal.SIGTERM), 0, 0, 0)
        if os.getppid() != parent:  # the supervisor died between fork and prctl
            os._exit(0)

    return bind
