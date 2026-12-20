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

    from . import ui_catalog
    _ = ui_catalog.translate

    base = Image.open(path).convert("RGBA")
    history: list[Image.Image] = [base]
    state: dict = {"tool": "arrow", "start": None, "current": None}

    window = Gtk.Window(title=_("Annotate") + f" — {path.name}")
    window.set_default_size(min(1100, base.width + 40), min(760, base.height + 90))
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    window.add(root)

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    bar.set_border_width(8)
    root.pack_start(bar, False, False, 0)

    canvas = Gtk.DrawingArea()
    scroll = Gtk.ScrolledWindow()
    scroll.add(canvas)
    root.pack_start(scroll, True, True, 0)

    status = Gtk.Label(xalign=0, label=_("Arrow"))
    status.set_margin_start(10)
    status.set_margin_bottom(6)
    root.pack_start(status, False, False, 0)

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
        ("text", _("Text")),
        ("blur", _("Blur")),
    ):
        btn = Gtk.Button(label=label)
        btn.get_accessible().set_name(label)
        btn.connect("clicked", lambda _b, tid=tool_id, lbl=label: set_tool(tid, lbl))
        bar.pack_start(btn, False, False, 0)

    def on_undo(_b) -> None:
        if len(history) > 1:
            history.pop()
            refresh_canvas()

    def on_save(_b) -> None:
        try:
            _atomic_save_png(history[-1], path)
            status.set_text(str(path))
        except OSError as exc:
            status.set_text(str(exc))

    def on_copy(_b) -> None:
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
        finally:
            tmp_path.unlink(missing_ok=True)

    for label, cb in ((_("Undo"), on_undo), (_("Copy"), on_copy), (_("Save"), on_save)):
        btn = Gtk.Button(label=label)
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
            cr.set_source_rgba(0.92, 0.25, 0.20, 0.85)
            cr.set_line_width(2.5)
            if state["tool"] == "arrow":
                cr.move_to(x0, y0)
                cr.line_to(x1, y1)
                cr.stroke()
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
                history.append(apply_text(history[-1], pos, val))
                refresh_canvas()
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
                history.append(apply_crop(history[-1], (*start, *end)))
            elif state["tool"] == "arrow":
                history.append(apply_arrow(history[-1], start, end))
            elif state["tool"] == "blur":
                history.append(apply_blur(history[-1], (*start, *end)))
        except ValueError:
            pass
        refresh_canvas()
        return True

    canvas.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.BUTTON_RELEASE_MASK
        | Gdk.EventMask.POINTER_MOTION_MASK
    )
    canvas.connect("draw", on_draw)
    canvas.connect("button-press-event", on_press)
    canvas.connect("motion-notify-event", on_motion)
    canvas.connect("button-release-event", on_release)
    window.connect("destroy", Gtk.main_quit)
    refresh_canvas()
    window.show_all()
    Gtk.main()
    return 0
