"""Corner preview of a fresh screenshot (Shift+Super+5 style thumbnail, bottom right).

After a capture the picture is already saved, so the preview only offers to open it: a click opens
the file in the default viewer, a right click or the timeout closes it, and while the pointer rests
on it the timer waits. It is a small layer-shell window of its own process that lives for a few
seconds and leaves nothing behind. Without GTK, gtk-layer-shell or a display the caller keeps
the plain notification instead.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

MAX_WIDTH, MAX_HEIGHT = 260, 170
MARGIN = 24
SECONDS = 6
MAX_BYTES = 64 * 1024 * 1024


def fit_size(width: int, height: int, max_width: int = MAX_WIDTH,
             max_height: int = MAX_HEIGHT) -> tuple[int, int]:
    """Largest size that keeps the aspect ratio inside the box; never enlarges."""
    if width < 1 or height < 1:
        raise ValueError("Image size must be positive")
    scale = min(max_width / width, max_height / height, 1.0)
    return max(1, round(width * scale)), max(1, round(height * scale))


def open_argv(path: Path) -> list[str] | None:
    """Command that opens ``path`` in the default viewer, or None when no opener exists."""
    for tool, extra in (("xdg-open", []), ("gio", ["open"])):
        found = shutil.which(tool)
        if found:
            return [found, *extra, str(path)]
    return None


def available() -> bool:
    """True when a layer-shell preview can be drawn in this session."""
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gdk, GtkLayerShell
    except (ImportError, ValueError):
        return False
    return bool(GtkLayerShell.is_supported() and Gdk.Display.get_default() is not None)


def _preview_argv(path: Path) -> list[str]:
    wrapper = Path("/usr/bin/ricebowl-wayland-app")
    if wrapper.is_file():
        return [str(wrapper), "de", "screenshot-preview", "--share-path", str(path)]
    return [sys.executable, "-m", "ricebowl", "de", "screenshot-preview", "--share-path", str(path)]


def _annotate_argv(path: Path) -> list[str]:
    wrapper = Path("/usr/bin/ricebowl-wayland-app")
    if wrapper.is_file():
        return [str(wrapper), "de", "screenshot-annotate", "--share-path", str(path)]
    return [sys.executable, "-m", "ricebowl", "de", "screenshot-annotate", "--share-path", str(path)]


def spawn(path: Path, *, popen=subprocess.Popen) -> bool:
    """Start the preview as a detached process; False when it cannot be started."""
    if not path.is_absolute() or not path.is_file():
        return False
    try:
        popen(_preview_argv(path),
              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        return False
    return True


_CSS = b"""
window.shot-preview { background: transparent; }
.shot-card { background: rgba(246,247,250,0.96); border: 1px solid rgba(0,0,0,0.18);
  border-radius: 12px; padding: 6px; }
.shot-card image { border-radius: 8px; }
.shot-hint { font-size: 11px; color: #5b6270; padding: 4px 2px 0 2px; }
"""


def show(path: Path, seconds: int = SECONDS) -> int:
    """Run the preview until it is clicked, dismissed or timed out. Exit 0, 2 when it cannot show."""
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return 2
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Gtk", "3.0")
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, GtkLayerShell
    except (ImportError, ValueError, OSError):
        return 2
    if not GtkLayerShell.is_supported() or Gdk.Display.get_default() is None:
        return 2
    try:
        _, width, height = GdkPixbuf.Pixbuf.get_file_info(str(path))
        if not width or not height:
            return 2
        fit_w, fit_h = fit_size(width, height)
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), fit_w, fit_h, True)
    except (GLib.Error, ValueError):
        return 2

    base = "macos"
    try:
        from . import gtk_theme_bridge
        theme = gtk_theme_bridge.resolve_theme()
        base = str(theme.get("base_theme", "macos"))
        pal = theme["palette"]
        radius = int(pal.get("corner_radius", 10))
        bw = int(pal.get("border_width", 1))
        card_radius = 14 if base == "macos" else radius
        extra = ""
        if base == "xp-luna":
            extra = (
                ".shot-hdr { background-image: linear-gradient(to bottom, #2f7df0, #1956c8 56%, #1143aa); "
                "color: #ffffff; padding: 4px 8px; border-radius: 3px 3px 0 0; font-weight: 700; font-size: 11px; }\n"
                ".shot-card button { background-image: linear-gradient(to bottom, #4b94f7, #1c5bc4); "
                "color: #ffffff; border: 1px solid #0e3d8c; }\n"
                ".shot-card .shot-hdr button.shot-ghost { background-image: linear-gradient(to bottom, #ef8666, #c43717); "
                "color: #ffffff; border: 1px solid #ffffff; border-radius: 2px; padding: 1px 6px; }\n"
            )
        elif base == "phantom":
            extra = (
                ".shot-hdr { background-color: #d90416; color: #ffffff; padding: 4px 8px; "
                "font-family: 'Anton', sans-serif; letter-spacing: 0.6px; font-size: 12px; }\n"
                ".shot-card { box-shadow: 4px 4px 0px #d90416; border: 2px solid #ffffff; }\n"
                ".shot-card button { border: 2px solid #ffffff; border-radius: 0px; font-weight: 700; }\n"
            )
        elif base == "windows10":
            extra = (
                f".shot-card {{ border-left: 3px solid {pal['accent']}; border-radius: 0px; }}\n"
                ".shot-hdr { font-weight: 700; font-size: 11px; padding: 0 2px 2px 2px; }\n"
            )
        else:
            extra = ".shot-hdr { font-weight: 700; font-size: 11px; padding: 0 2px 2px 2px; }\n"
        css = (
            f"window.shot-preview {{ background: transparent; }}\n"
            f".shot-card {{ background-color: {pal['surface_alt']}; color: {pal['text']}; "
            f"border: {bw}px solid {pal['border']}; border-radius: {card_radius}px; padding: 8px; }}\n"
            f".shot-card image {{ border-radius: {max(0, card_radius - 4)}px; }}\n"
            f".shot-card button {{ background-color: {pal['accent']}; color: {pal['accent_text']}; "
            f"border-radius: {max(0, radius - 2)}px; border: {bw}px solid {pal['accent']}; padding: 4px 10px; }}\n"
            f".shot-card button.shot-ghost {{ background-color: transparent; background-image: none; "
            f"color: {pal['text']}; border-color: {pal['border']}; }}\n"
            f".shot-hint {{ font-size: 11px; color: {pal['subtle']}; padding: 4px 2px 0 2px; }}\n"
            f"{extra}"
        ).encode("utf-8")
    except Exception:  # noqa: BLE001
        css = _CSS

    provider = Gtk.CssProvider()
    provider.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, title="RiceBowl screenshot")
    window.set_app_paintable(True)
    visual = window.get_screen().get_rgba_visual()
    if visual is not None:
        window.set_visual(visual)
    window.get_style_context().add_class("shot-preview")
    GtkLayerShell.init_for_window(window)
    GtkLayerShell.set_layer(window, GtkLayerShell.Layer.OVERLAY)
    GtkLayerShell.set_namespace(window, "ricebowl-shot-preview")
    GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)
    for edge in (GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.RIGHT):
        GtkLayerShell.set_anchor(window, edge, True)
        GtkLayerShell.set_margin(window, edge, MARGIN)

    from . import ui_catalog
    _ = ui_catalog.translate

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.get_style_context().add_class("shot-card")

    hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    hdr.get_style_context().add_class("shot-hdr")
    hdr_title = "CAPTURED" if base == "phantom" else _("Screenshot saved")
    hdr.pack_start(Gtk.Label(xalign=0, label=hdr_title), True, True, 0)
    dismiss_btn = Gtk.Button(label="×")
    dismiss_btn.get_style_context().add_class("shot-ghost")
    dismiss_btn.set_relief(Gtk.ReliefStyle.NONE)
    dismiss_btn.connect("clicked", lambda _b: Gtk.main_quit())
    hdr.pack_end(dismiss_btn, False, False, 0)
    box.pack_start(hdr, False, False, 0)

    box.pack_start(Gtk.Image.new_from_pixbuf(pixbuf), False, False, 0)

    actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    annotate_btn = Gtk.Button(label=_("Annotate"))
    annotate_btn.get_accessible().set_name(_("Annotate"))
    annotate_btn.connect("clicked", lambda _b: (
        subprocess.Popen(_annotate_argv(path), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True),
        Gtk.main_quit(),
    ))
    actions.pack_start(annotate_btn, True, True, 0)

    def _copy_shot(_b) -> None:
        tool = shutil.which("wl-copy")
        if tool:
            try:
                with path.open("rb") as fh:
                    subprocess.run([tool, "--type", "image/png"], stdin=fh, check=False, timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass
        Gtk.main_quit()

    copy_btn = Gtk.Button(label=_("Copy"))
    copy_btn.get_style_context().add_class("shot-ghost")
    copy_btn.connect("clicked", _copy_shot)
    actions.pack_start(copy_btn, False, False, 0)
    box.pack_start(actions, False, False, 0)
    event_box = Gtk.EventBox()
    event_box.add(box)
    event_box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK
                         | Gdk.EventMask.LEAVE_NOTIFY_MASK)
    window.add(event_box)

    state = {"left": float(seconds), "hover": False, "code": 0}

    def finish(open_it: bool) -> None:
        if open_it:
            argv = open_argv(path)
            if argv is not None:
                try:
                    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                except OSError:
                    state["code"] = 2
        Gtk.main_quit()

    def on_press(_widget, event):
        finish(open_it=event.button == 1)
        return True

    def on_enter(_widget, _event):
        state["hover"] = True
        return False

    def on_leave(_widget, _event):
        state["hover"] = False
        return False

    def tick():
        if not state["hover"]:
            state["left"] -= 0.25
        if state["left"] <= 0:
            finish(open_it=False)
            return False
        return True

    event_box.connect("button-press-event", on_press)
    event_box.connect("enter-notify-event", on_enter)
    event_box.connect("leave-notify-event", on_leave)
    GLib.timeout_add(250, tick)
    window.show_all()
    Gtk.main()
    return state["code"]
