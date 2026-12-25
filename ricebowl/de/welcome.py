"""First-run / Welcome setup wizard for RiceBowl Wayland sessions.

Guides a user on first login (or when opened from the app menu) through:
- UI Language (all 10 options backed by ``ui-language.json``)
- Desktop Rice (Cobalt, Luna, Meridian, Phantom)
- Light / Dark appearance
- Browser & Terminal skin opt-ins

All choices reuse the existing RiceBowl settings backends; nothing runs in the
background after closing.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import (
    active_theme,
    browser_skins,
    language_prefs,
    meridian_settings,
    recipes,
    ten_settings,
    terminal_skins,
    ui_catalog,
)
from .ui_catalog import translate as _

RICE_CHOICES: tuple[tuple[str, str], ...] = (
    ("meridian", "Meridian (macOS)"),
    ("win10", "Cobalt (Windows 10)"),
    ("xp-luna-columns", "Luna (Windows XP)"),
    ("phantom", "Phantom (Noir-Comic)"),
)
VALID_RICES = frozenset(item[0] for item in RICE_CHOICES)
MARKER_FILE = "welcome-done.json"


def _config_dir(env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    raw = source.get("XDG_CONFIG_HOME") or ""
    if raw and os.path.isabs(raw):
        return Path(raw) / "ricebowl"
    home = source.get("HOME") or str(Path.home())
    return Path(home) / ".config" / "ricebowl"


def marker_path(env: Mapping[str, str] | None = None) -> Path:
    return _config_dir(env) / MARKER_FILE


def is_completed(env: Mapping[str, str] | None = None) -> bool:
    path = marker_path(env)
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 1024:
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
        return isinstance(data, dict) and data.get("version") == 1 and bool(data.get("completed"))
    except (OSError, ValueError, UnicodeDecodeError):
        return False


def mark_completed(env: Mapping[str, str] | None = None) -> Path:
    path = marker_path(env)
    for parent in (path.parent.parent, path.parent):
        if not parent.exists() and not parent.is_symlink():
            parent.mkdir(mode=0o700)
            os.chmod(parent, 0o700)
    payload = json.dumps({"version": 1, "completed": True}, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".welcome-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)
    return path


def apply_choices(
    *,
    rice: str,
    dark: bool = True,
    language: str = "auto",
    browser_style: bool = True,
    terminal_style: bool = True,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Persist initial RiceBowl setup preferences and mark the wizard complete."""
    if rice not in VALID_RICES:
        raise ValueError(f"Unsupported rice: {rice!r}")
    if language not in language_prefs.SUPPORTED:
        raise ValueError(f"Unsupported language: {language!r}")

    saved_lang = language_prefs.save(language, env)
    if rice == "win10":
        ten_settings.save_win10_prefs({"dark_mode": bool(dark)}, env)
    elif rice == "meridian":
        meridian_settings.save_appearance_mode("dark" if dark else "light", env)

    terminal_skins.set_enabled(bool(terminal_style), env)

    loaded = recipes.load(rice)
    theme_env = dict(os.environ if env is None else env)
    if rice in ("phantom", "xp-luna-columns"):
        theme_env["RICEBOWL_COLOR_SCHEME"] = "prefer-dark" if dark else "prefer-light"
    active_theme.sync_best_effort(loaded, theme_env)

    browser_res: dict[str, Any] = {"enabled": False, "updated_profiles": []}
    if browser_style:
        browser_res = browser_skins.apply(recipe=loaded, env=theme_env, enable=True)
    else:
        browser_skins.set_enabled(False, env)

    done_path = mark_completed(env)
    return {
        "ok": True,
        "rice": rice,
        "dark": bool(dark),
        "language": saved_lang,
        "terminal_style": bool(terminal_style),
        "browser_style": bool(browser_style),
        "browser_profiles": len(browser_res.get("updated_profiles", ())),
        "marker": str(done_path),
    }


def launch() -> int:
    """Open the on-demand GTK3 Welcome wizard."""
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    from . import gtk_theme_bridge

    window = Gtk.Window(title=_("Welcome to RiceBowl"))
    window.set_default_size(520, 420)
    window.set_position(Gtk.WindowPosition.CENTER)
    gtk_theme_bridge.apply_active_theme(window, Gtk=Gtk, Gdk=Gdk)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    root.set_border_width(18)
    window.add(root)

    title = Gtk.Label()
    title.set_markup(f"<span size='x-large' weight='bold'>{_('Welcome to RiceBowl')}</span>")
    title.set_xalign(0)
    root.pack_start(title, False, False, 0)

    subtitle = Gtk.Label(label=_("Choose your language, desktop rice, and default app skins."))
    subtitle.set_xalign(0)
    subtitle.set_line_wrap(True)
    root.pack_start(subtitle, False, False, 0)

    grid = Gtk.Grid(column_spacing=14, row_spacing=10)
    root.pack_start(grid, True, True, 4)

    lang_lbl = Gtk.Label(label=_("Language"))
    lang_lbl.set_xalign(0)
    lang_combo = Gtk.ComboBoxText()
    for code in language_prefs.SUPPORTED:
        label = _(language_prefs.LANGUAGE_LABELS[code])
        if code in ui_catalog.PARTIAL_LANGUAGES:
            label += f" ({_('partly English')})"
        lang_combo.append(code, label)
    lang_combo.set_active_id(language_prefs.load())
    grid.attach(lang_lbl, 0, 0, 1, 1)
    grid.attach(lang_combo, 1, 0, 1, 1)

    rice_lbl = Gtk.Label(label=_("Desktop Rice"))
    rice_lbl.set_xalign(0)
    rice_combo = Gtk.ComboBoxText()
    for rid, rlabel in RICE_CHOICES:
        rice_combo.append(rid, rlabel)
    current_rice = recipes.current_selection()[0]
    rice_combo.set_active_id(current_rice if current_rice in VALID_RICES else "meridian")
    grid.attach(rice_lbl, 0, 1, 1, 1)
    grid.attach(rice_combo, 1, 1, 1, 1)

    dark_lbl = Gtk.Label(label=_("Dark mode"))
    dark_lbl.set_xalign(0)
    dark_switch = Gtk.Switch()
    dark_switch.set_halign(Gtk.Align.START)
    dark_switch.set_active(True)
    grid.attach(dark_lbl, 0, 2, 1, 1)
    grid.attach(dark_switch, 1, 2, 1, 1)

    term_lbl = Gtk.Label(label=_("Use rice terminal style"))
    term_lbl.set_xalign(0)
    term_switch = Gtk.Switch()
    term_switch.set_halign(Gtk.Align.START)
    term_switch.set_active(terminal_skins.enabled())
    grid.attach(term_lbl, 0, 3, 1, 1)
    grid.attach(term_switch, 1, 3, 1, 1)

    browser_lbl = Gtk.Label(label=_("Use rice browser style"))
    browser_lbl.set_xalign(0)
    browser_switch = Gtk.Switch()
    browser_switch.set_halign(Gtk.Align.START)
    browser_switch.set_active(browser_skins.enabled())
    grid.attach(browser_lbl, 0, 4, 1, 1)
    grid.attach(browser_switch, 1, 4, 1, 1)

    status = Gtk.Label(label="")
    status.set_xalign(0)
    status.set_line_wrap(True)
    root.pack_start(status, False, False, 0)

    buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    skip_btn = Gtk.Button(label=_("Skip"))
    apply_btn = Gtk.Button(label=_("Apply and finish"))
    apply_btn.get_style_context().add_class("suggested-action")
    buttons.pack_end(apply_btn, False, False, 0)
    buttons.pack_end(skip_btn, False, False, 0)
    root.pack_end(buttons, False, False, 0)

    def _skip(_btn):
        mark_completed()
        Gtk.main_quit()

    def _apply(_btn):
        try:
            apply_choices(
                rice=rice_combo.get_active_id() or "meridian",
                dark=dark_switch.get_active(),
                language=lang_combo.get_active_id() or "auto",
                browser_style=browser_switch.get_active(),
                terminal_style=term_switch.get_active(),
            )
            Gtk.main_quit()
        except Exception as exc:  # noqa: BLE001 - show honest error in wizard
            status.set_text(str(exc))

    skip_btn.connect("clicked", _skip)
    apply_btn.connect("clicked", _apply)
    window.connect("destroy", lambda _w: Gtk.main_quit())
    window.show_all()
    Gtk.main()
    return 0
