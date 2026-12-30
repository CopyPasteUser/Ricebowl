"""Own picture galleries on the background pages of every settings look."""
from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import live_wallpaper, wallpaper_galleries, wallpaper_prefs
from .ui_catalog import translate as _

THUMB = (112, 63)
FIRST = 60  # pictures shown before "Show more"


class WallpaperGalleryView:
    def _wallpaper_filter(self) -> Any:
        """File chooser filter for everything a wallpaper can be."""
        chooser_filter = self.Gtk.FileFilter()
        chooser_filter.set_name(_("Images, videos and GIFs"))
        for extension in sorted(wallpaper_prefs.MEDIA_EXTENSIONS):
            chooser_filter.add_pattern("*" + extension)
            chooser_filter.add_pattern("*" + extension.upper())
        return chooser_filter

    def _wallpaper_still(self, path: str, show: Callable[[str], None]) -> None:
        """Call ``show`` with a picture of ``path``: itself, or the still of a video.

        A new still takes ffmpeg a moment, so that one comes from a thread.
        """
        if not live_wallpaper.is_video(path):
            show(path)
            return
        ready = live_wallpaper.cached_poster(path)
        if ready is not None:
            show(str(ready))
            return
        from gi.repository import GLib
        show("")

        def finish(still: Path | None) -> bool:
            if still is not None and not self.closed:
                show(str(still))
            return False

        threading.Thread(target=lambda: GLib.idle_add(finish, live_wallpaper.still(path)),
                         daemon=True).start()

    def _wallpaper_galleries(self, parent: Any, pick: Callable[[str], None],
                             selected: Callable[[], str]) -> list[Any]:
        """One block per linked folder and the button that links another one.

        ``pick`` gets the path of a clicked picture. Folders are read and
        pictures are scaled on a worker thread, so the page opens at once.
        Returns the picture grids, so the caller can clear their selection.
        """
        Gtk = self.Gtk
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        parent.pack_start(holder, False, False, 4)
        stop = threading.Event()
        holder.connect("destroy", lambda _w: stop.set())
        flows: list[Any] = []

        def rebuild() -> None:
            for child in holder.get_children():
                holder.remove(child)
                child.destroy()
            flows.clear()
            for folder in wallpaper_galleries.folders():
                self._wallpaper_gallery(holder, folder, pick, selected, flows, stop, rebuild)
            button = Gtk.Button(label=_("Add picture folder…"))
            button.set_halign(Gtk.Align.START)
            button.connect("clicked", lambda _w: add())
            holder.pack_start(button, False, False, 2)
            holder.show_all()

        def add() -> None:
            dialog = Gtk.FileChooserDialog(
                title=_("Choose a folder with pictures"), transient_for=self.window,
                action=Gtk.FileChooserAction.SELECT_FOLDER)
            dialog.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("Open"), Gtk.ResponseType.OK)
            folder = dialog.get_filename() if dialog.run() == Gtk.ResponseType.OK else None
            dialog.destroy()
            if not folder:
                return
            try:
                wallpaper_galleries.add(folder)
            except (OSError, ValueError) as error:
                self._state(str(error))
                return
            self._state("Gallery added. All rices show it.")
            rebuild()

        rebuild()
        return flows

    def _wallpaper_gallery(self, holder: Any, folder: str, pick: Callable[[str], None],
                           selected: Callable[[], str], flows: list[Any],
                           stop: threading.Event, rebuild: Callable[[], None]) -> None:
        from gi.repository import GdkPixbuf, GLib
        Gtk = self.Gtk
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label=Path(folder).name or folder, xalign=0)
        title.set_tooltip_text(folder)
        title.set_ellipsize(3)
        note = Gtk.Label(label=_("Loading…"), xalign=0)
        note.get_style_context().add_class("ricespice-note")
        remove = Gtk.Button(label=_("Remove gallery"))
        remove.set_tooltip_text(_("The pictures stay in their folder."))

        def forget(_button: Any) -> None:
            try:
                wallpaper_galleries.remove(folder)
            except OSError as error:
                self._state(str(error))
                return
            rebuild()

        remove.connect("clicked", forget)
        head.pack_start(title, False, False, 0)
        head.pack_start(note, True, True, 0)
        head.pack_end(remove, False, False, 0)
        holder.pack_start(head, False, False, 2)
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        flow.set_max_children_per_line(6)
        flow.set_homogeneous(True)
        flow.set_row_spacing(8)
        flow.set_column_spacing(8)
        flow.get_accessible().set_name(Path(folder).name)
        holder.pack_start(flow, False, False, 0)
        flows.append(flow)
        more = Gtk.Button(label=_("Show more"))
        more.set_halign(Gtk.Align.START)
        more.set_no_show_all(True)
        holder.pack_start(more, False, False, 0)
        paths: dict[int, str] = {}
        waiting: list[str] = []
        gone = threading.Event()
        flow.connect("destroy", lambda _w: gone.set())

        def alive() -> bool:
            return not (stop.is_set() or gone.is_set())

        def chosen(_flow: Any, child: Any) -> None:
            path = paths.get(child.get_index())
            if path:
                for other in flows:
                    if other is not flow:
                        other.unselect_all()
                pick(path)

        flow.connect("child-activated", chosen)

        def show(path: str, pixbuf: Any) -> bool:
            if not alive():
                return False
            child = Gtk.FlowBoxChild()
            child.add(Gtk.Image.new_from_pixbuf(pixbuf))
            child.set_tooltip_text(Path(path).name)
            child.get_accessible().set_name(Path(path).name)
            flow.add(child)
            paths[child.get_index()] = path
            child.show_all()
            if path == selected():
                flow.select_child(child)
            return False

        def load(items: list[str]) -> None:
            for path in items:
                if not alive():
                    return
                try:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        str(live_wallpaper.still(path)), *THUMB, True)
                except Exception:  # noqa: BLE001 - a broken picture is left out
                    continue
                GLib.idle_add(show, path, pixbuf)

        def start(work: Callable[..., None], *args: Any) -> None:
            threading.Thread(target=work, args=args, daemon=True).start()

        def show_next(_button: Any = None) -> None:
            part, waiting[:] = waiting[:FIRST], waiting[FIRST:]
            more.set_visible(bool(waiting))
            start(load, part)

        def listed(gallery: wallpaper_galleries.Gallery) -> bool:
            if not alive():
                return False
            if not gallery.reachable:
                note.set_text(_("Folder not reachable"))
                title.get_style_context().add_class("ricespice-note")
                return False
            count = len(gallery.pictures)
            text = _("No pictures") if not count else (
                _("1 picture") if count == 1 else _("{} pictures").format(
                    f"{count}+" if gallery.more else count))
            note.set_text(text)
            waiting[:] = gallery.pictures
            show_next()
            return False

        more.connect("clicked", show_next)
        start(lambda: GLib.idle_add(listed, wallpaper_galleries.scan(folder)))
