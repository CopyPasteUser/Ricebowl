"""Session-only Phantom (Noir-Comic) app appearance.

Nothing global is written: never touches ~/.config/gtk-3.0, ~/.config/gtk-4.0,
~/.config/dconf or /usr. Everything lives inside the owner-private labwc
session directory under XDG_RUNTIME_DIR and is exposed only through environment
variables of the RiceBowl session when the active recipe is ``phantom``.
"""

from __future__ import annotations

import os
import shutil
import stat
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from . import rice_cursors, window_chrome

ASSETS_THEMES = Path(__file__).resolve().parents[2] / "assets" / "themes"
ASSETS_ICONS = Path(__file__).resolve().parents[2] / "assets" / "icons"
PHANTOM_THEME_NAME = "RiceBowl-Phantom"
PHANTOM_ICON_THEME_NAME = "RiceBowl-Phantom-Icons"
PHANTOM_CURSOR_THEME_NAME = "RiceBowl-Phantom-Cursors"
MANAGED = ("GTK_THEME", "XDG_CONFIG_DIRS", "XCURSOR_THEME", "XCURSOR_PATH")
BASE_KEY = "RICEBOWL_DE_PHANTOM_APPEARANCE_BASE"


def _warn(message: str) -> None:
    print(f"RiceBowl: Phantom app appearance: {message}", file=sys.stderr)


def _private_dir(directory: Path) -> Path:
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    except FileExistsError:
        pass
    info = os.lstat(directory)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
        raise OSError(f"Unsafe private Phantom appearance directory: {directory}")
    return directory


def _write(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    with os.fdopen(
        os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
        "w", encoding="utf-8",
    ) as output:
        output.write(text)
    os.replace(temporary, path)


def _install_private_gtk_theme(config: Path) -> str | None:
    source = ASSETS_THEMES / PHANTOM_THEME_NAME
    files = ("index.theme", "gtk-3.0/gtk.css", "gtk-4.0/gtk.css")
    if not all((source / rel).is_file() for rel in files):
        return None
    share = _private_dir(window_chrome.private_data_dir(config))
    root = _private_dir(_private_dir(share / "themes") / PHANTOM_THEME_NAME)
    for rel in files:
        dst = root / rel
        if dst.parent != root:
            _private_dir(dst.parent)
        _write(dst, (source / rel).read_text(encoding="utf-8"))
    return PHANTOM_THEME_NAME


def _install_private_icon_theme(config: Path) -> str | None:
    source = ASSETS_ICONS / PHANTOM_ICON_THEME_NAME
    index = source / "index.theme"
    if not index.is_file():
        return None
    share = _private_dir(window_chrome.private_data_dir(config))
    root = _private_dir(_private_dir(share / "icons") / PHANTOM_ICON_THEME_NAME)
    _write(root / "index.theme", index.read_text(encoding="utf-8"))
    for subdir in ("scalable/apps", "scalable/places"):
        src_dir = source / subdir
        if not src_dir.is_dir():
            continue
        dst_dir = _private_dir(_private_dir(root / "scalable") / Path(subdir).name)
        for svg in sorted(src_dir.glob("*.svg")):
            _write(dst_dir / svg.name, svg.read_text(encoding="utf-8"))
    return PHANTOM_ICON_THEME_NAME


def _settings_ini(*, theme_name: str | None, icon_theme_name: str | None,
                  cursor_theme: str | None, animations: bool = True) -> str:
    lines = [
        "[Settings]",
        "gtk-application-prefer-dark-theme=1",
        f"gtk-enable-animations={'1' if animations else '0'}",
        "gtk-decoration-layout=:minimize,maximize,close",
    ]
    if theme_name:
        lines.append(f"gtk-theme-name={theme_name}")
    if icon_theme_name:
        lines.append(f"gtk-icon-theme-name={icon_theme_name}")
    if cursor_theme:
        lines.append(f"gtk-cursor-theme-name={cursor_theme}")
    return "\n".join(lines) + "\n"


def prepare(config: Path, recipe: object, env: Mapping[str, str],
            *, which: Callable[[str], str | None] = shutil.which) -> dict[str, str]:
    """Return environment overrides for Phantom, or ``{}`` for any other recipe."""
    del which
    if not window_chrome.uses_phantom_theme(recipe):
        return {}
    values: dict[str, str] = {}
    try:
        theme_name = _install_private_gtk_theme(config)
        icon_theme_name = _install_private_icon_theme(config)
        cursor_env = rice_cursors.values(config, "phantom", env)
        cursor_theme = cursor_env.get("XCURSOR_THEME")
        if cursor_env:
            values.update(cursor_env)
        if theme_name:
            values["GTK_THEME"] = theme_name
        gtk_cfg = _private_dir(config / "phantom-gtk")
        from . import meridian_appearance
        ini = _settings_ini(
            theme_name=theme_name,
            icon_theme_name=icon_theme_name,
            cursor_theme=cursor_theme,
            animations=not meridian_appearance.prefers_reduce_motion(env),
        )
        for ver in ("gtk-3.0", "gtk-4.0"):
            _write(_private_dir(gtk_cfg / ver) / "settings.ini", ini)
        base_dirs = env.get("XDG_CONFIG_DIRS") or "/etc/xdg"
        values["XDG_CONFIG_DIRS"] = f"{gtk_cfg}:{base_dirs}"
    except OSError as error:
        _warn(f"could not prepare private Phantom appearance: {error}")
        return {}
    return values


def environment(base: Mapping[str, str], values: Mapping[str, str]) -> dict[str, str]:
    """Apply ``values`` on top of ``base``, restoring prior values when empty."""
    env = dict(base)
    if not values:
        return env
    env.update(values)
    return env
