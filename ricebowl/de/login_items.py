"""Login Items for System Settings: the user's real XDG autostart entries.

Reads exactly what the native session starts at login (see ``autostart``) and
changes only the user's own ``<config>/autostart`` directory: a system entry is
switched off by writing a user override of the same name, never by editing the
system file. Items added here start with ``ricebowl-login-`` so they can be
removed again; entries made by other programs are only enabled or disabled.
"""
from __future__ import annotations

import gettext
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from . import autostart
from .default_apps import _config_dirs, config_home, read_desktop_entry

PREFIX = "ricebowl-login-"
MAX_NAME = 80
MAX_COMMAND = 400
_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.desktop$")


class LoginItemError(ValueError):
    """The change was refused; the message is shown to the user."""


@dataclass(frozen=True)
class Item:
    file: str
    name: str
    command: str
    enabled: bool          # the user's on/off choice (Hidden / X-GNOME-Autostart-enabled)
    removable: bool        # created here, so deleting it is safe
    note: str | None       # why it will not start even though it is on, if known


def _user_dir(env: Mapping[str, str]) -> Path:
    return config_home(env) / "autostart"


def _user_switch_off(entry: dict[str, str]) -> bool:
    return (entry.get("Hidden", "").lower() == "true"
            or entry.get("X-GNOME-Autostart-enabled", "").lower() == "false")


def _name(entry: dict[str, str], env: Mapping[str, str], file: str) -> str:
    """The entry's name in the session language: from the entry or its gettext domain."""
    locale = (env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or "").partition(".")[0]
    name = entry.get("Name") or file[:-8]
    found = entry.get(f"Name[{locale}]") or entry.get(f"Name[{locale.partition('_')[0]}]")
    domain = entry.get("X-Ubuntu-Gettext-Domain") or entry.get("X-GNOME-Gettext-Domain")
    if found or not domain or not locale:
        return found or name
    for folder in (None, "/usr/share/locale-langpack"):
        text = gettext.translation(domain, folder, [locale], fallback=True).gettext(name)
        if text != name:
            return text
    return name


def list_items(env: Mapping[str, str], which=shutil.which) -> list[Item]:
    desktops = [d for d in env.get("XDG_CURRENT_DESKTOP", "").split(":") if d]
    chosen: dict[str, Path] = {}
    for base in (config_home(env), *_config_dirs(env)):
        try:
            files = sorted((base / "autostart").iterdir())
        except OSError:
            continue
        for path in files:
            if path.name.endswith(".desktop") and _FILE.match(path.name):
                chosen.setdefault(path.name, path)
    items: list[Item] = []
    for file in sorted(chosen)[:autostart.MAX_ENTRIES]:
        entry = read_desktop_entry(chosen[file])
        if entry is None or entry.get("Type", "Application") != "Application":
            continue
        enabled = not _user_switch_off(entry)
        note = None
        if enabled:
            probe = {k: v for k, v in entry.items()}
            note = autostart.skip_reason(probe, desktops, which)
            if note is None:
                argv = autostart.exec_argv(entry.get("Exec", ""))
                note = autostart.duplicate_of_session(argv) if argv else "unparsable Exec"
        items.append(Item(file, _name(entry, env, file), entry.get("Exec", ""), enabled,
                          file.startswith(PREFIX), note))
    return items


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".login-item-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _checked_file(file: str) -> str:
    if not isinstance(file, str) or not _FILE.match(file):
        raise LoginItemError("Not a valid login item")
    return file


def _with_flag(text: str, enabled: bool) -> str:
    """Set ``X-GNOME-Autostart-enabled`` in the [Desktop Entry] group, drop ``Hidden``."""
    out: list[str] = []
    inside = placed = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            if inside and not placed:
                out.append(f"X-GNOME-Autostart-enabled={'true' if enabled else 'false'}")
                placed = True
            inside = stripped == "[Desktop Entry]"
        elif inside and stripped.split("=", 1)[0].strip() in ("Hidden", "X-GNOME-Autostart-enabled"):
            continue
        out.append(line)
    if not placed:
        if not any(line.strip() == "[Desktop Entry]" for line in out):
            raise LoginItemError("The login item file is not a desktop entry")
        out.append(f"X-GNOME-Autostart-enabled={'true' if enabled else 'false'}")
    return "\n".join(out) + "\n"


def set_enabled(env: Mapping[str, str], file: str, enabled: bool) -> None:
    file = _checked_file(file)
    user = _user_dir(env) / file
    source = user if user.is_file() else None
    if source is None:
        for base in _config_dirs(env):
            if (base / "autostart" / file).is_file():
                source = base / "autostart" / file
                break
    if source is None:
        raise LoginItemError("That login item no longer exists")
    try:
        if source.stat().st_size > 64 * 1024:
            raise LoginItemError("The login item file is too large")
        text = source.read_text("utf-8", "replace")
    except OSError as exc:
        raise LoginItemError(f"Could not read the login item: {exc}") from exc
    try:
        _write_private(user, _with_flag(text, bool(enabled)))
    except OSError as exc:
        raise LoginItemError(f"Could not save the login item: {exc}") from exc


def add_item(env: Mapping[str, str], name: str, command: str) -> str:
    name, command = str(name).strip(), str(command).strip()
    if not name or len(name) > MAX_NAME or any(ord(c) < 32 for c in name):
        raise LoginItemError("Enter a name")
    if (not command or len(command) > MAX_COMMAND or any(ord(c) < 32 for c in command)
            or autostart.exec_argv(command) is None):
        raise LoginItemError("Enter a command that can be started directly")
    stem = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "item"
    directory, file, number = _user_dir(env), f"{PREFIX}{stem}.desktop", 1
    while (directory / file).exists():
        number += 1
        file = f"{PREFIX}{stem}-{number}.desktop"
    _write_private(directory / file,
                   f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\n"
                   "X-GNOME-Autostart-enabled=true\n")
    return file


def remove_item(env: Mapping[str, str], file: str) -> None:
    file = _checked_file(file)
    if not file.startswith(PREFIX):
        raise LoginItemError("Only items added here can be removed; switch others off instead")
    try:
        (_user_dir(env) / file).unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise LoginItemError(f"Could not remove the login item: {exc}") from exc
