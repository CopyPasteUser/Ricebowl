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
        from gi.repository import Gdk, GLib, Gtk, Pango
    except (ImportError, ValueError):
        return 2

    from . import gtk_theme_bridge, ui_catalog
    _ = ui_catalog.translate

    try:
        all_families = group_families(fonts.installed_fonts())
    except fonts.FontCatalogError:
        all_families = []

    window = Gtk.Window(title=_("RiceBowl Font Viewer"))
    window.set_default_size(900, 580)
    gtk_theme_bridge.setup_window(
        window, icon_name="ricebowl-font-viewer", app_id="ricebowl-font-viewer",
        Gtk=Gtk, Gdk=Gdk, GLib=GLib,
    )

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.add(outer)

    header, count_pill = gtk_theme_bridge.make_header(
        Gtk=Gtk,
        icon_name="ricebowl-font-viewer",
        title=_("Font Viewer"),
        subtitle=_("Browse installed families and preview typography live"),
        badge=f"{len(all_families)}",
    )
    copy_btn = Gtk.Button(label=_("Copy family name"))
    copy_btn.get_style_context().add_class("suggested-action")
    copy_btn.set_valign(Gtk.Align.CENTER)
    open_btn = Gtk.Button(label=_("Open folder"))
    open_btn.set_valign(Gtk.Align.CENTER)
    header.pack_end(copy_btn, False, False, 0)
    header.pack_end(open_btn, False, False, 0)
    outer.pack_start(header, False, False, 0)

    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    paned.set_position(270)
    outer.pack_start(paned, True, True, 0)

    # Left pane: searchable family list
    left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    left.get_style_context().add_class("rice-sidebar")
    search_entry = Gtk.SearchEntry()
    search_entry.set_placeholder_text(_("Search fonts…"))
    left.pack_start(search_entry, False, False, 0)

    listbox = Gtk.ListBox()
    scroll_left = Gtk.ScrolledWindow()
    scroll_left.get_style_context().add_class("rice-card-inset")
    scroll_left.add(listbox)
    left.pack_start(scroll_left, True, True, 0)
    paned.pack1(left, False, False)

    # Right pane: preview + controls + waterfall
    right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    right.set_border_width(14)

    title_lbl = Gtk.Label(xalign=0, label=_("Select a font family"))
    title_lbl.get_style_context().add_class("rice-title")
    right.pack_start(title_lbl, False, False, 0)

    controls_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    controls_card.get_style_context().add_class("rice-card")
    style_combo = Gtk.ComboBoxText()
    controls_card.pack_start(Gtk.Label(label=_("Style:")), False, False, 0)
    controls_card.pack_start(style_combo, False, False, 0)
    controls_card.pack_start(Gtk.Label(label=_("Size:")), False, False, 0)
    size_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 72, 1)
    size_scale.set_draw_value(False)
    size_scale.set_value(26)
    controls_card.pack_start(size_scale, True, True, 0)
    size_pill = Gtk.Label(label="26 pt")
    size_pill.get_style_context().add_class("rice-pill")
    controls_card.pack_end(size_pill, False, False, 0)
    right.pack_start(controls_card, False, False, 0)

    sample_entry = Gtk.Entry()
    sample_entry.set_text(DEFAULT_SAMPLE)
    right.pack_start(sample_entry, False, False, 0)

    specimen_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    specimen_box.set_border_width(14)

    preview_lbl = Gtk.Label(xalign=0, yalign=0, label=DEFAULT_SAMPLE)
    preview_lbl.set_line_wrap(True)
    preview_lbl.set_selectable(True)
    specimen_box.pack_start(preview_lbl, False, False, 0)

    sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
    specimen_box.pack_start(sep, False, False, 0)

    waterfall_sample = "AaBbCc 0123 — Quick fox"
    waterfall_lbls: list[tuple[int, Gtk.Label]] = []
    for pt in (14, 20, 30):
        wf_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pt_tag = Gtk.Label(xalign=0, label=f"{pt} pt")
        pt_tag.get_style_context().add_class("rice-subtle")
        pt_tag.set_size_request(44, -1)
        wf_txt = Gtk.Label(xalign=0, label=waterfall_sample)
        wf_txt.set_ellipsize(Pango.EllipsizeMode.END)
        wf_row.pack_start(pt_tag, False, False, 0)
        wf_row.pack_start(wf_txt, True, True, 0)
        specimen_box.pack_start(wf_row, False, False, 0)
        waterfall_lbls.append((pt, wf_txt))

    preview_scroll = Gtk.ScrolledWindow()
    preview_scroll.get_style_context().add_class("rice-card-inset")
    preview_scroll.add(specimen_box)
    right.pack_start(preview_scroll, True, True, 0)
    paned.pack2(right, True, False)

    status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    status_bar.get_style_context().add_class("rice-statusbar")
    path_lbl = Gtk.Label(xalign=0)
    path_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    status_lbl = Gtk.Label(xalign=1)
    status_bar.pack_start(path_lbl, True, True, 0)
    status_bar.pack_end(status_lbl, False, False, 0)
    outer.pack_end(status_bar, False, False, 0)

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
        size_pill.set_text(f"{pts} pt")
        text = sample_entry.get_text() or DEFAULT_SAMPLE
        desc = Pango.FontDescription.from_string(f"{face.family} {face.style} {pts}")
        preview_lbl.override_font(desc)
        preview_lbl.set_text(text)
        for wf_pt, wf_lbl in waterfall_lbls:
            wf_lbl.override_font(Pango.FontDescription.from_string(f"{face.family} {face.style} {wf_pt}"))
            wf_lbl.set_text(waterfall_sample if sample_entry.get_text() in ("", DEFAULT_SAMPLE) else text)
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
        if count_pill is not None:
            count_pill.set_text(str(len(filtered)))
        for entry in filtered:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row_box.set_margin_start(8)
            row_box.set_margin_end(8)
            row_box.set_margin_top(5)
            row_box.set_margin_bottom(5)
            lbl = Gtk.Label(xalign=0, label=entry["family"])
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            badge = Gtk.Label(label=str(len(entry["faces"])))
            badge.get_style_context().add_class("rice-subtle")
            row_box.pack_start(lbl, True, True, 0)
            row_box.pack_end(badge, False, False, 0)
            listbox.add(row_box)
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
