"""Session-only XP Luna app appearance for the opt-in labwc session (LX2).

Decision D2: nothing global. This module never runs ``gsettings set``, never
writes ``~/.config`` (gtk-3.0, fontconfig, dconf), ``~/.themes``, ``~/.icons``
or ``/usr``. Everything lives in the marked, owner-private labwc session
directory under ``XDG_RUNTIME_DIR`` (removed at logout) and is reached only
through environment variables of the RiceBowl session's own processes:

* ``GTK_THEME=RiceBowl-Luna`` and the icon theme via the private
  ``<config>/share`` entry that LX1 prepends to ``XDG_DATA_DIRS`` (symlinks to
  the installed ``assets/themes/RiceBowl-Luna/gtk-3.0`` and ``assets/icons``).
  Only ``gtk-3.0`` is linked: the same private ``themes/RiceBowl-Luna`` dir also
  holds the labwc ``openbox-3`` copy written by ``window_chrome``.
* GTK3 on Wayland takes icon theme, font and cursor from GSettings
  ``org.gnome.desktop.interface``, not from ``settings.ini`` (verified: a
  private ``XDG_CONFIG_DIRS`` settings.ini is ignored on Wayland). Those keys
  come from a **session-only dconf profile**: ``DCONF_PROFILE`` names a private
  profile file that keeps the user's own ``user-db:user`` (writable, so app
  preferences still save normally) and adds a private, read-only ``file-db``
  with *locked* Luna values. dconf reads a locked key from the lower database,
  so the user's stored values are shadowed only inside this session and are
  never rewritten; administrator ``system-db`` locks below keep precedence.
  This needs ``dconf compile`` (dconf-cli).
* ``FONTCONFIG_FILE``: a private fonts.conf that includes the system config,
  adds only Wine's LGPL Tahoma files from ``/usr/share/wine/fonts``
  (``fonts-wine``, decision D5; never embedded), prefers Tahoma for
  ``sans-serif`` and aliases Tahoma to Liberation Sans. Its font cache is
  private too, so ``~/.cache/fontconfig`` is not written.
* ``XCURSOR_THEME``/``XCURSOR_PATH``/``XCURSOR_SIZE`` for labwc itself and Qt
  clients: the original ``RiceBowl-Luna-Cursors`` (``scripts/gen_rice_cursors.py``),
  linked into the private ``share/icons``; else an installed free theme
  (DMZ-White).
* ``QT_QPA_PLATFORMTHEME=gtk3`` only if a Qt gtk3 platform-theme plugin is
  installed.

A missing piece never sets its variable; :func:`checks` reports it honestly
as unstyled. Accessibility wins: a RiceSpice ``HighContrast`` GTK theme and
an explicit ``XCURSOR_SIZE`` are kept.

Every variable this module may set is recorded with its original value in
``RICEBOWL_DE_APPEARANCE_BASE``; :func:`environment` restores the originals
first, so switching to any other rice removes all of them exactly.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from xml.sax.saxutils import escape

from . import rice_cursors, window_chrome

ASSETS = Path(__file__).resolve().parents[2] / "assets"
GTK_THEME = "RiceBowl-Luna"
ICON_THEME = "RiceHub-Luna-Icons"
GTK_THEME_SOURCE = ASSETS / "themes" / GTK_THEME
ICON_THEME_SOURCE = ASSETS / "icons" / ICON_THEME
# fonts-wine (LGPL-2.1+) ships Tahoma outside fontconfig's default dirs.
TAHOMA_DIR = Path("/usr/share/wine/fonts")
TAHOMA_FILES = ("tahoma.ttf", "tahomabd.ttf")
LIBERATION_FILES = (
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
)
# Same size as the LX1 labwc menu/OSD font; XP itself used Tahoma 8 pt.
FONT_SIZE = 9
# Installed, freely licensed cursor themes only, in order of preference.
CURSOR_THEMES = ("DMZ-White",)
CURSOR_DIRS = (Path("/usr/share/icons"), Path("/usr/local/share/icons"))
DEFAULT_CURSOR_SIZE = 24
QT_PLUGIN_GLOBS = {
    "qt5": ("/usr/lib/*/qt5/plugins/platformthemes/libqgtk3.so",
            "/usr/lib/qt5/plugins/platformthemes/libqgtk3.so"),
    "qt6": ("/usr/lib/*/qt6/plugins/platformthemes/libqgtk3.so",
            "/usr/lib/qt6/plugins/platformthemes/libqgtk3.so"),
}
HIGH_CONTRAST_THEMES = ("HighContrast", "HighContrastInverse")

MANAGED = ("GTK_THEME", "XCURSOR_THEME", "XCURSOR_SIZE", "XCURSOR_PATH", "FONTCONFIG_FILE",
           "DCONF_PROFILE", "QT_QPA_PLATFORMTHEME")
BASE_KEY = "RICEBOWL_DE_APPEARANCE_BASE"
INTERFACE = "org/gnome/desktop/interface"
_PROFILE_LINE = re.compile(r"(user-db|system-db|file-db|service-db):[A-Za-z0-9._/-]+")
_MAX_PROFILE = 4096


@dataclass(frozen=True)
class Host:
    """Installed, side-effect-free facts the Luna appearance depends on."""

    gtk_theme: bool
    icon_theme: bool
    tahoma: bool
    liberation: bool
    cursor: str | None
    qt: tuple[str, ...]
    dconf: str | None
    own_cursor: bool = False    # the original RiceBowl-Luna-Cursors are installed


def detect(which: Callable[[str], str | None] = shutil.which) -> Host:
    """Look only at fixed installed paths; never at user files or commands."""
    cursor = next((name for name in CURSOR_THEMES for root in CURSOR_DIRS
                   if (root / name / "cursors").is_dir()), None)
    qt = tuple(variant for variant, patterns in QT_PLUGIN_GLOBS.items()
               if any(os.path.isfile(path) for pattern in patterns
                      for path in glob.glob(pattern)))
    return Host(
        gtk_theme=(GTK_THEME_SOURCE / "gtk-3.0/gtk.css").is_file(),
        icon_theme=(ICON_THEME_SOURCE / "index.theme").is_file(),
        tahoma=all((TAHOMA_DIR / name).is_file() for name in TAHOMA_FILES),
        liberation=any(path.is_file() for path in LIBERATION_FILES),
        cursor=cursor, qt=qt, dconf=which("dconf"),
        own_cursor=rice_cursors.available("luna"))


def base_environment(env: Mapping[str, str]) -> dict[str, str]:
    """``env`` with every variable this module set back at its original value."""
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
        # Unknown provenance: leave the variables as they are, drop the marker.
        return result
    for key in MANAGED:
        if original[key] is None:
            result.pop(key, None)
        else:
            result[key] = original[key]
    return result


def environment(env: Mapping[str, str], values: Mapping[str, str]) -> dict[str, str]:
    """Restore the pre-Luna variables, then apply ``values`` (empty = not Luna)."""
    if set(values) - set(MANAGED):
        raise ValueError("Unexpected appearance variable")
    result = base_environment(env)
    if values:
        original = {key: result.get(key) for key in MANAGED}
        result.update(values)
        result[BASE_KEY] = json.dumps(original, sort_keys=True, separators=(",", ":"))
    return result


def _warn(message: str) -> None:
    print(f"RiceBowl: Luna app appearance: {message}", file=sys.stderr)


def _private_dir(directory: Path) -> Path:
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        pass
    info = os.lstat(directory)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
        raise OSError(f"Unsafe private appearance directory: {directory}")
    return directory


def _write(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                           0o600), "w", encoding="utf-8") as output:
        output.write(text)
    os.replace(temporary, path)


def _link(target: Path, source: Path) -> None:
    """Point a private share entry at an installed, read-only asset dir."""
    source = source.resolve(strict=True)
    if os.path.islink(target) and os.readlink(target) == str(source):
        return
    if target.exists() and not target.is_symlink():
        raise OSError(f"Refusing to replace a non-link private entry: {target.name}")
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.unlink(missing_ok=True)
    os.symlink(source, temporary)
    os.replace(temporary, target)


def fonts_conf(cache: Path, *, tahoma: bool = True) -> str:
    """Private fontconfig: one Luna face for GTK, labwc and Mako (P2-1, O-5).

    With ``fonts-wine``: system config + Wine's two Tahoma files only, Tahoma
    preferred for ``sans-serif``. Without it: Tahoma and ``sans-serif`` both
    resolve to Liberation Sans, the same single fallback RicePlate embeds.
    """
    if not tahoma:
        return f"""<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<!-- RiceBowl XP Luna: session-only; removed with the private session directory. -->
<fontconfig>
  <cachedir>{escape(str(cache))}</cachedir>
  <include ignore_missing="no">/etc/fonts/fonts.conf</include>
  <alias binding="strong"><family>Tahoma</family><prefer><family>Liberation Sans</family></prefer></alias>
  <alias binding="strong"><family>sans-serif</family><prefer><family>Liberation Sans</family></prefer></alias>
</fontconfig>
"""
    files = "".join(f"<glob>{escape(str(TAHOMA_DIR / name))}</glob>" for name in TAHOMA_FILES)
    return f"""<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<!-- RiceBowl XP Luna: session-only; removed with the private session directory. -->
<fontconfig>
  <!-- First writable cache dir wins: keep scans out of ~/.cache/fontconfig. -->
  <cachedir>{escape(str(cache))}</cachedir>
  <include ignore_missing="no">/etc/fonts/fonts.conf</include>
  <dir>{escape(str(TAHOMA_DIR))}</dir>
  <selectfont>
    <rejectfont><glob>{escape(str(TAHOMA_DIR))}/*</glob></rejectfont>
    <acceptfont>{files}</acceptfont>
  </selectfont>
  <alias binding="strong"><family>sans-serif</family><prefer><family>Tahoma</family></prefer></alias>
  <alias binding="same"><family>Tahoma</family>
    <accept><family>Liberation Sans</family><family>DejaVu Sans</family></accept></alias>
</fontconfig>
"""


def _data_dirs(env: Mapping[str, str], private: Path) -> list[str]:
    dirs = (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [entry for entry in dirs if os.path.isabs(entry) and Path(entry) != private]


def base_profile(env: Mapping[str, str], private: Path, *,
                 sysconfdir: str = "/etc") -> list[str] | None:
    """The dconf profile the session would use without RiceBowl, or None if unsafe.

    Mirrors dconf's own lookup for the default ``user`` profile: ``/etc``, then
    each ``XDG_DATA_DIRS`` entry; with no file dconf uses ``user-db:user``.
    """
    for prefix in (sysconfdir, *_data_dirs(env, private)):
        candidate = Path(prefix) / "dconf/profile/user"
        try:
            with candidate.open("rb") as stream:
                raw = stream.read(_MAX_PROFILE + 1)
        except FileNotFoundError:
            continue
        except OSError:
            return None
        if len(raw) > _MAX_PROFILE:
            return None
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
        lines = [line.split("#", 1)[0].strip() for line in text.splitlines()]
        lines = [line for line in lines if line]
        if not lines or not all(_PROFILE_LINE.fullmatch(line) for line in lines):
            return None
        return lines
    return ["user-db:user"]


def dconf_keys(host: Host, *, themes: bool, font: str | None,
               cursor_size: int) -> dict[str, str]:
    """GVariant text for the locked org.gnome.desktop.interface keys."""
    keys = {}
    if themes and host.gtk_theme:
        keys["gtk-theme"] = f"'{GTK_THEME}'"
        keys["color-scheme"] = "'prefer-light'"
    if themes and host.icon_theme:
        keys["icon-theme"] = f"'{ICON_THEME}'"
    if host.cursor:
        keys["cursor-theme"] = f"'{host.cursor}'"
        keys["cursor-size"] = str(cursor_size)
    if font:
        keys["font-name"] = f"'{font}'"
    return keys


def _write_dconf(config: Path, keys: Mapping[str, str], env: Mapping[str, str], dconf: str,
                 run: Callable[..., subprocess.CompletedProcess]) -> Path | None:
    share = window_chrome.private_data_dir(config)
    lines = base_profile(env, share)
    if lines is None:
        _warn("the system dconf profile is not understood; GTK icons, font and cursor "
              "are not overlaid")
        return None
    directory = _private_dir(config / "dconf")
    database = directory / "ricebowl-luna"
    if re.search(r"\s", str(database)):
        return None
    source = _private_dir(directory / "ricebowl-luna.d")
    locks = _private_dir(source / "locks")
    _write(source / "00-ricebowl-luna", f"[{INTERFACE}]\n" + "".join(
        f"{key}={value}\n" for key, value in sorted(keys.items())))
    _write(locks / "00-ricebowl-luna", "".join(
        f"/{INTERFACE}/{key}\n" for key in sorted(keys)))
    temporary = directory / ".ricebowl-luna.tmp"
    temporary.unlink(missing_ok=True)
    run([dconf, "compile", str(temporary), str(source)], check=True, timeout=10,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    if not temporary.is_file() or temporary.is_symlink():
        raise OSError("dconf compile produced no database")
    os.chmod(temporary, 0o600)
    os.replace(temporary, database)
    entry = f"file-db:{database}"
    at = 1 if lines[0].startswith("user-db:") else 0
    profile = directory / "profile"
    _write(profile, "\n".join([*lines[:at], entry, *lines[at:]]) + "\n")
    return profile


def _cursor_size(env: Mapping[str, str]) -> int:
    value = env.get("XCURSOR_SIZE", "")
    return int(value) if value.isdigit() and 8 <= int(value) <= 256 else DEFAULT_CURSOR_SIZE


def prepare(config: Path, recipe: object | None, env: Mapping[str, str], *,
            host: Host | None = None, which: Callable[[str], str | None] = shutil.which,
            run: Callable[..., subprocess.CompletedProcess] = subprocess.run
            ) -> dict[str, str]:
    """Write the private Luna appearance files; return the variables to set.

    Non-Luna rices get ``{}`` and nothing is written. Never raises for a
    missing or broken optional piece: that piece is simply not applied.
    """
    if not window_chrome.uses_luna_theme(recipe):  # type: ignore[arg-type]
        return {}
    host = detect(which) if host is None else host
    base = base_environment(env)
    themes = base.get("GTK_THEME", "").split(":", 1)[0] not in HIGH_CONTRAST_THEMES
    values: dict[str, str] = {}
    share = window_chrome.private_data_dir(config)
    try:
        if themes and (host.gtk_theme or host.icon_theme):
            _private_dir(share)
            if host.gtk_theme:
                theme = _private_dir(_private_dir(share / "themes") / GTK_THEME)
                for version in ("gtk-3.0", "gtk-4.0"):
                    _link(theme / version, GTK_THEME_SOURCE / version)
                values["GTK_THEME"] = GTK_THEME
            if host.icon_theme:
                _link(_private_dir(share / "icons") / ICON_THEME, ICON_THEME_SOURCE)
    except OSError as error:
        _warn(f"GTK theme unavailable: {error}")
        values.pop("GTK_THEME", None)
        host = replace(host, gtk_theme=False, icon_theme=False)
    cursor_size = _cursor_size(base)
    own: dict[str, str] = {}
    if host.own_cursor:
        try:
            own = rice_cursors.values(config, "luna", base)
        except OSError as error:
            _warn(f"RiceBowl Luna cursors unavailable: {error}")
    if own:
        # The original RiceBowl Luna set wins over the free fallback theme.
        host = replace(host, cursor=own["XCURSOR_THEME"])
        values["XCURSOR_PATH"] = own["XCURSOR_PATH"]
    if host.cursor:
        values["XCURSOR_THEME"] = host.cursor
        values["XCURSOR_SIZE"] = str(cursor_size)
    font = None
    if host.tahoma:
        try:
            fonts = _private_dir(config / "fontconfig")
            cache = _private_dir(fonts / "cache")
            _write(fonts / "fonts.conf", fonts_conf(cache))
            values["FONTCONFIG_FILE"] = str(fonts / "fonts.conf")
            font = f"Tahoma {FONT_SIZE}"
        except OSError as error:
            _warn(f"Tahoma font configuration unavailable: {error}")
    if font is None and host.liberation:
        try:
            fonts = _private_dir(config / "fontconfig")
            cache = _private_dir(fonts / "cache")
            _write(fonts / "fonts.conf", fonts_conf(cache, tahoma=False))
            values["FONTCONFIG_FILE"] = str(fonts / "fonts.conf")
        except OSError as error:
            _warn(f"Liberation Sans font configuration unavailable: {error}")
        font = f"Liberation Sans {FONT_SIZE}"
    if host.qt:
        values["QT_QPA_PLATFORMTHEME"] = "gtk3"
    keys = dconf_keys(host, themes=themes, font=font, cursor_size=cursor_size)
    if host.dconf and keys and "DCONF_PROFILE" not in base:
        try:
            profile = _write_dconf(config, keys, base, host.dconf, run)
        except (OSError, subprocess.SubprocessError) as error:
            _warn(f"session dconf profile unavailable: {error}")
            profile = None
        if profile is not None:
            values["DCONF_PROFILE"] = str(profile)
    return values


def checks(env: Mapping[str, str], host: Host) -> list[tuple[str, str, str, str]]:
    """(key, status, label, detail) rows for ``ricebowl de check``."""
    base = base_environment(env)
    rows = []
    if host.gtk_theme and host.icon_theme:
        rows.append(("luna-gtk-theme", "ok", "Luna GTK3 theme and icons",
                     "Installed; applied only inside the Luna session (GTK_THEME, private "
                     "XDG_DATA_DIRS)."))
    else:
        rows.append(("luna-gtk-theme", "unstyled", "Luna GTK3 theme and icons",
                     "RiceBowl-Luna assets missing from this installation; GTK apps keep "
                     "their default look in Luna."))
    if host.dconf and "DCONF_PROFILE" not in base:
        rows.append(("luna-gsettings", "ok", "Luna GTK icons, font and cursor",
                     "Session-only dconf profile over your own settings; nothing is "
                     "written to ~/.config/dconf."))
    elif host.dconf:
        rows.append(("luna-gsettings", "unstyled", "Luna GTK icons, font and cursor",
                     "A custom DCONF_PROFILE is set; RiceBowl leaves it alone, so GTK apps "
                     "keep your icon theme, font and cursor in Luna."))
    else:
        rows.append(("luna-gsettings", "unstyled", "Luna GTK icons, font and cursor",
                     "dconf-cli is not installed; GTK apps on Wayland keep your icon theme, "
                     "font and cursor in Luna (the GTK theme still applies)."))
    if host.tahoma:
        rows.append(("luna-font", "ok", "Luna Tahoma font",
                     "Wine's LGPL Tahoma (fonts-wine) via a private fontconfig file."))
    else:
        rows.append(("luna-font", "unstyled", "Luna Tahoma font",
                     "fonts-wine is not installed; Luna uses Liberation Sans instead"
                     + ("." if host.liberation else ", which is also missing.")))
    if host.own_cursor:
        rows.append(("luna-cursor", "ok", "Luna cursor theme",
                     "Original RiceBowl-Luna-Cursors; used by labwc and apps in Luna only."))
    elif host.cursor:
        rows.append(("luna-cursor", "ok", "Luna cursor theme",
                     f"{host.cursor} (free, installed); used by labwc and apps in Luna only."))
    else:
        rows.append(("luna-cursor", "unstyled", "Luna cursor theme",
                     "No supported free cursor theme (dmz-cursor-theme) installed; the "
                     "default cursor stays. Installing it may change the system default "
                     "cursor through update-alternatives."))
    missing = [variant for variant in ("qt5", "qt6") if variant not in host.qt]
    if not missing:
        rows.append(("luna-qt", "ok", "Qt apps follow the Luna GTK style",
                     "qt5/qt6 gtk3 platform themes installed (QT_QPA_PLATFORMTHEME=gtk3)."))
    else:
        names = " and ".join(f"{variant}-gtk-platformtheme" for variant in missing)
        rows.append(("luna-qt", "unstyled", "Qt apps follow the Luna GTK style",
                     f"{names} not installed; those Qt apps stay unstyled in Luna."))
    rows.append(("luna-toolkit-limits", "limit", "Luna app styling limits",
                 "GTK4/libadwaita apps keep their own theme (icons, font and cursor still "
                 "apply); client-side decorated browsers draw their own frames. After a "
                 "live switch, apps started by labwc itself keep the login rice's look "
                 "until the next login."))
    return rows
