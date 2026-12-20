"""Default programs (P1-10): XDG ``mimeapps.list`` and the terminal choice.

Candidates come from the installed ``.desktop`` files that really declare the
role (browser, mail, file manager, terminal); the current default is read the
way the MIME-apps spec orders the lists. A change rewrites only the
``[Default Applications]`` keys it owns in ``~/.config/mimeapps.list``, keeps
every other line byte-for-byte and replaces the file atomically. The terminal is
also written to ``xdg-terminals.list`` (xdg-terminal-exec convention). Nothing
runs a shell or a daemon; a missing candidate is reported, never faked.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .settings_backend import SettingsError

# role -> (label, MIME keys written)
ROLES: dict[str, tuple[str, tuple[str, ...]]] = {
    "browser": ("Web browser", ("x-scheme-handler/http", "x-scheme-handler/https",
                                "text/html", "application/xhtml+xml")),
    "mail": ("E-mail", ("x-scheme-handler/mailto",)),
    "files": ("File manager", ("inode/directory",)),
    "terminal": ("Terminal", ("x-scheme-handler/terminal",)),
    "editor": ("Text editor", ("text/plain",)),
    "pdf": ("PDF reader", ("application/pdf",)),
    "image": ("Image viewer", ("image/png", "image/jpeg", "image/webp", "image/gif", "image/svg+xml")),
    "audio": ("Music player", ("audio/mpeg", "audio/flac", "audio/ogg", "audio/x-wav")),
    "video": ("Video player", ("video/mp4", "video/x-matroska", "video/webm", "video/quicktime")),
    "archive": ("Archive manager", ("application/zip", "application/x-tar", "application/gzip", "application/x-7z-compressed")),
    "calendar": ("Calendar", ("text/calendar",)),
}
_PROBE = {"browser": "x-scheme-handler/http", "mail": "x-scheme-handler/mailto",
          "files": "inode/directory", "terminal": "x-scheme-handler/terminal",
          "editor": "text/plain", "pdf": "application/pdf",
          "image": "image/png", "audio": "audio/mpeg",
          "video": "video/mp4", "archive": "application/zip",
          "calendar": "text/calendar"}
MAX_FILE = 1024 * 1024
MAX_DESKTOP_FILES = 4000


def _split(value: str) -> list[str]:
    return [part for part in value.split(";") if part]


def config_home(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _config_dirs(env) -> list[Path]:
    return [Path(p) for p in (env.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if p]


def _data_dirs(env) -> list[Path]:
    home = Path(env.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    system = [Path(p) for p in (env.get("XDG_DATA_DIRS")
                                or "/usr/local/share:/usr/share").split(":") if p]
    return [home, *system]


def read_desktop_entry(path: Path) -> dict[str, str] | None:
    """The unlocalized keys of ``[Desktop Entry]``; None if unreadable/absent."""
    try:
        if path.stat().st_size > MAX_FILE:
            return None
        text = path.read_text("utf-8", "replace")
    except OSError:
        return None
    entry: dict[str, str] = {}
    inside = seen = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("["):
            if inside:
                break
            inside = seen = line == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            entry.setdefault(key.strip(), value.strip())
    return entry if seen else None


def try_exec_ok(entry: dict[str, str], which=shutil.which) -> bool:
    target = entry.get("TryExec", "").strip()
    if not target:
        return True
    if os.path.isabs(target):
        return os.path.isfile(target) and os.access(target, os.X_OK)
    return which(target) is not None


def installed_applications(env=None, which=shutil.which) -> dict[str, dict[str, str]]:
    """desktop-id -> entry for launchable applications (first dir wins)."""
    env = os.environ if env is None else env
    found: dict[str, dict[str, str]] = {}
    seen = 0
    for base in _data_dirs(env):
        root = base / "applications"
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.desktop")):
            seen += 1
            if seen > MAX_DESKTOP_FILES:
                return found
            ident = "-".join(path.relative_to(root).parts)
            if ident in found:
                continue
            entry = read_desktop_entry(path)
            if (entry is None or entry.get("Type", "Application") != "Application"
                    or entry.get("Hidden", "").lower() == "true" or not entry.get("Exec")
                    or not try_exec_ok(entry, which)):
                continue
            found[ident] = entry
    return found


def _declares(role: str, entry: dict[str, str]) -> bool:
    if _PROBE[role] in _split(entry.get("MimeType", "")):
        return True
    return role == "terminal" and "TerminalEmulator" in _split(entry.get("Categories", ""))


def _candidate_rows(role: str, installed: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    recommended = []
    other = []
    for ident, entry in installed.items():
        row = {"id": ident, "name": entry.get("Name", ident),
               "recommended": _declares(role, entry)}
        (recommended if row["recommended"] else other).append(row)
    recommended.sort(key=lambda row: (row["name"].casefold(), row["id"]))
    other.sort(key=lambda row: (row["name"].casefold(), row["id"]))
    return recommended + other


def candidates(role: str, env=None, which=shutil.which) -> list[dict[str, str]]:
    return _candidate_rows(role, installed_applications(env, which))


# --- mimeapps.list -----------------------------------------------------------

def mimeapps_paths(env=None) -> list[Path]:
    """Lookup order of the MIME-apps spec (desktop-specific file first per dir)."""
    env = os.environ if env is None else env
    desktops = [d.lower() for d in env.get("XDG_CURRENT_DESKTOP", "").split(":") if d]
    paths: list[Path] = []
    for base in (config_home(env), *_config_dirs(env)):
        paths += [base / f"{d}-mimeapps.list" for d in desktops] + [base / "mimeapps.list"]
    for base in _data_dirs(env):
        root = base / "applications"
        paths += [root / f"{d}-mimeapps.list" for d in desktops] + [root / "mimeapps.list"]
    return paths


def _group_values(path: Path, group: str) -> dict[str, list[str]]:
    try:
        if path.stat().st_size > MAX_FILE:
            return {}
        text = path.read_text("utf-8", "replace")
    except OSError:
        return {}
    values: dict[str, list[str]] = {}
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
        elif current == group and "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values.setdefault(key.strip(), _split(value))
    return values


def current_default(mime: str, installed: dict[str, Any], env=None) -> str | None:
    """First installed application the lists name as default for ``mime``."""
    for path in mimeapps_paths(env):
        for ident in _group_values(path, "Default Applications").get(mime, []):
            if ident in installed:
                return ident
    return None


def set_mimeapps_default(text: str, mime_keys: tuple[str, ...], ident: str) -> str:
    """Return ``text`` with ``mime=ident;`` in [Default Applications]; all else kept."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    start = end = None
    for index, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            if start is not None and end is None:
                end = index
            if line == "[Default Applications]" and start is None:
                start = index
    if start is None:
        if lines and lines[-1].strip():
            lines.append("\n")
        lines.append("[Default Applications]\n")
        start, end = len(lines) - 1, len(lines)
    elif end is None:
        end = len(lines)
    pending = list(mime_keys)
    for index in range(start + 1, end):
        text_line = lines[index]
        key = text_line.partition("=")[0].strip()
        if "=" in text_line and not text_line.lstrip().startswith("#") and key in pending:
            lines[index] = f"{key}={ident};\n"
            pending.remove(key)
    insert = end
    while insert > start + 1 and not lines[insert - 1].strip():
        insert -= 1
    lines[insert:insert] = [f"{key}={ident};\n" for key in pending]
    return "".join(lines)


def _atomic_write(path: Path, text: str) -> None:
    target = Path(os.path.realpath(path))  # keep a dotfile-manager symlink intact
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".ricebowl-", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, target.stat().st_mode & 0o777 if target.exists() else 0o644)
        os.replace(name, target)
    except BaseException:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise


def _read_text(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_FILE:
            raise SettingsError(f"{path.name} is too large to edit safely")
        return path.read_text("utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as exc:
        raise SettingsError(f"{path.name} cannot be read: {exc}") from exc


def terminal_preference(installed: dict[str, Any], env=None) -> str | None:
    path = config_home(env) / "xdg-terminals.list"
    try:
        for raw in path.read_text("utf-8", "replace").splitlines():
            ident = raw.strip()
            if ident and not ident.startswith("#") and ident in installed:
                return ident
    except OSError:
        pass
    return current_default("x-scheme-handler/terminal", installed, env)


def _current(role: str, installed: dict[str, Any], env) -> str | None:
    return (terminal_preference(installed, env) if role == "terminal"
            else current_default(_PROBE[role], installed, env))


def snapshot(env=None, which=shutil.which) -> dict[str, Any]:
    env = os.environ if env is None else env
    installed = installed_applications(env, which)
    roles = []
    for role, (label, _keys) in ROLES.items():
        current = _current(role, installed, env)
        roles.append({"role": role, "label": label, "current": current,
                      "current_name": installed[current].get("Name", current) if current else None,
                      "candidates": _candidate_rows(role, installed)})
    return {"roles": roles}


def set_default(role: str, ident: str, *, expected: str | None, env=None,
                which=shutil.which) -> str:
    """Make ``ident`` the default for ``role``; refuses stale or unknown choices."""
    env = os.environ if env is None else env
    if role not in ROLES:
        raise SettingsError("Unknown default-program role")
    label, keys = ROLES[role]
    installed = installed_applications(env, which)
    if ident not in installed:
        raise SettingsError(f"{ident} is not an installed application")
    if _current(role, installed, env) != expected:
        raise SettingsError(f"The {label.lower()} default changed; refresh and retry")
    mime = config_home(env) / "mimeapps.list"
    _atomic_write(mime, set_mimeapps_default(_read_text(mime), keys, ident))
    if role == "terminal":
        listing = config_home(env) / "xdg-terminals.list"
        old = [line for line in _read_text(listing).splitlines() if line.strip() != ident]
        _atomic_write(listing, "\n".join([ident, *old]) + "\n")
    if _current(role, installed, env) != ident:
        raise SettingsError(f"{label} default was written but another mimeapps.list "
                            "with higher precedence overrides it")
    return installed[ident].get("Name", ident)


# Riceware companion apps mapped to XDG default-app roles.
RICEWARE_DEFAULTS: dict[str, str] = {
    "files": "ricefield.desktop",
    "editor": "ricepaper.desktop",
    "image": "riceview.desktop",
    "archive": "ricebale.desktop",
}


def apply_riceware_defaults(env=None, which=shutil.which) -> dict[str, str]:
    """Set each installed Riceware app as the XDG default for its role.

    Honest: skips any Riceware ``.desktop`` entry that is not installed.
    Returns a mapping of ``role -> desktop_id`` for roles that were applied.
    """
    env = os.environ if env is None else env
    installed = installed_applications(env, which)
    applied: dict[str, str] = {}
    for role, ident in RICEWARE_DEFAULTS.items():
        if ident not in installed:
            continue
        current = _current(role, installed, env)
        if current == ident:
            applied[role] = ident
            continue
        set_default(role, ident, expected=current, env=env, which=which)
        applied[role] = ident
    return applied
