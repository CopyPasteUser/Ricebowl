"""Lightweight on-demand screenshot annotator for RiceShot (Crop, Arrow, Text, Blur).

Image operations are pure Pillow functions so they are deterministic and unit-testable
without a display. ``launch(path)`` opens a small GTK3 editor window only when requested.
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

DEFAULT_COLOR = (235, 64, 52, 255)
PALETTE_SWATCHES: tuple[tuple[str, tuple[int, int, int, int]], ...] = (
    ("Red", (235, 64, 52, 255)),
    ("Yellow", (255, 212, 59, 255)),
    ("Green", (46, 204, 113, 255)),
    ("Blue", (59, 130, 246, 255)),
    ("White", (255, 255, 255, 255)),
    ("Black", (17, 17, 17, 255)),
)
STROKE_WIDTHS = (2, 4, 8)
MIN_CROP_SIZE = 4


def _normalize_box(box: tuple[int, int, int, int], width: int, height: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = box
    left = max(0, min(width, int(min(x0, x1))))
    top = max(0, min(height, int(min(y0, y1))))
    right = max(0, min(width, int(max(x0, x1))))
    bottom = max(0, min(height, int(max(y0, y1))))
    if right - left < MIN_CROP_SIZE or bottom - top < MIN_CROP_SIZE:
        raise ValueError("Selection must be at least 4x4 pixels")
    return left, top, right, bottom


def apply_crop(img: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Return a copy cropped to ``box`` (clamped to image bounds; >= 4x4)."""
    left, top, right, bottom = _normalize_box(box, img.width, img.height)
    return img.crop((left, top, right, bottom)).copy()


def apply_arrow(
    img: Image.Image,
    start: tuple[int, int],
    end: tuple[int, int],
    color: tuple[int, int, int, int] = DEFAULT_COLOR,
    width: int = 4,
) -> Image.Image:
    """Draw an arrow from ``start`` to ``end`` onto a copy of ``img``."""
    out = img.convert("RGBA").copy()
    draw = ImageDraw.Draw(out)
    x0, y0 = float(start[0]), float(start[1])
    x1, y1 = float(end[0]), float(end[1])
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 2.0:
        raise ValueError("Arrow length must be at least 2 pixels")
    draw.line([(x0, y0), (x1, y1)], fill=color, width=max(1, int(width)))
    head_len = max(10.0, width * 3.8)
    head_w = max(6.0, width * 2.2)
    ux, uy = dx / length, dy / length
    bx, by = x1 - ux * head_len, y1 - uy * head_len
    px, py = -uy * head_w, ux * head_w
    draw.polygon([(x1, y1), (bx + px, by + py), (bx - px, by - py)], fill=color)
    return out


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def apply_text(
    img: Image.Image,
    pos: tuple[int, int],
    text: str,
    color: tuple[int, int, int, int] = DEFAULT_COLOR,
    size: int = 20,
) -> Image.Image:
    """Draw crisp label ``text`` with a subtle translucent dark backdrop pill."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Text annotation cannot be empty")
    out = img.convert("RGBA").copy()
    overlay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = _load_font(max(10, int(size)))
    x = max(0, min(out.width - 1, int(pos[0])))
    y = max(0, min(out.height - 1, int(pos[1])))
    bbox = draw.textbbox((x, y), cleaned, font=font)
    pad = 6
    pill = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
            min(out.width, bbox[2] + pad), min(out.height, bbox[3] + pad))
    draw.rounded_rectangle(pill, radius=6, fill=(16, 20, 28, 190))
    draw.text((x, y), cleaned, font=font, fill=color)
    return Image.alpha_composite(out, overlay)


def apply_blur(
    img: Image.Image,
    box: tuple[int, int, int, int],
    radius: int = 12,
) -> Image.Image:
    """Blur the rectangular region ``box`` (redaction) on a copy of ``img``."""
    left, top, right, bottom = _normalize_box(box, img.width, img.height)
    out = img.convert("RGBA").copy()
    region = out.crop((left, top, right, bottom))
    blurred = region.filter(ImageFilter.GaussianBlur(radius=max(1, int(radius))))
    out.paste(blurred, (left, top))
    return out


def apply_rect(
    img: Image.Image,
    box: tuple[int, int, int, int],
    color: tuple[int, int, int, int] = DEFAULT_COLOR,
    width: int = 4,
) -> Image.Image:
    """Draw a stroked rectangle outline for ``box`` onto a copy of ``img``."""
    left, top, right, bottom = _normalize_box(box, img.width, img.height)
    out = img.convert("RGBA").copy()
    draw = ImageDraw.Draw(out)
    draw.rectangle((left, top, right, bottom), outline=color, width=max(1, int(width)))
    return out


def apply_highlight(
    img: Image.Image,
    box: tuple[int, int, int, int],
    color: tuple[int, int, int, int] = (255, 212, 59, 110),
) -> Image.Image:
    """Draw a translucent marker highlight rectangle over ``box``."""
    left, top, right, bottom = _normalize_box(box, img.width, img.height)
    out = img.convert("RGBA").copy()
    overlay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    fill = (color[0], color[1], color[2], min(160, max(40, color[3] if len(color) > 3 else 110)))
    ImageDraw.Draw(overlay).rectangle((left, top, right, bottom), fill=fill)
    return Image.alpha_composite(out, overlay)


def _atomic_save_png(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".shot-annotate-", suffix=".png", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            img.save(handle, format="PNG")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        Path(tmp_name).unlink(missing_ok=True)


def launch(path: Path) -> int:
    """Open the GTK3 RiceShot annotator for ``path``. Exit 0 on close, 2 on error."""
    if not path.is_file():
        return 2
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, GdkPixbuf, Gtk
    except (ImportError, ValueError):
        return 2

    from . import gtk_theme_bridge, ui_catalog
    _ = ui_catalog.translate

    base = Image.open(path).convert("RGBA")
    history: list[Image.Image] = [base]
    redo_stack: list[Image.Image] = []
    state: dict = {
        "tool": "arrow",
        "color": DEFAULT_COLOR,
        "width": 4,
        "start": None,
        "current": None,
    }

    window = Gtk.Window(title=_("Annotate") + f" — {path.name}")
    window.set_default_size(min(1160, base.width + 60), min(780, base.height + 130))
    gtk_theme_bridge.apply_active_theme(window, Gtk=Gtk, Gdk=Gdk)
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.add(root)

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    bar.set_border_width(8)
    bar.get_style_context().add_class("rice-toolbar")
    root.pack_start(bar, False, False, 0)

    opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    opts.set_border_width(6)
    opts.get_style_context().add_class("rice-toolbar")
    root.pack_start(opts, False, False, 0)

    canvas = Gtk.DrawingArea()
    scroll = Gtk.ScrolledWindow()
    scroll.add(canvas)
    root.pack_start(scroll, True, True, 0)

    status = Gtk.Label(xalign=0, label=_("Arrow"))
    status.set_margin_start(10)
    status.set_margin_bottom(6)
    status.set_margin_top(4)
    root.pack_start(status, False, False, 0)

    def push_edit(new_img: Image.Image) -> None:
        history.append(new_img)
        redo_stack.clear()
        refresh_canvas()

    def refresh_canvas() -> None:
        img = history[-1]
        canvas.set_size_request(img.width, img.height)
        canvas.queue_draw()

    def set_tool(name: str, label: str) -> None:
        state["tool"] = name
        state["start"] = None
        state["current"] = None
        status.set_text(label)

    for tool_id, label in (
        ("crop", _("Crop")),
        ("arrow", _("Arrow")),
        ("rect", _("Rectangle")),
        ("highlight", _("Highlight")),
        ("text", _("Text")),
        ("blur", _("Blur")),
    ):
        btn = Gtk.Button(label=label)
        btn.get_accessible().set_name(label)
        btn.connect("clicked", lambda _b, tid=tool_id, lbl=label: set_tool(tid, lbl))
        bar.pack_start(btn, False, False, 0)

    opts.pack_start(Gtk.Label(label=_("Color:")), False, False, 0)
    color_combo = Gtk.ComboBoxText()
    color_combo.get_accessible().set_name(_("Color"))
    for idx, (cname, _rgba) in enumerate(PALETTE_SWATCHES):
        color_combo.append(str(idx), _(cname))
    color_combo.set_active(0)
    color_combo.connect("changed", lambda w: state.update(
        color=PALETTE_SWATCHES[int(w.get_active_id() or "0")][1]
    ))
    opts.pack_start(color_combo, False, False, 0)

    opts.pack_start(Gtk.Label(label=_("Width:")), False, False, 0)
    width_combo = Gtk.ComboBoxText()
    width_combo.get_accessible().set_name(_("Stroke width"))
    for w_px in STROKE_WIDTHS:
        width_combo.append(str(w_px), f"{w_px} px")
    width_combo.set_active_id("4")
    width_combo.connect("changed", lambda w: state.update(width=int(w.get_active_id() or "4")))
    opts.pack_start(width_combo, False, False, 0)

    def on_undo(_b=None) -> None:
        if len(history) > 1:
            redo_stack.append(history.pop())
            refresh_canvas()

    def on_redo(_b=None) -> None:
        if redo_stack:
            history.append(redo_stack.pop())
            refresh_canvas()

    def on_save(_b=None) -> None:
        try:
            _atomic_save_png(history[-1], path)
            status.set_text(_("Saved: {}").format(path))
        except OSError as exc:
            status.set_text(str(exc))

    def on_copy(_b=None) -> None:
        tool = shutil.which("wl-copy")
        if not tool:
            status.set_text("wl-copy not installed")
            return
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            history[-1].save(tmp_path, format="PNG")
            with tmp_path.open("rb") as fh:
                subprocess.run([tool, "--type", "image/png"], stdin=fh, check=False, timeout=5)
            status.set_text(_("Copied to clipboard"))
        finally:
            tmp_path.unlink(missing_ok=True)

    for label, cb in (
        (_("Save"), on_save),
        (_("Copy"), on_copy),
        (_("Redo"), on_redo),
        (_("Undo"), on_undo),
    ):
        btn = Gtk.Button(label=label)
        if label == _("Save"):
            btn.get_style_context().add_class("suggested-action")
        btn.get_accessible().set_name(label)
        btn.connect("clicked", cb)
        bar.pack_end(btn, False, False, 0)

    def on_draw(_widget, cr) -> bool:
        img = history[-1]
        data = img.tobytes()
        pb = GdkPixbuf.Pixbuf.new_from_data(
            data, GdkPixbuf.Colorspace.RGB, True, 8, img.width, img.height, img.width * 4
        )
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.paint()
        if state["start"] and state["current"]:
            x0, y0 = state["start"]
            x1, y1 = state["current"]
            r, g, b, _a = state["color"]
            alpha = 0.45 if state["tool"] == "highlight" else 0.85
            cr.set_source_rgba(r / 255.0, g / 255.0, b / 255.0, alpha)
            cr.set_line_width(max(1.5, float(state["width"])))
            if state["tool"] == "arrow":
                cr.move_to(x0, y0)
                cr.line_to(x1, y1)
                cr.stroke()
            elif state["tool"] == "highlight":
                cr.rectangle(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
                cr.fill()
            else:
                cr.rectangle(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
                cr.stroke()
        return False

    def prompt_text(pos: tuple[int, int]) -> None:
        dialog = Gtk.Dialog(title=_("Text"), transient_for=window, modal=True)
        dialog.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL, _("OK"), Gtk.ResponseType.OK)
        entry = Gtk.Entry()
        entry.set_activates_default(True)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.get_content_area().add(entry)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            val = entry.get_text().strip()
            if val:
                size = 16 + state["width"] * 2
                push_edit(apply_text(history[-1], pos, val, color=state["color"], size=size))
        dialog.destroy()

    def on_press(_widget, event) -> bool:
        if event.button != 1:
            return False
        pos = (int(event.x), int(event.y))
        if state["tool"] == "text":
            prompt_text(pos)
            return True
        state["start"] = pos
        state["current"] = pos
        return True

    def on_motion(_widget, event) -> bool:
        if state["start"] is not None:
            state["current"] = (int(event.x), int(event.y))
            canvas.queue_draw()
        return False

    def on_release(_widget, event) -> bool:
        if state["start"] is None:
            return False
        start = state["start"]
        end = (int(event.x), int(event.y))
        state["start"] = None
        state["current"] = None
        try:
            if state["tool"] == "crop":
                push_edit(apply_crop(history[-1], (*start, *end)))
            elif state["tool"] == "arrow":
                push_edit(apply_arrow(history[-1], start, end, color=state["color"], width=state["width"]))
            elif state["tool"] == "rect":
                push_edit(apply_rect(history[-1], (*start, *end), color=state["color"], width=state["width"]))
            elif state["tool"] == "highlight":
                c = state["color"]
                push_edit(apply_highlight(history[-1], (*start, *end), color=(c[0], c[1], c[2], 110)))
            elif state["tool"] == "blur":
                push_edit(apply_blur(history[-1], (*start, *end)))
        except ValueError:
            pass
        refresh_canvas()
        return True

    def on_key(_widget, event) -> bool:
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        kv = event.keyval
        if kv == Gdk.KEY_Escape:
            window.destroy()
            return True
        if ctrl and kv in (Gdk.KEY_z, Gdk.KEY_Z):
            on_redo() if shift else on_undo()
            return True
        if ctrl and kv in (Gdk.KEY_y, Gdk.KEY_Y):
            on_redo()
            return True
        if ctrl and kv in (Gdk.KEY_s, Gdk.KEY_S):
            on_save()
            return True
        if ctrl and kv in (Gdk.KEY_c, Gdk.KEY_C):
            on_copy()
            return True
        return False

    canvas.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.BUTTON_RELEASE_MASK
        | Gdk.EventMask.POINTER_MOTION_MASK
    )
    canvas.connect("draw", on_draw)
    canvas.connect("button-press-event", on_press)
    canvas.connect("motion-notify-event", on_motion)
    canvas.connect("button-release-event", on_release)
    window.connect("key-press-event", on_key)
    window.connect("destroy", Gtk.main_quit)
    refresh_canvas()
    window.show_all()
    Gtk.main()
    return 0
