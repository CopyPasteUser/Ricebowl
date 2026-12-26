"""Session-only Meridian app appearance and private GTK CSD layout (M2-4).

Nothing global is written: never touches ~/.config/gtk-3.0, ~/.config/gtk-4.0,
~/.config/dconf or /usr. Everything lives inside the owner-private labwc
session directory under XDG_RUNTIME_DIR and is exposed only through environment
variables of the RiceBowl session:

* Private ``<config>/meridian-gtk/gtk-{3,4}.0/settings.ini`` with
  ``gtk-decoration-layout=:minimize,maximize,close`` (and dark preference when
  active), prepended to ``XDG_CONFIG_DIRS``.
* Session-only ``DCONF_PROFILE`` locking
  ``org/gnome/desktop/wm/preferences button-layout=':minimize,maximize,close'``
  and ``org/gnome/desktop/interface color-scheme`` so GTK3/GTK4/libadwaita apps
  on Wayland place CSD window controls on the right without touching ~/.config.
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

WINDOW_BUTTON_SIDES = ("right", "left")
DEFAULT_WINDOW_BUTTONS = "right"
DECORATION_LAYOUT_RIGHT = ":minimize,maximize,close"
DECORATION_LAYOUT_LEFT = "close,minimize,maximize:"
DECORATION_LAYOUT = DECORATION_LAYOUT_RIGHT
MANAGED = ("GTK_THEME", "XDG_CONFIG_DIRS", "DCONF_PROFILE", "QT_QPA_PLATFORMTHEME",
           "XCURSOR_THEME", "XCURSOR_PATH", "MOZ_ENABLE_WAYLAND", "MOZ_DBUS_REMOTE")
WAYLAND_BROWSER_ENV = {"MOZ_ENABLE_WAYLAND": "1", "MOZ_DBUS_REMOTE": "1"}
BASE_KEY = "RICEBOWL_DE_MERIDIAN_APPEARANCE_BASE"
WM_PREFS = "org/gnome/desktop/wm/preferences"
INTERFACE = "org/gnome/desktop/interface"
ASSETS_THEMES = Path(__file__).resolve().parents[2] / "assets" / "themes"
ASSETS_ICONS = Path(__file__).resolve().parents[2] / "assets" / "icons"
MERIDIAN_ICON_THEME_NAME = "RiceBowl-Meridian-Icons"
ASSETS_CURSORS = Path(__file__).resolve().parents[2] / "assets" / "cursors"
MERIDIAN_CURSOR_THEME_NAME = "RiceBowl-Meridian-Cursors"
_DEFAULT_CURSOR_PATH = "~/.local/share/icons:~/.icons:/usr/share/icons:/usr/share/pixmaps"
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


def _read_appearance_json(env: Mapping[str, str] | None = None) -> dict[str, object] | None:
    """Read optional owner-private ~/.config/ricebowl/meridian-appearance.json."""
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
    return data


def _read_appearance_override(env: Mapping[str, str] | None = None) -> str | None:
    data = _read_appearance_json(env)
    if data is None:
        return None
    mode = data.get("mode")
    if mode == "auto":
        # GTK apps cannot switch while running: resolve the schedule once, at session start.
        return _auto_scheme_now(data)
    return mode if mode in ("system", "light", "dark") else None


def _auto_scheme_now(data: Mapping[str, object]) -> str:
    import datetime
    start, end = data.get("auto_from", "19:00"), data.get("auto_to", "07:00")
    try:
        t_from = datetime.time.fromisoformat(str(start))
        t_to = datetime.time.fromisoformat(str(end))
    except ValueError:
        return "light"
    now = datetime.datetime.now().time().replace(second=0, microsecond=0)
    if t_from < t_to:
        dark = t_from <= now < t_to
    else:
        dark = now >= t_from or now < t_to
    return "dark" if dark else "light"


def window_buttons_side(env: Mapping[str, str] | None = None) -> str:
    """Return 'left' or 'right' for Meridian window buttons (default: 'right')."""
    data = _read_appearance_json(env)
    if data is not None and data.get("window_buttons") == "left":
        return "left"
    return DEFAULT_WINDOW_BUTTONS


def decoration_layout(env: Mapping[str, str] | None = None, *, button_side: str | None = None) -> str:
    """Return GTK/dconf decoration-layout string matching the chosen Meridian button side."""
    side = button_side if button_side in WINDOW_BUTTON_SIDES else window_buttons_side(env)
    return DECORATION_LAYOUT_LEFT if side == "left" else DECORATION_LAYOUT_RIGHT


def prefers_inter_app_font(env: Mapping[str, str] | None = None) -> bool:
    """O-M5 owner decision (2026-12-09): use Inter for GTK apps in Meridian unless opted out."""
    data = _read_appearance_json(env)
    if data is not None and data.get("app_font_inter") is False:
        return False
    return True


def prefers_meridian_cursor(env: Mapping[str, str] | None = None) -> bool:
    """Original black Meridian cursors unless opted out (``"cursor_theme": false``)."""
    data = _read_appearance_json(env)
    return not (data is not None and data.get("cursor_theme") is False)


def prefers_reduce_motion(env: Mapping[str, str] | None = None) -> bool:
    """Return True when the user enabled ``reduce_motion`` in ``meridian-appearance.json``."""
    data = _read_appearance_json(env)
    return bool(data is not None and data.get("reduce_motion") is True)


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
    # A session started by an older RiceBowl recorded fewer variables; restore
    # those and leave any variable it never managed untouched.
    if (not isinstance(original, dict) or not original or set(original) - set(MANAGED)
            or not all(value is None or isinstance(value, str) for value in original.values())):
        return result
    for key in MANAGED:
        if key not in original:
            continue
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


def gtk_settings_ini(*, dark: bool = False, theme_name: str | None = None,
                     icon_theme_name: str | None = None,
                     inter_font: bool = True, cursor_theme: str | None = None,
                     decoration_layout: str = DECORATION_LAYOUT,
                     animations: bool = True) -> str:
    lines = [
        "# RiceBowl Meridian: session-only GTK appearance; never writes ~/.config/gtk-*.",
        "[Settings]",
        f"gtk-decoration-layout={decoration_layout}",
        f"gtk-application-prefer-dark-theme={'1' if dark else '0'}",
        f"gtk-enable-animations={'1' if animations else '0'}",
    ]
    if theme_name:
        lines.append(f"gtk-theme-name={theme_name}")
    if icon_theme_name:
        lines.append(f"gtk-icon-theme-name={icon_theme_name}")
    if inter_font:
        lines.append("gtk-font-name=Inter 10")
    if cursor_theme:
        lines.append(f"gtk-cursor-theme-name={cursor_theme}")
    return "\n".join(lines) + "\n"


def _theme_source(dark: bool) -> tuple[str, Path]:
    name = (
        window_chrome.MERIDIAN_DARK_THEME_NAME
        if dark
        else window_chrome.MERIDIAN_THEME_NAME
    )
    return name, ASSETS_THEMES / name


def _install_private_gtk_theme(config: Path, *, dark: bool) -> str | None:
    """Copy Meridian's original GTK3/GTK4 CSS into ``<config>/share/themes`` (0600)."""
    name, source = _theme_source(dark)
    files = ("index.theme", "gtk-3.0/gtk.css", "gtk-4.0/gtk.css")
    if not all((source / rel).is_file() for rel in files):
        return None
    share = _private_dir(window_chrome.private_data_dir(config))
    themes = _private_dir(share / "themes")
    root = _private_dir(themes / name)
    for rel in files:
        src = source / rel
        dst = root / rel
        if dst.parent != root:
            _private_dir(dst.parent)
        _write(dst, src.read_text(encoding="utf-8"))
    return name


def _install_private_icon_theme(config: Path, *, dark: bool) -> str | None:
    """Copy Meridian's original squircle icon theme into ``<config>/share/icons`` (O-M3)."""
    source = ASSETS_ICONS / MERIDIAN_ICON_THEME_NAME
    index = source / "index.theme"
    if not index.is_file():
        return None
    share = _private_dir(window_chrome.private_data_dir(config))
    icons = _private_dir(share / "icons")
    root = _private_dir(icons / MERIDIAN_ICON_THEME_NAME)
    index_text = index.read_text(encoding="utf-8")
    if dark:
        index_text = index_text.replace(
            "Inherits=Papirus,Adwaita,hicolor",
            "Inherits=Papirus-Dark,Papirus,Adwaita,hicolor",
        )
    _write(root / "index.theme", index_text)
    for subdir in ("scalable/apps", "scalable/places", "scalable/devices"):
        src_dir = source / subdir
        if not src_dir.is_dir():
            continue
        parent = _private_dir(root / "scalable")
        dst_dir = _private_dir(parent / Path(subdir).name)
        for svg in sorted(src_dir.glob("*.svg")):
            _write(dst_dir / svg.name, svg.read_text(encoding="utf-8"))
    return MERIDIAN_ICON_THEME_NAME


def cursor_values(config: Path, look: str, base: Mapping[str, str]) -> dict[str, str]:
    """The session cursor variables of ``look``; ``{}`` when its theme is unavailable."""
    from . import rice_cursors
    try:
        return rice_cursors.values(config, look, base)
    except OSError as error:
        _warn(f"private {look} cursor theme unavailable: {error}")
        return {}


def _write_dconf(config: Path, *, dark: bool, theme_name: str | None,
                 icon_theme_name: str | None, inter_font: bool,
                 env: Mapping[str, str], dconf: str,
                 cursor_theme: str | None = None,
                 decoration_layout: str = DECORATION_LAYOUT,
                 animations: bool = True,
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
    anim_val = "true" if animations else "false"
    iface_lines = [
        f"[{INTERFACE}]",
        f"color-scheme={scheme}",
        f"enable-animations={anim_val}",
    ]
    lock_lines = [
        f"/{WM_PREFS}/button-layout",
        f"/{INTERFACE}/color-scheme",
        f"/{INTERFACE}/enable-animations",
    ]
    if theme_name:
        iface_lines.append(f"gtk-theme='{theme_name}'")
        lock_lines.append(f"/{INTERFACE}/gtk-theme")
    if icon_theme_name:
        iface_lines.append(f"icon-theme='{icon_theme_name}'")
        lock_lines.append(f"/{INTERFACE}/icon-theme")
    if inter_font:
        iface_lines.append("font-name='Inter 10'")
        lock_lines.append(f"/{INTERFACE}/font-name")
    if cursor_theme:
        iface_lines.append(f"cursor-theme='{cursor_theme}'")
        lock_lines.append(f"/{INTERFACE}/cursor-theme")
    _write(
        source / "00-ricebowl-meridian",
        f"[{WM_PREFS}]\n"
        f"button-layout='{decoration_layout}'\n\n"
        + "\n".join(iface_lines) + "\n",
    )
    _write(locks / "00-ricebowl-meridian", "\n".join(lock_lines) + "\n")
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


def refresh_session_scheme(
    dark: bool,
    env: Mapping[str, str],
    *,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> bool:
    """Update existing session-private GTK ``settings.ini`` and dconf ``color-scheme``.

    Never touches the user's global ``~/.config/dconf/user``. Returns ``True``
    if at least one session file was updated.
    """
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG")
    if not raw:
        return False
    config = Path(raw)
    if not config.is_dir():
        return False
    updated = False
    prefer_val = "1" if dark else "0"
    for dir_name in ("meridian-gtk", "ten-gtk"):
        for sub in ("gtk-3.0", "gtk-4.0"):
            ini = config / dir_name / sub / "settings.ini"
            if not ini.is_file() or ini.is_symlink():
                continue
            try:
                old = ini.read_text(encoding="utf-8")
                new = re.sub(
                    r"^gtk-application-prefer-dark-theme=[01]$",
                    f"gtk-application-prefer-dark-theme={prefer_val}",
                    old,
                    flags=re.MULTILINE,
                )
                if new != old:
                    _write(ini, new)
                    updated = True
            except OSError as error:
                _warn(f"session GTK settings unchanged: {error}")

    directory = config / "meridian-dconf"
    source = directory / "ricebowl-meridian.d"
    conf = source / "00-ricebowl-meridian"
    database = directory / "ricebowl-meridian"
    dconf = which("dconf")
    if conf.is_file() and not conf.is_symlink() and dconf:
        scheme = "'prefer-dark'" if dark else "'prefer-light'"
        try:
            old = conf.read_text(encoding="utf-8")
            new = re.sub(
                r"^color-scheme='prefer-(?:dark|light)'$",
                f"color-scheme={scheme}",
                old,
                flags=re.MULTILINE,
            )
            if new != old:
                _write(conf, new)
                temporary = directory / ".ricebowl-meridian.tmp"
                temporary.unlink(missing_ok=True)
                run(
                    [dconf, "compile", str(temporary), str(source)],
                    check=True,
                    timeout=10,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                )
                if temporary.is_file() and not temporary.is_symlink():
                    os.chmod(temporary, 0o600)
                    os.replace(temporary, database)
                    updated = True
        except (OSError, subprocess.SubprocessError) as error:
            _warn(f"session dconf color-scheme unchanged: {error}")
    return updated


def refresh_session_button_layout(
    side: str,
    env: Mapping[str, str],
    *,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> bool:
    """Update existing session-private GTK ``settings.ini`` and dconf ``button-layout``.

    Never touches the user's global ``~/.config/dconf/user`` or ``~/.config/gtk-*``.
    Returns ``True`` if at least one session file was updated.
    """
    if side not in WINDOW_BUTTON_SIDES:
        raise ValueError("Window buttons must be left or right")
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG")
    if not raw:
        return False
    config = Path(raw)
    if not config.is_dir():
        return False
    layout = decoration_layout(button_side=side)
    updated = False
    for sub in ("gtk-3.0", "gtk-4.0"):
        ini = config / "meridian-gtk" / sub / "settings.ini"
        if not ini.is_file() or ini.is_symlink():
            continue
        try:
            old = ini.read_text(encoding="utf-8")
            new = re.sub(
                r"^gtk-decoration-layout=.*$",
                f"gtk-decoration-layout={layout}",
                old,
                flags=re.MULTILINE,
            )
            if new != old:
                _write(ini, new)
                updated = True
        except OSError as error:
            _warn(f"session GTK button layout unchanged: {error}")

    directory = config / "meridian-dconf"
    source = directory / "ricebowl-meridian.d"
    conf = source / "00-ricebowl-meridian"
    database = directory / "ricebowl-meridian"
    dconf = which("dconf")
    if conf.is_file() and not conf.is_symlink() and dconf:
        try:
            old = conf.read_text(encoding="utf-8")
            new = re.sub(
                r"^button-layout='[^']*'$",
                f"button-layout='{layout}'",
                old,
                flags=re.MULTILINE,
            )
            if new != old:
                _write(conf, new)
                temporary = directory / ".ricebowl-meridian.tmp"
                temporary.unlink(missing_ok=True)
                run(
                    [dconf, "compile", str(temporary), str(source)],
                    check=True,
                    timeout=10,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                )
                if temporary.is_file() and not temporary.is_symlink():
                    os.chmod(temporary, 0o600)
                    os.replace(temporary, database)
                    updated = True
        except (OSError, subprocess.SubprocessError) as error:
            _warn(f"session dconf button-layout unchanged: {error}")
    return updated


def refresh_session_animations(
    reduce_motion: bool,
    env: Mapping[str, str],
    *,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> bool:
    """Update existing session-private GTK ``gtk-enable-animations`` and dconf ``enable-animations``.

    Never touches the user's global ``~/.config/dconf/user`` or ``~/.config/gtk-*``.
    Returns ``True`` if at least one session file was updated.
    """
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG")
    if not raw:
        return False
    config = Path(raw)
    if not config.is_dir():
        return False
    updated = False
    ini_val = "0" if reduce_motion else "1"
    for dir_name in ("meridian-gtk", "ten-gtk", "phantom-gtk"):
        for sub in ("gtk-3.0", "gtk-4.0"):
            ini = config / dir_name / sub / "settings.ini"
            if not ini.is_file() or ini.is_symlink():
                continue
            try:
                old = ini.read_text(encoding="utf-8")
                if re.search(r"^gtk-enable-animations=[01]$", old, flags=re.MULTILINE):
                    new = re.sub(
                        r"^gtk-enable-animations=[01]$",
                        f"gtk-enable-animations={ini_val}",
                        old,
                        flags=re.MULTILINE,
                    )
                elif "[Settings]" in old:
                    new = old.replace("[Settings]\n", f"[Settings]\ngtk-enable-animations={ini_val}\n", 1)
                else:
                    sep = "" if old.endswith("\n") or not old else "\n"
                    new = f"{old}{sep}[Settings]\ngtk-enable-animations={ini_val}\n"
                if new != old:
                    _write(ini, new)
                    updated = True
            except OSError as error:
                _warn(f"session GTK animations unchanged: {error}")

    directory = config / "meridian-dconf"
    source = directory / "ricebowl-meridian.d"
    conf = source / "00-ricebowl-meridian"
    lock_file = source / "locks" / "00-ricebowl-meridian"
    database = directory / "ricebowl-meridian"
    dconf = which("dconf")
    if conf.is_file() and not conf.is_symlink() and dconf:
        dconf_val = "false" if reduce_motion else "true"
        try:
            old = conf.read_text(encoding="utf-8")
            header = f"[{INTERFACE}]"
            if re.search(r"^enable-animations=(?:true|false)$", old, flags=re.MULTILINE):
                new = re.sub(
                    r"^enable-animations=(?:true|false)$",
                    f"enable-animations={dconf_val}",
                    old,
                    flags=re.MULTILINE,
                )
            elif header in old:
                new = old.replace(f"{header}\n", f"{header}\nenable-animations={dconf_val}\n", 1)
            else:
                sep = "" if old.endswith("\n") or not old else "\n"
                new = f"{old}{sep}\n{header}\nenable-animations={dconf_val}\n"
            lock_changed = False
            if lock_file.is_file() and not lock_file.is_symlink():
                lock_entry = f"/{INTERFACE}/enable-animations"
                old_lock = lock_file.read_text(encoding="utf-8")
                if lock_entry not in old_lock.splitlines():
                    sep = "" if old_lock.endswith("\n") or not old_lock else "\n"
                    _write(lock_file, f"{old_lock}{sep}{lock_entry}\n")
                    lock_changed = True
            if new != old or lock_changed:
                if new != old:
                    _write(conf, new)
                temporary = directory / ".ricebowl-meridian.tmp"
                temporary.unlink(missing_ok=True)
                run(
                    [dconf, "compile", str(temporary), str(source)],
                    check=True,
                    timeout=10,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                )
                if temporary.is_file() and not temporary.is_symlink():
                    os.chmod(temporary, 0o600)
                    os.replace(temporary, database)
                    updated = True
        except (OSError, subprocess.SubprocessError) as error:
            _warn(f"session dconf enable-animations unchanged: {error}")
    return updated


def prepare(config: Path, recipe: object | None, env: Mapping[str, str], *,
            dark: bool | None = None,
            which: Callable[[str], str | None] = shutil.which,
            run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
            ) -> dict[str, str]:
    """Write private Meridian GTK theme, settings.ini & dconf overlay; return env overrides.

    The Windows 10 rice gets its own theme through the same variables
    (``ten_appearance``). Every other rice gets ``{}`` and nothing is written. System cursor theme is
    never modified, and HighContrast GTK accessibility themes always win.
    """
    if window_chrome.uses_win10_theme(recipe):  # type: ignore[arg-type]
        from . import ten_appearance
        return ten_appearance.prepare(config, env, which=which, run=run)
    if not window_chrome.uses_meridian_theme(recipe):  # type: ignore[arg-type]
        return {}
    base = base_environment(env)
    use_dark = prefers_dark(recipe, base) if dark is None else dark
    high_contrast = base.get("GTK_THEME") in luna_appearance.HIGH_CONTRAST_THEMES
    inter_font = prefers_inter_app_font(base)
    layout = decoration_layout(base)
    animations = not prefers_reduce_motion(base)
    values: dict[str, str] = {}

    theme_name: str | None = None
    icon_theme_name: str | None = None
    if not high_contrast:
        try:
            theme_name = _install_private_gtk_theme(config, dark=use_dark)
        except OSError as error:
            _warn(f"private Meridian GTK theme unavailable: {error}")
        if theme_name is not None:
            values["GTK_THEME"] = theme_name
        try:
            icon_theme_name = _install_private_icon_theme(config, dark=use_dark)
        except OSError as error:
            _warn(f"private Meridian icon theme unavailable: {error}")

    cursor = cursor_values(config, "meridian", base) if prefers_meridian_cursor(base) else {}
    values.update(cursor)
    cursor_theme = cursor.get("XCURSOR_THEME")

    try:
        gtk_root = _private_dir(config / "meridian-gtk")
        ini = gtk_settings_ini(
            dark=use_dark, theme_name=theme_name,
            icon_theme_name=icon_theme_name, inter_font=inter_font,
            cursor_theme=cursor_theme, decoration_layout=layout,
            animations=animations,
        )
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
    elif which("qt6ct"):
        values["QT_QPA_PLATFORMTHEME"] = "qt6ct"
    if host.dconf and "DCONF_PROFILE" not in base:
        try:
            profile = _write_dconf(
                config, dark=use_dark, theme_name=theme_name,
                icon_theme_name=icon_theme_name, inter_font=inter_font,
                env=base, dconf=host.dconf, run=run, cursor_theme=cursor_theme,
                decoration_layout=layout, animations=animations,
            )
        except (OSError, subprocess.SubprocessError) as error:
            _warn(f"session dconf profile unavailable: {error}")
            profile = None
        if profile is not None:
            values["DCONF_PROFILE"] = str(profile)
    # Firefox-family browsers (Waterfox, Firefox ESR) run as native Wayland
    # clients, so they never start or keep alive the lazy Xwayland server.
    # D-Bus remoting lets a later "open URL" reach the running instance
    # without X11. An explicit owner setting in the base environment wins.
    for key, value in WAYLAND_BROWSER_ENV.items():
        if key not in base:
            values[key] = value
    return values


def checks(env: Mapping[str, str] | None = None,
           which: Callable[[str], str | None] = shutil.which) -> tuple[tuple[str, str, str, str], ...]:
    """Honest diagnostic rows for Meridian session-private app theming (M9)."""
    source = os.environ if env is None else env
    light_ok = all((ASSETS_THEMES / window_chrome.MERIDIAN_THEME_NAME / p).is_file()
                   for p in ("index.theme", "gtk-3.0/gtk.css", "gtk-4.0/gtk.css"))
    dark_ok = all((ASSETS_THEMES / window_chrome.MERIDIAN_DARK_THEME_NAME / p).is_file()
                  for p in ("index.theme", "gtk-3.0/gtk.css", "gtk-4.0/gtk.css"))
    icons_ok = (ASSETS_ICONS / MERIDIAN_ICON_THEME_NAME / "index.theme").is_file()
    cursor_ok = (ASSETS_CURSORS / MERIDIAN_CURSOR_THEME_NAME / "cursors" / "left_ptr").is_file()
    host = luna_appearance.detect(which)
    qt_note = (
        f"QT_QPA_PLATFORMTHEME=gtk3 via {', '.join(host.qt)} platform plugin(s); "
        "custom-painted Qt widgets and apps overriding palette stay unthemed."
        if host.qt
        else ("qt6ct available" if which("qt6ct")
              else "No Qt gtk3/qt6ct platform theme plugin installed; Qt apps keep default style.")
    )
    return (
        ("meridian_gtk", "ok" if (light_ok and dark_ok) else "missing",
         "Meridian session GTK3/GTK4 accent overlay",
         "Light and dark CSS overlays ready (session-private, ~/.config/gtk-* untouched)."
         if (light_ok and dark_ok) else "Meridian GTK3/GTK4 CSS overlays are missing."),
        ("meridian_dconf", "ok" if host.dconf else "optional",
         "Meridian session dconf color-scheme & CSD layout",
         f"dconf available for session-private color-scheme and {window_buttons_side(source)}-side CSD button-layout."
         if host.dconf else "dconf-cli missing; GTK falls back to session settings.ini."),
        ("meridian_qt", "ok" if (host.qt or which("qt6ct")) else "optional",
         "Meridian Qt palette integration", qt_note),
        ("meridian_cursor", "ok" if cursor_ok else "missing", "Meridian cursor theme",
         "Original RiceBowl-Meridian-Cursors (session-private; XCURSOR_SIZE and the system theme are untouched; "
         "opt out with \"cursor_theme\": false in meridian-appearance.json)."
         if cursor_ok else "RiceBowl-Meridian-Cursors is missing."),
        ("meridian_icons", "ok" if icons_ok else "missing",
         "Meridian squircle icon theme (O-M3)",
         "RiceBowl-Meridian-Icons (inheriting Papirus/Adwaita) ready (session-private)."
         if icons_ok else "RiceBowl-Meridian-Icons is missing."),
        ("meridian_app_font", "ok", "Application interface font",
         "Inter enabled for GTK apps in Meridian (O-M5; session-private)."
         if prefers_inter_app_font(source)
         else "System app font restored via meridian-appearance.json (app_font_inter=false)."),
    )
