"""On-demand RiceBowl Screen Color Picker (slurp + grim, HEX/RGB/HSL).

Zero background daemons. Stores up to 24 recent swatches locally in
``~/.config/ricebowl/color-history.json`` (0600, atomic write).
"""

from __future__ import annotations

import colorsys
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

MAX_HISTORY = 24
MAX_FILE_BYTES = 16 * 1024
HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, int(r))):02x}{max(0, min(255, int(g))):02x}{max(0, min(255, int(b))):02x}"


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    match = HEX_RE.match((value or "").strip())
    if not match:
        raise ValueError("Enter a valid 6-digit hex color such as #d90416")
    raw = match.group(1)
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def rgb_to_hsl(r: int, g: int, b: int) -> tuple[int, int, int]:
    h, l, s = colorsys.rgb_to_hls(
        max(0, min(255, int(r))) / 255.0,
        max(0, min(255, int(g))) / 255.0,
        max(0, min(255, int(b))) / 255.0,
    )
    return round(h * 360) % 360, round(s * 100), round(l * 100)


def format_color(r: int, g: int, b: int) -> dict[str, str]:
    hx = rgb_to_hex(r, g, b)
    h, s, l = rgb_to_hsl(r, g, b)
    return {
        "hex": hx,
        "rgb": f"rgb({int(r)}, {int(g)}, {int(b)})",
        "hsl": f"hsl({h}, {s}%, {l}%)",
    }


def parse_ppm_pixel(data: bytes) -> tuple[int, int, int]:
    """Parse the first pixel of a binary ``P6`` PPM image produced by ``grim``."""
    tokens: list[bytes] = []
    idx = 0
    length = len(data)
    while len(tokens) < 4 and idx < length:
        while idx < length and data[idx:idx + 1] in (b" ", b"\t", b"\r", b"\n"):
            idx += 1
        if idx < length and data[idx:idx + 1] == b"#":
            while idx < length and data[idx:idx + 1] != b"\n":
                idx += 1
            continue
        start = idx
        while idx < length and data[idx:idx + 1] not in (b" ", b"\t", b"\r", b"\n"):
            idx += 1
        if idx > start:
            tokens.append(data[start:idx])
    if len(tokens) < 4 or tokens[0] != b"P6":
        raise ValueError("Expected P6 PPM output from grim")
    # Exactly one whitespace byte separates maxval from raw pixel bytes.
    idx += 1
    if idx + 3 > length:
        raise ValueError("Truncated PPM pixel payload")
    return data[idx], data[idx + 1], data[idx + 2]


def pick_screen_pixel(*, which=shutil.which, run=subprocess.run) -> tuple[int, int, int]:
    """Pick one screen pixel using ``slurp -p`` and ``grim -t ppm``."""
    slurp = which("slurp")
    grim = which("grim")
    if not slurp or not grim:
        raise RuntimeError("Screen color picking requires both slurp and grim.")
    sel = run([slurp, "-p"], capture_output=True, text=True, timeout=60, check=False)
    if sel.returncode != 0:
        raise RuntimeError("Color pick cancelled.")
    geom = sel.stdout.strip()
    if not re.fullmatch(r"-?\d+,-?\d+ \d+x\d+", geom):
        raise RuntimeError("Invalid screen coordinate returned by slurp.")
    cap = run([grim, "-g", geom, "-t", "ppm", "-"], capture_output=True, timeout=15, check=False)
    if cap.returncode != 0 or not cap.stdout:
        raise RuntimeError("grim failed to sample the selected pixel.")
    return parse_ppm_pixel(cap.stdout)


def _history_path(env: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if env is None else env
    raw = environ.get("XDG_CONFIG_HOME") or ""
    base = Path(raw) if raw and os.path.isabs(raw) else Path(environ.get("HOME") or Path.home()) / ".config"
    return base / "ricebowl" / "color-history.json"


def load_history(env: Mapping[str, str] | None = None) -> list[str]:
    path = _history_path(env)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077
                    or info.st_size > MAX_FILE_BYTES):
                return []
            data = json.load(stream)
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("version") != 1:
        return []
    items = data.get("colors")
    if not isinstance(items, list):
        return []
    return [c.lower() for c in items if isinstance(c, str) and HEX_RE.match(c)][:MAX_HISTORY]


def record_color(hex_str: str, env: Mapping[str, str] | None = None) -> list[str]:
    r, g, b = hex_to_rgb(hex_str)
    normalized = rgb_to_hex(r, g, b)
    items = [normalized, *[c for c in load_history(env) if c != normalized]][:MAX_HISTORY]
    path = _history_path(env)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    payload = json.dumps({"version": 1, "colors": items}, indent=1).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".color-history-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)
    return items


def _copy_text(text: str, Gtk=None, Gdk=None) -> bool:
    tool = shutil.which("wl-copy")
    if tool:
        try:
            subprocess.run([tool], input=text.encode("utf-8"), check=False, timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            pass
    if Gtk is not None and Gdk is not None:
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(text, -1)
        cb.store()
        return True
    return False


def _rel_luminance(r: int, g: int, b: int) -> float:
    def chan(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def _contrast_ratio(l1: float, l2: float) -> float:
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _wcag_tag(ratio: float) -> str:
    if ratio >= 7.0:
        return "AAA"
    if ratio >= 4.5:
        return "AA"
    if ratio >= 3.0:
        return "AA+"
    return "Low"


def launch() -> int:
    """Open the GTK3 Color Picker window."""
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, GLib, Gtk
    except (ImportError, ValueError):
        return 2

    from . import gtk_theme_bridge, ui_catalog
    _ = ui_catalog.translate

    state: dict[str, int | bool] = {"r": 217, "g": 4, "b": 22, "updating": False}
    history = load_history()
    if history:
        state["r"], state["g"], state["b"] = hex_to_rgb(history[0])

    window = Gtk.Window(title=_("RiceBowl Color Picker"))
    window.set_default_size(520, 560)
    gtk_theme_bridge.setup_window(
        window, icon_name="ricebowl-color-picker", app_id="ricebowl-color-picker",
        Gtk=Gtk, Gdk=Gdk, GLib=GLib,
    )

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.add(outer)

    header, _badge = gtk_theme_bridge.make_header(
        Gtk=Gtk,
        icon_name="ricebowl-color-picker",
        title=_("Color Picker"),
        subtitle=_("Sample screen colors & copy HEX, RGB, or HSL"),
    )
    pick_btn = Gtk.Button(label=_("Pick from Screen"))
    pick_btn.get_style_context().add_class("suggested-action")
    pick_btn.set_valign(Gtk.Align.CENTER)
    header.pack_end(pick_btn, False, False, 0)
    outer.pack_start(header, False, False, 0)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    root.set_border_width(14)
    outer.pack_start(root, True, True, 0)

    # Framed color hero with live WCAG contrast badge
    hero_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    hero_card.get_style_context().add_class("rice-card-inset")
    swatch = Gtk.DrawingArea()
    swatch.set_size_request(-1, 108)

    def draw_swatch(widget, cr) -> bool:
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        r, g, b = int(state["r"]), int(state["g"]), int(state["b"])
        cr.set_source_rgb(r / 255.0, g / 255.0, b / 255.0)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        lum = _rel_luminance(r, g, b)
        c_white = _contrast_ratio(lum, 1.0)
        c_black = _contrast_ratio(lum, 0.0)
        use_white = c_white >= c_black
        if use_white:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        else:
            cr.set_source_rgba(0.05, 0.05, 0.06, 0.94)
        cr.select_font_face("monospace", 0, 1)
        cr.set_font_size(24)
        hx_txt = rgb_to_hex(r, g, b).upper()
        cr.move_to(16, 44)
        cr.show_text(hx_txt)
        cr.set_font_size(12)
        cr.move_to(16, 70)
        cr.show_text(f"W {c_white:.1f}:1 ({_wcag_tag(c_white)})   ·   B {c_black:.1f}:1 ({_wcag_tag(c_black)})")
        # Contrast preview pill bottom-right
        pill_x = max(16, w - 134)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.92 if not use_white else 0.2)
        cr.rectangle(pill_x, h - 32, 118, 22)
        cr.fill()
        cr.set_source_rgb(0.06, 0.06, 0.07) if not use_white else cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.set_font_size(11)
        cr.move_to(pill_x + 10, h - 17)
        cr.show_text(f"Best: {'White' if use_white else 'Black'}")
        return False

    swatch.connect("draw", draw_swatch)
    hero_card.pack_start(swatch, True, True, 0)
    root.pack_start(hero_card, False, False, 0)

    # Formats card
    fmt_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    fmt_card.get_style_context().add_class("rice-card")
    fmt_grid = Gtk.Grid(column_spacing=10, row_spacing=8)
    fmt_entries: dict[str, Gtk.Entry] = {}
    for row_idx, (key, lbl) in enumerate((("hex", "HEX"), ("rgb", "RGB"), ("hsl", "HSL"))):
        tag = Gtk.Label(xalign=0, label=lbl)
        tag.get_style_context().add_class("rice-section-title")
        tag.set_size_request(42, -1)
        entry = Gtk.Entry()
        entry.get_style_context().add_class("rice-mono")
        entry.set_editable(key == "hex")
        entry.set_hexpand(True)
        fmt_entries[key] = entry
        cbtn = Gtk.Button(label=_("Copy"))
        cbtn.connect("clicked", lambda _b, k=key: (
            _copy_text(fmt_entries[k].get_text(), Gtk, Gdk),
            status.set_text(_("Copied: {}").format(fmt_entries[k].get_text())),
        ))
        fmt_grid.attach(tag, 0, row_idx, 1, 1)
        fmt_grid.attach(entry, 1, row_idx, 1, 1)
        fmt_grid.attach(cbtn, 2, row_idx, 1, 1)
    fmt_card.pack_start(fmt_grid, False, False, 0)
    root.pack_start(fmt_card, False, False, 0)

    # RGB sliders card
    sliders_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    sliders_card.get_style_context().add_class("rice-card")
    sliders: dict[str, Gtk.Scale] = {}
    slider_vals: dict[str, Gtk.Label] = {}
    chan_colors = {"r": "#e74856", "g": "#16a34a", "b": "#2563eb"}
    for chan, lbl in (("r", "R"), ("g", "G"), ("b", "B")):
        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dot = Gtk.DrawingArea()
        dot.set_size_request(10, 10)
        dot.set_valign(Gtk.Align.CENTER)
        hx_dot = chan_colors[chan]

        def _draw_dot(w, cr, hx=hx_dot) -> bool:
            dr, dg, db = hex_to_rgb(hx)
            cr.set_source_rgb(dr / 255.0, dg / 255.0, db / 255.0)
            cr.arc(5, 5, 4.5, 0, 6.2831853)
            cr.fill()
            return False

        dot.connect("draw", _draw_dot)
        srow.pack_start(dot, False, False, 0)
        lbl_w = Gtk.Label(xalign=0, label=lbl)
        lbl_w.get_style_context().add_class("rice-section-title")
        lbl_w.set_size_request(16, -1)
        srow.pack_start(lbl_w, False, False, 0)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        scale.set_draw_value(False)
        scale.set_value(int(state[chan]))
        sliders[chan] = scale
        srow.pack_start(scale, True, True, 0)
        val_lbl = Gtk.Label(xalign=1, label=str(int(state[chan])))
        val_lbl.get_style_context().add_class("rice-mono")
        val_lbl.set_size_request(34, -1)
        slider_vals[chan] = val_lbl
        srow.pack_end(val_lbl, False, False, 0)
        sliders_card.pack_start(srow, False, False, 0)
    root.pack_start(sliders_card, False, False, 0)

    # Recent swatches card
    recent_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    recent_card.get_style_context().add_class("rice-card")
    recent_label = Gtk.Label(xalign=0, label=_("RECENT COLORS"))
    recent_label.get_style_context().add_class("rice-section-title")
    recent_card.pack_start(recent_label, False, False, 0)
    recent_box = Gtk.FlowBox()
    recent_box.set_max_children_per_line(10)
    recent_box.set_column_spacing(6)
    recent_box.set_row_spacing(6)
    recent_box.set_selection_mode(Gtk.SelectionMode.NONE)
    recent_card.pack_start(recent_box, False, False, 0)
    root.pack_start(recent_card, False, False, 0)

    status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    status_bar.get_style_context().add_class("rice-statusbar")
    status = Gtk.Label(xalign=0, label=_("Ready"))
    status_bar.pack_start(status, True, True, 0)
    outer.pack_end(status_bar, False, False, 0)

    def sync_ui(save: bool = False) -> None:
        state["updating"] = True
        try:
            r, g, b = int(state["r"]), int(state["g"]), int(state["b"])
            fmt = format_color(r, g, b)
            for k in ("hex", "rgb", "hsl"):
                fmt_entries[k].set_text(fmt[k])
            for c, val in (("r", r), ("g", g), ("b", b)):
                sliders[c].set_value(val)
                slider_vals[c].set_text(str(val))
            swatch.queue_draw()
            if save:
                rebuild_recent(record_color(fmt["hex"]))
        finally:
            state["updating"] = False

    def rebuild_recent(items: list[str]) -> None:
        for child in recent_box.get_children():
            recent_box.remove(child)
        if not items:
            empty = Gtk.Label(xalign=0, label=_("No saved colors yet — click Pick from Screen."))
            empty.get_style_context().add_class("rice-subtle")
            recent_box.add(empty)
            recent_box.show_all()
            return
        current_hex = rgb_to_hex(int(state["r"]), int(state["g"]), int(state["b"]))
        for hx in items[:16]:
            btn = Gtk.Button()
            btn.get_style_context().add_class("rice-swatch-btn")
            if hx.lower() == current_hex.lower():
                btn.get_style_context().add_class("rice-swatch-active")
            btn.set_tooltip_text(hx.upper())
            chip = Gtk.DrawingArea()
            chip.set_size_request(34, 24)

            def _draw_chip(w, cr, hex_val=hx) -> bool:
                try:
                    cr_r, cr_g, cr_b = hex_to_rgb(hex_val)
                except ValueError:
                    cr_r, cr_g, cr_b = 128, 128, 128
                cr.set_source_rgb(cr_r / 255.0, cr_g / 255.0, cr_b / 255.0)
                cr.rectangle(0, 0, w.get_allocated_width(), w.get_allocated_height())
                cr.fill()
                return False

            chip.connect("draw", _draw_chip)
            btn.add(chip)
            btn.connect("clicked", lambda _b, h=hx: set_from_hex(h))
            recent_box.add(btn)
        recent_box.show_all()

    def set_from_hex(hx: str) -> None:
        try:
            r, g, b = hex_to_rgb(hx)
        except ValueError as exc:
            status.set_text(str(exc))
            return
        state["r"], state["g"], state["b"] = r, g, b
        sync_ui(save=False)

    for chan, scale in sliders.items():
        def on_slide(_s, c=chan):
            if not state["updating"]:
                state[c] = int(_s.get_value())
                sync_ui(save=False)
        scale.connect("value-changed", on_slide)

    fmt_entries["hex"].connect("activate", lambda e: set_from_hex(e.get_text()))

    def do_pick() -> bool:
        try:
            r, g, b = pick_screen_pixel()
            state["r"], state["g"], state["b"] = r, g, b
            sync_ui(save=True)
            hx = rgb_to_hex(r, g, b)
            _copy_text(hx, Gtk, Gdk)
            status.set_text(_("Picked and copied {}").format(hx))
        except RuntimeError as exc:
            status.set_text(str(exc))
        window.show_all()
        return False

    def on_pick(_b) -> None:
        window.hide()
        GLib.timeout_add(200, do_pick)

    pick_btn.connect("clicked", on_pick)
    rebuild_recent(history)
    sync_ui(save=False)
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    Gtk.main()
    return 0
