"""Switch connected monitors on or off, with the same timed rollback as modes.

A trial never leaves the desktop without a picture: at least one connected
monitor stays on, and the detached guard restores the earlier arrangement
unless the owner confirms it within eighteen seconds. The choice of the main
monitor is a name in the private configuration; the native shell reads it.
"""

from __future__ import annotations

import fcntl
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

if not __package__:  # Independent worker launched from an installed checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ricebowl import display_guard as guard
from ricebowl.de import display_mirror, display_presets, preferences, wayland_displays


_OFF_FILE = "ricespice-displays-off.json"
_PRIMARY_FILE = "primary-output"
_TOOL = "/usr/lib/ricebowl-wayland/bin/riceplate-native"


@dataclass(frozen=True)
class Connector:
    name: str
    enabled: bool
    description: str = ""


def _name(value: object) -> str:
    if type(value) is not str or not wayland_displays._SAFE_NAME.fullmatch(value):
        raise ValueError("Invalid monitor name")
    return value


def parse(text: str) -> tuple[Connector, ...]:
    """Every connected monitor, including those that are switched off."""
    if len(text) > 64 * 1024:
        raise ValueError("Monitor inventory is too large")
    found: list[list] = []
    for line in text.splitlines():
        match = wayland_displays._HEADER.fullmatch(line)
        if match:
            title = line[len(match[1]) + 2:-1].split(" (", 1)[0].strip()
            found.append([_name(match[1]), False, title[:80]])
        elif found and line.strip() == "Enabled: yes":
            found[-1][1] = True
    if len(found) > 8 or len({item[0] for item in found}) != len(found):
        raise ValueError("Invalid monitor inventory")
    return tuple(Connector(*item) for item in found)


def connectors(environ=None) -> tuple[Connector, ...]:
    if not wayland_displays._in_session(environ):
        raise RuntimeError("Display editor is restricted to an active RiceBowl labwc session")
    return parse(wayland_displays._run((), environ))


def _layout(environ=None) -> list[dict]:
    return [{"name": out.name, "mode": out.current_mode, "scale": out.scale,
             "x": out.position[0], "y": out.position[1], "transform": out.transform}
            for out in wayland_displays.inventory(environ)]


def _enable(name: str, x: int, y: int, environ=None) -> None:
    wayland_displays._run(("--output", name, "--on", "--pos", f"{x},{y}"), environ)


def _disable(name: str, environ=None) -> None:
    wayland_displays._run(("--output", name, "--off"), environ)


def _right_edge(layout: list[dict]) -> int:
    edges = [entry["x"] + (wayland_displays.logical_size(
        entry["mode"], entry["scale"], entry["transform"]) or (0, 0))[0] for entry in layout]
    return max(edges, default=0)


def _enabled(environ=None) -> set[str]:
    return {item.name for item in connectors(environ) if item.enabled}


def _switch(wanted: set[str], environ=None) -> None:
    """Turn monitors on first and off last, so one is always lit."""
    if not wanted:
        raise ValueError("At least one monitor must stay on")
    known = {item.name: item.enabled for item in connectors(environ)}
    if not wanted <= known.keys():
        raise ValueError("Monitor is no longer connected")
    for name in sorted(wanted):
        if not known[name]:
            _enable(name, _right_edge(_layout(environ)), 0, environ)
    if not wanted <= _enabled(environ):
        raise RuntimeError("Monitor did not switch on")
    for name in sorted(known.keys() - wanted):
        if known[name]:
            _disable(name, environ)
    if _enabled(environ) != wanted:
        raise RuntimeError("Monitor change could not be verified")


def _arrange(wanted: set[str], mirror: str | None) -> None:
    found = display_mirror.find(wayland_displays.inventory(), primary())
    # A copy left alone would keep the odd place and scale of a copy.
    if mirror is not None or (found and found[0] not in wanted):
        _extend()
    _switch(wanted)
    if mirror:
        _mirror(mirror, wanted)


def _repeat(name: str, mode: str, scale: float, position: tuple[int, int],
            environ=None) -> None:
    """Switch a monitor off and on again, now on the place of another one."""
    if name in _enabled(environ):
        _disable(name, environ)
    wayland_displays._run(("--output", name, "--on", "--mode", mode, "--scale", str(scale),
                           "--pos", f"{position[0]},{position[1]}", "--transform", "normal"),
                          environ)


def _mirror(source: str, wanted: set[str], environ=None) -> None:
    """Let every other wanted monitor show what ``source`` shows."""
    for name in sorted(wanted - {source}):
        outputs = {out.name: out for out in wayland_displays.inventory(environ)}
        mode, scale, position = display_mirror.place(outputs[source], outputs[name])
        _repeat(name, mode, scale, position, environ)
        shown = {out.name: out for out in wayland_displays.inventory(environ)}
        if name not in shown or not wayland_displays._matches(
                name, mode, scale, position, "normal"):
            raise RuntimeError("Mirroring could not be verified")


def _extend(environ=None) -> None:
    """Give every repeating monitor its own place again, to the right."""
    found = display_mirror.find(wayland_displays.inventory(environ), primary())
    for name in found[1] if found else ():
        rest = [entry for entry in _layout(environ) if entry["name"] != name]
        mode = next(entry["mode"] for entry in _layout(environ) if entry["name"] == name)
        wayland_displays._set(name, mode, 1.0, (_right_edge(rest), 0), environ)


def settle_mirrors(environ=None) -> None:
    """After a layout was put back in any order: the original comes first."""
    outputs = wayland_displays.inventory(environ)
    found = display_mirror.find(outputs, primary())
    for out in outputs:
        if found and out.name in found[1]:
            _repeat(out.name, out.current_mode, out.scale, out.position, environ)


def _restore(baseline: list[dict]) -> None:
    before = {entry["name"] for entry in baseline}
    known = {item.name: item.enabled for item in connectors()}
    for entry in baseline:
        if entry["name"] not in known:
            continue
        if not known[entry["name"]]:
            _enable(entry["name"], entry["x"], entry["y"])
        transform = entry["transform"]
        wayland_displays._set(entry["name"], entry["mode"], entry["scale"],
                              (entry["x"], entry["y"]), transform=transform)
    if before & known.keys():
        for name in known.keys() - before:
            if known[name]:
                _disable(name)
    settle_mirrors()


def begin(wanted: set[str], mirror: str | None = None) -> guard.DisplayChange:
    """Try the given set of active monitors; never commits by itself.

    ``mirror`` names the monitor all others repeat; "" ends the mirroring.
    """
    wanted = {_name(name) for name in wanted}
    current = connectors()
    known = {item.name for item in current}
    if not wanted:
        raise ValueError("At least one monitor must stay on")
    if not wanted <= known:
        raise ValueError("Monitor is no longer connected")
    if mirror and (_name(mirror) not in wanted or len(wanted) < 2):
        raise ValueError("Mirroring needs two monitors")
    if mirror is None and wanted == {item.name for item in current if item.enabled}:
        raise ValueError("Monitor settings are already selected")
    change = guard.DisplayChange(secrets.token_hex(16), wayland_displays.runtime_root())
    guard._write_new(guard._request_path(change), {
        "version": 1, "baseline": _layout(), "wanted": sorted(wanted), "mirror": mirror})
    try:
        subprocess.Popen((sys.executable, str(Path(__file__).resolve()), "--worker",
                          str(change.root), change.token), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
    except OSError as exc:
        guard._request_path(change).unlink(missing_ok=True)
        raise RuntimeError("Could not start the independent monitor guard") from exc
    return change


def _request(change: guard.DisplayChange) -> tuple[list[dict], set[str], str | None]:
    path = guard._request_path(change)
    if path.is_symlink() or path.stat().st_size > 4096:
        raise ValueError("Unsafe monitor request")
    record = json.loads(path.read_text(encoding="utf-8"),
                        object_pairs_hook=guard._unique_record)
    if (type(record) is not dict or set(record) - {"mirror"} != {"version", "baseline", "wanted"}
            or type(record["version"]) is not int or record["version"] != 1
            or type(record["baseline"]) is not list or type(record["wanted"]) is not list):
        raise ValueError("Unsupported monitor request")
    baseline = []
    for entry in record["baseline"]:
        if type(entry) is not dict or type(entry.get("transform")) is not str:
            raise ValueError("Invalid monitor request")
        transform = entry["transform"]
        if not wayland_displays._TRANSFORM.fullmatch("Transform: " + transform):
            raise ValueError("Invalid monitor rotation request")
        plain = {key: value for key, value in entry.items() if key != "transform"}
        baseline.append({**display_presets._validated([plain])[0], "transform": transform})
    wanted = {_name(name) for name in record["wanted"]}
    mirror = record.get("mirror")
    if not baseline or not wanted or (mirror and _name(mirror) not in wanted):
        raise ValueError("Invalid monitor request")
    return baseline, wanted, mirror


def run_worker(change: guard.DisplayChange) -> int:
    baseline, wanted, mirror = _request(change)
    lock_fd = os.open(change.root / "change.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, "rb") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            guard._write_state(change, "failed", "Another monitor change is pending")
            return 1
        if _layout() != baseline:
            guard._write_state(change, "failed", "Monitor changed; no change applied")
            guard._request_path(change).unlink(missing_ok=True)
            return 1
        stopped = [False]

        def stop(_signal, _frame):
            stopped[0] = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGHUP, stop)
        kept = False
        try:
            guard._write_state(change, "starting", "Trying new monitor settings")
            _arrange(wanted, mirror)
            guard._write_state(change, "pending", "Confirm within 18 seconds or rollback")
            deadline = time.monotonic() + guard.TIMEOUT_SECONDS
            while time.monotonic() < deadline and not stopped[0]:
                if guard._keep_requested(change):
                    guard._write_state(change, "kept", "Monitor settings confirmed")
                    kept = True
                    return 0
                time.sleep(0.12)
        except (OSError, RuntimeError, ValueError) as exc:
            guard._write_state(change, "starting", str(exc))
        finally:
            if not kept:
                try:
                    _restore(baseline)
                    if _layout() != baseline:
                        raise RuntimeError("Display rollback could not be verified")
                    guard._write_state(change, "reverted", "Original monitor settings restored")
                except (OSError, RuntimeError, ValueError) as exc:
                    guard._write_state(change, "revert-failed", str(exc))
            guard._keep_path(change).unlink(missing_ok=True)
            guard._request_path(change).unlink(missing_ok=True)
    return 1


# --- remembered choices ---------------------------------------------------------

def _write_private(name: str, body: bytes) -> None:
    directory, lock_fd = display_presets._directory_lock()
    with os.fdopen(lock_fd, "rb") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        fd, temporary = tempfile.mkstemp(prefix=".ricespice-displays-", dir=directory)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, directory / name)
        finally:
            Path(temporary).unlink(missing_ok=True)


def load_off() -> tuple[str, ...]:
    """Monitors the owner keeps switched off together with the saved layout."""
    raw = preferences._checked_file(preferences._directory() / _OFF_FILE)
    if raw is None:
        return ()
    try:
        data = json.loads(raw, object_pairs_hook=preferences._unique_json_object)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid saved monitor JSON") from exc
    if (type(data) is not dict or set(data) != {"version", "off"} or data["version"] != 1
            or type(data["off"]) is not list or len(data["off"]) > 8):
        raise ValueError("Unsupported saved monitor format")
    return tuple(_name(name) for name in data["off"])


def save_off(names) -> None:
    checked = sorted({_name(name) for name in names})
    if checked or load_off():
        _write_private(_OFF_FILE, json.dumps({"version": 1, "off": checked}).encode("utf-8"))


def save_layout(*, expected: list[dict]) -> list[dict]:
    """Remember active monitors, their arrangement and which ones are off."""
    off = [item.name for item in connectors() if not item.enabled]
    entries = display_presets.save(
        display_presets.from_outputs(wayland_displays.inventory()), expected=expected)
    save_off(off)
    return entries


def forget_layout(*, expected: list[dict]) -> None:
    display_presets.save([], expected=expected)
    save_off(())


def apply_off_at_login(saved: list[dict], environ=None) -> tuple[str, ...]:
    """Switch the remembered monitors off when exactly the saved set is connected.

    Returns the names switched off now. Any other set of monitors, such as the
    laptop without its external screen, is left alone so nothing stays dark.
    """
    off = set(load_off())
    active = {entry["name"] for entry in saved}
    if not off or not active or off & active:
        return ()
    known = {item.name: item.enabled for item in connectors(environ)}
    if known.keys() != off | active or not all(known[name] for name in active):
        return ()
    done = []
    for name in sorted(off):
        if known[name]:
            _disable(name, environ)
            done.append(name)
    return tuple(done)


def primary() -> str | None:
    """The chosen main monitor, or None while the compositor decides."""
    raw = preferences._checked_file(preferences._directory() / _PRIMARY_FILE)
    if raw is None:
        return None
    try:
        return _name(raw.decode("ascii").rstrip("\n"))
    except (UnicodeError, ValueError):
        return None


def set_primary(name: str | None) -> None:
    """Remember the main monitor and let the running shell move there."""
    if name is None:
        (preferences._directory() / _PRIMARY_FILE).unlink(missing_ok=True)
    else:
        _write_private(_PRIMARY_FILE, (_name(name) + "\n").encode("ascii"))
    tool = shutil.which("riceplate-native") or _TOOL
    try:
        done = subprocess.run((tool, "--desktop-command", "reload-outputs"), timeout=5,
                              check=False, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Saved; the main monitor changes at the next login") from exc
    if done.returncode:
        raise RuntimeError("Saved; the main monitor changes at the next login")


def main(args: list[str]) -> int:
    if len(args) != 3 or args[0] != "--worker" or not wayland_displays._in_session():
        return 2
    try:
        root = wayland_displays.runtime_root()
        if root != Path(args[1]):
            return 2
        return run_worker(guard.DisplayChange(args[2], root))
    except (OSError, RuntimeError, ValueError) as exc:
        try:
            guard._write_state(guard.DisplayChange(args[2], root), "failed", str(exc))
        except (OSError, ValueError, UnboundLocalError):
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
