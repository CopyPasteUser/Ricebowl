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
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_border_width(14)
        self.window.add(root)

        def section(title):
            label = Gtk.Label(label=self._(title))
            label.set_xalign(0)
            label.get_style_context().add_class("heading")
            root.pack_start(label, False, False, 0)

        def radios(options, current, setter):
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            group = None
            for value, label in options:
                button = Gtk.RadioButton.new_with_label_from_widget(group, self._(label)) \
                    if group else Gtk.RadioButton.new_with_label(None, self._(label))
                group = group or button
                button.set_active(value == current)
                button.connect("toggled", lambda b, v=value: b.get_active() and setter(v))
                box.pack_start(button, False, False, 0)
            root.pack_start(box, False, False, 0)

        section("Capture")
        radios((("full", "Entire screen"), ("region", "Selection"), ("window", "Window")),
               self.choices["mode"], lambda v: self.choices.update(mode=v))
        self.hint = Gtk.Label(label=self._("Selection and Window: drag a rectangle with the mouse."))
        self.hint.set_xalign(0)
        root.pack_start(self.hint, False, False, 0)
        section("Timer")
        radios(((0, "None"), (5, "5 seconds"), (10, "10 seconds")),
               self.choices["timer"], lambda v: self.choices.update(timer=v))
        section("Save to")
        radios((("screenshots", "Screenshots"), ("desktop", "Desktop"),
                ("documents", "Documents"), ("clipboard", "Clipboard only")),
               self.choices["place"], lambda v: self.choices.update(place=v))
        for key, label in (("copy", "Also copy saved pictures to the clipboard"),
                           ("thumbnail", "Show the picture in the notification"),
                           ("annotate", "Open in Annotator after capture")):
            check = Gtk.CheckButton(label=self._(label))
            check.set_active(self.choices[key])
            check.connect("toggled", lambda b, k=key: self.choices.update({k: b.get_active()}))
            root.pack_start(check, False, False, 0)
        self.status = Gtk.Label()
        self.status.set_xalign(0)
        self.status.set_line_wrap(True)
        root.pack_start(self.status, False, False, 0)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cancel = Gtk.Button(label=self._("Cancel"))
        cancel.connect("clicked", lambda _b: self.window.destroy())
        buttons.pack_end(cancel, False, False, 0)
        self.take = Gtk.Button(label=self._("Capture"))
        self.take.get_style_context().add_class("suggested-action")
        self.take.connect("clicked", lambda _b: self._capture())
        buttons.pack_end(self.take, False, False, 0)
        root.pack_start(buttons, False, False, 0)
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
