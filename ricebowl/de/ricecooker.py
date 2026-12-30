"""RiceCooker: RiceBowl's own software updater (apt through PackageKit, pacman, dnf, Flatpak).

RiceCooker refreshes the package lists, lists the pending updates and installs
them through the system's PackageKit service, which already owns privilege
checks (polkit asks for the administrator password when installing) and the
apt lock. RiceCooker adds no root helper and no resident daemon: a check runs
at login after a delay when the last one is older than the chosen interval,
and otherwise only when the owner opens the Updates page.

Backends (see package_backends.py): apt through PackageKit (preferred there),
pacman (``checkupdates``; never ``pacman -Sy``), dnf (``dnf check-update``) and
Flatpak (user + system). On SteamOS the whole read-only system image is
checked and installed through Valve's ``atomupd-manager`` (polkit allows the
active user, like the Steam client), never through pacman. A missing tool is reported with its reason, never as
"no updates". Installing on pacman is always a full ``pacman -Syu`` (partial
upgrades are unsupported on Arch).

RiceBowl and the other Riceware programs are checked against their published
releases (see self_update.py).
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

from . import package_backends as pb
from . import self_update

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
    backend: str = "packagekit"


@dataclass(frozen=True)
class PackageResult:
    name: str
    summary: str
    version: str
    repo: str
    backend: str
    install_id: str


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


def backends(*, which=shutil.which, release=None) -> list[pb.Backend]:
    """Backends RiceCooker would use here, each with a usable flag and a reason."""
    found = pb.detect(which, release)
    out = []
    for item in found:
        if item.name == "apt" and item.usable:
            try:
                _packagekit()
            except RiceCookerError as exc:
                item = pb.Backend("apt", False, str(exc))
        out.append(item)
    return out


def status(*, which=shutil.which, release=None) -> dict:
    """Backend names and reasons for the Settings page and the CLI."""
    found = backends(which=which, release=release)
    usable = [b for b in found if b.usable]
    if not found:
        reason = pb.NO_BACKEND
    elif not usable:
        reason = " ".join(b.reason for b in found if b.reason)
    else:
        reason = None
    return {"backends": [{"name": b.name, "display": b.display, "usable": b.usable,
                          "reason": b.reason} for b in found],
            "summary": ", ".join(b.display for b in usable), "reason": reason,
            "distro": pb.distro_info(release),
            "aur_helper": pb.aur_helper(which) if any(b.name == "pacman" and b.usable for b in found) else None}


def available() -> str | None:
    """None when RiceCooker can work here, otherwise why not (for the page)."""
    return status()["reason"]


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


def _tool_failure(tool: str, which) -> RiceCookerError | None:
    return None if which(tool) else RiceCookerError(pb.MISSING_REASONS.get(tool, f"{tool} is missing."))


def _check_packagekit(refresh, progress) -> list[Update]:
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
    return updates


def _check_pacman(which, runner) -> list[Update]:
    if (failure := _tool_failure("checkupdates", which)):
        raise failure
    result = pb.run(["checkupdates"], runner)
    if result.returncode == 2:  # documented: no updates available
        return []
    if result.returncode != 0:
        raise RiceCookerError(pb.first_line(result, "checkupdates failed"))
    return [Update(f"@pacman;{n};{v};", n, v, "", "", "normal", "", "pacman")
            for n, v in pb.parse_checkupdates(result.stdout)]


def _check_steamos(which, runner) -> list[Update]:
    if (failure := _tool_failure("atomupd-manager", which)):
        raise failure
    result = pb.run(["atomupd-manager", "check"], runner, 300)
    if result.returncode != 0:
        raise RiceCookerError(pb.first_line(result, "atomupd-manager check failed"))
    try:
        found = pb.parse_atomupd_check(result.stdout)
    except ValueError as exc:
        raise RiceCookerError(pb.first_line(result, str(exc))) from exc
    if found is None:
        return []
    build, version = found
    return [Update(f"@steamos;{build};{version};steamos", "SteamOS", version, build,
                   "steamos", "important", f"SteamOS {version} (build {build})", "steamos")]


def _check_riceware(refresh, env, which, runner) -> tuple[list[Update], str | None]:
    found, problem = self_update.check(refresh=refresh, env=env, which=which, runner=runner)
    return [Update(f"@riceware;{program.name};{latest};release", program.name, latest, "",
                   "GitHub", "important", f"{program.name} {program.version} → {latest}",
                   "riceware") for program, latest in found], problem


def _check_dnf(which, runner) -> list[Update]:
    result = pb.run(["dnf", "check-update", "-q"], runner, 300)
    if result.returncode == 0:
        return []
    if result.returncode != 100:
        raise RiceCookerError(pb.first_line(result, "dnf check-update failed"))
    return [Update(f"@dnf;{n};{v};{a}", n, v, a, repo, "normal", "", "dnf")
            for n, a, v, repo in pb.parse_dnf_check_update(result.stdout)]


def _check_flatpak(which, runner) -> list[Update]:
    updates = []
    for installation in ("user", "system"):
        result = pb.run(["flatpak", "remote-ls", "--updates", f"--{installation}", "--app",
                         "--columns=application,branch,origin"], runner, 120)
        if result.returncode != 0:
            raise RiceCookerError(pb.first_line(result, "flatpak remote-ls failed"))
        updates += [Update(f"@flatpak;{app};{branch};{installation}", app, branch, installation,
                           origin, "normal", "", "flatpak")
                    for app, branch, origin in pb.parse_flatpak_updates(result.stdout)]
    return updates


def _check_zypper(which, runner) -> list[Update]:
    result = pb.run(["zypper", "--non-interactive", "list-updates"], runner, 180)
    if result.returncode != 0:
        raise RiceCookerError(pb.first_line(result, "zypper list-updates failed"))
    return [Update(f"@zypper;{name};{ver};{arch}", name, ver, arch, repo, "normal", "", "zypper")
            for repo, name, ver, arch in pb.parse_zypper_lu(result.stdout)]


def _check_apk(which, runner) -> list[Update]:
    result = pb.run(["apk", "version", "-l", "<"], runner, 120)
    if result.returncode != 0:
        raise RiceCookerError(pb.first_line(result, "apk version failed"))
    return [Update(f"@apk;{name};{ver};", name, ver, "", "apk", "normal", "", "apk")
            for name, ver in pb.parse_apk_updates(result.stdout)]


def _check_xbps(which, runner) -> list[Update]:
    result = pb.run(["xbps-install", "-Sun"], runner, 120)
    if result.returncode != 0:
        raise RiceCookerError(pb.first_line(result, "xbps-install -Sun failed"))
    return [Update(f"@xbps;{name};{ver};{arch}", name, ver, arch, "xbps", "normal", "", "xbps")
            for name, ver, arch in pb.parse_xbps_updates(result.stdout)]


def _check_aur(which, runner) -> list[Update]:
    helper = pb.aur_helper(which)
    if not helper:
        return []
    result = pb.run([helper, "-Qua"], runner, 120)
    if result.returncode == 1:  # no AUR updates available
        return []
    if result.returncode != 0:
        raise RiceCookerError(pb.first_line(result, f"{helper} -Qua failed"))
    return [Update(f"@aur;{name};{ver};", name, ver, "", "AUR", "normal", "", "aur")
            for name, ver in pb.parse_aur_updates(result.stdout)]


def check(*, refresh: bool = True, progress: Callable[[int, str], None] | None = None,
          env: dict | None = None, which=shutil.which, runner=subprocess.run,
          release=None) -> list[Update]:
    """Refresh the package lists (optional) and return the pending updates.

    Raises RiceCookerError with the reason when no backend could be checked, so a
    missing tool is never shown as "up to date"."""
    found = backends(which=which, release=release)
    if not found:
        raise RiceCookerError(pb.NO_BACKEND)
    updates: list[Update] = []
    problems: list[str] = []
    for item in found:
        if not item.usable:
            problems.append(item.reason)
            continue
        try:
            if item.name == "apt":
                updates += _check_packagekit(refresh, progress)
            elif item.name == "pacman":
                updates += _check_pacman(which, runner)
                if pb.aur_helper(which):
                    try:
                        updates += _check_aur(which, runner)
                    except (OSError, subprocess.SubprocessError, RiceCookerError) as exc:
                        problems.append(f"AUR: {exc}")
            elif item.name == "dnf":
                updates += _check_dnf(which, runner)
            elif item.name == "zypper":
                updates += _check_zypper(which, runner)
            elif item.name == "apk":
                updates += _check_apk(which, runner)
            elif item.name == "xbps":
                updates += _check_xbps(which, runner)
            elif item.name == "flatpak":
                updates += _check_flatpak(which, runner)
            elif item.name == "steamos":
                updates += _check_steamos(which, runner)
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(f"{item.display}: {exc}")
        except RiceCookerError as exc:
            problems.append(str(exc))
    riceware, problem = _check_riceware(refresh, env, which, runner)
    updates += riceware
    if problem:
        problems.append(problem)
    if problems and not updates:
        raise RiceCookerError(" ".join(problems))
    updates = sort_updates(updates)
    _save_state(updates, env)
    return updates


def _id_backend(package_id: str) -> str:
    return package_id[1:].split(";", 1)[0] if package_id.startswith("@") else "packagekit"


def _privileged(cmd: list[str], progress, which, runner, text: str) -> None:
    if not which("pkexec"):
        raise RiceCookerError(pb.MISSING_REASONS["pkexec"])
    if progress:
        progress(-1, text)
    try:
        result = pb.run(["pkexec", *cmd], runner, 3600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RiceCookerError(str(exc)) from exc
    if result.returncode in (126, 127):
        raise RiceCookerError("Authorisation was refused or cancelled")
    if result.returncode != 0:
        raise RiceCookerError(pb.first_line(result, f"{cmd[0]} failed"))


def _history_path(env: dict | None = None) -> Path:
    return _config_dir(env) / "ricecooker-history.json"


MAX_HISTORY = 100


def load_history(env: dict | None = None) -> list[dict]:
    """Return recorded update runs (newest first); empty list if missing or malformed."""
    data = _read_json(_history_path(env))
    items = data.get("entries")
    if not isinstance(items, list):
        return []
    out: list[dict] = []
    for item in items:
        if (isinstance(item, dict)
                and isinstance(item.get("timestamp"), (int, float))
                and isinstance(item.get("count"), int)
                and isinstance(item.get("packages"), list)):
            out.append(item)
    return out


def record_history(package_ids: list[str], *, env: dict | None = None,
                   now: float | None = None) -> dict:
    """Append an installed-update entry (capped at MAX_HISTORY, atomic 0600 write)."""
    names = [pid.split(";")[1] if ";" in pid else str(pid) for pid in package_ids]
    backends_used = sorted({_id_backend(pid) for pid in package_ids if pid.count(";") == 3})
    entry = {
        "timestamp": float(time.time() if now is None else now),
        "count": len(names),
        "backends": backends_used,
        "packages": names[:40],
    }
    entries = [entry, *load_history(env)][:MAX_HISTORY]
    _write_json(_history_path(env), {"version": 1, "entries": entries})
    return entry


def install(package_ids: list[str], *, progress: Callable[[int, str], None] | None = None,
            env: dict | None = None, which=shutil.which, runner=subprocess.run,
            release=None) -> dict:
    """Install the given updates (polkit asks for the administrator password)."""
    if not package_ids or not all(isinstance(p, str) and p.count(";") == 3 for p in package_ids):
        raise RiceCookerError("Nothing valid to install")
    groups: dict[str, list[str]] = {}
    for package_id in package_ids:
        groups.setdefault(_id_backend(package_id), []).append(package_id)
    if not set(groups) <= {"packagekit", "pacman", "dnf", "zypper", "apk", "xbps", "aur", "flatpak",
                           "steamos", "riceware"}:
        raise RiceCookerError("Nothing valid to install")
    name_ok = lambda n: bool(n) and not n.startswith("-") and all(  # noqa: E731
        c.isalnum() or c in "._+-:@" for c in n)
    if "packagekit" in groups:
        pk = _packagekit()
        client = pk.Client()
        try:
            client.update_packages(pk.transaction_flag_bitfield_from_string("only-trusted"),
                                   groups["packagekit"], None, _progress(progress), None)
        except Exception as exc:
            raise RiceCookerError(_error_text(exc)) from exc
    if "pacman" in groups:  # Arch has no safe partial upgrade: always the full system upgrade
        _privileged(["pacman", "-Syu", "--noconfirm"], progress, which, runner, "pacman -Syu")
    if "dnf" in groups:
        names = [i.split(";")[1] for i in groups["dnf"]]
        if not all(map(name_ok, names)):
            raise RiceCookerError("Nothing valid to install")
        _privileged(["dnf", "upgrade", "-y", "--", *names], progress, which, runner, "dnf upgrade")
    if "zypper" in groups:
        _privileged(["zypper", "--non-interactive", "update"], progress, which, runner, "zypper update")
    if "apk" in groups:
        _privileged(["apk", "upgrade"], progress, which, runner, "apk upgrade")
    if "xbps" in groups:
        _privileged(["xbps-install", "-Suy"], progress, which, runner, "xbps-install -Suy")
    if "aur" in groups:
        helper = pb.aur_helper(which)
        if not helper:
            raise RiceCookerError("No AUR helper (paru, yay) is installed.")
        if progress:
            progress(-1, f"{helper} -Sua")
        # AUR helpers must NEVER run as root via pkexec.
        result = pb.run([helper, "-Sua", "--noconfirm"], runner, 3600)
        if result.returncode != 0:
            raise RiceCookerError(pb.first_line(result, f"{helper} -Sua failed"))
    if "steamos" in groups:
        builds = {p.split(";")[1] for p in groups["steamos"]}
        build = builds.pop() if len(builds) == 1 else ""
        if not build or not all(c.isdigit() or c == "." for c in build):
            raise RiceCookerError("Nothing valid to install")
        if (failure := _tool_failure("atomupd-manager", which)):
            raise failure
        if progress:
            progress(-1, "atomupd-manager update")
        try:  # atomupd-daemon downloads and writes the inactive A/B slot; polkit allows the active user
            result = pb.run(["atomupd-manager", "update", build], runner, 3600)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RiceCookerError(str(exc)) from exc
        if result.returncode != 0:
            raise RiceCookerError(pb.first_line(result, "atomupd-manager update failed"))
    if "flatpak" in groups:
        if (failure := _tool_failure("flatpak", which)):
            raise failure
        for installation in ("user", "system"):
            apps = [p.split(";") for p in groups["flatpak"] if p.split(";")[3] == installation]
            if not apps:
                continue
            if not all(name_ok(a[1]) for a in apps):
                raise RiceCookerError("Nothing valid to install")
            if progress:
                progress(-1, "flatpak update")
            result = pb.run(["flatpak", "update", f"--{installation}", "--noninteractive", "-y",
                             *[a[1] for a in apps]], runner, 3600)
            if result.returncode != 0:
                raise RiceCookerError(pb.first_line(result, "flatpak update failed"))
    if "riceware" in groups:  # last: it replaces the program that is running
        versions = dict(p.split(";")[1:3] for p in groups["riceware"])
        try:
            self_update.install(versions, progress=progress, env=env, which=which, runner=runner)
        except self_update.SelfUpdateError as exc:
            raise RiceCookerError(str(exc)) from exc
    record_history(package_ids, env=env)
    try:
        remaining = check(refresh=False, env=env, which=which, runner=runner, release=release)
    except RiceCookerError:
        remaining = []
    system = "steamos" if pb.is_steamos(release) else pb.system_backend(which, release)
    return {"installed": len(package_ids), "remaining": len(remaining),
            "relogin": any(p.startswith("@riceware;RiceBowl;") for p in package_ids),
            "reboot": REBOOT_FLAG.exists() if system in (None, "apt")
            else pb.reboot_required(system, which=which, runner=runner)}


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


def _validate_query(query: str) -> str:
    cleaned = (query or "").strip()
    if len(cleaned) < 2 or len(cleaned) > 80 or any(ord(ch) < 32 for ch in cleaned):
        raise RiceCookerError("Enter between 2 and 80 characters to search for software.")
    return cleaned


def search(query: str, *, limit: int = 40, which=shutil.which,
           runner=subprocess.run, release=None) -> list[PackageResult]:
    """Search installable software across the system package manager and Flatpak."""
    term = _validate_query(query)
    cap = max(1, min(100, int(limit)))
    system = pb.system_backend(which, release)
    results: list[PackageResult] = []
    problems: list[str] = []
    any_tried = False

    if system == "apt" and which("apt-cache"):
        any_tried = True
        try:
            res = pb.run(["apt-cache", "search", "--", term], runner, 60)
            if res.returncode == 0:
                for name, summary in pb.parse_apt_search(res.stdout):
                    results.append(PackageResult(name, summary, "", "apt", "apt", name))
            else:
                problems.append(pb.first_line(res, "apt-cache search failed"))
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(str(exc))
    elif system == "pacman" and which("pacman"):
        any_tried = True
        try:
            res = pb.run(["pacman", "-Ss", "--", term], runner, 60)
            if res.returncode == 0:
                for repo, name, version, summary in pb.parse_pacman_search(res.stdout):
                    results.append(PackageResult(name, summary, version, repo, "pacman", name))
            elif res.returncode != 1:  # 1 = no matches
                problems.append(pb.first_line(res, "pacman -Ss failed"))
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(str(exc))
    elif system == "dnf" and which("dnf"):
        any_tried = True
        try:
            res = pb.run(["dnf", "search", "-q", "--", term], runner, 90)
            if res.returncode == 0:
                for name, arch, summary in pb.parse_dnf_search(res.stdout):
                    results.append(PackageResult(name, summary, "", arch or "dnf", "dnf", name))
            elif res.returncode != 1:
                problems.append(pb.first_line(res, "dnf search failed"))
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(str(exc))
    elif system == "zypper" and which("zypper"):
        any_tried = True
        try:
            res = pb.run(["zypper", "--non-interactive", "search", "--", term], runner, 90)
            if res.returncode == 0:
                for name, summary in pb.parse_zypper_search(res.stdout):
                    results.append(PackageResult(name, summary, "", "zypper", "zypper", name))
            elif res.returncode != 104:  # 104 = no packages found
                problems.append(pb.first_line(res, "zypper search failed"))
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(str(exc))
    elif system == "apk" and which("apk"):
        any_tried = True
        try:
            res = pb.run(["apk", "search", "-v", "--", term], runner, 60)
            if res.returncode == 0:
                for name, summary in pb.parse_apk_search(res.stdout):
                    results.append(PackageResult(name, summary, "", "apk", "apk", name))
            else:
                problems.append(pb.first_line(res, "apk search failed"))
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(str(exc))
    elif system == "xbps" and which("xbps-query"):
        any_tried = True
        try:
            res = pb.run(["xbps-query", "-Rs", "--", term], runner, 60)
            if res.returncode == 0:
                for name, summary in pb.parse_xbps_search(res.stdout):
                    results.append(PackageResult(name, summary, "", "xbps", "xbps", name))
            elif res.returncode != 2:  # 2 = no match
                problems.append(pb.first_line(res, "xbps-query failed"))
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(str(exc))

    if which("flatpak"):
        any_tried = True
        try:
            res = pb.run(["flatpak", "search",
                          "--columns=name,description,application,version,remotes",
                          "--", term], runner, 60)
            if res.returncode == 0:
                for name, summary, app_id, version, remote in pb.parse_flatpak_search(res.stdout):
                    results.append(PackageResult(name, summary, version, remote, "flatpak", app_id))
            else:
                problems.append(pb.first_line(res, "flatpak search failed"))
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(str(exc))

    if not any_tried:
        raise RiceCookerError(pb.NO_BACKEND)
    if problems and not results:
        raise RiceCookerError(" ".join(problems))
    return results[:cap]


def install_package(backend: str, install_id: str, *,
                    progress: Callable[[int, str], None] | None = None,
                    env: dict | None = None, which=shutil.which,
                    runner=subprocess.run) -> dict:
    """Install one package via ``apt``, ``pacman``, ``dnf`` (polkit) or user ``flatpak``."""
    if backend not in ("apt", "pacman", "dnf", "zypper", "apk", "xbps", "flatpak"):
        raise RiceCookerError(f"Unsupported backend: {backend}")
    if not pb.valid_package_name(install_id):
        raise RiceCookerError("Invalid package identifier.")
    if backend == "apt":
        if (failure := _tool_failure("apt-get", which)):
            raise failure
        _privileged(["apt-get", "install", "-y", "--", install_id],
                    progress, which, runner, f"apt-get install {install_id}")
    elif backend == "pacman":
        if (failure := _tool_failure("pacman", which)):
            raise failure
        _privileged(["pacman", "-S", "--noconfirm", "--needed", "--", install_id],
                    progress, which, runner, f"pacman -S {install_id}")
    elif backend == "dnf":
        if (failure := _tool_failure("dnf", which)):
            raise failure
        _privileged(["dnf", "install", "-y", "--", install_id],
                    progress, which, runner, f"dnf install {install_id}")
    elif backend == "zypper":
        if (failure := _tool_failure("zypper", which)):
            raise failure
        _privileged(["zypper", "--non-interactive", "install", "--", install_id],
                    progress, which, runner, f"zypper install {install_id}")
    elif backend == "apk":
        if (failure := _tool_failure("apk", which)):
            raise failure
        _privileged(["apk", "add", "--", install_id],
                    progress, which, runner, f"apk add {install_id}")
    elif backend == "xbps":
        if (failure := _tool_failure("xbps-install", which)):
            raise failure
        _privileged(["xbps-install", "-y", "--", install_id],
                    progress, which, runner, f"xbps-install {install_id}")
    else:
        if (failure := _tool_failure("flatpak", which)):
            raise failure
        if progress:
            progress(-1, f"flatpak install {install_id}")
        result = pb.run(["flatpak", "install", "--user", "--noninteractive", "-y",
                         "--", install_id], runner, 3600)
        if result.returncode != 0:
            raise RiceCookerError(pb.first_line(result, "flatpak install failed"))
    record_history([f"@{backend};{install_id};;"], env=env)
    return {"installed": install_id, "backend": backend}


def as_json(updates: list[Update]) -> list[dict]:
    return [asdict(u) for u in updates]


def results_as_json(results: list[PackageResult]) -> list[dict]:
    return [asdict(r) for r in results]
