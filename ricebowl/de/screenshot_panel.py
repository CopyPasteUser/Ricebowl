"""Shift+Super+5 screenshot panel for Meridian (S9.1).

An on-demand GTK3 window, no resident process. It only collects choices (what to
capture, a timer, where to put it, clipboard copy, thumbnail balloon) and hands them
to ``capture.take_screenshot``, the same code the Print keys use. "Window" is a
rectangle the user drags over the window: labwc exposes no active-window geometry.
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path

from . import capture, preferences

PREFS_FILE = "meridian-screenshot.json"
MODES = ("full", "region", "window")
TIMERS = (0, 5, 10)
DEFAULTS = {"mode": "region", "timer": 0, "place": "screenshots", "copy": True, "thumbnail": True,
            "annotate": False}
_KEYS = {"version", *DEFAULTS}


def _clean(value: object) -> dict | None:
    if type(value) is not dict or value.get("version") != 1 or set(value) - _KEYS:
        return None
    result = dict(DEFAULTS)
    result.update({key: value[key] for key in DEFAULTS if key in value})
    if (result["mode"] not in MODES or result["timer"] not in TIMERS
            or type(result["timer"]) is not int or result["place"] not in capture.PLACES
            or type(result["copy"]) is not bool or type(result["thumbnail"]) is not bool
            or type(result["annotate"]) is not bool):
        return None
    return result


def load() -> dict:
    try:
        raw = preferences._checked_file(preferences._directory() / PREFS_FILE)
        value = json.loads(raw) if raw is not None and len(raw) <= 1024 else None
    except (OSError, UnicodeError, ValueError, preferences.PreferenceError):
        return dict(DEFAULTS)
    return _clean(value) or dict(DEFAULTS)


def save(choices: dict) -> dict:
    cleaned = _clean({"version": 1, **choices})
    if cleaned is None:
        raise ValueError("Screenshot options are not valid")
    directory = preferences._directory()
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o022):
            return cleaned
        fd, temporary = tempfile.mkstemp(prefix=".meridian-shot-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                json.dump({"version": 1, **cleaned}, output, sort_keys=True)
            os.replace(temporary, directory / PREFS_FILE)
        finally:
            Path(temporary).unlink(missing_ok=True)
    except OSError:
        pass
    return cleaned


def run(choices: dict, *, take=capture.take_screenshot) -> int:
    """Capture with the panel's choices. ``window`` and ``region`` are both a dragged rectangle."""
    cleaned = _clean({"version": 1, **choices})
    if cleaned is None:
        raise ValueError("Screenshot options are not valid")
    kwargs = dict(window=cleaned["mode"] != "full", delay=cleaned["timer"], place=cleaned["place"],
                  copy=cleaned["copy"], thumbnail=cleaned["thumbnail"])
    if cleaned.get("annotate"):
        kwargs["annotate"] = True
    return take(**kwargs)


class PanelWindow:
    def __init__(self, Gtk, GLib, translate=lambda text: text):
        self.Gtk, self.GLib, self._ = Gtk, GLib, translate
        self.choices = load()
        self.exit_code = 3
        self.window = Gtk.Window(title=self._("Screenshot"))
        self.window.set_resizable(False)
        self.window.connect("destroy", lambda _w: Gtk.main_quit())
        self.window.connect("key-press-event", self._key)

        from . import _shot_icons, gtk_theme_bridge
        base = "macos"
        try:
            from gi.repository import Gdk
            theme = gtk_theme_bridge.setup_window(
                self.window, icon_name="ricebowl-screenshot", app_id="ricebowl-screenshot",
                Gtk=Gtk, Gdk=Gdk, GLib=GLib,
            )
            if theme:
                base = str(theme.get("base_theme", "macos"))
        except Exception:  # noqa: BLE001 - safe fallback
            pass

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.window.add(outer)

        def make_mode_tiles(icon_size: int, vertical: bool = True, uppercase: bool = False) -> Gtk.Box:
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8 if vertical else 4)
            box.set_homogeneous(True)
            group = None
            tile_btns: dict[str, Gtk.RadioButton] = {}
            for value, opt_label in (
                ("full", "Entire screen"),
                ("region", "Selection"),
                ("window", "Window"),
            ):
                btn = Gtk.RadioButton.new_from_widget(group) if group else Gtk.RadioButton()
                group = group or btn
                btn.set_mode(False)
                btn.get_style_context().add_class("rice-mode-tile")
                inner = Gtk.Box(
                    orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                    spacing=6,
                )
                inner.set_halign(Gtk.Align.CENTER)
                inner.set_valign(Gtk.Align.CENTER)
                inner.pack_start(_shot_icons.make_icon_widget(Gtk, value, size=icon_size), False, False, 0)
                text = self._(opt_label).upper() if uppercase else self._(opt_label)
                lbl = Gtk.Label(label=text)
                if uppercase:
                    lbl.get_style_context().add_class("rice-section-title")
                inner.pack_start(lbl, False, False, 0)
                btn.add(inner)
                btn.set_active(value == self.choices["mode"])
                if value == self.choices["mode"] and base == "xp-luna":
                    btn.get_style_context().add_class("rice-luna-tile-active")

                def _on_toggled(b, v=value):
                    if base == "xp-luna":
                        for k, tb in tile_btns.items():
                            ctx = tb.get_style_context()
                            ctx.add_class("rice-luna-tile-active") if (k == v and b.get_active()) else ctx.remove_class("rice-luna-tile-active")
                    if b.get_active():
                        self.choices.update(mode=v)

                btn.connect("toggled", _on_toggled)
                tile_btns[value] = btn
                box.pack_start(btn, True, True, 0)
            return box

        def make_timer_pills() -> Gtk.Box:
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            box.get_style_context().add_class("rice-seg-box")
            group = None
            for value, opt_label in ((0, "None"), (5, "5s"), (10, "10s")):
                btn = Gtk.RadioButton.new_with_label_from_widget(group, self._(opt_label)) \
                    if group else Gtk.RadioButton.new_with_label(None, self._(opt_label))
                group = group or btn
                btn.set_mode(False)
                btn.get_style_context().add_class("rice-tool-btn")
                btn.set_active(value == self.choices["timer"])
                btn.connect("toggled", lambda b, v=value: b.get_active() and self.choices.update(timer=v))
                box.pack_start(btn, True, True, 0)
            return box

        def make_place_combo() -> Gtk.ComboBoxText:
            combo = Gtk.ComboBoxText()
            for value, opt_label in (
                ("screenshots", "Screenshots"),
                ("desktop", "Desktop"),
                ("documents", "Documents"),
                ("clipboard", "Clipboard only"),
            ):
                combo.append(value, self._(opt_label))
            combo.set_active_id(self.choices["place"])
            combo.connect("changed", lambda w: self.choices.update(place=w.get_active_id() or "screenshots"))
            return combo

        def make_checks_box() -> Gtk.Box:
            checks = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            for key, label in (
                ("copy", "Also copy saved pictures to the clipboard"),
                ("thumbnail", "Show the picture in the notification"),
                ("annotate", "Open in Annotator after capture"),
            ):
                check = Gtk.CheckButton(label=self._(label))
                check.set_active(self.choices[key])
                check.connect("toggled", lambda b, k=key: self.choices.update({k: b.get_active()}))
                checks.pack_start(check, False, False, 0)
            return checks

        def make_capture_btn(label: str, style_class: str = "suggested-action") -> Gtk.Button:
            btn = Gtk.Button()
            btn.get_style_context().add_class(style_class)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.set_halign(Gtk.Align.CENTER)
            row.pack_start(_shot_icons.make_icon_widget(Gtk, "camera", size=16), False, False, 0)
            row.pack_start(Gtk.Label(label=label), False, False, 0)
            btn.add(row)
            btn.connect("clicked", lambda _b: self._capture())
            return btn

        self.status = Gtk.Label()
        self.status.set_xalign(0)
        self.status.set_line_wrap(True)
        self.status.get_style_context().add_class("rice-subtle")

        if base == "phantom":
            # Persona 5 Noir-Comic Tactical Capture HUD
            self.window.set_default_size(600, 0)
            outer.pack_start(
                _shot_icons.make_phantom_banner(
                    Gtk, "PHANTOM // CAPTURE", self._("Selection and Window: drag a rectangle with the mouse."), 62
                ),
                False, False, 0,
            )
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            body.set_border_width(14)
            outer.pack_start(body, True, True, 0)

            body.pack_start(make_mode_tiles(30, vertical=True, uppercase=True), False, False, 0)

            cfg_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            cfg_card.get_style_context().add_class("rice-card")
            left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            tl = Gtk.Label(xalign=0, label=self._("Timer").upper())
            tl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(tl, False, False, 0)
            left_col.pack_start(make_timer_pills(), False, False, 0)
            sl = Gtk.Label(xalign=0, label=self._("Save to").upper())
            sl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(sl, False, False, 0)
            left_col.pack_start(make_place_combo(), False, False, 0)
            cfg_card.pack_start(left_col, True, True, 0)
            cfg_card.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            cfg_card.pack_start(make_checks_box(), True, True, 0)
            body.pack_start(cfg_card, False, False, 0)
            body.pack_start(self.status, False, False, 0)

            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            footer.get_style_context().add_class("rice-statusbar")
            cancel = Gtk.Button(label=self._("Cancel"))
            cancel.connect("clicked", lambda _b: self.window.destroy())
            self.take = make_capture_btn(f"★ {self._('Capture').upper()}", "rice-phantom-cta")
            footer.pack_end(self.take, False, False, 0)
            footer.pack_end(cancel, False, False, 0)
            outer.pack_end(footer, False, False, 0)

        elif base == "windows10":
            # Windows 10 Snip & Sketch Command Bar
            self.window.set_default_size(580, 0)
            cmdbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            cmdbar.get_style_context().add_class("rice-toolbar")
            self.take = make_capture_btn(self._("Capture"))
            cmdbar.pack_start(self.take, False, False, 0)
            cmdbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)
            cmdbar.pack_start(make_mode_tiles(18, vertical=False), True, True, 0)
            outer.pack_start(cmdbar, False, False, 0)

            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            body.set_border_width(14)
            outer.pack_start(body, True, True, 0)

            grid_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            grid_card.get_style_context().add_class("rice-card")
            left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            tl = Gtk.Label(xalign=0, label=self._("Timer"))
            tl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(tl, False, False, 0)
            left_col.pack_start(make_timer_pills(), False, False, 0)
            sl = Gtk.Label(xalign=0, label=self._("Save to"))
            sl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(sl, False, False, 0)
            left_col.pack_start(make_place_combo(), False, False, 0)
            grid_card.pack_start(left_col, True, True, 0)
            grid_card.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            grid_card.pack_start(make_checks_box(), True, True, 0)
            body.pack_start(grid_card, False, False, 0)
            body.pack_start(self.status, False, False, 0)

            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            footer.get_style_context().add_class("rice-statusbar")
            hint = Gtk.Label(xalign=0, label=self._("Selection and Window: drag a rectangle with the mouse."))
            hint.get_style_context().add_class("rice-subtle")
            cancel = Gtk.Button(label=self._("Cancel"))
            cancel.connect("clicked", lambda _b: self.window.destroy())
            footer.pack_start(hint, True, True, 0)
            footer.pack_end(cancel, False, False, 0)
            outer.pack_end(footer, False, False, 0)

        elif base == "xp-luna":
            # Windows XP Classic Glossy Capture Dialog
            self.window.set_default_size(530, 0)
            header, _b = gtk_theme_bridge.make_header(
                Gtk=Gtk,
                icon_name="ricebowl-screenshot",
                title=self._("Screenshot"),
                subtitle=self._("Selection and Window: drag a rectangle with the mouse."),
            )
            outer.pack_start(header, False, False, 0)

            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            body.set_border_width(14)
            outer.pack_start(body, True, True, 0)

            mode_group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            mode_group.get_style_context().add_class("rice-xp-group")
            ml = Gtk.Label(xalign=0, label=self._("Capture"))
            ml.get_style_context().add_class("rice-section-title")
            mode_group.pack_start(ml, False, False, 0)
            mode_group.pack_start(make_mode_tiles(26, vertical=True), False, False, 0)
            body.pack_start(mode_group, False, False, 0)

            opts_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            opts_group.get_style_context().add_class("rice-xp-group")
            left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            tl = Gtk.Label(xalign=0, label=self._("Timer"))
            tl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(tl, False, False, 0)
            left_col.pack_start(make_timer_pills(), False, False, 0)
            sl = Gtk.Label(xalign=0, label=self._("Save to"))
            sl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(sl, False, False, 0)
            left_col.pack_start(make_place_combo(), False, False, 0)
            opts_group.pack_start(left_col, True, True, 0)
            opts_group.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            opts_group.pack_start(make_checks_box(), True, True, 0)
            body.pack_start(opts_group, False, False, 0)
            body.pack_start(self.status, False, False, 0)

            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            footer.get_style_context().add_class("rice-statusbar")
            cancel = Gtk.Button(label=self._("Cancel"))
            cancel.connect("clicked", lambda _b: self.window.destroy())
            self.take = make_capture_btn(self._("Capture"))
            footer.pack_end(cancel, False, False, 0)
            footer.pack_end(self.take, False, False, 0)
            outer.pack_end(footer, False, False, 0)

        else:
            # Meridian (macOS Shift+Cmd+5 Floating Capture Dock)
            self.window.set_default_size(600, 0)
            dock_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            dock_wrap.set_border_width(14)
            outer.pack_start(dock_wrap, True, True, 0)

            dock_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            dock_bar.get_style_context().add_class("rice-card")
            dock_bar.pack_start(make_mode_tiles(24, vertical=True), True, True, 0)
            dock_bar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)
            right_cta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            right_cta.set_valign(Gtk.Align.CENTER)
            self.take = make_capture_btn(self._("Capture"))
            cancel = Gtk.Button(label=self._("Cancel"))
            cancel.connect("clicked", lambda _b: self.window.destroy())
            right_cta.pack_start(self.take, False, False, 0)
            right_cta.pack_start(cancel, False, False, 0)
            dock_bar.pack_end(right_cta, False, False, 0)
            dock_wrap.pack_start(dock_bar, False, False, 0)

            opt_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
            opt_card.get_style_context().add_class("rice-card")
            left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            tl = Gtk.Label(xalign=0, label=self._("Timer"))
            tl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(tl, False, False, 0)
            left_col.pack_start(make_timer_pills(), False, False, 0)
            sl = Gtk.Label(xalign=0, label=self._("Save to"))
            sl.get_style_context().add_class("rice-section-title")
            left_col.pack_start(sl, False, False, 0)
            left_col.pack_start(make_place_combo(), False, False, 0)
            opt_card.pack_start(left_col, True, True, 0)
            opt_card.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            opt_card.pack_start(make_checks_box(), True, True, 0)
            dock_wrap.pack_start(opt_card, False, False, 0)

            hint = Gtk.Label(xalign=0, label=self._("Selection and Window: drag a rectangle with the mouse."))
            hint.get_style_context().add_class("rice-subtle")
            dock_wrap.pack_start(hint, False, False, 0)
            dock_wrap.pack_start(self.status, False, False, 0)

        self.window.show_all()
        self.take.grab_focus()

    def _key(self, _window, event):
        if event.keyval == 0xFF1B:  # Escape
            self.window.destroy()
            return True
        return False

    def _capture(self):
        try:
            self.choices = save(self.choices)
        except ValueError as exc:
            self.status.set_text(self._(str(exc)))
            return
        # Hide first and give the compositor a moment so the panel is not in the picture.
        self.window.hide()
        self.GLib.timeout_add(400, self._finish)

    def _finish(self):
        try:
            self.exit_code = run(self.choices)
        finally:
            self.window.destroy()
        return False


def launch() -> int:
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, GLib, Gtk
    except (ImportError, ValueError) as exc:
        raise RuntimeError("The screenshot panel requires GTK 3 and PyGObject") from exc
    if Gdk.Display.get_default() is None:
        raise RuntimeError("The screenshot panel requires a graphical Wayland display")
    from .ui_catalog import translate
    panel = PanelWindow(Gtk, GLib, translate)
    Gtk.main()
    return panel.exit_code
