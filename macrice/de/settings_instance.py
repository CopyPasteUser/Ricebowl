"""One Control Panel window per user session (P1-11).

The first ``ricebowl de settings`` process holds an exclusive lock and listens
on a private Unix socket in ``XDG_RUNTIME_DIR``. A later request (a tray icon,
the Start menu, ``--page network``) connects, sends one validated page name and
exits; the open window is re-pointed and raised. Nothing is executed from the
message: the only accepted payload is a page ID from the caller's allowlist.

If the runtime directory is missing or unsafe the guard is simply absent and
the caller opens a window as it always did.
"""
from __future__ import annotations

import fcntl
import json
import os
import socket
import stat
import struct
import time
from pathlib import Path
from typing import Callable

_NAME = "ricebowl-control-panel"
_MAX_REQUEST = 256
_FORWARD_WAIT_S = 3.0


def _runtime_dir() -> Path | None:
    raw = os.environ.get("XDG_RUNTIME_DIR")
    if not raw or not os.path.isabs(raw):
        return None
    path = Path(raw)
    try:
        info = path.lstat()
    except OSError:
        return None
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077):
        return None
    return path


class Instance:
    """Either the owner of the single window (``server``) or a forwarder."""

    def __init__(self, directory: Path):
        self.lock_path = directory / f"{_NAME}.lock"
        self.socket_path = directory / f"{_NAME}.sock"
        self._lock_fd: int | None = None
        self.server: socket.socket | None = None

    # -- owner side ----------------------------------------------------------

    def try_own(self) -> bool:
        """Take the lock and listen. False when another window already owns it."""
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        self._lock_fd = fd
        try:
            self.socket_path.unlink()  # stale socket of a crashed owner
        except FileNotFoundError:
            pass
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        try:
            old = os.umask(0o177)
            try:
                server.bind(str(self.socket_path))
            finally:
                os.umask(old)
            server.listen(4)
            server.setblocking(False)
        except OSError:
            server.close()
            self.release()
            raise
        self.server = server
        return True

    def handle_ready(self, handler: Callable[[str], bool], *, limit: int = 8) -> int:
        """Accept pending clients; ``handler(page)`` returns whether it was shown.

        Each client is answered ``ok`` or ``unavailable`` so a forwarder can
        tell the user the truth. Returns the number of requests served.
        """
        served = 0
        while self.server is not None and served < limit:
            try:
                client, _addr = self.server.accept()
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break
            served += 1
            with client:
                client.settimeout(0.5)
                reply = b"error"
                try:
                    uid = struct.unpack("3i", client.getsockopt(
                        socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))[1]
                    if uid != os.geteuid():
                        continue
                    raw = client.recv(_MAX_REQUEST + 1)
                    page = _parse(raw)
                    reply = b"ok" if page is not None and handler(page) else b"unavailable"
                except (OSError, ValueError):
                    pass
                try:
                    client.sendall(reply)
                except OSError:
                    pass
        return served

    def release(self) -> None:
        if self.server is not None:
            try:
                self.server.close()
            finally:
                self.server = None
            try:
                self.socket_path.unlink()
            except OSError:
                pass
        if self._lock_fd is not None:
            os.close(self._lock_fd)
            self._lock_fd = None

    # -- forwarder side ------------------------------------------------------

    def forward(self, page: str, *, wait: float = _FORWARD_WAIT_S) -> str | None:
        """Ask the owner to show ``page``. ``None`` when no owner answered."""
        deadline = time.monotonic() + wait
        payload = json.dumps({"page": page}).encode("ascii")
        while True:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC) as client:
                    client.settimeout(1.0)
                    client.connect(str(self.socket_path))
                    client.sendall(payload)
                    answer = client.recv(32).decode("ascii", "replace")
                    return answer if answer in ("ok", "unavailable") else None
            except OSError:
                # The owner holds the lock but may not be listening yet.
                if time.monotonic() >= deadline:
                    return None
                time.sleep(0.05)


def _parse(raw: bytes) -> str | None:
    if len(raw) > _MAX_REQUEST:
        return None
    try:
        data = json.loads(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return None
    page = data.get("page") if isinstance(data, dict) else None
    return page if type(page) is str and page.isidentifier() and len(page) <= 32 else None


def acquire() -> Instance | None:
    """The guard for this user session, or None when it cannot be created."""
    directory = _runtime_dir()
    return Instance(directory) if directory is not None else None
