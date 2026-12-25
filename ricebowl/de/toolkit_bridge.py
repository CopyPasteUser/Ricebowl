"""Qt5/Qt6 (qt5ct/qt6ct) and GTK4/Libadwaita theme bridge driven by ``active-theme.toml``.

Writes strictly owner-private generated files under ``$XDG_CONFIG_HOME/ricebowl/``:
- ``qt/ricebowl-active.conf`` (20-role Qt ``[ColorScheme]`` INI for qt5ct/qt6ct)
- ``gtk4/active-theme.css`` (Libadwaita/GTK4 ``@define-color`` overrides)

Never overwrites global ``~/.config/qt5ct/qt5ct.conf`` or ``~/.config/gtk-4.0/gtk.css``.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _config_root(env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    raw = source.get("XDG_CONFIG_HOME") or ""
    if raw and os.path.isabs(raw):
        return Path(raw) / "ricebowl"
    home = source.get("HOME") or str(Path.home())
    return Path(home) / ".config" / "ricebowl"


def _hex(value: Any, fallback: str) -> str:
    if isinstance(value, str) and _HEX_RE.match(value.strip()):
        return value.strip().lower()
    return fallback


def _argb(hex_color: str, alpha: str = "ff") -> str:
    c = _hex(hex_color, "#202020").lstrip("#")
    return f"#{alpha}{c}"


def _blend_hex(a: str, b: str, t: float) -> str:
    ca = _hex(a, "#202020").lstrip("#")
    cb = _hex(b, "#ffffff").lstrip("#")
    ra, ga, ba = int(ca[0:2], 16), int(ca[2:4], 16), int(ca[4:6], 16)
    rb, gb, bb = int(cb[0:2], 16), int(cb[2:4], 16), int(cb[4:6], 16)
    r = max(0, min(255, round(ra + (rb - ra) * t)))
    g = max(0, min(255, round(ga + (gb - ga) * t)))
    bl = max(0, min(255, round(ba + (bb - ba) * t)))
    return f"#{r:02x}{g:02x}{bl:02x}"


def _qt_roles(
    *,
    window: str,
    window_text: str,
    base: str,
    alt_base: str,
    text: str,
    button: str,
    button_text: str,
    highlight: str,
    highlighted_text: str,
    border: str,
    bright_text: str,
    subtle: str,
    link: str,
) -> list[str]:
    """Return the 20 standard QPalette color roles in qt5ct/qt6ct order."""
    light = _blend_hex(button, "#ffffff", 0.25)
    midlight = _blend_hex(button, "#ffffff", 0.12)
    dark = _blend_hex(button, "#000000", 0.25)
    mid = _blend_hex(button, "#000000", 0.12)
    shadow = _blend_hex(window, "#000000", 0.45)
    visited = _blend_hex(link, subtle, 0.35)
    return [
        _argb(window_text),       # 0  WindowText
        _argb(button),            # 1  Button
        _argb(light),             # 2  Light
        _argb(midlight),          # 3  Midlight
        _argb(dark),              # 4  Dark
        _argb(mid),               # 5  Mid
        _argb(text),              # 6  Text
        _argb(bright_text),       # 7  BrightText
        _argb(button_text),       # 8  ButtonText
        _argb(base),              # 9  Base
        _argb(window),            # 10 Window
        _argb(shadow),            # 11 Shadow
        _argb(highlight),         # 12 Highlight
        _argb(highlighted_text),  # 13 HighlightedText
        _argb(link),              # 14 Link
        _argb(visited),           # 15 LinkVisited
        _argb(alt_base),          # 16 AlternateBase
        _argb(border),            # 17 NoRole
        _argb(alt_base),          # 18 ToolTipBase
        _argb(text),              # 19 ToolTipText
    ]


def render_qt_palette(theme: Mapping[str, Any]) -> str:
    """Render a 20-role qt5ct/qt6ct ``[ColorScheme]`` INI palette."""
    pal = theme["palette"]
    surface = _hex(pal.get("surface"), "#202020")
    surface_alt = _hex(pal.get("surface_alt"), "#2b2b2b")
    canvas = _hex(pal.get("canvas"), "#191919")
    text = _hex(pal.get("text"), "#f3f7fa")
    subtle = _hex(pal.get("subtle"), "#a0a8b0")
    accent = _hex(pal.get("accent"), "#0078d7")
    accent_text = _hex(pal.get("accent_text"), "#ffffff")
    border = _hex(pal.get("border"), "#3d3d3d")
    bright = "#ffffff" if theme.get("color_mode", "dark") == "dark" else "#000000"

    active = _qt_roles(
        window=surface,
        window_text=text,
        base=canvas,
        alt_base=surface_alt,
        text=text,
        button=surface_alt,
        button_text=text,
        highlight=accent,
        highlighted_text=accent_text,
        border=border,
        bright_text=bright,
        subtle=subtle,
        link=accent,
    )
    disabled = _qt_roles(
        window=surface,
        window_text=subtle,
        base=surface,
        alt_base=surface_alt,
        text=subtle,
        button=surface,
        button_text=subtle,
        highlight=border,
        highlighted_text=subtle,
        border=border,
        bright_text=subtle,
        subtle=subtle,
        link=subtle,
    )
    inactive = _qt_roles(
        window=surface,
        window_text=text,
        base=canvas,
        alt_base=surface_alt,
        text=text,
        button=surface_alt,
        button_text=text,
        highlight=_blend_hex(surface_alt, accent, 0.45),
        highlighted_text=text,
        border=border,
        bright_text=bright,
        subtle=subtle,
        link=accent,
    )
    return "\n".join([
        "# RiceBowl generated Qt5/Qt6 color scheme (qt5ct / qt6ct)",
        "[ColorScheme]",
        f"active_colors={', '.join(active)}",
        f"disabled_colors={', '.join(disabled)}",
        f"inactive_colors={', '.join(inactive)}",
        "",
    ])


def render_gtk4_css(theme: Mapping[str, Any]) -> str:
    """Render clean Libadwaita/GTK4 ``@define-color`` CSS from ``active-theme``."""
    pal = theme["palette"]
    base = str(theme.get("base_theme", "windows10"))
    surface = _hex(pal.get("surface"), "#202020")
    surface_alt = _hex(pal.get("surface_alt"), "#2b2b2b")
    canvas = _hex(pal.get("canvas"), "#191919")
    text = _hex(pal.get("text"), "#f3f7fa")
    accent = _hex(pal.get("accent"), "#0078d7")
    accent_text = _hex(pal.get("accent_text"), "#ffffff")
    border = _hex(pal.get("border"), "#3d3d3d")
    error = _hex(pal.get("error"), "#d70015")
    radius = max(0, min(16, int(pal.get("corner_radius", 6))))
    bw = max(0, min(4, int(pal.get("border_width", 1))))

    extra = ""
    if base in ("phantom", "windows10"):
        extra = f"""
window, dialog, popover > contents, button, entry, headerbar, .card {{
  border-radius: {radius}px;
}}
"""
    if base == "phantom":
        extra += f"""
button, entry, popover > contents, .card {{
  border: {bw}px solid {border};
}}
headerbar {{
  border-bottom: 2px solid {accent};
}}
"""
    elif base == "macos":
        extra += f"""
popover > contents, .card {{
  border-radius: 10px;
}}
button, entry {{
  border-radius: 6px;
}}
entry:focus, button:focus {{
  outline: 2px solid {accent};
  outline-offset: 1px;
}}
"""
    elif base == "xp-luna":
        extra += """
@define-color headerbar_bg_color #245edb;
@define-color headerbar_fg_color #ffffff;
@define-color headerbar_backdrop_color #7a96df;
button {
  border: 1px solid #003c74;
  border-radius: 3px;
  background-image: linear-gradient(to bottom, #ffffff, #ecebe5 65%, #d6d0c5);
}
button:hover {
  box-shadow: inset 0 2px #fdd889, inset 0 -2px #f8b330;
}
entry {
  border: 1px solid #7f9db9;
  border-radius: 1px;
}
progressbar progress {
  background-image: repeating-linear-gradient(to right, #39c839 0px, #39c839 8px, #ffffff 8px, #ffffff 10px);
}
notebook tab:checked {
  box-shadow: inset 0 3px #e68b2c;
}
"""

    return f"""/* RiceBowl generated GTK4 / Libadwaita palette */
@define-color window_bg_color {surface};
@define-color window_fg_color {text};
@define-color view_bg_color {canvas};
@define-color view_fg_color {text};
@define-color headerbar_bg_color {surface_alt};
@define-color headerbar_fg_color {text};
@define-color headerbar_border_color {border};
@define-color headerbar_backdrop_color {surface};
@define-color card_bg_color {surface_alt};
@define-color card_fg_color {text};
@define-color dialog_bg_color {surface};
@define-color dialog_fg_color {text};
@define-color popover_bg_color {surface_alt};
@define-color popover_fg_color {text};
@define-color accent_bg_color {accent};
@define-color accent_fg_color {accent_text};
@define-color accent_color {accent};
@define-color destructive_bg_color {error};
@define-color destructive_fg_color #ffffff;
@define-color borders {border};
{extra}"""


def _atomic_write_private(path: Path, text: str) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing to overwrite symlink: {path}")
    for parent in (path.parent.parent, path.parent):
        if not parent.exists() and not parent.is_symlink():
            parent.mkdir(mode=0o700)
            os.chmod(parent, 0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)


def qt_palette_path(env: Mapping[str, str] | None = None) -> Path:
    return _config_root(env) / "qt" / "ricebowl-active.conf"


def gtk4_css_path(env: Mapping[str, str] | None = None) -> Path:
    return _config_root(env) / "gtk4" / "active-theme.css"


def sync(theme: Mapping[str, Any], env: Mapping[str, str] | None = None) -> dict[str, Path]:
    """Atomically write owner-private Qt and GTK4 theme artifacts."""
    qt_path = qt_palette_path(env)
    gtk4_path = gtk4_css_path(env)
    _atomic_write_private(qt_path, render_qt_palette(theme))
    _atomic_write_private(gtk4_path, render_gtk4_css(theme))
    return {"qt": qt_path, "gtk4": gtk4_path}


def sync_best_effort(theme: Mapping[str, Any], env: Mapping[str, str] | None = None) -> bool:
    """Sync Qt/GTK4 artifacts without crashing callers on I/O or config errors."""
    try:
        sync(theme, env)
        return True
    except Exception:  # noqa: BLE001 - best-effort sync must never break desktop theme sync
        return False
