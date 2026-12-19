"""RiceCooker: RiceBowl's own software updater (apt through PackageKit).

RiceCooker refreshes the package lists, lists the pending updates and installs
them through the system's PackageKit service, which already owns privilege
checks (polkit asks for the administrator password when installing) and the
apt lock. RiceCooker adds no root helper and no resident daemon: a check runs
at login after a delay when the last one is older than the chosen interval,
and otherwise only when the owner opens the Updates page.

Only apt (via PackageKit's apt backend) is supported today; Flatpak and other
package managers are future goals (see ROADMAP.md).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

INTERVALS = {"daily": 86400, "weekly": 7 * 86400, "never": None}
DEFAULTS = {"check": "daily", "notify": True}
KIND_ORDER = ("security", "important", "bugfix", "enhancement", "normal", "low")
REBOOT_FLAG = Path("/var/run/reboot-required")


class RiceCookerError(RuntimeError):
    """A refresh, check or install failed; the message is shown to the owner."""


@dataclass(frozen=True)
class Update:
    package_id: str
    name: str
    version: str
    arch: str
    repo: str
    kind: str
    summary: str


def _config_dir(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or ""
    root = Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / ".config"
    return root / "ricebowl"


def _state_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_STATE_HOME") or ""
    root = Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / ".local" / "state"
    return root / "ricebowl" / "ricecooker.json"


def _read_json(path: Path) -> dict:
    try:
        if path.is_symlink() or path.stat().st_size > 256 * 1024:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("version") == 1 else {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".ricecooker-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"version": 1, **data}, out, indent=1, sort_keys=True)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def load_prefs(env: dict | None = None) -> dict:
    data = _read_json(_config_dir(env) / "ricecooker.json")
    prefs = dict(DEFAULTS)
    if data.get("check") in INTERVALS:
        prefs["check"] = data["check"]
    if isinstance(data.get("notify"), bool):
        prefs["notify"] = data["notify"]
    return prefs


def save_prefs(changes: dict, env: dict | None = None) -> dict:
    prefs = load_prefs(env)
    if "check" in changes:
        if changes["check"] not in INTERVALS:
            raise ValueError("Unknown check interval")
        prefs["check"] = changes["check"]
    if "notify" in changes:
        if not isinstance(changes["notify"], bool):
            raise ValueError("notify must be true or false")
        prefs["notify"] = changes["notify"]
    _write_json(_config_dir(env) / "ricecooker.json", prefs)
    return prefs


def load_state(env: dict | None = None) -> dict:
    data = _read_json(_state_path(env))
    checked = data.get("checked")
    count = data.get("count")
    return {
        "checked": checked if isinstance(checked, (int, float)) and checked > 0 else None,
        "count": count if isinstance(count, int) and count >= 0 else None,
        "security": data.get("security") if isinstance(data.get("security"), int) else 0,
    }


def _save_state(updates: list[Update], env: dict | None = None, now: float | None = None) -> None:
    _write_json(_state_path(env), {
        "checked": int(now if now is not None else time.time()),
        "count": len(updates),
        "security": sum(1 for u in updates if u.kind == "security"),
    })


def check_due(prefs: dict, state: dict, now: float | None = None) -> bool:
    interval = INTERVALS.get(prefs.get("check"))
    if interval is None:
        return False
    checked = state.get("checked")
    return checked is None or (now if now is not None else time.time()) - checked >= interval


def available() -> str | None:
    """None when RiceCooker can work here, otherwise why not (for the page)."""
    try:
        _packagekit()
    except RiceCookerError as exc:
        return str(exc)
    return None


def _packagekit():
    try:
        import gi
        gi.require_version("PackageKitGlib", "1.0")
        from gi.repository import PackageKitGlib
    except (ImportError, ValueError) as exc:
        raise RiceCookerError(
            "PackageKit is not installed (packages packagekit and gir1.2-packagekitglib-1.0)"
        ) from exc
    return PackageKitGlib


def _progress(callback: Callable[[int, str], None] | None):
    def report(progress, _kind, _data=None):
        if callback is None:
            return
        try:
            percent = progress.get_property("percentage")
            status = progress.get_property("status")
        except (TypeError, AttributeError):
            return
        pk = _packagekit()
        callback(percent if isinstance(percent, int) and 0 <= percent <= 100 else -1,
                 pk.status_enum_to_string(status) if status is not None else "")
    return report


def _error_text(exc: Exception) -> str:
    message = getattr(exc, "message", None) or str(exc)
    lowered = message.lower()
    if "not authorized" in lowered or "authentication" in lowered or "dismissed" in lowered:
        return "Authorisation was refused or cancelled"
    if "lock" in lowered:
        return "Another package manager is running; try again when it has finished"
    if "network" in lowered or "resolve" in lowered or "download" in lowered:
        return "The package servers could not be reached"
    return message.strip().splitlines()[0][:200] if message.strip() else "PackageKit failed"


def parse_package(package_id: str, info: str, summary: str) -> Update | None:
    parts = package_id.split(";")
    if len(parts) != 4 or not parts[0]:
        return None
    name, version, arch, repo = parts
    kind = info if info in KIND_ORDER else "normal"
    return Update(package_id, name, version, arch, repo, kind, summary or "")


def sort_updates(updates: list[Update]) -> list[Update]:
    return sorted(updates, key=lambda u: (KIND_ORDER.index(u.kind), u.name))


def check(*, refresh: bool = True, progress: Callable[[int, str], None] | None = None,
          env: dict | None = None) -> list[Update]:
    """Refresh the package lists (optional) and return the pending updates."""
    pk = _packagekit()
    client = pk.Client()
    report = _progress(progress)
    try:
        if refresh:
            client.refresh_cache(False, None, report, None)
        results = client.get_updates(pk.filter_bitfield_from_string("none"), None, report, None)
    except Exception as exc:  # GLib.Error: PackageKit owns the failure detail
        raise RiceCookerError(_error_text(exc)) from exc
    updates = []
    for package in results.get_package_array():
        info = pk.info_enum_to_string(package.get_info())
        update = parse_package(package.get_id(), info, package.get_summary())
        if update is not None:
            updates.append(update)
    updates = sort_updates(updates)
    _save_state(updates, env)
    return updates


def install(package_ids: list[str], *, progress: Callable[[int, str], None] | None = None,
            env: dict | None = None) -> dict:
    """Install the given updates (polkit asks for the administrator password)."""
    if not package_ids or not all(isinstance(p, str) and p.count(";") == 3 for p in package_ids):
        raise RiceCookerError("Nothing valid to install")
    pk = _packagekit()
    client = pk.Client()
    try:
        client.update_packages(pk.transaction_flag_bitfield_from_string("only-trusted"),
                               package_ids, None, _progress(progress), None)
    except Exception as exc:
        raise RiceCookerError(_error_text(exc)) from exc
    try:
        remaining = check(refresh=False, env=env)
    except RiceCookerError:
        remaining = []
    return {"installed": len(package_ids), "remaining": len(remaining),
            "reboot": REBOOT_FLAG.exists()}


def notify(updates: list[Update], *, which=shutil.which, run=subprocess.run) -> bool:
    """One desktop notification when updates are waiting; no notification for none."""
    if not updates or not (tool := which("notify-send")):
        return False
    from . import ui_catalog
    _ = ui_catalog.translate
    security = sum(1 for u in updates if u.kind == "security")
    body = _("{} updates are ready to install.").format(len(updates))
    if security:
        body += " " + _("{} of them fix security problems.").format(security)
    run([tool, "--app-name=RiceCooker", "--icon=system-software-update",
         _("Updates available"), body], check=False, timeout=10,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def login_check(*, delay: float = 600, sleep=time.sleep, env: dict | None = None) -> int:
    """At login: wait, then check and notify when the interval has passed."""
    prefs = load_prefs(env)
    if not check_due(prefs, load_state(env)):
        return 0
    sleep(delay)
    try:
        updates = check(env=env)
    except RiceCookerError:
        return 2
    if prefs["notify"]:
        notify(updates)
    return 0


def as_json(updates: list[Update]) -> list[dict]:
    return [asdict(u) for u in updates]
