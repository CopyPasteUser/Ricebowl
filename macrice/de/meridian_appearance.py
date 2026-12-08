"""Session-only Meridian app appearance and private GTK CSD layout (M2-4).

Nothing global is written: never touches ~/.config/gtk-3.0, ~/.config/gtk-4.0,
~/.config/dconf or /usr. Everything lives inside the owner-private labwc
session directory under XDG_RUNTIME_DIR and is exposed only through environment
variables of the RiceBowl session:

* Private ``<config>/meridian-gtk/gtk-{3,4}.0/settings.ini`` with
  ``gtk-decoration-layout=close,minimize,maximize:`` (and dark preference when
  active), prepended to ``XDG_CONFIG_DIRS``.
* Session-only ``DCONF_PROFILE`` locking
  ``org/gnome/desktop/wm/preferences button-layout='close,minimize,maximize:'``
  and ``org/gnome/desktop/interface color-scheme`` so GTK3/GTK4/libadwaita apps
  on Wayland place CSD window controls on the left without touching ~/.config.
* ``QT_QPA_PLATFORMTHEME=gtk3`` only when a Qt gtk3 platform plugin is installed.

Every variable modified here is recorded in ``RICEBOWL_DE_MERIDIAN_APPEARANCE_BASE``
and restored exactly when switching to XP Luna or any other rice.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from . import luna_appearance, window_chrome

DECORATION_LAYOUT = "close,minimize,maximize:"
MANAGED = ("XDG_CONFIG_DIRS", "DCONF_PROFILE", "QT_QPA_PLATFORMTHEME")
BASE_KEY = "RICEBOWL_DE_MERIDIAN_APPEARANCE_BASE"
WM_PREFS = "org/gnome/desktop/wm/preferences"
INTERFACE = "org/gnome/desktop/interface"
_MAX_OVERRIDE_BYTES = 1024


def _warn(message: str) -> None:
    print(f"RiceBowl: Meridian app appearance: {message}", file=sys.stderr)


def _private_dir(directory: Path) -> Path:
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        pass
    info = os.lstat(directory)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
        raise OSError(f"Unsafe private Meridian appearance directory: {directory}")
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


def _read_appearance_override(env: Mapping[str, str] | None = None) -> str | None:
    """Read optional owner-private ~/.config/ricebowl/meridian-appearance.json mode."""
    source = os.environ if env is None else env
    raw_cfg = source.get("XDG_CONFIG_HOME")
    if raw_cfg:
        cfg = Path(raw_cfg)
    else:
        home = source.get("HOME")
        if not home:
            return None
        cfg = Path(home) / ".config"
    if not cfg.is_absolute():
        return None
    path = cfg / "ricebowl/meridian-appearance.json"
    try:
        parent = os.lstat(path.parent)
        uid = os.geteuid()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != uid or parent.st_mode & 0o022:
            return None
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            meta = os.fstat(stream.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != uid
                    or meta.st_mode & 0o077 or meta.st_size > _MAX_OVERRIDE_BYTES):
                return None
            data = json.loads(stream.read(_MAX_OVERRIDE_BYTES + 1).decode("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != 1:
        return None
    mode = data.get("mode")
    return mode if mode in ("system", "light", "dark") else None


def prefers_dark(recipe: object | None, env: Mapping[str, str] | None = None) -> bool:
    """Resolve Meridian light/dark preference for session config generation."""
    override = _read_appearance_override(env)
    if override == "dark":
        return True
    if override == "light":
        return False
    theme = getattr(recipe, "theme", None)
    if theme is not None and getattr(theme, "mode", None) == "dark":
        return True
    return False


def base_environment(env: Mapping[str, str]) -> dict[str, str]:
    """``env`` with every Meridian appearance variable back at its original value."""
    result = dict(env)
    raw = result.pop(BASE_KEY, None)
    if raw is None:
        return result
    try:
        original = json.loads(raw) if len(raw) <= 16_384 else None
    except ValueError:
        original = None
    if (not isinstance(original, dict) or set(original) != set(MANAGED)
            or not all(value is None or isinstance(value, str) for value in original.values())):
        return result
    for key in MANAGED:
        if original[key] is None:
            result.pop(key, None)
        else:
            result[key] = original[key]
    return result


def environment(env: Mapping[str, str], values: Mapping[str, str]) -> dict[str, str]:
    """Restore pre-Meridian variables, then apply ``values`` (empty = not Meridian)."""
    if set(values) - set(MANAGED):
        raise ValueError("Unexpected Meridian appearance variable")
    result = base_environment(env)
    if values:
        original = {key: result.get(key) for key in MANAGED}
        result.update(values)
        result[BASE_KEY] = json.dumps(original, sort_keys=True, separators=(",", ":"))
    return result


def gtk_settings_ini(*, dark: bool = False) -> str:
    lines = [
        "# RiceBowl Meridian: session-only GTK CSD layout; never writes ~/.config/gtk-*.",
        "[Settings]",
        f"gtk-decoration-layout={DECORATION_LAYOUT}",
        f"gtk-application-prefer-dark-theme={'1' if dark else '0'}",
    ]
    return "\n".join(lines) + "\n"


def _write_dconf(config: Path, *, dark: bool, env: Mapping[str, str], dconf: str,
                 run: Callable[..., subprocess.CompletedProcess]) -> Path | None:
    share = window_chrome.private_data_dir(config)
    lines = luna_appearance.base_profile(env, share)
    if lines is None:
        _warn("system dconf profile not understood; Wayland CSD layout falls back to settings.ini")
        return None
    directory = _private_dir(config / "meridian-dconf")
    database = directory / "ricebowl-meridian"
    if re.search(r"\s", str(database)):
        return None
    source = _private_dir(directory / "ricebowl-meridian.d")
    locks = _private_dir(source / "locks")
    scheme = "'prefer-dark'" if dark else "'prefer-light'"
    _write(
        source / "00-ricebowl-meridian",
        f"[{WM_PREFS}]\n"
        f"button-layout='{DECORATION_LAYOUT}'\n\n"
        f"[{INTERFACE}]\n"
        f"color-scheme={scheme}\n",
    )
    _write(
        locks / "00-ricebowl-meridian",
        f"/{WM_PREFS}/button-layout\n"
        f"/{INTERFACE}/color-scheme\n",
    )
    temporary = directory / ".ricebowl-meridian.tmp"
    temporary.unlink(missing_ok=True)
    run(
        [dconf, "compile", str(temporary), str(source)],
        check=True, timeout=10,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    )
    if not temporary.is_file() or temporary.is_symlink():
        raise OSError("dconf compile produced no Meridian database")
    os.chmod(temporary, 0o600)
    os.replace(temporary, database)
    entry = f"file-db:{database}"
    at = 1 if lines[0].startswith("user-db:") else 0
    profile = directory / "profile"
    _write(profile, "\n".join([*lines[:at], entry, *lines[at:]]) + "\n")
    return profile


def prepare(config: Path, recipe: object | None, env: Mapping[str, str], *,
            dark: bool | None = None,
            which: Callable[[str], str | None] = shutil.which,
            run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
            ) -> dict[str, str]:
    """Write private Meridian GTK settings.ini & dconf overlay; return env overrides.

    Non-Meridian rices get ``{}`` and nothing is written.
    """
    if not window_chrome.uses_meridian_theme(recipe):  # type: ignore[arg-type]
        return {}
    base = base_environment(env)
    use_dark = prefers_dark(recipe, base) if dark is None else dark
    values: dict[str, str] = {}
    try:
        gtk_root = _private_dir(config / "meridian-gtk")
        ini = gtk_settings_ini(dark=use_dark)
        for subdir in ("gtk-3.0", "gtk-4.0"):
            target = _private_dir(gtk_root / subdir)
            _write(target / "settings.ini", ini)
        rest = base.get("XDG_CONFIG_DIRS") or "/etc/xdg"
        values["XDG_CONFIG_DIRS"] = f"{gtk_root}:{rest}"
    except OSError as error:
        _warn(f"private GTK settings unavailable: {error}")

    host = luna_appearance.detect(which)
    if host.qt:
        values["QT_QPA_PLATFORMTHEME"] = "gtk3"
    if host.dconf and "DCONF_PROFILE" not in base:
        try:
            profile = _write_dconf(config, dark=use_dark, env=base, dconf=host.dconf, run=run)
        except (OSError, subprocess.SubprocessError) as error:
            _warn(f"session dconf profile unavailable: {error}")
            profile = None
        if profile is not None:
            values["DCONF_PROFILE"] = str(profile)
    return values
