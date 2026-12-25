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


_RICE_PREVIEWS: dict[str, tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], str]] = {
    # rid: (bg_rgb, panel_rgb, accent_rgb, tagline)
    "meridian": ((0.18, 0.24, 0.36), (0.92, 0.93, 0.96), (0.04, 0.52, 1.0), "Rounded translucent dock & bar"),
    "win10": ((0.06, 0.14, 0.24), (0.12, 0.12, 0.14), (0.0, 0.47, 0.84), "Sharp flat tiles & Start menu"),
    "xp-luna-columns": ((0.22, 0.52, 0.28), (0.10, 0.35, 0.78), (0.90, 0.55, 0.17), "Classic glossy blue & warm cream"),
    "phantom": ((0.04, 0.04, 0.05), (0.85, 0.02, 0.09), (0.85, 0.02, 0.09), "High-contrast Noir-Comic style"),
}


def launch() -> int:
    """Open the on-demand GTK3 Welcome wizard."""
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    from . import active_theme, gtk_theme_bridge

    current_rice = recipes.current_selection()[0]
    selected = {"rice": current_rice if current_rice in VALID_RICES else "meridian"}

    window = Gtk.Window(title=_("Welcome to RiceBowl"))
    window.set_default_size(680, 580)
    window.set_position(Gtk.WindowPosition.CENTER)

    def _preview_theme(rid: str, is_dark: bool) -> None:
        try:
            rec = recipes.load(rid)
            data = active_theme.build_dict(rec, env={"RICEBOWL_COLOR_SCHEME": "prefer-dark" if is_dark else "prefer-light"})
            data["color_mode"] = "dark" if is_dark else "light"
            # Override palette to reflect toggled dark/light immediately.
            base = data.get("base_theme", "macos")
            pal = active_theme._BUILTIN_PALETTES.get((base, data["color_mode"]))
            if pal:
                data["palette"] = dict(pal)
        except Exception:  # noqa: BLE001
            data = None
        gtk_theme_bridge.setup_window(
            window, icon_name="ricebowl-welcome", app_id="ricebowl-welcome",
            Gtk=Gtk, Gdk=Gdk, GLib=GLib, theme_override=data,
        )

    initial_dark = not selected["rice"].startswith("xp-luna")
    _preview_theme(selected["rice"], initial_dark)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.add(outer)

    header, _badge = gtk_theme_bridge.make_header(
        Gtk=Gtk,
        icon_name="ricebowl-welcome",
        title=_("Welcome to RiceBowl"),
        subtitle=_("Choose your language, desktop rice, and default app skins."),
    )
    outer.pack_start(header, False, False, 0)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    root.set_border_width(16)
    outer.pack_start(root, True, True, 0)

    rice_hdr = Gtk.Label(xalign=0, label=_("DESKTOP RICE"))
    rice_hdr.get_style_context().add_class("rice-section-title")
    root.pack_start(rice_hdr, False, False, 0)

    cards_grid = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
    card_buttons: dict[str, Gtk.Button] = {}

    def _update_card_selection() -> None:
        for rid, btn in card_buttons.items():
            ctx = btn.get_style_context()
            if rid == selected["rice"]:
                ctx.add_class("rice-choice-card-active")
            else:
                ctx.remove_class("rice-choice-card-active")

    for idx, (rid, rlabel) in enumerate(RICE_CHOICES):
        bg_c, panel_c, acc_c, tagline = _RICE_PREVIEWS.get(
            rid, ((0.15, 0.18, 0.24), (0.25, 0.28, 0.35), (0.2, 0.5, 0.9), "")
        )
        btn = Gtk.Button()
        btn.get_style_context().add_class("rice-choice-card")
        cbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        mini = Gtk.DrawingArea()
        mini.set_size_request(-1, 56)

        def _draw_mini(w, cr, bg=bg_c, pn=panel_c, ac=acc_c, key=rid) -> bool:
            width = max(1, w.get_allocated_width())
            height = max(1, w.get_allocated_height())
            cr.set_source_rgb(*bg)
            cr.rectangle(0, 0, width, height)
            cr.fill()
            # Diagonal accent slash for Phantom, clean bottom panel for others.
            if key == "phantom":
                cr.set_source_rgb(*ac)
                cr.move_to(0, height)
                cr.line_to(width * 0.42, 0)
                cr.line_to(width * 0.56, 0)
                cr.line_to(width * 0.14, height)
                cr.close_path()
                cr.fill()
                cr.set_source_rgb(1, 1, 1)
                cr.set_line_width(2)
                cr.rectangle(10, 10, width * 0.46, height - 24)
                cr.stroke()
            elif key == "meridian":
                # Top translucent menu bar
                cr.set_source_rgba(*pn, 0.88)
                cr.rectangle(0, 0, width, 7)
                cr.fill()
                # Floating rounded app window with traffic-light dots
                cr.set_source_rgba(1, 1, 1, 0.92)
                cr.rectangle(14, 12, width * 0.54, height - 28)
                cr.fill()
                for di, col in enumerate(((1.0, 0.37, 0.34), (1.0, 0.74, 0.18), (0.16, 0.78, 0.25))):
                    cr.set_source_rgb(*col)
                    cr.arc(20 + di * 6, 16, 2, 0, 6.2832)
                    cr.fill()
                # Centered floating rounded Dock pill with colored app dots
                dw = min(width * 0.58, 76)
                dx = (width - dw) / 2
                cr.set_source_rgba(*pn, 0.85)
                cr.rectangle(dx, height - 11, dw, 8)
                cr.fill()
                for di, col in enumerate((ac, (0.2, 0.78, 0.35), (1.0, 0.62, 0.04), (0.69, 0.32, 0.87))):
                    cr.set_source_rgb(*col)
                    cr.arc(dx + 9 + di * ((dw - 18) / 3), height - 7, 2.3, 0, 6.2832)
                    cr.fill()
            elif key.startswith("xp-luna"):
                # Sky-blue backdrop + rolling green hill
                cr.set_source_rgb(0.24, 0.56, 0.90)
                cr.rectangle(0, 0, width, height)
                cr.fill()
                cr.set_source_rgb(0.32, 0.68, 0.24)
                cr.rectangle(0, height * 0.56, width, height * 0.44)
                cr.fill()
                # Royal-blue taskbar + glossy green Start pill
                cr.set_source_rgb(0.14, 0.37, 0.83)
                cr.rectangle(0, height - 12, width, 12)
                cr.fill()
                cr.set_source_rgb(0.22, 0.55, 0.16)
                cr.rectangle(0, height - 12, 28, 12)
                cr.fill()
                # White window with royal-blue caption + red close button
                cr.set_source_rgb(1, 1, 1)
                cr.rectangle(12, 10, width * 0.54, height - 28)
                cr.fill()
                cr.set_source_rgb(0.0, 0.33, 0.89)
                cr.rectangle(12, 10, width * 0.54, 7)
                cr.fill()
                cr.set_source_rgb(0.88, 0.29, 0.20)
                cr.rectangle(12 + width * 0.54 - 7, 11, 6, 5)
                cr.fill()
            else:
                cr.set_source_rgb(*pn)
                cr.rectangle(0, height - 12, width, 12)
                cr.fill()
                cr.set_source_rgb(*ac)
                cr.rectangle(6, height - 9, 24, 6)
                cr.fill()
                cr.set_source_rgba(1, 1, 1, 0.9)
                cr.rectangle(12, 10, width * 0.52, height - 28)
                cr.fill()
                cr.set_source_rgb(*ac)
                cr.rectangle(12, 10, width * 0.52, 6)
                cr.fill()
            return False

        mini.connect("draw", _draw_mini)
        cbox.pack_start(mini, False, False, 0)
        name_lbl = Gtk.Label(xalign=0, label=rlabel)
        name_lbl.get_style_context().add_class("rice-title")
        sub_lbl = Gtk.Label(xalign=0, label=_(tagline) if tagline else "")
        sub_lbl.get_style_context().add_class("rice-subtle")
        sub_lbl.set_ellipsize(3)
        cbox.pack_start(name_lbl, False, False, 0)
        cbox.pack_start(sub_lbl, False, False, 0)
        btn.add(cbox)

        def _pick(_b, target=rid) -> None:
            selected["rice"] = target
            _update_card_selection()
            _preview_theme(target, dark_switch.get_active())

        btn.connect("clicked", _pick)
        card_buttons[rid] = btn
        cards_grid.attach(btn, idx % 2, idx // 2, 1, 1)
    root.pack_start(cards_grid, False, False, 0)

    prefs_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    prefs_card.get_style_context().add_class("rice-card")
    grid = Gtk.Grid(column_spacing=14, row_spacing=10)

    lang_lbl = Gtk.Label(label=_("Language"), xalign=0)
    lang_lbl.set_hexpand(True)
    lang_combo = Gtk.ComboBoxText()
    for code in language_prefs.SUPPORTED:
        label = _(language_prefs.LANGUAGE_LABELS[code])
        if code in ui_catalog.PARTIAL_LANGUAGES:
            label += f" ({_('partly English')})"
        lang_combo.append(code, label)
    lang_combo.set_active_id(language_prefs.load())
    grid.attach(lang_lbl, 0, 0, 1, 1)
    grid.attach(lang_combo, 1, 0, 1, 1)

    dark_lbl = Gtk.Label(label=_("Dark mode"), xalign=0)
    dark_switch = Gtk.Switch()
    dark_switch.set_halign(Gtk.Align.END)
    dark_switch.set_active(True)
    dark_switch.connect("notify::active", lambda sw, _ps: _preview_theme(selected["rice"], sw.get_active()))
    grid.attach(dark_lbl, 0, 1, 1, 1)
    grid.attach(dark_switch, 1, 1, 1, 1)

    term_lbl = Gtk.Label(label=_("Use rice terminal style"), xalign=0)
    term_switch = Gtk.Switch()
    term_switch.set_halign(Gtk.Align.END)
    term_switch.set_active(terminal_skins.enabled())
    grid.attach(term_lbl, 0, 2, 1, 1)
    grid.attach(term_switch, 1, 2, 1, 1)

    browser_lbl = Gtk.Label(label=_("Use rice browser style"), xalign=0)
    browser_switch = Gtk.Switch()
    browser_switch.set_halign(Gtk.Align.END)
    browser_switch.set_active(browser_skins.enabled())
    grid.attach(browser_lbl, 0, 3, 1, 1)
    grid.attach(browser_switch, 1, 3, 1, 1)

    prefs_card.pack_start(grid, False, False, 0)
    root.pack_start(prefs_card, False, False, 0)

    status = Gtk.Label(label="")
    status.set_xalign(0)
    status.set_line_wrap(True)
    status.get_style_context().add_class("rice-subtle")
    root.pack_start(status, False, False, 0)

    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.get_style_context().add_class("rice-statusbar")
    skip_btn = Gtk.Button(label=_("Skip"))
    apply_btn = Gtk.Button(label=_("Apply and finish"))
    apply_btn.get_style_context().add_class("suggested-action")
    footer.pack_end(apply_btn, False, False, 0)
    footer.pack_end(skip_btn, False, False, 0)
    outer.pack_end(footer, False, False, 0)

    _update_card_selection()

    def _skip(_btn):
        mark_completed()
        Gtk.main_quit()

    def _apply(_btn):
        try:
            apply_choices(
                rice=selected["rice"],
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
