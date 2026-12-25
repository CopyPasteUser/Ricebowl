"""On-demand RiceBowl Font Viewer built on ``ricebowl.de.fonts``.

Read-only inventory with live Pango preview, style/size controls, editable
pangram, copy-family button, and open-folder shortcut.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import Any

from . import fonts

DEFAULT_SAMPLE = "The quick brown fox jumps over the lazy dog. 0123456789 ÄÖÜäöüß"


def group_families(faces: list[fonts.FontFace]) -> list[dict[str, Any]]:
    """Group ``FontFace`` records by case-insensitive family name."""
    grouped: dict[str, dict[str, Any]] = {}
    for face in faces:
        key = face.family.casefold()
        entry = grouped.setdefault(key, {"family": face.family, "faces": []})
        entry["faces"].append(face)
    for entry in grouped.values():
        entry["faces"].sort(key=lambda f: f.style.casefold())
    return sorted(grouped.values(), key=lambda e: e["family"].casefold())


def filter_families(families: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """Return families whose name contains ``query`` (case-insensitive)."""
    term = (query or "").strip().casefold()
    if not term:
        return list(families)
    return [entry for entry in families if term in entry["family"].casefold()]


def _copy_text(text: str, Gtk=None, Gdk=None) -> bool:
    tool = shutil.which("wl-copy")
    if tool:
        try:
            subprocess.run([tool], input=text.encode("utf-8"), check=False, timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            pass
    if Gtk is not None and Gdk is not None:
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(text, -1)
        cb.store()
        return True
    return False


def launch() -> int:
    """Open the GTK3 Font Viewer window."""
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("Pango", "1.0")
        from gi.repository import Gdk, Gtk, Pango
    except (ImportError, ValueError):
        return 2

    from . import gtk_theme_bridge, ui_catalog
    _ = ui_catalog.translate

    try:
        all_families = group_families(fonts.installed_fonts())
    except fonts.FontCatalogError:
        all_families = []

    window = Gtk.Window(title=_("RiceBowl Font Viewer"))
    window.set_default_size(820, 520)
    gtk_theme_bridge.apply_active_theme(window, Gtk=Gtk, Gdk=Gdk)

    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    paned.set_position(250)
    window.add(paned)

    # Left pane: searchable family list
    left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    left.set_border_width(8)
    search_entry = Gtk.SearchEntry()
    search_entry.set_placeholder_text(_("Search fonts…"))
    left.pack_start(search_entry, False, False, 0)

    listbox = Gtk.ListBox()
    scroll_left = Gtk.ScrolledWindow()
    scroll_left.add(listbox)
    left.pack_start(scroll_left, True, True, 0)
    paned.pack1(left, False, False)

    # Right pane: preview + controls
    right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    right.set_border_width(14)
    title_lbl = Gtk.Label(xalign=0, label=_("Select a font family"))
    title_lbl.modify_font(Pango.FontDescription("Sans Bold 16"))
    right.pack_start(title_lbl, False, False, 0)

    controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    style_combo = Gtk.ComboBoxText()
    controls.pack_start(Gtk.Label(label=_("Style:")), False, False, 0)
    controls.pack_start(style_combo, False, False, 0)
    controls.pack_start(Gtk.Label(label=_("Size:")), False, False, 0)
    size_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 72, 1)
    size_scale.set_value(24)
    controls.pack_start(size_scale, True, True, 0)
    right.pack_start(controls, False, False, 0)

    sample_entry = Gtk.Entry()
    sample_entry.set_text(DEFAULT_SAMPLE)
    right.pack_start(sample_entry, False, False, 0)

    preview_lbl = Gtk.Label(xalign=0, yalign=0, label=DEFAULT_SAMPLE)
    preview_lbl.set_line_wrap(True)
    preview_lbl.set_selectable(True)
    preview_scroll = Gtk.ScrolledWindow()
    preview_scroll.get_style_context().add_class("rice-card")
    preview_scroll.add(preview_lbl)
    right.pack_start(preview_scroll, True, True, 0)

    path_lbl = Gtk.Label(xalign=0)
    path_lbl.get_style_context().add_class("rice-subtle")
    path_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    right.pack_start(path_lbl, False, False, 0)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    copy_btn = Gtk.Button(label=_("Copy family name"))
    copy_btn.get_style_context().add_class("suggested-action")
    open_btn = Gtk.Button(label=_("Open folder"))
    status_lbl = Gtk.Label(xalign=0)
    status_lbl.get_style_context().add_class("rice-subtle")
    actions.pack_start(copy_btn, False, False, 0)
    actions.pack_start(open_btn, False, False, 0)
    actions.pack_start(status_lbl, True, True, 0)
    right.pack_start(actions, False, False, 0)
    paned.pack2(right, True, False)

    state: dict[str, Any] = {"visible": [], "selected": None}

    def current_face() -> fonts.FontFace | None:
        entry = state["selected"]
        if not entry:
            return None
        style = style_combo.get_active_id()
        for f in entry["faces"]:
            if f.style == style:
                return f
        return entry["faces"][0] if entry["faces"] else None

    def update_preview(*_args) -> None:
        face = current_face()
        if not face:
            return
        pts = int(size_scale.get_value())
        desc = Pango.FontDescription.from_string(f"{face.family} {face.style} {pts}")
        preview_lbl.override_font(desc)
        preview_lbl.set_text(sample_entry.get_text() or DEFAULT_SAMPLE)
        path_lbl.set_text(str(face.path))

    def on_row_selected(_lb, row) -> None:
        if row is None:
            return
        idx = row.get_index()
        if 0 <= idx < len(state["visible"]):
            entry = state["visible"][idx]
            state["selected"] = entry
            title_lbl.set_text(entry["family"])
            style_combo.remove_all()
            for face in entry["faces"]:
                style_combo.append(face.style, face.style)
            style_combo.set_active(0)
            update_preview()

    def populate(query: str = "") -> None:
        for child in listbox.get_children():
            listbox.remove(child)
        filtered = filter_families(all_families, query)
        state["visible"] = filtered
        for entry in filtered:
            lbl = Gtk.Label(xalign=0, label=entry["family"])
            lbl.set_margin_start(6)
            lbl.set_margin_end(6)
            lbl.set_margin_top(4)
            lbl.set_margin_bottom(4)
            listbox.add(lbl)
        listbox.show_all()
        if filtered:
            listbox.select_row(listbox.get_row_at_index(0))

    def on_copy(_b) -> None:
        if state["selected"]:
            name = state["selected"]["family"]
            _copy_text(name, Gtk, Gdk)
            status_lbl.set_text(_("Copied: {}").format(name))

    def on_open_folder(_b) -> None:
        face = current_face()
        if not face:
            return
        folder = str(face.path.parent)
        opener = shutil.which("ricefield") or shutil.which("xdg-open")
        if opener:
            try:
                subprocess.Popen([opener, folder], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            except OSError:
                pass

    search_entry.connect("search-changed", lambda e: populate(e.get_text()))
    listbox.connect("row-selected", on_row_selected)
    style_combo.connect("changed", update_preview)
    size_scale.connect("value-changed", update_preview)
    sample_entry.connect("changed", update_preview)
    copy_btn.connect("clicked", on_copy)
    open_btn.connect("clicked", on_open_folder)
    window.connect("destroy", Gtk.main_quit)

    populate("")
    window.show_all()
    Gtk.main()
    return 0
