"""Custom Desktop icons ("Change Icon…" in the Desktop context menus).

The map ``$XDG_CONFIG_HOME/ricebowl/desktop-icons.json`` holds
``{"version": 1, "icons": {"/abs/item": "/abs/picture.png"}}``; riceplate
reads it as bounded data and draws the picture instead of the rice glyph.
Only absolute ``.png``/``.svg`` pictures are stored; resetting removes the
entry. After a change the shell is asked to refresh (``--desktop-command
refresh``). The dialog is an on-demand GTK window, no resident process.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

MAX_ENTRIES = 512
PICTURE_SUFFIXES = (".png", ".svg")


def config_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or ""
    root = Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / ".config"
    return root / "ricebowl" / "desktop-icons.json"


def load(env: dict | None = None) -> dict[str, str]:
    path = config_path(env)
    try:
        if path.is_symlink() or path.stat().st_size > 64 * 1024:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("icons"), dict):
        return {}
    return {item: picture for item, picture in list(data["icons"].items())[:MAX_ENTRIES]
            if _valid(item, picture)}


def _valid(item: object, picture: object) -> bool:
    return (isinstance(item, str) and isinstance(picture, str) and item.startswith("/")
            and picture.startswith("/") and picture.lower().endswith(PICTURE_SUFFIXES))


def save(icons: dict[str, str], env: dict | None = None) -> None:
    path = config_path(env)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    clean = {item: picture for item, picture in icons.items() if _valid(item, picture)}
    fd, temporary = tempfile.mkstemp(prefix=".desktop-icons-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "icons": clean}, out, indent=1, sort_keys=True)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def set_icon(item: Path, picture: Path | None, env: dict | None = None) -> None:
    """Store ``picture`` for ``item``; ``None`` restores the rice's own icon."""
    icons = load(env)
    if picture is None:
        icons.pop(str(item), None)
    else:
        if not picture.is_absolute() or picture.suffix.lower() not in PICTURE_SUFFIXES:
            raise ValueError("Choose a PNG or SVG picture")
        if not picture.is_file():
            raise ValueError("The picture does not exist")
        icons[str(item)] = str(picture)
    save(icons, env)


LOOKS = ("luna", "meridian", "win10", "classic", "phantom")


def theme_path(env: dict | None = None) -> Path:
    return config_path(env).with_name("icon-theme.json")


def installed_icon_themes(roots: list[Path] | None = None) -> list[tuple[str, str]]:
    """(directory, display name) of installed icon themes with app icons."""
    if roots is None:
        roots = [Path.home() / ".local/share/icons", Path("/usr/local/share/icons"),
                 Path("/usr/share/icons")]
    found: dict[str, str] = {}
    for root in roots:
        try:
            entries = sorted(root.iterdir())
        except OSError:
            continue
        for theme in entries:
            index = theme / "index.theme"
            if theme.name in found or theme.name in ("hicolor", "default") or not index.is_file():
                continue
            try:
                text = index.read_text(encoding="utf-8", errors="replace")[:65536]
            except OSError:
                continue
            if "apps" not in text.lower():  # cursor-only themes have no app icons
                continue
            name = next((line.split("=", 1)[1].strip() for line in text.splitlines()
                         if line.startswith("Name=")), theme.name)
            found[theme.name] = name
    return sorted(found.items(), key=lambda item: item[1].lower())


def load_theme(look: str, env: dict | None = None) -> str | None:
    try:
        path = theme_path(env)
        if path.is_symlink() or path.stat().st_size > 64 * 1024:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = data.get("themes", {}).get(look) if isinstance(data, dict) and data.get("version") == 1 else None
    return value if isinstance(value, str) and value else None


def save_theme(look: str, theme: str | None, env: dict | None = None) -> None:
    """Remember the icon theme for ``look``; ``None`` restores the rice's icons."""
    if look not in LOOKS:
        raise ValueError("Unknown look")
    if theme is not None and (not theme or "/" in theme or theme.startswith(".") or len(theme) > 64):
        raise ValueError("Not an icon theme name")
    path = theme_path(env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        themes = dict(data.get("themes", {})) if data.get("version") == 1 else {}
    except (OSError, ValueError, AttributeError):
        themes = {}
    if theme is None:
        themes.pop(look, None)
    else:
        themes[look] = theme
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".icon-theme-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "themes": {k: v for k, v in themes.items() if k in LOOKS}},
                      out, indent=1, sort_keys=True)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def notify_shell() -> None:
    tool = shutil.which("riceplate-native") or "/usr/lib/ricebowl-wayland/bin/riceplate-native"
    try:
        subprocess.run([tool, "--desktop-command", "refresh"], timeout=5, check=False,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def launch(item: Path) -> int:
    """The small Change Icon dialog: preview, Choose…, Restore Default, OK/Cancel."""
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, Gtk

    from . import gtk_theme_bridge, ui_catalog
    _ = ui_catalog.translate

    current = load().get(str(item))
    chosen: dict[str, str | None] = {"picture": current}
    window = Gtk.Dialog(title=_("Change Icon"), modal=True)
    window.set_default_size(380, 0)
    gtk_theme_bridge.setup_window(
        window, icon_name="ricebowl-settings", app_id="ricebowl-desktop-icon",
        Gtk=Gtk, Gdk=Gdk,
    )
    window.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("OK"), Gtk.ResponseType.OK)
    window.set_default_response(Gtk.ResponseType.OK)
    box = window.get_content_area()
    box.set_spacing(10)
    box.set_border_width(14)
    title_lbl = Gtk.Label(label=item.name, xalign=0)
    title_lbl.get_style_context().add_class("rice-title")
    box.pack_start(title_lbl, False, False, 0)
    preview_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    preview_card.get_style_context().add_class("rice-card")
    preview = Gtk.Image()
    preview_card.pack_start(preview, False, False, 4)
    note = Gtk.Label(xalign=0.5)
    note.get_style_context().add_class("rice-subtle")
    note.set_line_wrap(True)
    preview_card.pack_start(note, False, False, 0)
    box.pack_start(preview_card, False, False, 0)

    def show() -> None:
        picture = chosen["picture"]
        if picture:
            try:
                preview.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(picture, 64, 64))
                note.set_text(picture)
                return
            except Exception:  # noqa: BLE001 - an unreadable picture is shown as such
                note.set_text(_("The picture cannot be read."))
        preview.set_from_icon_name("folder" if item.is_dir() else "text-x-generic", Gtk.IconSize.DIALOG)
        if not picture:
            note.set_text(_("The rice's own icon is used."))

    def choose(_button) -> None:
        chooser = Gtk.FileChooserDialog(title=_("Choose a picture"), transient_for=window,
                                        action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Open"), Gtk.ResponseType.OK)
        pictures = Gtk.FileFilter()
        pictures.set_name(_("Pictures (PNG, SVG)"))
        for pattern in ("*.png", "*.PNG", "*.svg", "*.SVG"):
            pictures.add_pattern(pattern)
        chooser.add_filter(pictures)
        icons = Path("/usr/share/icons")
        if icons.is_dir():
            chooser.set_current_folder(str(icons))
        if chooser.run() == Gtk.ResponseType.OK and chooser.get_filename():
            chosen["picture"] = chooser.get_filename()
            show()
        chooser.destroy()

    def restore(_button) -> None:
        chosen["picture"] = None
        show()

    row = Gtk.Box(spacing=8)
    pick = Gtk.Button(label=_("Choose Picture…"))
    pick.connect("clicked", choose)
    reset = Gtk.Button(label=_("Restore Default"))
    reset.connect("clicked", restore)
    row.pack_start(pick, False, False, 0)
    row.pack_start(reset, False, False, 0)
    box.pack_start(row, False, False, 0)
    show()
    window.show_all()
    status = 3
    while True:
        if window.run() != Gtk.ResponseType.OK:
            break
        try:
            picture = chosen["picture"]
            set_icon(item, Path(picture) if picture else None)
        except (OSError, ValueError) as exc:
            note.set_text(_(str(exc)))
            continue
        notify_shell()
        status = 0
        break
    window.destroy()
    return status
