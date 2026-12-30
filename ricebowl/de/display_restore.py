"""All-output RiceSpice preset trial with an independent, all-or-nothing rollback.

A saved layout is never trusted without comparing it with the live enabled
outputs and their advertised modes. The detached guard rolls *every* touched
output back unless the user explicitly confirms within eighteen seconds.
"""

from __future__ import annotations

import fcntl
import json
import os
import secrets
import signal
import stat
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

if not __package__:  # Independent worker launched from an installed checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ricebowl import display_guard as guard
from ricebowl.de import display_mirror, display_power, display_presets, wayland_displays


def _by_name(entries: list[dict]) -> dict[str, dict]:
    return {entry["name"]: entry for entry in entries}


def _copies(target: list[dict], current: dict[str, wayland_displays.Output]) -> tuple[str, ...]:
    """The monitors that only repeat another one in the wanted layout."""
    wanted = [replace(current[entry["name"]], current_mode=entry["mode"], scale=entry["scale"],
                      position=(entry["x"], entry["y"])) for entry in target]
    found = display_mirror.find(wanted, display_power.primary())
    return found[1] if found else ()


def plan(saved: list[dict], outputs: tuple[wayland_displays.Output, ...]
         ) -> tuple[list[dict], list[dict]]:
    """Validate the complete enabled topology before returning a restore plan."""
    target = display_presets._validated(saved)
    baseline = display_presets.from_outputs(outputs)
    if (not target or len(target) != len(baseline)
            or _by_name(target).keys() != _by_name(baseline).keys()):
        raise ValueError("Saved layout does not match the connected enabled monitors")
    current = {output.name: output for output in outputs}
    copies = _copies(target, current)
    for entry in target:
        actual = current[entry["name"]]
        if entry["name"] in copies and entry["mode"] in actual.modes:
            continue  # its scale follows from the monitor it repeats
        # Reuse the same advertised-mode / supported-scale checks as a single
        # guarded output trial. Never enable a disconnected monitor.
        wayland_displays._validated(entry["name"], entry["mode"], entry["scale"], outputs)
        if entry["mode"] not in actual.modes:
            raise ValueError("Saved monitor mode is no longer available")
    if _by_name(target) == _by_name(baseline):
        raise ValueError("Saved monitor layout is already active")
    return baseline, target


class LoginResult:
    """Outcome of the login-time re-apply: status plus one honest line."""
    __slots__ = ("status", "detail")

    def __init__(self, status: str, detail: str = ""):
        self.status, self.detail = status, detail

    def __repr__(self) -> str:
        return f"LoginResult({self.status!r}, {self.detail!r})"


def apply_at_login(environ=None) -> LoginResult:
    """Re-apply the owner's saved layout at session start, without a prompt.

    Only when the connected enabled outputs match the saved ones *exactly*
    (same names, every saved mode still advertised); otherwise nothing is
    touched and a guarded trial stays the way to try a layout on new hardware.
    Statuses: ``none`` (nothing saved), ``unavailable`` (no wlr-randr/session),
    ``already``, ``mismatch``, ``applied``, ``failed`` (rolled back).
    """
    try:
        saved = display_presets.load()
    except (OSError, ValueError) as exc:
        return LoginResult("unavailable", f"saved monitor layout unreadable: {exc}")
    if not saved:
        return LoginResult("none")
    switched_off: tuple[str, ...] = ()
    try:
        switched_off = display_power.apply_off_at_login(saved, environ)
    except (OSError, RuntimeError, ValueError):
        pass  # every monitor stays on; the layout check below decides the rest
    try:
        outputs = wayland_displays.inventory(environ)
    except (OSError, RuntimeError, ValueError) as exc:
        return LoginResult("unavailable", str(exc))
    baseline = display_presets.from_outputs(outputs)
    if _by_name(saved) == _by_name(baseline):
        return LoginResult("applied" if switched_off else "already")
    try:
        plan(saved, outputs)
    except ValueError as exc:
        return LoginResult("mismatch", str(exc))
    old, target = _by_name(baseline), _by_name(saved)
    touched: list[str] = []
    try:
        for name, wanted in target.items():
            if old[name] == wanted:
                continue
            touched.append(name)
            wayland_displays._set(name, wanted["mode"], wanted["scale"],
                                  (wanted["x"], wanted["y"]), environ)
        if touched:
            display_power.settle_mirrors(environ)
        if _by_name(display_presets.from_outputs(wayland_displays.inventory(environ))) != target:
            raise RuntimeError("the compositor did not report the saved layout")
    except (OSError, RuntimeError, ValueError) as exc:
        for name in reversed(touched):
            previous = old[name]
            try:
                wayland_displays._set(name, previous["mode"], previous["scale"],
                                      (previous["x"], previous["y"]), environ)
            except (OSError, RuntimeError, ValueError):
                pass
        return LoginResult("failed", f"saved layout not applied, original restored: {exc}")
    return LoginResult("applied")


def begin(saved: list[dict]) -> guard.DisplayChange:
    """Start one bounded trial of the full reviewed layout; never commit automatically."""
    if not wayland_displays._in_session():
        raise RuntimeError("Monitor restore is restricted to the active RiceBowl session")
    checked = display_presets._validated(saved)
    if checked != display_presets.load():
        raise ValueError("Saved monitor layout changed; refresh before restoring")
    baseline, target = plan(checked, wayland_displays.inventory())
    change = guard.DisplayChange(secrets.token_hex(16), wayland_displays.runtime_root())
    guard._write_new(guard._request_path(change), {
        "version": 1, "baseline": baseline, "target": target,
    })
    try:
        subprocess.Popen((sys.executable, str(Path(__file__).resolve()), "--worker",
                          str(change.root), change.token), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
    except OSError as exc:
        guard._request_path(change).unlink(missing_ok=True)
        raise RuntimeError("Could not start the independent monitor restore guard") from exc
    return change


def _request(change: guard.DisplayChange) -> tuple[list[dict], list[dict]]:
    path = guard._request_path(change)
    if path.is_symlink() or path.stat().st_size > 4096:
        raise ValueError("Unsafe monitor restore request")
    try:
        record = json.loads(path.read_text(encoding="utf-8"),
                            object_pairs_hook=guard._unique_record)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Invalid monitor restore request") from exc
    if (type(record) is not dict or set(record) != {"version", "baseline", "target"}
            or record["version"] != 1 or type(record["version"]) is not int):
        raise ValueError("Unsupported monitor restore request")
    return (display_presets._validated(record["baseline"]),
            display_presets._validated(record["target"]))


def _is_layout(entries: list[dict], outputs: tuple[wayland_displays.Output, ...]) -> bool:
    return _by_name(display_presets.from_outputs(outputs)) == _by_name(entries)


def run_worker(change: guard.DisplayChange) -> int:
    baseline, target = _request(change)
    root = change.root
    lock_fd = os.open(root / "change.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, "rb") as lock:
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise ValueError("Unsafe display guard lock")
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            guard._write_state(change, "failed", "Another monitor change is pending")
            return 1

        try:
            original = wayland_displays.inventory()
            if not _is_layout(baseline, original):
                raise ValueError("Monitor topology changed; nothing applied")
            plan(target, original)
        except (OSError, RuntimeError, ValueError) as exc:
            guard._write_state(change, "failed", str(exc))
            guard._request_path(change).unlink(missing_ok=True)
            return 1
        old_by_name, target_by_name = _by_name(baseline), _by_name(target)
        touched: list[str] = []
        stopped = [False]

        def stop(_signal, _frame):
            stopped[0] = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGHUP, stop)
        kept = False
        try:
            guard._write_state(change, "starting", "Trying all saved monitor settings")
            for old in baseline:
                name = old["name"]
                wanted = target_by_name[name]
                if old == wanted:
                    continue
                if stopped[0]:
                    raise RuntimeError("Monitor restore was interrupted")
                touched.append(name)  # A failed write may already have changed the output.
                wayland_displays._set(name, wanted["mode"], wanted["scale"],
                                      (wanted["x"], wanted["y"]))
                if not wayland_displays._matches(
                        name, wanted["mode"], wanted["scale"], (wanted["x"], wanted["y"])):
                    raise RuntimeError("Monitor restore could not be verified")
            display_power.settle_mirrors()
            if not _is_layout(target, wayland_displays.inventory()):
                raise RuntimeError("Full monitor layout does not match the preset")
            guard._write_state(change, "pending", "Confirm the entire layout within 18 seconds")
            deadline = time.monotonic() + guard.TIMEOUT_SECONDS
            while time.monotonic() < deadline and not stopped[0]:
                if guard._keep_requested(change):
                    guard._write_state(change, "kept", "Full monitor layout confirmed")
                    kept = True
                    if os.environ.get("RICEBOWL_DE_LIVE") == "1":
                        try:
                            from ricebowl.de import live
                            if not live.request("refresh-outputs").get("ok"):
                                raise live.LiveError("Output refresh rejected")
                        except (ImportError, OSError, RuntimeError, ValueError,
                                AttributeError, TypeError):
                            # An already confirmed layout must stay confirmed
                            # when the optional owner-local panel refresh is
                            # missing, disconnected or returns an invalid reply.
                            # LiveError derives from RuntimeError; referencing
                            # live.LiveError here would itself raise
                            # UnboundLocalError when importing live failed.
                            guard._write_state(change, "kept",
                                               "Layout kept; restart RiceBowl to refresh the panel")
                    return 0
                time.sleep(0.12)
        except (OSError, RuntimeError, ValueError) as exc:
            guard._write_state(change, "starting", str(exc))
        finally:
            if not kept:
                errors = []
                for name in reversed(touched):
                    old = old_by_name[name]
                    try:
                        wayland_displays._set(name, old["mode"], old["scale"],
                                              (old["x"], old["y"]))
                    except (OSError, RuntimeError, ValueError) as exc:
                        errors.append(f"{name}: {exc}")
                try:
                    display_power.settle_mirrors()
                    if not _is_layout(baseline, wayland_displays.inventory()):
                        errors.append("Original full monitor layout could not be verified")
                except (OSError, RuntimeError, ValueError) as exc:
                    errors.append(f"Cannot verify full rollback: {exc}")
                guard._write_state(change, "revert-failed" if errors else "reverted",
                                   "; ".join(errors) if errors else "Full original layout restored")
            guard._keep_path(change).unlink(missing_ok=True)
            guard._request_path(change).unlink(missing_ok=True)
    return 1


def main(args: list[str]) -> int:
    if args and args[0] == "--apply":
        delay = 0.0
        if len(args) == 3 and args[1] == "--delay":
            try:
                delay = float(args[2])
            except ValueError:
                return 2
            if not 0.0 <= delay <= 5.0:
                return 2
        elif len(args) != 1:
            return 2
        if delay > 0.0:
            time.sleep(delay)
        apply_at_login()
        return 0
    if len(args) != 3 or args[0] != "--worker" or not wayland_displays._in_session():
        return 2
    try:
        root = wayland_displays.runtime_root()
        if root != Path(args[1]):
            return 2
        return run_worker(guard.DisplayChange(args[2], root))
    except (OSError, ValueError, RuntimeError) as exc:
        try:
            guard._write_state(guard.DisplayChange(args[2], root), "failed", str(exc))
        except (OSError, ValueError, UnboundLocalError):
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
