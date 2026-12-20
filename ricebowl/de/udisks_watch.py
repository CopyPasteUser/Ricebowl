"""Event-driven removable-drive balloons from udisks2 (P1-6, no polling).

One resident process blocks on ``gdbus monitor`` for the udisks2
``InterfacesAdded`` / ``InterfacesRemoved`` signals. A newly plugged USB stick
or card (a filesystem on a removable drive; never a system or hidden volume)
gets one balloon "Removable drive detected" (German: "Wechseldatenträger erkannt") with Open and Eject. Open mounts
through udisks when needed and then opens the folder; Eject unmounts and asks
the drive to eject or power off, and reports a refusal (busy, denied) as is.

Everything real goes through the small ``Bus`` interface so tests can supply a
fake. The real bus uses ``gdbus`` (signals) and ``busctl --json`` (property
reads and method calls); each is one short-lived child per event, never a
timer. Without them the watcher says so once and exits.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from . import child_lifetime, helpers, session_text

SERVICE = "org.freedesktop.UDisks2"
ROOT = "/org/freedesktop/UDisks2"
DRIVES_STATE_FILE = "ricebowl-removable-drives.json"
MAX_DRIVES_STATE_BYTES = 16 * 1024
_BLOCK_PATH_RE = re.compile(r"\A/org/freedesktop/UDisks2/block_devices/[A-Za-z0-9_]{1,64}\Z")
_SIGNAL = re.compile(r"ObjectManager\.(InterfacesAdded|InterfacesRemoved) \(objectpath "
                     r"'(/org/freedesktop/UDisks2/block_devices/[A-Za-z0-9_]+)'")
_PROP_SIGNAL = re.compile(
    r"(/org/freedesktop/UDisks2/block_devices/[A-Za-z0-9_]+): "
    r"org\.freedesktop\.DBus\.Properties\.PropertiesChanged \('org\.freedesktop\.UDisks2\.Filesystem',")
_INTERFACE = re.compile(r"org\.freedesktop\.UDisks2\.[A-Za-z]+")
TITLE = "Removable drive detected"  # msgid; shown through session_text.tr


class BusError(RuntimeError):
    """A udisks call failed; the message is shown to the user as is."""


class Bus(Protocol):
    def signals(self) -> Iterator[tuple[str, str, list[str]]]: ...
    def get_all(self, path: str, interface: str) -> dict[str, Any]: ...
    def call(self, path: str, interface: str, method: str) -> Any: ...


def parse_signals(lines: Iterable[str]) -> Iterator[tuple[str, str, list[str]]]:
    """``gdbus monitor`` lines to (``added``/``removed``/``changed``, block path, interfaces)."""
    for line in lines:
        match = _SIGNAL.search(line)
        if match:
            kind = "added" if match.group(1) == "InterfacesAdded" else "removed"
            yield kind, match.group(2), sorted(set(_INTERFACE.findall(line)))
            continue
        prop = _PROP_SIGNAL.search(line)
        if prop:
            yield "changed", prop.group(1), [SERVICE + ".Filesystem"]


def _plain(value: Any) -> Any:
    """busctl ``--json`` ``{"type", "data"}`` values to plain Python."""
    if isinstance(value, dict) and set(value) == {"type", "data"}:
        data = _plain(value["data"])
        if value["type"] == "ay" and isinstance(data, list):
            return bytes(data).rstrip(b"\0").decode("utf-8", "replace")
        if value["type"] == "aay" and isinstance(data, list):
            return [bytes(item).rstrip(b"\0").decode("utf-8", "replace") if isinstance(item, list)
                    else item for item in data]
        return data
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


class GdbusBus:
    """The real system bus through gdbus and busctl; no Python D-Bus binding needed."""

    def __init__(self, gdbus: str, busctl: str,
                 popen: Callable[..., subprocess.Popen] = subprocess.Popen,
                 run: Callable[..., subprocess.CompletedProcess] = subprocess.run):
        self._gdbus, self._busctl, self._popen, self._run = gdbus, busctl, popen, run
        self._monitor: subprocess.Popen | None = None

    def signals(self) -> Iterator[tuple[str, str, list[str]]]:
        self._monitor = self._popen(
            [self._gdbus, "monitor", "--system", "--dest", SERVICE, "--object-path", ROOT],
            stdout=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL,
            preexec_fn=child_lifetime.die_with_parent())
        try:
            yield from parse_signals(self._monitor.stdout)
        finally:
            self._monitor.terminate()

    def _busctl_call(self, *args: str) -> Any:
        try:
            done = self._run([self._busctl, "--system", "--json=short", "call", SERVICE, *args],
                             capture_output=True, text=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            raise BusError(str(exc)) from exc
        if done.returncode != 0:
            raise BusError((done.stderr.strip().splitlines() or ["udisks call failed"])[-1])
        try:
            data = json.loads(done.stdout)["data"]
        except (ValueError, KeyError, TypeError) as exc:
            raise BusError("unreadable udisks reply") from exc
        return _plain(data)

    def get_all(self, path: str, interface: str) -> dict[str, Any]:
        data = self._busctl_call(path, "org.freedesktop.DBus.Properties", "GetAll", "s", interface)
        return data[0] if data and isinstance(data[0], dict) else {}

    def call(self, path: str, interface: str, method: str) -> Any:
        return self._busctl_call(path, interface, method, "a{sv}", "0")

    def list_block_paths(self) -> list[str]:
        """List existing udisks2 block device paths once at watcher startup."""
        try:
            data = self._busctl_call(ROOT, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
        except BusError:
            return []
        if not data or not isinstance(data[0], dict):
            return []
        return sorted(path for path in data[0] if _BLOCK_PATH_RE.fullmatch(str(path)))


@dataclass(frozen=True)
class Volume:
    path: str
    label: str
    size: int
    drive: str
    mountpoints: tuple[str, ...]


def describe(bus: Bus, path: str) -> Volume | None:
    """The volume at a block device path when it is a removable filesystem, else None."""
    try:
        block = bus.get_all(path, SERVICE + ".Block")
        if (block.get("IdUsage") != "filesystem" or block.get("HintSystem")
                or block.get("HintIgnore")):
            return None
        drive_path = str(block.get("Drive", "/"))
        drive = bus.get_all(drive_path, SERVICE + ".Drive") if drive_path != "/" else {}
        if not (drive.get("Removable") or drive.get("ConnectionBus") == "usb"):
            return None
        filesystem = bus.get_all(path, SERVICE + ".Filesystem")
    except BusError:
        return None
    label = str(block.get("IdLabel") or "") or str(drive.get("Model") or "") \
        or session_text.tr("Removable drive")
    return Volume(path, label, int(block.get("Size") or 0), drive_path,
                  tuple(str(item) for item in filesystem.get("MountPoints", []) if item))


def size_text(size: int) -> str:
    if size <= 0:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            text = session_text.decimal(f"{value:.1f}").removesuffix(session_text.decimal(".0")) \
                if unit != "B" and value < 100 else f"{value:.0f}"
            return f"{text} {unit}"
        value /= 1000
    return ""


def open_volume(bus: Bus, volume: Volume, opener: Callable[[str], object]) -> str:
    """Mount through udisks when needed, then open the folder. Returns the mount point."""
    current = describe(bus, volume.path)
    mountpoints = current.mountpoints if current else volume.mountpoints
    if mountpoints:
        point = mountpoints[0]
    else:
        point = str(bus.call(volume.path, SERVICE + ".Filesystem", "Mount")[0])
    opener(point)
    return point


def eject_volume(bus: Bus, volume: Volume) -> str:
    """Unmount, then eject or power off the drive. Returns what happened, in the session language."""
    current = describe(bus, volume.path)
    if current is not None and current.mountpoints:
        bus.call(volume.path, SERVICE + ".Filesystem", "Unmount")
    if volume.drive != "/":
        drive = bus.get_all(volume.drive, SERVICE + ".Drive")
        if drive.get("Ejectable"):
            bus.call(volume.drive, SERVICE + ".Drive", "Eject")
        elif drive.get("CanPowerOff"):
            bus.call(volume.drive, SERVICE + ".Drive", "PowerOff")
    return session_text.trf("{label} can now be removed.", label=volume.label)


def write_mounted_drives_state(volumes: Iterable[Volume],
                               runtime_dir: str | Path | None = None) -> Path | None:
    """Atomically publish currently mounted removable drives for desktop icons (0600)."""
    raw = os.environ.get("XDG_RUNTIME_DIR", "") if runtime_dir is None else str(runtime_dir)
    if not raw:
        return None
    root = Path(raw)
    if not root.is_absolute():
        return None
    try:
        info = os.lstat(root)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            return None
    except OSError:
        return None
    rows = []
    for vol in sorted(volumes, key=lambda v: (v.label.lower(), v.path)):
        if not vol.mountpoints or not _BLOCK_PATH_RE.fullmatch(vol.path):
            continue
        point = vol.mountpoints[0]
        if not point.startswith("/"):
            continue
        rows.append({
            "path": vol.path,
            "label": vol.label[:80],
            "mountpoint": point,
            "size": max(0, int(vol.size)),
        })
        if len(rows) >= 16:
            break
    payload = (json.dumps({"version": 1, "drives": rows}, ensure_ascii=False) + "\n").encode("utf-8")
    if len(payload) > MAX_DRIVES_STATE_BYTES:
        return None
    target = root / DRIVES_STATE_FILE
    fd, tmp_name = tempfile.mkstemp(prefix=".ricebowl-drives-", dir=root)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
        os.replace(tmp_name, target)
    except OSError:
        if os.path.lexists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        return None
    return target


def eject_by_path(path: str, which: Callable[[str], str | None] = shutil.which) -> tuple[bool, str]:
    """Unmount and eject one validated removable block device via udisks2."""
    if not _BLOCK_PATH_RE.fullmatch(path):
        return False, "Invalid udisks2 block device path"
    gdbus, busctl = which("gdbus"), which("busctl")
    if not gdbus or not busctl:
        return False, "udisks2 tools (gdbus/busctl) are not installed"
    bus = GdbusBus(gdbus, busctl)
    volume = describe(bus, path)
    if volume is None:
        return False, "Removable drive is no longer available"
    try:
        return True, eject_volume(bus, volume)
    except BusError as exc:
        return False, str(exc)


def watch(bus: Bus, notify: Callable[[str, str, list[str]], str | None],
          opener: Callable[[str], object], *,
          spawn: Callable[[Callable[[], None]], object] | None = None,
          say: Callable[[str, str], object] | None = None,
          on_mounted_change: Callable[[list[Volume]], object] | None = None,
          on_sound: Callable[[str], object] | None = None) -> None:
    """Balloon once per plugged removable volume until the signal stream ends.

    ``notify(title, body, actions)`` blocks until the balloon closes and
    returns the chosen action key (or None); each runs on its own daemon
    thread so a lingering balloon never delays the next plug event.
    """
    if spawn is None:
        def spawn(target: Callable[[], None]) -> object:
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            return thread
    if say is None:
        def say(title: str, body: str) -> None:
            notify(title, body, [])

    mounted: dict[str, Volume] = {}

    def sound(event: str) -> None:
        # A sound must never interrupt the watcher.
        if on_sound is not None:
            try:
                on_sound(event)
            except Exception:  # noqa: BLE001
                pass

    def publish() -> None:
        if on_mounted_change is not None:
            on_mounted_change(list(mounted.values()))

    list_paths = getattr(bus, "list_block_paths", None)
    if callable(list_paths):
        for initial_path in list_paths():
            vol = describe(bus, initial_path)
            if vol is not None and vol.mountpoints:
                mounted[initial_path] = vol
        publish()

    def balloon(volume: Volume) -> None:
        body = volume.label + (f" ({size_text(volume.size)})" if volume.size else "")
        choice = notify(session_text.tr(TITLE), body,
                        [f"open={session_text.tr('Open')}", f"eject={session_text.tr('Eject')}"])
        try:
            if choice == "open":
                open_volume(bus, volume, opener)
            elif choice == "eject":
                say(session_text.tr("Removable drive"), eject_volume(bus, volume))
        except (BusError, OSError, IndexError, TypeError) as exc:
            template = "Open failed: {error}" if choice == "open" else "Eject failed: {error}"
            say(session_text.tr("Removable drive"), session_text.trf(template, error=exc))

    seen: set[str] = set()
    for kind, path, interfaces in bus.signals():
        if kind == "removed":
            was_seen = path in seen
            seen.discard(path)
            if mounted.pop(path, None) is not None:
                publish()
                sound("device-out")
            elif was_seen:
                sound("device-out")
        elif kind == "changed":
            volume = describe(bus, path)
            if volume is not None and volume.mountpoints:
                if mounted.get(path) != volume:
                    mounted[path] = volume
                    publish()
            elif mounted.pop(path, None) is not None:
                publish()
        elif SERVICE + ".Filesystem" in interfaces and path not in seen:
            volume = describe(bus, path)
            if volume is not None:
                seen.add(path)
                if volume.mountpoints:
                    mounted[path] = volume
                    publish()
                sound("device-in")
                spawn(lambda volume=volume: balloon(volume))


def run(which: Callable[[str], str | None] = shutil.which,
        popen: Callable[..., subprocess.Popen] = subprocess.Popen) -> int:
    gdbus, busctl, send = which("gdbus"), which("busctl"), which("notify-send")
    missing = [name for name, found in (("libglib2.0-bin (gdbus)", gdbus),
                                        ("systemd (busctl)", busctl),
                                        ("libnotify-bin (notify-send)", send)) if not found]
    if missing:
        print("RiceBowl: removable-drive balloons unavailable: install " + ", ".join(missing),
              file=sys.stderr)
        return 3

    def notify(title: str, body: str, actions: list[str]) -> str | None:
        argv = [send, "--app-name=RiceBowl", "--icon=drive-removable-media"]
        if actions:
            argv.append("--wait")
            argv += [f"--action={item}" for item in actions]
        try:
            done = subprocess.run([*argv, title, body], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=3600, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip() or None if actions else None

    def opener(point: str) -> None:
        # gio, then xdg-open, or the user's choice: the validated helper table.
        try:
            argv = helpers.open_target(point, which=which)
        except helpers.HelperError as exc:
            raise OSError(session_text.tr("Neither gio nor xdg-open is installed")) from exc
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True)

    from . import rice_sounds
    watch(GdbusBus(gdbus, busctl, popen), notify, opener,
          on_mounted_change=write_mounted_drives_state,
          on_sound=lambda event: rice_sounds.play(event))
    print("RiceBowl: udisks2 monitor ended (udisks2 not running or unreachable); "
          "removable-drive balloons stopped", file=sys.stderr)
    return 1
