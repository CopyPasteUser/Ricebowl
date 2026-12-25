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
    pill_radius = 6
    try:
        from . import active_theme
        if active_theme.current_theme().get("base_theme") == "windows10":
            pill_radius = 0
    except Exception:  # noqa: BLE001
        pass
    draw.rounded_rectangle(pill, radius=pill_radius, fill=(16, 20, 28, 190))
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

    from . import _shot_icons, gtk_theme_bridge, ui_catalog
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
        "ox": 0,
        "oy": 0,
    }

    window = Gtk.Window(title=_("Annotate") + f" — {path.name}")
    window.set_default_size(min(1160, max(760, base.width + 80)), min(780, max(500, base.height + 170)))
    theme = gtk_theme_bridge.setup_window(
        window, icon_name="ricebowl-screenshot", app_id="ricebowl-screenshot",
        Gtk=Gtk, Gdk=Gdk,
    )
    rice_base = str((theme or {}).get("base_theme", "macos"))

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.add(root)

    if rice_base == "phantom":
        root.pack_start(
            _shot_icons.make_phantom_banner(Gtk, "PHANTOM // ANNOTATOR", path.name, 54),
            False, False, 0,
        )
    elif rice_base == "xp-luna":
        hdr, _b = gtk_theme_bridge.make_header(
            Gtk=Gtk, icon_name="ricebowl-screenshot", title=_("Annotate"), subtitle=path.name,
        )
        root.pack_start(hdr, False, False, 0)

    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    bar.get_style_context().add_class("rice-toolbar")
    root.pack_start(bar, False, False, 0)

    canvas = Gtk.DrawingArea()
    scroll = Gtk.ScrolledWindow()
    scroll.get_style_context().add_class("rice-studio-canvas")
    scroll.add(canvas)
    root.pack_start(scroll, True, True, 0)

    status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    status_bar.get_style_context().add_class("rice-statusbar")
    status = Gtk.Label(xalign=0, label=_("Arrow"))
    dims_lbl = Gtk.Label(xalign=1, label=f"{base.width} × {base.height} px")
    dims_lbl.get_style_context().add_class("rice-mono")
    status_bar.pack_start(status, True, True, 0)
    status_bar.pack_end(dims_lbl, False, False, 0)
    root.pack_end(status_bar, False, False, 0)

    def push_edit(new_img: Image.Image) -> None:
        history.append(new_img)
        redo_stack.clear()
        refresh_canvas()

    def refresh_canvas() -> None:
        img = history[-1]
        canvas.set_size_request(img.width + 36, img.height + 36)
        dims_lbl.set_text(f"{img.width} × {img.height} px")
        canvas.queue_draw()

    tool_buttons: dict[str, Gtk.ToggleButton] = {}
    updating_tool = {"busy": False}

    def set_tool(name: str, label: str) -> None:
        if updating_tool["busy"]:
            return
        updating_tool["busy"] = True
        try:
            state["tool"] = name
            state["start"] = None
            state["current"] = None
            status.set_text(label)
            for tid, tb in tool_buttons.items():
                tb.set_active(tid == name)
                ctx = tb.get_style_context()
                if tid == name:
                    ctx.add_class("rice-tool-active")
                else:
                    ctx.remove_class("rice-tool-active")
        finally:
            updating_tool["busy"] = False

    tools_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
    tools_box.get_style_context().add_class("rice-seg-box")
    for idx_t, (tool_id, label) in enumerate((
        ("crop", _("Crop")),
        ("arrow", _("Arrow")),
        ("rect", _("Rectangle")),
        ("highlight", _("Highlight")),
        ("text", _("Text")),
        ("blur", _("Blur")),
    ), start=1):
        btn = Gtk.ToggleButton()
        btn.get_style_context().add_class("rice-tool-btn")
        btn.set_tooltip_text(f"{label} ({idx_t})")
        btn.get_accessible().set_name(label)
        t_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        t_inner.pack_start(_shot_icons.make_icon_widget(Gtk, tool_id, size=16), False, False, 0)
        if rice_base in ("windows10", "xp-luna", "phantom"):
            t_inner.pack_start(Gtk.Label(label=label), False, False, 0)
        btn.add(t_inner)
        btn.connect("toggled", lambda _b, tid=tool_id, lbl=label: set_tool(tid, lbl))
        tool_buttons[tool_id] = btn
        tools_box.pack_start(btn, False, False, 0)
    bar.pack_start(tools_box, False, False, 0)
    set_tool("arrow", _("Arrow"))

    bar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)

    swatch_buttons: list[Gtk.Button] = []

    def select_color(idx: int) -> None:
        state["color"] = PALETTE_SWATCHES[idx][1]
        for s_idx, s_btn in enumerate(swatch_buttons):
            ctx = s_btn.get_style_context()
            if s_idx == idx:
                ctx.add_class("rice-swatch-active")
            else:
                ctx.remove_class("rice-swatch-active")

    colors_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    for idx, (cname, rgba) in enumerate(PALETTE_SWATCHES):
        s_btn = Gtk.Button()
        s_btn.get_style_context().add_class("rice-swatch-btn")
        s_btn.set_tooltip_text(_(cname))
        s_btn.get_accessible().set_name(_(cname))
        dot = Gtk.DrawingArea()
        dot.set_size_request(18, 18)

        def _draw_swatch(w, cr, col=rgba, is_round=(rice_base == "macos")) -> bool:
            aw, ah = w.get_allocated_width(), w.get_allocated_height()
            cr.set_source_rgb(col[0] / 255.0, col[1] / 255.0, col[2] / 255.0)
            if is_round:
                cr.arc(aw / 2.0, ah / 2.0, min(aw, ah) * 0.44, 0, 6.2831853)
            else:
                cr.rectangle(1, 1, max(1, aw - 2), max(1, ah - 2))
            cr.fill()
            return False

        dot.connect("draw", _draw_swatch)
        s_btn.add(dot)
        s_btn.connect("clicked", lambda _b, i=idx: select_color(i))
        swatch_buttons.append(s_btn)
        colors_box.pack_start(s_btn, False, False, 0)
    bar.pack_start(colors_box, False, False, 0)
    select_color(0)

    bar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 2)

    width_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
    width_box.get_style_context().add_class("rice-seg-box")
    width_buttons: dict[int, Gtk.ToggleButton] = {}
    updating_width = {"busy": False}

    def select_width(w_px: int) -> None:
        if updating_width["busy"]:
            return
        updating_width["busy"] = True
        try:
            state["width"] = w_px
            for wp, wb in width_buttons.items():
                wb.set_active(wp == w_px)
                ctx = wb.get_style_context()
                if wp == w_px:
                    ctx.add_class("rice-tool-active")
                else:
                    ctx.remove_class("rice-tool-active")
        finally:
            updating_width["busy"] = False

    for w_px in STROKE_WIDTHS:
        wbtn = Gtk.ToggleButton()
        wbtn.get_style_context().add_class("rice-tool-btn")
        wbtn.set_tooltip_text(f"{w_px} px")
        wbtn.get_accessible().set_name(f"{w_px} px")
        wdot = Gtk.DrawingArea()
        wdot.set_size_request(16, 16)

        def _draw_wdot(w, cr, radius=max(2.0, min(6.0, w_px * 0.72))) -> bool:
            ctx = w.get_style_context()
            c = ctx.get_color(ctx.get_state())
            cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
            cr.arc(w.get_allocated_width() / 2.0, w.get_allocated_height() / 2.0, radius, 0, 6.2831853)
            cr.fill()
            return False

        wdot.connect("draw", _draw_wdot)
        wbtn.add(wdot)
        wbtn.connect("toggled", lambda _b, wp=w_px: select_width(wp))
        width_buttons[w_px] = wbtn
        width_box.pack_start(wbtn, False, False, 0)
    bar.pack_start(width_box, False, False, 0)
    select_width(4)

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

    for icon_kind, label, cb, show_text in (
        ("save", _("Save"), on_save, True),
        ("copy", _("Copy"), on_copy, True),
        ("redo", _("Redo"), on_redo, False),
        ("undo", _("Undo"), on_undo, False),
    ):
        btn = Gtk.Button()
        btn.set_tooltip_text(label)
        btn.get_accessible().set_name(label)
        b_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        b_inner.pack_start(_shot_icons.make_icon_widget(Gtk, icon_kind, size=16), False, False, 0)
        if show_text:
            b_inner.pack_start(Gtk.Label(label=label), False, False, 0)
        btn.add(b_inner)
        if icon_kind == "save":
            btn.get_style_context().add_class("rice-phantom-cta" if rice_base == "phantom" else "suggested-action")
        btn.connect("clicked", cb)
        bar.pack_end(btn, False, False, 0)

    def on_draw(widget, cr) -> bool:
        img = history[-1]
        alloc_w = max(img.width + 36, widget.get_allocated_width())
        alloc_h = max(img.height + 36, widget.get_allocated_height())
        ox = max(18, (alloc_w - img.width) // 2)
        oy = max(18, (alloc_h - img.height) // 2)
        state["ox"], state["oy"] = ox, oy
        # Studio drop shadow + crisp border around screenshot
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.32)
        cr.rectangle(ox + 4, oy + 5, img.width, img.height)
        cr.fill()
        data = img.tobytes()
        pb = GdkPixbuf.Pixbuf.new_from_data(
            data, GdkPixbuf.Colorspace.RGB, True, 8, img.width, img.height, img.width * 4
        )
        Gdk.cairo_set_source_pixbuf(cr, pb, ox, oy)
        cr.paint()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.35 if rice_base != "phantom" else 0.95)
        cr.set_line_width(2.0 if rice_base == "phantom" else 1.0)
        cr.rectangle(ox - 0.5, oy - 0.5, img.width + 1, img.height + 1)
        cr.stroke()
        if state["start"] and state["current"]:
            x0, y0 = state["start"]
            x1, y1 = state["current"]
            r, g, b, _a = state["color"]
            alpha = 0.45 if state["tool"] == "highlight" else 0.85
            cr.set_source_rgba(r / 255.0, g / 255.0, b / 255.0, alpha)
            cr.set_line_width(max(1.5, float(state["width"])))
            if state["tool"] == "arrow":
                cr.move_to(ox + x0, oy + y0)
                cr.line_to(ox + x1, oy + y1)
                cr.stroke()
            elif state["tool"] == "highlight":
                cr.rectangle(ox + min(x0, x1), oy + min(y0, y1), abs(x1 - x0), abs(y1 - y0))
                cr.fill()
            else:
                cr.rectangle(ox + min(x0, x1), oy + min(y0, y1), abs(x1 - x0), abs(y1 - y0))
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

    def _to_img_pos(event) -> tuple[int, int]:
        img = history[-1]
        x = max(0, min(img.width - 1, int(event.x) - state["ox"]))
        y = max(0, min(img.height - 1, int(event.y) - state["oy"]))
        return (x, y)

    def on_press(_widget, event) -> bool:
        if event.button != 1:
            return False
        pos = _to_img_pos(event)
        if state["tool"] == "text":
            prompt_text(pos)
            return True
        state["start"] = pos
        state["current"] = pos
        return True

    def on_motion(_widget, event) -> bool:
        if state["start"] is not None:
            state["current"] = _to_img_pos(event)
            canvas.queue_draw()
        return False

    def on_release(_widget, event) -> bool:
        if state["start"] is None:
            return False
        start = state["start"]
        end = _to_img_pos(event)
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
