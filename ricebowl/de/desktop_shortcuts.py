"""Manage installed .desktop app shortcuts on the user's Desktop (Decision D7 safe)."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path

from . import default_apps

_MAX_DESKTOP_BYTES = 128 * 1024
_VALID_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-@]{0,200}\.desktop$")


def _validate_desktop_id(desktop_id: str) -> str:
    if not isinstance(desktop_id, str) or "/" in desktop_id or "\\" in desktop_id or ".." in desktop_id:
        raise ValueError(f"Invalid desktop ID: {desktop_id!r}")
    if not _VALID_ID_RE.fullmatch(desktop_id):
        raise ValueError(f"Invalid desktop ID: {desktop_id!r}")
    return desktop_id


def desktop_dir(env: Mapping[str, str] | None = None) -> Path:
    """Resolve the user's XDG Desktop directory without creating symlinks."""
    e = os.environ if env is None else env
    home = Path(e.get("HOME") or Path.home())
    cfg = Path(e.get("XDG_CONFIG_HOME") or home / ".config")
    user_dirs = cfg / "user-dirs.dirs"
    try:
        if user_dirs.is_file() and not user_dirs.is_symlink() and user_dirs.stat().st_size <= 65536:
            for line in user_dirs.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line.startswith("XDG_DESKTOP_DIR="):
                    raw = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if raw.startswith("$HOME/"):
                        return home / raw[len("$HOME/"):]
                    if raw == "$HOME":
                        return home
                    if os.path.isabs(raw):
                        return Path(raw)
    except OSError:
        pass
    return home / "Desktop"


def list_desktop_app_ids(env: Mapping[str, str] | None = None) -> list[str]:
    """Return sorted regular .desktop filenames currently on the Desktop."""
    root = desktop_dir(env)
    if not root.is_dir() or root.is_symlink():
        return []
    ids = []
    try:
        for entry in root.iterdir():
            if entry.name.endswith(".desktop") and entry.is_file() and not entry.is_symlink():
                ids.append(entry.name)
    except OSError:
        return []
    return sorted(ids)


def available_apps(env: Mapping[str, str] | None = None) -> list[dict[str, object]]:
    """Return installed applications with ``on_desktop`` flag, sorted by name."""
    on_desktop = set(list_desktop_app_ids(env))
    installed = default_apps.installed_applications(env)
    rows = [
        {
            "id": ident,
            "name": entry.get("Name", ident),
            "on_desktop": ident in on_desktop,
        }
        for ident, entry in installed.items()
    ]
    rows.sort(key=lambda r: (str(r["name"]).casefold(), str(r["id"])))
    return rows


def _find_installed_desktop_file(desktop_id: str, env: Mapping[str, str] | None) -> Path | None:
    e = os.environ if env is None else env
    for base in default_apps._data_dirs(e):
        root = base / "applications"
        candidate = root / desktop_id
        if not candidate.is_file() or candidate.is_symlink():
            # Also support nested subdir desktop IDs (e.g. foo-bar.desktop -> foo/bar.desktop)
            if "-" in desktop_id:
                parts = desktop_id.split("-", 1)
                alt = root / parts[0] / parts[1]
                if alt.is_file() and not alt.is_symlink():
                    candidate = alt
                else:
                    continue
            else:
                continue
        try:
            if candidate.stat().st_size <= _MAX_DESKTOP_BYTES:
                return candidate
        except OSError:
            continue
    return None


def add_to_desktop(desktop_id: str, env: Mapping[str, str] | None = None) -> Path:
    """Copy a verified installed .desktop file atomically onto the Desktop."""
    ident = _validate_desktop_id(desktop_id)
    src = _find_installed_desktop_file(ident, env)
    if src is None:
        raise FileNotFoundError(f"Installed application {ident!r} not found")
    dest_dir = desktop_dir(env)
    if dest_dir.is_symlink():
        raise OSError("Desktop directory is a symlink")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / ident
    if target.is_symlink():
        raise OSError("Target on Desktop is a symlink")
    content = src.read_bytes()
    fd, tmp_name = tempfile.mkstemp(prefix=".ricebowl-app-", dir=dest_dir)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def remove_from_desktop(desktop_id: str, env: Mapping[str, str] | None = None) -> None:
    """Safely remove a regular .desktop shortcut owned by the current user from Desktop."""
    ident = _validate_desktop_id(desktop_id)
    target = desktop_dir(env) / ident
    st = target.lstat()
    if target.is_symlink() or not target.is_file():
        raise OSError("Target is not a regular file")
    if st.st_uid != os.geteuid():
        raise PermissionError("Target is owned by another user")
    target.unlink()
