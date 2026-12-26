"""Session-only Windows 10 look of GTK programs: flat windows, controls and menus.

The stylesheet is generated from the rice's own mode and accent
(``ten_settings``) and stored in the private session directory, next to what
``meridian_appearance`` writes for Meridian. Nothing global is touched and a
running program keeps the look it started with.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import luna_appearance, meridian_appearance, ten_settings, window_chrome

# One name for both modes: rewriting the file restyles every program opened next.
THEME_NAME = "RiceBowl-Ten"
TEN_ICON_THEME_NAME = "RiceHub-Ten-Penguin"
ASSETS_ICONS = Path(__file__).resolve().parents[2] / "assets" / "icons"

_PALETTES = {
    True: {
        "PAGE": "#202020", "BASE": "#191919", "INK": "#ffffff", "MUTED": "#9d9d9d",
        "BAR": "#2b2b2b", "MENU": "#2b2b2b", "MENUEDGE": "#4a4a4a", "MENUHOVER": "#414141",
        "LINE": "#3d3d3d", "EDGE": "#6e6e6e", "BUTTON": "#333333", "HOVER": "#404040",
        "PRESSED": "#555555", "THUMB": "#4d4d4d", "THUMBHOVER": "#7a7a7a",
    },
    False: {
        "PAGE": "#f3f3f3", "BASE": "#ffffff", "INK": "#111111", "MUTED": "#6b6b6b",
        "BAR": "#ffffff", "MENU": "#f2f2f2", "MENUEDGE": "#c8c8c8", "MENUHOVER": "#dadada",
        "LINE": "#d9d9d9", "EDGE": "#8a8a8a", "BUTTON": "#e1e1e1", "HOVER": "#d0d0d0",
        "PRESSED": "#b8b8b8", "THUMB": "#cdcdcd", "THUMBHOVER": "#a6a6a6",
    },
}

_COLORS = """
@define-color theme_bg_color PAGE;
@define-color theme_fg_color INK;
@define-color theme_base_color BASE;
@define-color theme_text_color INK;
@define-color theme_selected_bg_color ACCENT;
@define-color theme_selected_fg_color ONACCENT;
@define-color theme_unfocused_bg_color PAGE;
@define-color theme_unfocused_fg_color INK;
@define-color theme_unfocused_base_color BASE;
@define-color borders LINE;
@define-color window_bg_color PAGE;
@define-color window_fg_color INK;
@define-color view_bg_color BASE;
@define-color view_fg_color INK;
@define-color headerbar_bg_color BAR;
@define-color headerbar_fg_color INK;
@define-color popover_bg_color MENU;
@define-color popover_fg_color INK;
@define-color card_bg_color BAR;
@define-color accent_bg_color ACCENT;
@define-color accent_fg_color ONACCENT;
@define-color accent_color LINK;
"""

_COMMON = """
.background { background-color: PAGE; color: INK; }
.view, iconview, treeview.view, textview text { background-color: BASE; color: INK; }
.view:selected, iconview:selected, treeview.view:selected, textview text selection {
  background-color: ACCENT; color: ONACCENT; }
selection, *:selected { background-color: ACCENT; color: ONACCENT; }

/* title bars drawn by the program: flat, wide buttons, red Close */
headerbar, .titlebar { background-image: none; background-color: BAR; color: INK;
  border-radius: 0; border-bottom: 1px solid LINE; box-shadow: none; }

/* controls: square, no gradient, no shadow */
button { border-radius: 0; background-image: none; background-color: BUTTON; color: INK;
  border: 1px solid BUTTON; box-shadow: none; text-shadow: none; }
button:hover { background-color: HOVER; border-color: EDGE; }
button:active, button:checked { background-color: PRESSED; border-color: PRESSED; }
button:disabled { color: MUTED; }
button.flat, headerbar button, .titlebar button, toolbar button { background-color: transparent;
  border-color: transparent; }
button.flat:hover, headerbar button:hover, .titlebar button:hover, toolbar button:hover {
  background-color: HOVER; border-color: transparent; }
button.suggested-action { background-image: none; background-color: ACCENT; border-color: ACCENT; color: ONACCENT; }
button.destructive-action { background-image: none; background-color: #c42b1c; border-color: #c42b1c; color: #ffffff; }
entry, spinbutton { border-radius: 0; background-image: none; background-color: BASE; color: INK;
  border: 2px solid EDGE; box-shadow: none; }
entry:focus, spinbutton:focus { border-color: ACCENT; box-shadow: none; }
check, radio { background-image: none; background-color: BASE; border: 1px solid EDGE;
  box-shadow: none; }
check { border-radius: 0; }
check:checked, radio:checked { background-image: none; background-color: ACCENT; border-color: ACCENT; color: ONACCENT; }
switch { min-width: 44px; min-height: 20px; border-radius: 9999px; background-image: none;
  background-color: transparent; border: 2px solid EDGE; color: transparent; font-size: 1px; }
switch slider { border-radius: 9999px; background-image: none; background-color: INK;
  border: none; box-shadow: none; min-width: 12px; min-height: 12px; margin: 2px 3px; }
switch:checked { background-color: ACCENT; border-color: ACCENT; }
switch:checked slider { background-color: ONACCENT; }
scale trough, progressbar trough { border-radius: 0; border: none; background-color: EDGE;
  min-height: 2px; }
scale highlight, progressbar progress { border-radius: 0; border: none; background-color: ACCENT;
  min-height: 2px; }
scale slider { border-radius: 4px; background-image: none; background-color: ACCENT; border: none;
  box-shadow: none; min-width: 8px; min-height: 22px; }
scrollbar, scrollbar trough { background-color: PAGE; border: none; }
scrollbar slider { border-radius: 0; background-color: THUMB; border: none; min-width: 8px;
  min-height: 24px; }
scrollbar slider:hover { background-color: THUMBHOVER; }
notebook > header { background-color: PAGE; border-color: LINE; }
notebook > header tab { border-radius: 0; }
.sidebar, placessidebar, .navigation-sidebar { background-color: BASE; }
tooltip, tooltip.background { border-radius: 0; background-image: none; background-color: MENU;
  color: INK; border: 1px solid EDGE; box-shadow: none; }
tooltip label { color: INK; }
"""

# The row height, edge and hover tone are those of the shell's own menus.
_MENUS_3 = """
decoration, .csd.popup decoration, .csd menu, window.csd > .titlebar, headerbar:first-child,
headerbar:last-child, headerbar:only-child,
.background:not(.tiled):not(.maximized):not(.solid-csd) .titlebar { border-radius: 0; }
headerbar button.titlebutton, .titlebar button.titlebutton { min-width: 44px; min-height: 30px;
  padding: 0; margin: 0; border-radius: 0; }
headerbar button.titlebutton.close:hover, .titlebar button.titlebutton.close:hover {
  background-color: #e81123; color: #ffffff; }
menubar, .menubar { background-image: none; background-color: BAR; color: INK; box-shadow: none;
  border: none; padding: 0; }
menubar > menuitem { margin: 0; padding: 5px 9px; min-height: 16px; border-radius: 0; }
menubar > menuitem:hover { background-color: MENUHOVER; color: INK; box-shadow: none; }
menu, .menu, .context-menu { border-radius: 0; background-image: none; background-color: MENU;
  color: INK; border: 1px solid MENUEDGE; padding: 3px 0; margin: 0; }
menu > menuitem, .menu > menuitem, .context-menu > menuitem { margin: 0; padding: 4px 12px;
  min-height: 18px; border-radius: 0; color: INK; }
menu > menuitem:hover, .menu > menuitem:hover, .context-menu > menuitem:hover {
  background-image: none; background-color: MENUHOVER; color: INK; }
menuitem:disabled, menuitem:disabled label, menuitem accelerator { color: MUTED; }
menu separator, .context-menu separator { background-color: MENUEDGE; min-height: 1px;
  margin: 3px 10px; }
menu menuitem check, menu menuitem radio, .context-menu menuitem check { background-image: none;
  background-color: transparent;
  border: none; box-shadow: none; color: INK; }
popover, popover.background { border-radius: 0; background-image: none; background-color: MENU;
  color: INK; border: 1px solid MENUEDGE; padding: 3px 0; }
modelbutton { border-radius: 0; padding: 4px 12px; min-height: 18px; background-color: transparent;
  border: none; }
modelbutton:hover { background-color: MENUHOVER; color: INK; }
"""

_MENUS_4 = """
window, window.csd { border-radius: 0; }
windowcontrols > button { min-width: 44px; min-height: 30px; padding: 0; margin: 0;
  border-radius: 0; }
windowcontrols > button.close:hover { background-color: #e81123; color: #ffffff; }
menubar { background-color: BAR; color: INK; padding: 0; box-shadow: none; }
menubar > item { padding: 5px 9px; border-radius: 0; }
menubar > item:selected, menubar > item:hover { background-color: MENUHOVER; color: INK; }
popover > contents { border-radius: 0; background-color: MENU; color: INK;
  border: 1px solid MENUEDGE; padding: 3px 0; }
popover.menu modelbutton { border-radius: 0; margin: 0; padding: 4px 12px; min-height: 18px; }
popover.menu modelbutton:hover, popover.menu modelbutton:selected { background-color: MENUHOVER;
  color: INK; }
popover.menu separator { background-color: MENUEDGE; margin: 3px 10px; }
popover.menu accelerator { color: MUTED; }
"""

_BASE_THEME = {
    (3, True): "resource:///org/gtk/libgtk/theme/Adwaita/gtk-contained-dark.css",
    (3, False): "resource:///org/gtk/libgtk/theme/Adwaita/gtk-contained.css",
    (4, True): "resource:///org/gtk/libgtk/theme/Default/Default-dark.css",
    (4, False): "resource:///org/gtk/libgtk/theme/Default/Default-light.css",
}


def stylesheet(prefs: Mapping[str, Any], *, gtk4: bool = False) -> str:
    """The GTK 3 or GTK 4 theme file for the user's mode and accent."""
    dark = bool(prefs.get("dark_mode", True))
    accent = str(prefs.get("accent") or "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = str(ten_settings.DEFAULT_WIN10_PREFS["accent"])
    words = dict(_PALETTES[dark], ACCENT=accent)
    words["LINK"] = ten_settings.readable_on(accent, words["PAGE"])
    words["ONACCENT"] = ("#ffffff" if ten_settings.contrast("#ffffff", accent) >= 4.0
                         else max(("#ffffff", "#000000"),
                                  key=lambda ink: ten_settings.contrast(ink, accent)))
    rules = _COLORS + _COMMON + (_MENUS_4 if gtk4 else _MENUS_3)
    rules = re.sub(r"\b[A-Z]{3,}\b", lambda m: words.get(m.group(0), m.group(0)), rules)
    return (f"/* RiceBowl Windows 10 style {'dark' if dark else 'light'} (generated, MIT) */\n"
            f'@import url("{_BASE_THEME[4 if gtk4 else 3, dark]}");\n{rules}')


def _install_theme(config: Path, prefs: Mapping[str, Any]) -> str:
    name = THEME_NAME
    private = meridian_appearance._private_dir
    root = private(private(private(window_chrome.private_data_dir(config)) / "themes") / name)
    meridian_appearance._write(
        root / "index.theme",
        f"[Desktop Entry]\nType=X-GNOME-Metatheme\nName={name}\n\n"
        f"[X-GNOME-Metatheme]\nGtkTheme={name}\n")
    for gtk4 in (False, True):
        directory = private(root / ("gtk-4.0" if gtk4 else "gtk-3.0"))
        meridian_appearance._write(directory / "gtk.css", stylesheet(prefs, gtk4=gtk4))
    return name


def _install_private_icon_theme(config: Path) -> str | None:
    """Copy Cobalt's original flat icon theme into ``<config>/share/icons``."""
    source = ASSETS_ICONS / TEN_ICON_THEME_NAME
    index = source / "index.theme"
    if not index.is_file():
        return None
    private = meridian_appearance._private_dir
    share = private(window_chrome.private_data_dir(config))
    root = private(private(share / "icons") / TEN_ICON_THEME_NAME)
    meridian_appearance._write(root / "index.theme", index.read_text(encoding="utf-8"))
    for subdir in ("scalable/apps", "scalable/places"):
        src_dir = source / subdir
        if not src_dir.is_dir():
            continue
        dst_dir = private(private(root / "scalable") / Path(subdir).name)
        for svg in sorted(src_dir.glob("*.svg")):
            meridian_appearance._write(dst_dir / svg.name, svg.read_text(encoding="utf-8"))
    return TEN_ICON_THEME_NAME


def refresh(prefs: Mapping[str, Any], env: Mapping[str, str]) -> bool:
    """Apply a changed mode or accent to programs opened from now on.

    Only in a session whose Windows 10 theme is in use; returns whether it was
    rewritten.
    """
    config = env.get("RICEBOWL_DE_SESSION_CONFIG")
    if not config or env.get("GTK_THEME") != THEME_NAME:
        try:
            from . import active_theme, recipes
            active_theme.sync_best_effort(recipes.load("win10"), env)
        except Exception:  # noqa: BLE001 - best-effort theme sync
            pass
        return False
    root = window_chrome.private_data_dir(Path(config)) / "themes" / THEME_NAME
    if not root.is_dir():
        return False
    try:
        _install_theme(Path(config), prefs)
    except OSError as error:
        meridian_appearance._warn(f"program colours unchanged: {error}")
        return False
    dark = bool(prefs.get("dark_mode", True))
    meridian_appearance.refresh_session_scheme(dark, env)
    try:
        from . import recipes, riceprofile
        riceprofile.refresh_current(recipes.load("win10"))
    except Exception:  # noqa: BLE001 - appearance saving must never fail because of this
        pass
    return True


def prepare(config: Path, env: Mapping[str, str], *,
            which: Callable[[str], str | None] = shutil.which,
            run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
            ) -> dict[str, str]:
    """Write the private theme and settings; return the environment overrides.

    The variables are a subset of ``meridian_appearance.MANAGED`` and are kept
    and restored by ``meridian_appearance.environment``.
    """
    base = meridian_appearance.base_environment(env)
    prefs = ten_settings.load_win10_prefs(base)
    dark = bool(prefs.get("dark_mode", True))
    font = meridian_appearance.prefers_inter_app_font(base)
    animations = not meridian_appearance.prefers_reduce_motion(base)
    values: dict[str, str] = meridian_appearance.cursor_values(config, "win10", base)
    cursor = values.get("XCURSOR_THEME")
    theme: str | None = None
    if base.get("GTK_THEME") not in luna_appearance.HIGH_CONTRAST_THEMES:
        try:
            theme = _install_theme(config, prefs)
            values["GTK_THEME"] = theme
        except OSError as error:
            meridian_appearance._warn(f"private Windows 10 GTK theme unavailable: {error}")
    icon_theme_name: str | None = None
    try:
        icon_theme_name = _install_private_icon_theme(config)
    except OSError as error:
        meridian_appearance._warn(f"private Windows 10 icon theme unavailable: {error}")
    try:
        root = meridian_appearance._private_dir(config / "ten-gtk")
        ini = meridian_appearance.gtk_settings_ini(dark=dark, theme_name=theme,
                                                   icon_theme_name=icon_theme_name,
                                                   inter_font=font, cursor_theme=cursor,
                                                   animations=animations)
        for name in ("gtk-3.0", "gtk-4.0"):
            meridian_appearance._write(
                meridian_appearance._private_dir(root / name) / "settings.ini", ini)
        values["XDG_CONFIG_DIRS"] = f"{root}:{base.get('XDG_CONFIG_DIRS') or '/etc/xdg'}"
    except OSError as error:
        meridian_appearance._warn(f"private GTK settings unavailable: {error}")
    host = luna_appearance.detect(which)
    if host.qt:
        values["QT_QPA_PLATFORMTHEME"] = "gtk3"
    if host.dconf and "DCONF_PROFILE" not in base:
        try:
            profile = meridian_appearance._write_dconf(
                config, dark=dark, theme_name=theme, icon_theme_name=icon_theme_name,
                inter_font=font, env=base, dconf=host.dconf, run=run, cursor_theme=cursor,
                animations=animations)
        except (OSError, subprocess.SubprocessError) as error:
            meridian_appearance._warn(f"session dconf profile unavailable: {error}")
            profile = None
        if profile is not None:
            values["DCONF_PROFILE"] = str(profile)
    for key, value in meridian_appearance.WAYLAND_BROWSER_ENV.items():
        if key not in base:
            values[key] = value
    return values
