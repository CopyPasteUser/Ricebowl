"""Pictures of every rice in Settings; a click switches the running session.

The live supervisor switches panel, wallpaper, window frames, shortcuts and
notifications together and saves the choice, so the next login starts with it.
Outside a running RiceBowl session a click only saves the choice.
"""
from __future__ import annotations

from typing import Any

import cairo

from . import recipes, wallpaper_prefs
from .ui_catalog import translate as _

WIDTH, HEIGHT = 200, 125
_SCREEN = 1000  # logical width the small picture stands for


def _rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[at:at + 2], 16) / 255 for at in (1, 3, 5))


def _rounded(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    ctx.new_sub_path()
    for cx, cy, start in ((x + w - r, y + r, -1.5708), (x + w - r, y + h - r, 0),
                          (x + r, y + h - r, 1.5708), (x + r, y + r, 3.1416)):
        ctx.arc(cx, cy, r, start, start + 1.5708)
    ctx.close_path()


def preview(recipe: recipes.PanelRecipe, width: int = WIDTH, height: int = HEIGHT) -> cairo.ImageSurface:
    """Draw wallpaper, a window and the bars of ``recipe`` from its own data."""
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GdkPixbuf

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    ctx = cairo.Context(surface)
    background, foreground, active = (_rgb(color) for color in recipe.colors)
    ctx.set_source_rgb(*active)
    ctx.paint()
    try:
        picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(
            str(wallpaper_prefs.for_recipe(recipe)[0]), width * 2, height * 2, True)
        factor = max(width / picture.get_width(), height / picture.get_height())
        ctx.save()
        ctx.translate((width - picture.get_width() * factor) / 2,
                      (height - picture.get_height() * factor) / 2)
        ctx.scale(factor, factor)
        Gdk.cairo_set_source_pixbuf(ctx, picture, 0, 0)
        ctx.paint()
        ctx.restore()
    except Exception:  # noqa: BLE001 - a missing picture leaves the plain colour
        ctx.new_path()
    scale = width / _SCREEN
    meridian = recipe.has_feature("window_chrome.meridian")
    luna = recipe.has_feature("window_chrome.luna")
    radius = 4 if meridian else 3 if luna else 0.01
    # One window with the title bar of the rice.
    x, y, w, h = width * 0.3, height * 0.24, width * 0.46, height * 0.42
    _rounded(ctx, x, y, w, h, radius)
    ctx.set_source_rgb(0.97, 0.97, 0.98)
    ctx.fill_preserve()
    ctx.clip()
    ctx.rectangle(x, y, w, 9)
    ctx.set_source_rgb(*((0.89, 0.91, 0.94) if meridian else background))
    ctx.fill()
    ctx.reset_clip()
    # The bars, at least six pixels high so that they stay visible.
    for bar in recipe.effective_bars:
        size = max(6, bar.height * scale)
        top = 0 if bar.edge == "top" else height - size
        if meridian and bar.edge == "bottom":
            dock = width * 0.4
            _rounded(ctx, (width - dock) / 2, height - size - 3, dock, size, 4)
            ctx.set_source_rgba(*background, 0.85)
            ctx.fill()
            for step in range(6):
                _rounded(ctx, (width - dock) / 2 + 5 + step * 12, height - size, 8, size - 6, 2)
                ctx.set_source_rgb(*(active if step % 2 else (0.35, 0.72, 0.5)))
                ctx.fill()
            continue
        ctx.rectangle(0, top, width, size)
        ctx.set_source_rgb(*background)
        ctx.fill()
        ctx.rectangle(0, top, 26 if luna else size, size)
        ctx.set_source_rgb(*((0.24, 0.55, 0.22) if luna else active))
        ctx.fill()
        ctx.rectangle(width - 24, top + size / 2 - 1, 18, 2)
        ctx.set_source_rgb(*foreground)
        ctx.fill()
    return surface


class RiceSwitcherView:
    """Mixin of the Settings window."""

    def _rice_picker(self, parent: Any = None) -> None:
        from . import settings
        Gtk = self.Gtk
        model = settings.appearance_model()
        live = settings.live_rice_status()
        running = live.get("active") if live else None
        current = running or model["next_login"]
        group = Gtk.FlowBox()
        group.set_selection_mode(Gtk.SelectionMode.NONE)
        group.set_homogeneous(True)
        group.set_max_children_per_line(3)
        group.set_row_spacing(10)
        group.set_column_spacing(10)
        group.get_accessible().set_name(_("Desktop design"))
        for token, label in model["choices"]:
            try:
                recipe = recipes.load(token)
            except (OSError, recipes.RecipeError):
                continue  # a damaged imported rice cannot be chosen
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            box.pack_start(Gtk.Image.new_from_surface(preview(recipe)), False, False, 0)
            chosen = token == current
            box.pack_start(Gtk.Label(label=f"{label} ✓" if chosen else label), False, False, 0)
            button = Gtk.Button()
            button.add(box)
            button.get_accessible().set_name(
                f"{label} ({_('In use') if running else _('Next login')})" if chosen else label)
            button.get_style_context().add_class("rice-choice")
            if chosen:
                button.get_style_context().add_class("suggested-action")
            button.connect("clicked", lambda _b, target=token: self._choose_rice(
                target, current, live is not None, model["saved"]))
            group.add(button)
        target_box = self.content if parent is None else parent
        target_box.pack_start(group, False, False, 0)
        target_box.pack_start(self._label("A click switches the whole desktop at once and keeps the choice for the "
                                          "next login. Open programs stay open." if live else
                                          "No RiceBowl session is running here. The choice is "
                                          "used at the next login.", css="ricespice-note"),
                              False, False, 0)

    def _choose_rice(self, target: str, current: str, live: bool, saved: str | None) -> None:
        from . import settings
        if target == current:
            return
        if live:
            self._background(
                lambda: settings.switch_rice_live(target, expected_active=current),
                lambda _result: self._reopen_settings_for_live_rice(target))
        else:
            self._background(lambda: settings.save_next_login(target, saved),
                             lambda _result: self.show_page(self.page))
