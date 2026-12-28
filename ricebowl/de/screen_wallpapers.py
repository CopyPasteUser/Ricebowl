"""A different wallpaper per display, edited on the wallpaper settings page.

Writes ``$XDG_CONFIG_HOME/ricebowl/screen-wallpapers.json``; the running
wallpaper process picks the change up within a second.
"""
import json
import os
import subprocess
from pathlib import Path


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
    listed = json.loads(subprocess.run(["wlr-randr", "--json"], capture_output=True,
                                       text=True, check=True, timeout=10).stdout)
    active = [o for o in listed if o.get("enabled")]
    active.sort(key=lambda o: (o["position"]["x"], o["position"]["y"]))
    return [(o["name"], f"{o['name']}  ({o.get('model') or 'Display'})") for o in active]


def build(Gtk, translate=lambda text: text):
    """Rows for the wallpaper settings page, or None with fewer than two displays."""
    try:
        screens = outputs()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None
    if len(screens) < 2:
        return None
    grid = Gtk.Grid(row_spacing=8, column_spacing=10)
    pictures = Gtk.FileFilter()
    pictures.set_name(translate("Images (PNG, JPEG, WebP)"))
    for pattern in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
        pictures.add_pattern(pattern)
        pictures.add_pattern(pattern.upper())
    choices = load()
    for row, (name, label) in enumerate(screens):
        chooser = Gtk.FileChooserButton(title=label, action=Gtk.FileChooserAction.OPEN)
        chooser.add_filter(pictures)
        chooser.set_hexpand(True)
        chooser.set_width_chars(24)
        chooser.get_accessible().set_name(label)
        if name in choices:
            chooser.set_filename(choices[name])

        def chosen(widget, key=name):
            path = widget.get_filename()
            if path:
                choices[key] = path
                save(choices)

        def reset(_widget, key=name, button=chooser):
            button.unselect_all()
            if choices.pop(key, None) is not None:
                save(choices)

        chooser.connect("file-set", chosen)
        same = Gtk.Button(label=translate("Same as above"))
        same.connect("clicked", reset)
        grid.attach(Gtk.Label(label=label, xalign=0), 0, row, 1, 1)
        grid.attach(chooser, 1, row, 1, 1)
        grid.attach(same, 2, row, 1, 1)
    return grid
