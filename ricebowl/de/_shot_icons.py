"""Crisp Cairo vector icon widgets shared by RiceBowl screenshot utilities.

Zero external image files or icon-theme lookups required — every glyph renders
at exact physical sharpness in every rice palette and contrast state.
"""
from __future__ import annotations

import math
from typing import Any


def star_points(cx: float, cy: float, r_out: float, r_in: float, angle_deg: float = -18.0) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(10):
        a = math.radians(angle_deg + i * 36.0)
        r = r_out if i % 2 == 0 else r_in
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    return pts


def draw_icon(cr: Any, kind: str, size: float, rgba: tuple[float, float, float, float]) -> None:
    """Draw normalized 24×24 vector glyph ``kind`` scaled to ``size``."""
    s = size / 24.0
    cr.save()
    cr.scale(s, s)
    cr.set_source_rgba(*rgba)
    cr.set_line_width(2.0)
    cr.set_line_cap(1)   # CAIRO_LINE_CAP_ROUND
    cr.set_line_join(1)  # CAIRO_LINE_JOIN_ROUND

    if kind == "full":
        cr.rectangle(2.5, 4.0, 19.0, 12.5)
        cr.stroke()
        cr.move_to(8.5, 20.0)
        cr.line_to(15.5, 20.0)
        cr.stroke()
        cr.move_to(12.0, 16.5)
        cr.line_to(12.0, 20.0)
        cr.stroke()
        # subtle inner corner brackets
        cr.set_line_width(1.5)
        cr.move_to(5.5, 9.0)
        cr.line_to(5.5, 6.8)
        cr.line_to(7.8, 6.8)
        cr.stroke()
        cr.move_to(18.5, 11.5)
        cr.line_to(18.5, 13.7)
        cr.line_to(16.2, 13.7)
        cr.stroke()
    elif kind == "region":
        cr.set_dash([2.6, 2.2])
        cr.rectangle(4.0, 4.0, 16.0, 16.0)
        cr.stroke()
        cr.set_dash([])
        cr.set_line_width(2.4)
        for (x, y, dx, dy) in ((3.5, 3.5, 4, 4), (20.5, 3.5, -4, 4), (3.5, 20.5, 4, -4), (20.5, 20.5, -4, -4)):
            cr.move_to(x + dx, y)
            cr.line_to(x, y)
            cr.line_to(x, y + dy)
            cr.stroke()
        cr.set_line_width(1.8)
        cr.move_to(12, 9.5)
        cr.line_to(12, 14.5)
        cr.move_to(9.5, 12)
        cr.line_to(14.5, 12)
        cr.stroke()
    elif kind == "window":
        cr.rectangle(2.5, 4.0, 19.0, 16.0)
        cr.stroke()
        cr.move_to(2.5, 9.0)
        cr.line_to(21.5, 9.0)
        cr.stroke()
        is_mac = False
        try:
            from . import active_theme
            is_mac = (active_theme.load() or {}).get("base_theme") == "macos"
        except Exception:  # noqa: BLE001
            pass
        if is_mac:
            for cx in (5.8, 8.6, 11.4):
                cr.arc(cx, 6.5, 0.9, 0, 6.2831853)
                cr.fill()
        else:
            cr.set_line_width(1.2)
            cr.move_to(11.8, 6.8)
            cr.line_to(14.0, 6.8)
            cr.stroke()
            cr.rectangle(15.2, 5.5, 2.2, 2.2)
            cr.stroke()
            cr.move_to(18.5, 5.5)
            cr.line_to(20.6, 7.6)
            cr.move_to(20.6, 5.5)
            cr.line_to(18.5, 7.6)
            cr.stroke()
    elif kind == "camera":
        cr.move_to(3.0, 8.0)
        cr.line_to(7.5, 8.0)
        cr.line_to(9.2, 5.2)
        cr.line_to(14.8, 5.2)
        cr.line_to(16.5, 8.0)
        cr.line_to(21.0, 8.0)
        cr.line_to(21.0, 18.8)
        cr.line_to(3.0, 18.8)
        cr.close_path()
        cr.stroke()
        cr.arc(12.0, 13.0, 3.6, 0, 6.2831853)
        cr.stroke()
    elif kind == "timer":
        cr.arc(12.0, 13.2, 7.2, 0, 6.2831853)
        cr.stroke()
        cr.move_to(9.5, 3.6)
        cr.line_to(14.5, 3.6)
        cr.stroke()
        cr.move_to(12.0, 13.2)
        cr.line_to(12.0, 9.0)
        cr.move_to(12.0, 13.2)
        cr.line_to(15.2, 15.0)
        cr.stroke()
    elif kind == "crop":
        cr.move_to(6.5, 2.5)
        cr.line_to(6.5, 17.5)
        cr.line_to(21.5, 17.5)
        cr.stroke()
        cr.move_to(2.5, 6.5)
        cr.line_to(17.5, 6.5)
        cr.line_to(17.5, 21.5)
        cr.stroke()
    elif kind == "arrow":
        cr.move_to(4.8, 19.2)
        cr.line_to(18.8, 5.2)
        cr.stroke()
        cr.move_to(11.5, 5.2)
        cr.line_to(18.8, 5.2)
        cr.line_to(18.8, 12.5)
        cr.stroke()
    elif kind == "rect":
        cr.rectangle(4.0, 5.5, 16.0, 13.0)
        cr.stroke()
    elif kind == "highlight":
        cr.save()
        cr.set_source_rgba(rgba[0], rgba[1], rgba[2], rgba[3] * 0.42)
        cr.rectangle(3.5, 14.5, 17.0, 5.5)
        cr.fill()
        cr.restore()
        cr.move_to(14.5, 4.0)
        cr.line_to(19.0, 8.5)
        cr.line_to(10.5, 17.0)
        cr.line_to(6.0, 17.0)
        cr.line_to(6.0, 12.5)
        cr.close_path()
        cr.stroke()
    elif kind == "text":
        cr.set_line_width(2.5)
        cr.move_to(5.0, 6.0)
        cr.line_to(19.0, 6.0)
        cr.move_to(12.0, 6.0)
        cr.line_to(12.0, 19.2)
        cr.move_to(9.0, 19.2)
        cr.line_to(15.0, 19.2)
        cr.stroke()
    elif kind == "blur":
        for ry in range(3):
            for rx in range(3):
                alpha = 0.95 if (rx + ry) % 2 == 0 else 0.42
                cr.set_source_rgba(rgba[0], rgba[1], rgba[2], rgba[3] * alpha)
                cr.rectangle(4.0 + rx * 5.6, 4.0 + ry * 5.6, 4.6, 4.6)
                cr.fill()
    elif kind == "undo":
        cr.move_to(9.0, 5.5)
        cr.line_to(4.2, 10.2)
        cr.line_to(9.0, 14.9)
        cr.stroke()
        cr.move_to(4.8, 10.2)
        cr.curve_to(11.5, 10.2, 19.5, 10.0, 19.5, 18.2)
        cr.stroke()
    elif kind == "redo":
        cr.move_to(15.0, 5.5)
        cr.line_to(19.8, 10.2)
        cr.line_to(15.0, 14.9)
        cr.stroke()
        cr.move_to(19.2, 10.2)
        cr.curve_to(12.5, 10.2, 4.5, 10.0, 4.5, 18.2)
        cr.stroke()
    elif kind == "copy":
        cr.rectangle(8.0, 8.0, 12.0, 12.5)
        cr.stroke()
        cr.move_to(15.5, 8.0)
        cr.line_to(15.5, 4.0)
        cr.line_to(4.0, 4.0)
        cr.line_to(4.0, 16.0)
        cr.line_to(8.0, 16.0)
        cr.stroke()
    elif kind == "save":
        cr.move_to(4.5, 4.0)
        cr.line_to(16.5, 4.0)
        cr.line_to(20.0, 7.5)
        cr.line_to(20.0, 20.0)
        cr.line_to(4.5, 20.0)
        cr.close_path()
        cr.stroke()
        cr.rectangle(8.0, 4.0, 7.0, 5.0)
        cr.stroke()
        cr.rectangle(7.8, 13.0, 8.8, 7.0)
        cr.stroke()
    cr.restore()


def make_icon_widget(Gtk: Any, kind: str, size: int = 20, color_rgba: tuple[float, float, float, float] | None = None) -> Any:
    """Create a crisp Cairo-drawn ``Gtk.DrawingArea`` icon inheriting widget fg colour."""
    area = Gtk.DrawingArea()
    area.set_size_request(size, size)
    area.set_halign(Gtk.Align.CENTER)
    area.set_valign(Gtk.Align.CENTER)

    def _on_draw(widget: Any, cr: Any) -> bool:
        if color_rgba is not None:
            rgba = color_rgba
        else:
            ctx = widget.get_style_context()
            c = ctx.get_color(ctx.get_state())
            rgba = (c.red, c.green, c.blue, c.alpha)
        draw_icon(cr, kind, float(size), rgba)
        return False

    area.connect("draw", _on_draw)
    return area


def make_phantom_banner(Gtk: Any, title: str, subtitle: str = "", height: int = 60) -> Any:
    """Paint an authentic Noir-Comic diagonal-slash header banner for Phantom tools."""
    area = Gtk.DrawingArea()
    area.set_size_request(-1, height)

    def _on_draw(widget: Any, cr: Any) -> bool:
        w = max(1, widget.get_allocated_width())
        h = max(1, widget.get_allocated_height())
        # Obsidian background
        cr.set_source_rgb(0.039, 0.039, 0.047)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        # Bold diagonal crimson slash (wide enough for subtitle text)
        slash_top = min(w * 0.72, 430)
        slash_bot = min(w * 0.62, 370)
        cr.set_source_rgb(0.851, 0.016, 0.086)
        cr.move_to(0, 0)
        cr.line_to(slash_top, 0)
        cr.line_to(slash_bot, h)
        cr.line_to(0, h)
        cr.close_path()
        cr.fill()
        # Crisp white divider stripe
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.move_to(slash_top, 0)
        cr.line_to(slash_top + 5, 0)
        cr.line_to(slash_bot + 5, h)
        cr.line_to(slash_bot, h)
        cr.close_path()
        cr.fill()
        # 5-point comic star badge on right
        sx, sy = w - 34, h * 0.48
        pts_out = star_points(sx, sy, 15.0, 6.2, -16.0)
        cr.move_to(*pts_out[0])
        for px, py in pts_out[1:]:
            cr.line_to(px, py)
        cr.close_path()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill()
        pts_in = star_points(sx, sy, 9.5, 4.0, -16.0)
        cr.move_to(*pts_in[0])
        for px, py in pts_in[1:]:
            cr.line_to(px, py)
        cr.close_path()
        cr.set_source_rgb(0.851, 0.016, 0.086)
        cr.fill()
        # Headline text
        cr.select_font_face("Anton", 0, 1)
        cr.set_font_size(22)
        cr.set_source_rgb(0.04, 0.04, 0.05)
        cr.move_to(18, 32)
        cr.show_text(title)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.move_to(16, 30)
        cr.show_text(title)
        if subtitle:
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(11)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
            cr.move_to(18, 48)
            cr.show_text(subtitle)
        # Bottom white/crimson comic edge
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(0, h - 2.5, w, 2.5)
        cr.fill()
        return False

    area.connect("draw", _on_draw)
    return area
