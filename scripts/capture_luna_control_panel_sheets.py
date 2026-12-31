#!/usr/bin/env python3
"""Real grim captures of the Luna Control Panel property sheets on labwc.

Run it inside a headless labwc session (see
``scripts/capture_luna_control_panel_sheets.sh``). It opens the genuine GTK
``RiceSpiceWindow`` (Luna), walks the tabs of the property-sheet pages and
saves one ``grim`` frame per tab. No setting is changed: only page and tab
navigation; whatever a service reports (unavailable, denied, not installed) is
shown as the page really renders it.

Also writes ``measurements.json``: the task-pane width, the width of every
drop-down on the sheets and the longest German/English label, which is what the
German-fit claim in the evidence README rests on.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ricebowl.de import settings  # noqa: E402

FRAMES = (
    ("power", 0), ("power", 1), ("input", 0), ("input", 1), ("input", 2),
    ("input", 3), ("input", 4),
    ("displays", 0), ("audio", 0), ("audio", 1), ("timezone", 0),
    ("region", 0), ("appearance", 0),
)
# Second pass: every tab of the remaining pages, plus two first-pass pages again
# (mnemonic underlines are visible in these runs, see --mnemonics).
PAGES_FRAMES = (
    ("network", 0), ("network", 1), ("network", 2),
    ("bluetooth", 0), ("bluetooth", 1),
    ("notifications", 0), ("notifications", 1),
    ("users", 0), ("users", 1),
    ("updates", 0), ("updates", 1),
    ("printers", 0), ("printers", 1),
    ("defaults", 0), ("defaults", 1),
    ("keybinds", 0),
    ("help", 0), ("help", 1),
    ("taskbar", 0), ("taskbar", 1),
    ("accessibility", 0), ("accessibility", 1),
    ("power", 0), ("input", 0),
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--tag", required=True, help="file name prefix, e.g. de-1024x768")
    parser.add_argument("--frames", choices=("sheets", "pages"), default="sheets",
                        help="sheets: the first seven sheet pages; pages: the remaining pages")
    parser.add_argument("--mnemonics", action="store_true",
                        help="show the Alt+letter underlines (what holding Alt shows)")
    args = parser.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    Gtk, Gdk, GLib = settings._gtk_modules()
    if not Gtk.init_check([])[0]:
        parser.error("needs a Wayland display (run inside labwc)")

    def pump(seconds: float) -> None:
        end = time.monotonic() + seconds
        context = GLib.MainContext.default()
        while time.monotonic() < end:
            while context.iteration(False):
                pass
            time.sleep(0.01)

    measurements: dict = {"lang": os.environ.get("LANG", ""), "frames": {}}
    window = settings.RiceSpiceWindow(Gtk, Gdk, GLib, page="home", luna=True)
    window.window.maximize()
    window.window.present()
    pump(1.0)
    nav = window.nav_buttons["power"].get_ancestor(Gtk.ScrolledWindow)
    measurements["task_pane_width"] = nav.get_allocated_width()
    measurements["window_size"] = [window.window.get_allocated_width(),
                                   window.window.get_allocated_height()]
    subprocess.run(["grim", str(out / f"{args.tag}-00-category-view.png")],
                   check=True, timeout=15)
    for page, tab in (PAGES_FRAMES if args.frames == "pages" else FRAMES):
        window.show_page(page)
        pump(1.5)
        sheet = window._luna_sheet
        notebook = sheet["notebook"]
        notebook.set_current_page(tab)
        window.window.set_mnemonics_visible(args.mnemonics)
        pump(0.5)
        name = f"{args.tag}-{page}-{tab}.png"
        subprocess.run(["grim", str(out / name)], check=True, timeout=15)
        combos = []

        def walk(widget):
            if isinstance(widget, Gtk.ComboBox):
                combos.append(widget.get_allocated_width())
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    walk(child)
        walk(sheet["tabs"][sheet_tab_key(page, tab)])
        found = []

        def buttons_of(widget):
            if isinstance(widget, Gtk.Button):
                found.append(widget)
            elif isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    buttons_of(child)
        buttons_of(sheet["footer"])
        buttons = [b.get_label() for b in found]
        tab_labels = [notebook.get_tab_label_text(notebook.get_nth_page(i))
                      for i in range(notebook.get_n_pages())]
        # Alt+letter: every mnemonic letter of the sheet, and that none repeats.
        button_labels = [b.get_child().get_label() for b in found
                         if isinstance(b.get_child(), Gtk.Label)]
        tab_marked = [notebook.get_tab_label(notebook.get_nth_page(i)).get_label()
                      for i in range(notebook.get_n_pages())]
        letters = [text.split("_", 1)[1][:1].lower()
                   for text in button_labels + tab_marked if "_" in text]
        # Every text the page shows (labels, button captions, the status strip): what
        # the page said in this language, so a leftover English word can be searched.
        texts = []

        def collect(widget):
            if isinstance(widget, Gtk.Label):
                texts.append(widget.get_text())
            elif isinstance(widget, Gtk.Button):
                texts.append(widget.get_label() or "")
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    collect(child)
        collect(window.content)
        texts.append(window.status.get_text())
        measurements["frames"][name] = {
            "texts": [text for text in texts if text],
            "tabs": tab_labels,
            "mnemonic_letters": letters,
            "mnemonic_labels": button_labels + tab_marked,
            "mnemonics_unique": len(letters) == len(set(letters)),
            "title": window.window.get_title(),
            "combo_widths": combos,
            "sheet_buttons": buttons,
            "buttons_sensitive": [b.get_sensitive() for b in found],
            "window_min_width": window.window.get_preferred_width()[0],
            "task_pane_width": nav.get_allocated_width(),
        }
    (out / f"{args.tag}-measurements.json").write_text(
        json.dumps(measurements, indent=2, ensure_ascii=False) + "\n")
    window.window.destroy()
    return 0


def sheet_tab_key(page: str, index: int) -> str:
    from ricebowl.de import luna_control_panel as cpl
    return cpl.PROPERTY_SHEETS[page]["tabs"][index][0]


if __name__ == "__main__":
    raise SystemExit(main())
