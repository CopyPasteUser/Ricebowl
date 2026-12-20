"""Opt-in, session-memory Wayland clipboard history.

The watcher owns no clipboard selection: wl-paste --watch delivers changes
through a short-lived receiver. Nothing starts with the desktop by default.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
from pathlib import Path

MAX_TEXT_BYTES = 64 * 1024
MAX_ITEMS = 20
MAX_PINS = 5
MAX_SUBSCRIBERS = 8
MAX_EVENT_BYTES = 512
MAX_REQUEST_BYTES = 512 * 1024
ERROR_MESSAGES = {
    "unavailable": "RiceClip requires a private XDG runtime directory and Wayland session",
    "not_running": "RiceClip is not running; explicitly start 'ricebowl de clip --clip-op watch'",
    "already_running": "RiceClip already has a watcher for this Wayland display",
    "watch_unavailable": "RiceClip needs wl-paste --watch and compositor data-control support",
    "invalid_request": "Invalid RiceClip operation or history index",
    "stale_history": "RiceClip history changed; refresh the list before copying",
    "copy_unavailable": "Wayland clipboard copy requires wl-copy",
    "copy_failed": "Could not restore this RiceClip item to the clipboard",
    "pin_limit": "Only five clipboard entries can be pinned per session",
}


class ClipError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(ERROR_MESSAGES[code])


def socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    display = os.environ.get("WAYLAND_DISPLAY")
    if not runtime or not display:
        raise ClipError("unavailable")
    root = Path(runtime)
    try:
        info = root.lstat()
    except OSError as exc:
        raise ClipError("unavailable") from exc
    if not (root.is_absolute() and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid() and not info.st_mode & 0o077):
        raise ClipError("unavailable")
    digest = hashlib.sha256(display.encode("utf-8")).hexdigest()[:16]
    return root / f"ricebowl-clip-{digest}.sock"


class History:
    def __init__(self):
        self.items: list[str] = []
        self.pins: set[str] = set()
        self.paused = False
        # A per-watcher monotonic generation protects GUI list selections
        # against asynchronous clipboard ingestion/reordering.
        self.revision = 0
        self.session_id = secrets.token_hex(16)

    def handle(self, request: dict[str, object]) -> dict[str, object]:
        op = request.get("op")
        if op == "ingest":
            data = request.get("text")
            if (request.get("state") != "data" or not isinstance(data, str)
                    or len(data.encode("utf-8")) > MAX_TEXT_BYTES or "\x00" in data):
                return {"ok": True, "recorded": False}
            if self.paused or not data:
                return {"ok": True, "recorded": False}
            previous = self.items.copy()
            if data in self.items:
                self.items.remove(data)
            # Keep pinned entries as a stable prefix; new selections cannot
            # evict a favorite. Repeated copies of pinned text stay pinned.
            first_unpinned = sum(item in self.pins for item in self.items)
            self.items.insert(0 if data in self.pins else first_unpinned, data)
            del self.items[MAX_ITEMS:]
            if self.items != previous:
                self.revision += 1
            return {"ok": True, "recorded": True}
        if op == "subscribe":
            return {"ok": True, "session_id": self.session_id,
                    "revision": self.revision, "paused": self.paused,
                    "count": len(self.items)}
        if op == "status":
            return {"ok": True, "paused": self.paused, "count": len(self.items),
                    "revision": self.revision, "session_id": self.session_id,
                    "max_items": MAX_ITEMS, "max_text_bytes": MAX_TEXT_BYTES,
                    "pinned_count": len(self.pins), "max_pins": MAX_PINS,
                    "persistent": False}
        if op == "list":
            return {"ok": True, "revision": self.revision,
                    "session_id": self.session_id, "items": [
                {"index": index, "preview": item[:80], "characters": len(item),
                 "pinned": item in self.pins}
                for index, item in enumerate(self.items)]}
        if op == "clear":
            if self.items:
                self.items.clear()
                self.pins.clear()
                self.revision += 1
            return {"ok": True, "count": 0}
        if op in ("pause", "resume"):
            self.paused = op == "pause"
            return {"ok": True, "paused": self.paused}
        if op == "quit":
            # Same-UID only (peer credentials are checked); the watch loop stops after the reply.
            self.items.clear()
            self.pins.clear()
            return {"ok": True}
        if op in ("pin", "unpin"):
            # Unlike legacy index-only copy, pin mutations always require
            # a current GUI snapshot from this exact watcher incarnation.
            identity = request.get("session_id")
            revision = request.get("revision")
            index = request.get("index")
            if (type(identity) is not str or type(revision) is not int or revision < 0
                    or type(index) is not int):
                raise ClipError("invalid_request")
            if identity != self.session_id or revision != self.revision:
                raise ClipError("stale_history")
            if not 0 <= index < len(self.items):
                raise ClipError("invalid_request")
            item = self.items[index]
            already_pinned = item in self.pins
            if op == "pin" and not already_pinned:
                if len(self.pins) >= MAX_PINS:
                    raise ClipError("pin_limit")
                self.pins.add(item)
                self.items.pop(index)
                self.items.insert(0, item)
            elif op == "unpin" and already_pinned:
                self.pins.remove(item)
                self.items.pop(index)
                boundary = sum(other in self.pins for other in self.items)
                self.items.insert(boundary, item)
            else:
                return {"ok": True, "pinned": already_pinned,
                        "revision": self.revision, "selected_index": index}
            self.revision += 1
            return {"ok": True, "pinned": op == "pin",
                    "revision": self.revision,
                    "selected_index": self.items.index(item)}
        if op == "copy":
            # A restart resets numeric revisions; its random watcher ID must
            # also match, or a once-valid index could refer to different text.
            if "session_id" in request:
                identity = request["session_id"]
                if type(identity) is not str:
                    raise ClipError("invalid_request")
                if identity != self.session_id:
                    raise ClipError("stale_history")
            # Old CLI index-only copy remains supported. GUI clients send the
            # revision of their visible snapshot, failing closed if an ingest
            # has moved a row since it was shown.
            if "revision" in request:
                revision = request["revision"]
                if type(revision) is not int or revision < 0:
                    raise ClipError("invalid_request")
                if revision != self.revision:
                    raise ClipError("stale_history")
            index = request.get("index")
            if type(index) is not int or not 0 <= index < len(self.items):
                raise ClipError("invalid_request")
            copier = shutil.which("wl-copy")
            if not copier:
                raise ClipError("copy_unavailable")
            try:
                subprocess.run([copier, "--type", "text/plain;charset=utf-8"],
                               input=self.items[index].encode("utf-8"),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10, check=True)
            except (OSError, subprocess.SubprocessError) as exc:
                raise ClipError("copy_failed") from exc
            return {"ok": True, "copied_index": index}
        raise ClipError("invalid_request")


def _transact(connection: socket.socket, history: History) -> str | None:
    connection.settimeout(2)
    data = bytearray()
    while b"\n" not in data and len(data) <= MAX_REQUEST_BYTES:
        part = connection.recv(min(8192, MAX_REQUEST_BYTES + 1 - len(data)))
        if not part:
            break
        data.extend(part)
    request = None
    try:
        if len(data) > MAX_REQUEST_BYTES or not data.endswith(b"\n"):
            raise ClipError("invalid_request")
        request = json.loads(data.decode("utf-8"))
        if not isinstance(request, dict):
            raise ClipError("invalid_request")
        response = history.handle(request)
    except (ValueError, UnicodeError) as exc:
        code = exc.code if isinstance(exc, ClipError) else "invalid_request"
        response = {"ok": False, "error": code}
    connection.sendall(json.dumps(response, ensure_ascii=False).encode("utf-8") + b"\n")
    return request.get("op") if response.get("ok") and isinstance(request.get("op"), str) else None


def _prune_subscribers(subscribers: list[socket.socket]) -> list[socket.socket]:
    """Remove closed/invalid sockets; do not read or retain client payloads."""
    live = []
    for connection in subscribers:
        try:
            unexpected = connection.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
        except BlockingIOError:
            live.append(connection)
            continue
        except OSError:
            pass
        else:
            # EOF or unsolicited input; subscriptions are receive-only.
            del unexpected
        connection.close()
    return live


def _publish_state(subscribers: list[socket.socket], history: History,
                   *, privacy: bool) -> None:
    """Best-effort bounded notification; never expose clipboard previews."""
    message = json.dumps({
        "event": "privacy" if privacy else "state",
        "session_id": history.session_id, "revision": history.revision,
        "paused": history.paused, "count": len(history.items),
    }, separators=(",", ":")).encode("ascii") + b"\n"
    assert len(message) <= MAX_EVENT_BYTES
    live = []
    for connection in subscribers:
        try:
            if connection.send(message) == len(message):
                live.append(connection)
                continue
        except (BlockingIOError, OSError):
            pass
        connection.close()
    subscribers[:] = live


def _read_event_line(reader) -> dict[str, object]:
    """Read one bounded server message; EOF or corruption revokes GUI trust."""
    data = reader.readline(MAX_EVENT_BYTES + 1)
    if not data:
        raise ClipError("not_running")
    if len(data) > MAX_EVENT_BYTES or not data.endswith(b"\n"):
        raise ClipError("invalid_request")
    try:
        message = json.loads(data)
    except (UnicodeError, ValueError) as exc:
        raise ClipError("invalid_request") from exc
    if (not isinstance(message, dict)
            or type(message.get("revision")) is not int
            or message["revision"] < 0
            or type(message.get("count")) is not int
            or not 0 <= message["count"] <= MAX_ITEMS
            or type(message.get("paused")) is not bool
            or not isinstance(message.get("session_id"), str)
            or len(message["session_id"]) != 32
            or any(ch not in "0123456789abcdef" for ch in message["session_id"])):
        raise ClipError("invalid_request")
    return message


def open_event_subscription():
    """Open a same-UID read-only event stream; caller owns socket and reader."""
    path = socket_path()
    connection = socket.socket(socket.AF_UNIX)
    try:
        connection.settimeout(3)
        connection.connect(str(path))
        connection.sendall(b'{"op":"subscribe"}\n')
        reader = connection.makefile("rb")
        response = _read_event_line(reader)
        if response.get("ok") is not True:
            raise ClipError("invalid_request")
        connection.settimeout(None)  # wake only on watcher events / disconnect
        return connection, reader, response
    except Exception:
        connection.close()
        raise


def request(op: str, *, index: int | None = None, text: str | None = None,
            state: str | None = None, revision: int | None = None,
            session_id: str | None = None) -> dict[str, object]:
    path = socket_path()
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            # wl-copy has a bounded 10-second timeout at the server, so a
            # guarded copy needs longer than the usual 3-second socket read.
            connection.settimeout(12 if op == "copy" else 3)
            connection.connect(str(path))
            payload = {"op": op}
            if index is not None:
                payload["index"] = index
            if revision is not None:
                payload["revision"] = revision
            if session_id is not None:
                payload["session_id"] = session_id
            if text is not None:
                payload.update(text=text, state=state)
            connection.sendall(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
            answer = bytearray()
            while b"\n" not in answer and len(answer) < MAX_REQUEST_BYTES:
                part = connection.recv(8192)
                if not part:
                    break
                answer.extend(part)
            result = json.loads(answer.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ClipError("not_running") from exc
    if not isinstance(result, dict):
        raise ClipError("invalid_request")
    if not result.get("ok"):
        code = result.get("error")
        raise ClipError(code if isinstance(code, str) and code in ERROR_MESSAGES
                        else "invalid_request")
    return result


SENSITIVE_TYPES = ("x-kde-passwordmanagerhint", "application/x-kde-passwordmanagerhint")


def is_sensitive(types_output: str) -> bool:
    """True when the offered MIME types carry the password-manager hint (never recorded)."""
    return any(line.strip().lower() in SENSITIVE_TYPES for line in types_output.splitlines())


def _offered_types() -> str:
    command = shutil.which("wl-paste")
    if not command:
        return ""
    try:
        done = subprocess.run([command, "--list-types"], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=2, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def ingest() -> dict[str, object]:
    if os.environ.get("CLIPBOARD_STATE") != "data":
        return {"ok": True, "recorded": False}
    if is_sensitive(_offered_types()):
        return {"ok": True, "recorded": False}
    data = sys.stdin.buffer.read(MAX_TEXT_BYTES + 1)
    if len(data) > MAX_TEXT_BYTES:
        return {"ok": True, "recorded": False}
    try:
        return request("ingest", text=data.decode("utf-8"), state="data")
    except UnicodeError:
        return {"ok": True, "recorded": False}


def watch(*, on_ready=None) -> None:
    path = socket_path()
    command = shutil.which("wl-paste")
    if not command:
        raise ClipError("watch_unavailable")
    server = socket.socket(socket.AF_UNIX)
    watcher = None
    subscribers: list[socket.socket] = []
    original_termination = signal.getsignal(signal.SIGTERM)
    original_interrupt = signal.getsignal(signal.SIGINT)

    def stop(_signum, _frame):
        raise KeyboardInterrupt

    try:
        try:
            server.bind(str(path))
        except OSError as exc:
            raise ClipError("already_running") from exc
        os.chmod(path, 0o600)
        inode = path.lstat().st_ino
        server.listen(4)
        server.settimeout(0.5)
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        try:
            # The standalone .deb executes launcher.py from /usr/lib/ricebowl-wayland;
            # `python -m macrice` would not find that module from other CWDs.
            launcher = Path(__file__).resolve().parents[2] / "launcher.py"
            watcher = subprocess.Popen(
                [command, "--type", "text", "--watch", sys.executable, "-B",
                 str(launcher), "de", "clip", "--clip-op", "ingest"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise ClipError("watch_unavailable") from exc
        if on_ready:
            on_ready()
        history = History()
        while watcher.poll() is None:
            try:
                connection, _ = server.accept()
            except socket.timeout:
                continue
            retained = False
            try:
                if hasattr(socket, "SO_PEERCRED"):
                    import struct
                    _pid, uid, _gid = struct.unpack("3i", connection.getsockopt(
                        socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                    if uid != os.getuid():
                        continue
                op = _transact(connection, history)
                if op == "subscribe":
                    # A subscription never receives clipboard text. Maintain
                    # only a few nonblocking same-UID sockets; a stuck browser
                    # must never block the watcher or a lock/clear operation.
                    subscribers[:] = _prune_subscribers(subscribers)
                    if len(subscribers) < MAX_SUBSCRIBERS:
                        connection.setblocking(False)
                        subscribers.append(connection)
                        retained = True
                elif op == "quit":
                    raise KeyboardInterrupt
                elif op in ("pause", "clear", "resume"):
                    _publish_state(subscribers, history, privacy=op != "resume")
            except (OSError, TimeoutError):
                pass
            finally:
                if not retained:
                    connection.close()
        raise ClipError("watch_unavailable")
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, original_termination)
        signal.signal(signal.SIGINT, original_interrupt)
        if watcher is not None and watcher.poll() is None:
            watcher.terminate()
            try:
                watcher.wait(timeout=3)
            except subprocess.TimeoutExpired:
                watcher.kill()
                watcher.wait()
        for subscriber in subscribers:
            subscriber.close()
        server.close()
        try:
            if path.lstat().st_ino == locals().get("inode"):
                path.unlink()
        except FileNotFoundError:
            pass


_AUTOSTART_FILE = "meridian-clipboard-history.json"


def autostart_enabled() -> bool:
    """Owner switch: keep the clipboard history watcher running in the desktop session."""
    from . import preferences
    try:
        raw = preferences._checked_file(preferences._directory() / _AUTOSTART_FILE)
        value = json.loads(raw) if raw is not None and len(raw) <= 256 else None
    except (OSError, ValueError, preferences.PreferenceError):
        return False
    return (type(value) is dict and value.get("version") == 1
            and set(value) == {"version", "enabled"} and value["enabled"] is True)


def set_autostart(enabled: bool) -> None:
    from . import preferences
    if type(enabled) is not bool:
        raise ValueError("Clipboard history takes on or off")
    directory = preferences._directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022):
        raise ValueError("RiceBowl configuration directory is not private")
    import tempfile
    fd, temporary = tempfile.mkstemp(prefix=".meridian-clip-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump({"version": 1, "enabled": enabled}, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, directory / _AUTOSTART_FILE)
    finally:
        Path(temporary).unlink(missing_ok=True)


def is_running() -> bool:
    try:
        return bool(request("status").get("ok"))
    except (ClipError, OSError):
        return False


def start_detached() -> bool:
    """Start the watcher unless one runs. ``True`` if a new process was started."""
    if is_running() or not shutil.which("wl-paste"):
        return False
    launcher = Path(__file__).resolve().parents[2] / "launcher.py"
    try:
        subprocess.Popen([sys.executable, "-B", str(launcher), "de", "clip", "--clip-op", "watch"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


def stop_running() -> bool:
    """Ask a running watcher to forget everything and exit. ``True`` if one was running."""
    try:
        return bool(request("quit").get("ok"))
    except (ClipError, OSError):
        return False
