"""Pick a different wallpaper for each display (native wallpaper layer).

Writes ``$XDG_CONFIG_HOME/ricebowl/screen-wallpapers.json``; the running
wallpaper process picks the change up within a second.
"""
import json
import os
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "ricebowl" / "screen-wallpapers.json"


def load() -> dict:
    try:
        data = json.loads(config_path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(choices: dict) -> None:
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(choices, indent=2))
    temporary.replace(path)


def outputs() -> list:
    """(connector name, label) for every display, left to right."""
    import subprocess

    listed = json.loads(subprocess.run(["wlr-randr", "--json"], capture_output=True,
                                       text=True, check=True, timeout=10).stdout)
    active = [o for o in listed if o.get("enabled")]
    active.sort(key=lambda o: (o["position"]["x"], o["position"]["y"]))
    return [(o["name"], f"{o['name']}  ({o.get('model') or 'Display'})") for o in active]


def main() -> None:
    window = Gtk.Window(title="Hintergrund je Bildschirm")
    window.set_border_width(16)
    window.connect("destroy", Gtk.main_quit)
    grid = Gtk.Grid(row_spacing=10, column_spacing=10)
    window.add(grid)
    pictures = Gtk.FileFilter()
    pictures.set_name("Bilder")
    pictures.add_pixbuf_formats()
    choices = load()
    for row, (name, label) in enumerate(outputs()):
        button = Gtk.FileChooserButton(title=label, action=Gtk.FileChooserAction.OPEN)
        button.add_filter(pictures)
        button.set_hexpand(True)
        button.set_width_chars(28)
        if name in choices:
            button.set_filename(choices[name])

        def chosen(widget, key=name):
            path = widget.get_filename()
            if path:
                choices[key] = path
                save(choices)

        def reset(_widget, key=name, chooser=button):
            chooser.unselect_all()
            if choices.pop(key, None) is not None:
                save(choices)

        button.connect("file-set", chosen)
        default = Gtk.Button(label="Standard")
        default.connect("clicked", reset)
        grid.attach(Gtk.Label(label=label, xalign=0), 0, row, 1, 1)
        grid.attach(button, 1, row, 1, 1)
        grid.attach(default, 2, row, 1, 1)
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
