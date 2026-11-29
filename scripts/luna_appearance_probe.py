#!/usr/bin/env python3
"""CI only: print what a real GTK3 Wayland client sees (LX2 smoke helper).

Prints one JSON object: GtkSettings theme/icon/font/cursor names, the font of
a realized label and the file a themed icon resolves to.
"""
from __future__ import annotations

import json
import sys

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402


def main() -> int:
    display = Gdk.Display.get_default()
    if display is None or type(display).__name__ != "GdkWaylandDisplay":
        print(json.dumps({"error": f"not a Wayland display: {display!r}"}))
        return 1
    settings = Gtk.Settings.get_default()
    result = {key: settings.get_property(key) for key in (
        "gtk-theme-name", "gtk-icon-theme-name", "gtk-font-name",
        "gtk-cursor-theme-name", "gtk-cursor-theme-size")}
    window = Gtk.Window(title="RiceBowl LX2 appearance probe")
    label = Gtk.Label(label="Luna")
    window.add(label)
    window.show_all()
    GLib.timeout_add(400, Gtk.main_quit)
    Gtk.main()
    result["label-font"] = label.get_pango_context().get_font_description().to_string()
    info = Gtk.IconTheme.get_default().lookup_icon("folder", 48, 0)
    result["folder-icon"] = info.get_filename() if info else None
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
