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
    window.set_default_size(460, 420)
    gtk_theme_bridge.apply_active_theme(window, Gtk=Gtk, Gdk=Gdk)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    root.set_border_width(14)
    window.add(root)

    swatch = Gtk.DrawingArea()
    swatch.set_size_request(-1, 88)

    def draw_swatch(_widget, cr) -> bool:
        cr.set_source_rgb(state["r"] / 255.0, state["g"] / 255.0, state["b"] / 255.0)
        cr.paint()
        return False

    swatch.connect("draw", draw_swatch)
    root.pack_start(swatch, False, False, 0)

    pick_btn = Gtk.Button(label=_("Pick from Screen"))
    pick_btn.get_style_context().add_class("suggested-action")
    root.pack_start(pick_btn, False, False, 0)

    fmt_entries: dict[str, Gtk.Entry] = {}
    for key, lbl in (("hex", "HEX"), ("rgb", "RGB"), ("hsl", "HSL")):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.pack_start(Gtk.Label(label=lbl, xalign=0), False, False, 0)
        entry = Gtk.Entry()
        entry.set_editable(key == "hex")
        fmt_entries[key] = entry
        row.pack_start(entry, True, True, 0)
        cbtn = Gtk.Button(label=_("Copy"))
        cbtn.connect("clicked", lambda _b, k=key: (
            _copy_text(fmt_entries[k].get_text(), Gtk, Gdk),
            status.set_text(_("Copied: {}").format(fmt_entries[k].get_text())),
        ))
        row.pack_end(cbtn, False, False, 0)
        root.pack_start(row, False, False, 0)

    sliders: dict[str, Gtk.Scale] = {}
    for chan, lbl in (("r", "R"), ("g", "G"), ("b", "B")):
        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        srow.pack_start(Gtk.Label(label=lbl), False, False, 0)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        scale.set_value(int(state[chan]))
        sliders[chan] = scale
        srow.pack_start(scale, True, True, 0)
        root.pack_start(srow, False, False, 0)

    recent_label = Gtk.Label(xalign=0, label=_("Recent colors"))
    recent_label.get_style_context().add_class("rice-subtle")
    root.pack_start(recent_label, False, False, 0)
    recent_box = Gtk.FlowBox()
    recent_box.set_max_children_per_line(8)
    recent_box.set_selection_mode(Gtk.SelectionMode.NONE)
    root.pack_start(recent_box, False, False, 0)

    status = Gtk.Label(xalign=0)
    status.get_style_context().add_class("rice-subtle")
    root.pack_start(status, False, False, 0)

    def sync_ui(save: bool = False) -> None:
        state["updating"] = True
        try:
            r, g, b = int(state["r"]), int(state["g"]), int(state["b"])
            fmt = format_color(r, g, b)
            for k in ("hex", "rgb", "hsl"):
                fmt_entries[k].set_text(fmt[k])
            for c, val in (("r", r), ("g", g), ("b", b)):
                sliders[c].set_value(val)
            swatch.queue_draw()
            if save:
                rebuild_recent(record_color(fmt["hex"]))
        finally:
            state["updating"] = False

    def rebuild_recent(items: list[str]) -> None:
        for child in recent_box.get_children():
            recent_box.remove(child)
        for hx in items[:16]:
            btn = Gtk.Button(label=hx)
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
