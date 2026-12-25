"""Shared GTK3 CSS bridge driven by ``active-theme.toml`` v1.

On-demand RiceBowl tools (Annotator, Clock, Color Picker, Font Viewer) call
``apply_active_theme`` so they automatically follow Luna, Cobalt, Meridian,
Phantom, or any custom mockup-derived rice without duplicating themes.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import active_theme


def build_css(theme: Mapping[str, Any]) -> bytes:
    """Generate clean, minimal GTK3 CSS from a validated ``active-theme`` dict."""
    pal = theme["palette"]
    base = theme.get("base_theme", "windows10")
    surface = pal["surface"]
    surface_alt = pal["surface_alt"]
    canvas = pal["canvas"]
    text = pal["text"]
    subtle = pal["subtle"]
    accent = pal["accent"]
    accent_text = pal["accent_text"]
    border = pal["border"]
    radius = int(pal["corner_radius"])
    bw = int(pal["border_width"])

    css = f"""
window, dialog {{
    background-color: {surface};
    color: {text};
}}
.rice-toolbar {{
    background-color: {surface_alt};
    border-bottom: {bw}px solid {border};
    padding: 6px;
}}
.rice-card {{
    background-color: {surface_alt};
    border: {bw}px solid {border};
    border-radius: {radius}px;
    padding: 10px;
}}
.rice-subtle {{
    color: {subtle};
}}
button {{
    background-image: none;
    background-color: {surface_alt};
    color: {text};
    border: {bw}px solid {border};
    border-radius: {radius}px;
    padding: 4px 10px;
}}
button:hover {{
    border-color: {accent};
}}
button.suggested-action {{
    background-image: none;
    background-color: {accent};
    color: {accent_text};
    border: {bw}px solid {accent};
}}
entry, textview, textview text {{
    background-color: {canvas};
    color: {text};
    border: {bw}px solid {border};
    border-radius: {radius}px;
}}
notebook header {{
    background-color: {surface_alt};
    border-bottom: {bw}px solid {border};
}}
notebook tab {{
    color: {subtle};
    padding: 6px 12px;
    border-radius: {radius}px {radius}px 0 0;
}}
notebook tab:checked {{
    background-color: {surface};
    color: {text};
    border-bottom: 2px solid {accent};
}}
list, treeview {{
    background-color: {canvas};
    color: {text};
}}
row:selected, treeview:selected {{
    background-color: {accent};
    color: {accent_text};
}}
calendar {{
    background-color: {canvas};
    color: {text};
    border: {bw}px solid {border};
    border-radius: {radius}px;
}}
calendar:selected {{
    background-color: {accent};
    color: {accent_text};
}}
"""
    if base == "phantom":
        css += f"""
button.suggested-action {{
    border-color: {border};
}}
notebook tab:checked {{
    background-color: {accent};
    color: {accent_text};
}}
"""
    return css.strip().encode("utf-8")


def apply_active_theme(window: Any, *, Gtk: Any, Gdk: Any,
                       env: Mapping[str, str] | None = None) -> bool:
    """Apply ``active-theme.toml`` to ``window``'s screen; False when unavailable."""
    theme = active_theme.load(env)
    if theme is None:
        return False
    try:
        screen = window.get_screen() if hasattr(window, "get_screen") else Gdk.Screen.get_default()
        if screen is None:
            return False
        provider = Gtk.CssProvider()
        provider.load_from_data(build_css(theme))
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        return True
    except Exception:  # noqa: BLE001 - theming must never block opening a tool
        return False
