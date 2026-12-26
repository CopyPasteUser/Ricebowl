"""Shared GTK3 CSS & chrome bridge driven by ``active-theme.toml`` v1.

On-demand RiceBowl tools (Clock, Color Picker, Font Viewer, Welcome, Annotator,
Screenshot Panel, RiceClip, Emoji Picker, Desktop Icon Dialog) call
``setup_window`` and ``make_header`` so they adopt the exact identity of
Meridian, Cobalt, Luna, Phantom, or any custom mockup-derived rice.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import active_theme, recipes


def _hex_to_rgba(hex_color: str, alpha: float) -> str:
    raw = (hex_color or "").strip().lstrip("#")
    if len(raw) != 6:
        return f"rgba(128, 128, 128, {alpha:.2f})"
    try:
        r, g, b = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    except ValueError:
        return f"rgba(128, 128, 128, {alpha:.2f})"
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def resolve_theme(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Return active ``active-theme.toml`` data or synthesize from the selected recipe."""
    loaded = active_theme.load(env)
    if loaded is not None:
        return loaded
    try:
        recipe_id = recipes.current_selection()[0]
    except Exception:  # noqa: BLE001 - safe fallback
        recipe_id = "meridian"
    try:
        recipe = recipes.load(recipe_id)
    except Exception:  # noqa: BLE001 - safe fallback
        recipe = recipes.load("meridian")
    return active_theme.build_dict(recipe, env=env)


def build_css(theme: Mapping[str, Any]) -> bytes:
    """Generate rich, 100% valid GTK3 CSS from a validated ``active-theme`` dict."""
    pal = theme["palette"]
    base = str(theme.get("base_theme", "windows10"))
    mode = str(theme.get("color_mode", "dark"))
    is_dark = mode == "dark"

    surface = pal["surface"]
    surface_alt = pal["surface_alt"]
    canvas = pal["canvas"]
    text = pal["text"]
    subtle = pal["subtle"]
    accent = pal["accent"]
    accent_text = pal["accent_text"]
    border = pal["border"]
    error = pal.get("error", "#d90416")
    radius = int(pal["corner_radius"])
    bw = int(pal["border_width"])

    accent_soft = _hex_to_rgba(accent, 0.16 if not is_dark else 0.24)
    accent_mid = _hex_to_rgba(accent, 0.28 if not is_dark else 0.36)
    card_radius = 10 if base == "macos" else radius
    pill_radius = 999 if base == "macos" else (0 if base in ("windows10", "phantom") else 4)
    btn_radius = 7 if base == "macos" else radius
    shadow_soft = "0 1px 3px rgba(0, 0, 0, 0.08)" if (base == "macos" and not is_dark) else "none"

    css = f"""
window, dialog {{
    background-color: {surface};
    color: {text};
}}
.rice-header {{
    background-color: {surface_alt};
    border-bottom: {bw}px solid {border};
    padding: 10px 14px;
}}
.rice-title {{
    color: {text};
    font-weight: 700;
    font-size: 15px;
}}
.rice-section-title {{
    color: {subtle};
    font-weight: 700;
    font-size: 11px;
    letter-spacing: 0.4px;
}}
.rice-subtle {{
    color: {subtle};
    font-size: 12px;
}}
.rice-mono {{
    font-family: monospace;
}}
.rice-hero-num {{
    font-family: monospace;
    font-weight: 700;
    font-size: 30px;
    color: {text};
}}
.rice-pill {{
    background-color: {accent_soft};
    color: {accent};
    border: 1px solid {accent_mid};
    border-radius: {pill_radius}px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 700;
}}
.rice-toolbar {{
    background-color: {surface_alt};
    border-bottom: {bw}px solid {border};
    padding: 6px 10px;
}}
.rice-statusbar {{
    background-color: {surface_alt};
    border-top: {bw}px solid {border};
    padding: 5px 12px;
    color: {subtle};
    font-size: 11px;
}}
.rice-sidebar {{
    background-color: {surface_alt};
    border-right: {bw}px solid {border};
    padding: 8px;
}}
.rice-card {{
    background-color: {surface_alt};
    border: {bw}px solid {border};
    border-radius: {card_radius}px;
    padding: 12px;
    box-shadow: {shadow_soft};
}}
.rice-card-inset {{
    background-color: {canvas};
    border: {bw}px solid {border};
    border-radius: {card_radius}px;
}}
.rice-row-card {{
    background-color: {canvas};
    border: {bw}px solid {border};
    border-radius: {btn_radius}px;
    padding: 8px 12px;
}}
.rice-seg-box {{
    background-color: {canvas};
    border: {bw}px solid {border};
    border-radius: {btn_radius}px;
    padding: 2px;
}}
button {{
    background-image: none;
    background-color: {surface_alt};
    color: {text};
    border: {bw}px solid {border};
    border-radius: {btn_radius}px;
    padding: 5px 12px;
    font-weight: 600;
}}
button:hover {{
    border-color: {accent};
    background-color: {accent_soft};
}}
button:active {{
    background-color: {accent_mid};
}}
button:disabled {{
    opacity: 0.68;
}}
button.suggested-action {{
    background-image: none;
    background-color: {accent};
    color: {accent_text};
    border: {bw}px solid {accent};
}}
button.suggested-action:hover {{
    background-color: {accent};
    opacity: 0.92;
}}
button.suggested-action:disabled {{
    background-color: {_hex_to_rgba(accent, 0.45)};
    color: {"#e8e8ee" if is_dark else "#222226"};
    border-color: {_hex_to_rgba(accent, 0.6)};
    opacity: 1.0;
}}
button.destructive-action, button.rice-destructive {{
    background-image: none;
    background-color: {"#3a0b10" if is_dark else "#fce8ea"};
    color: {"#ff7b87" if is_dark else "#b00020"};
    border: {bw}px solid {"#ff1f33" if is_dark else error};
}}
button.destructive-action:hover, button.rice-destructive:hover {{
    background-color: {error};
    color: #ffffff;
}}
button.destructive-action:disabled, button.rice-destructive:disabled {{
    background-color: {"#2a0f13" if is_dark else "#f5e3e5"};
    color: {"#f2a0a8" if is_dark else "#8c303a"};
    border-color: {"#99303b" if is_dark else "#d6949b"};
    opacity: 1.0;
}}
button.rice-tool-btn {{
    padding: 5px 10px;
    background-color: transparent;
    border-color: transparent;
}}
button.rice-tool-btn:hover {{
    background-color: {accent_soft};
    border-color: {accent_mid};
}}
button.rice-tool-btn:checked, button.rice-tool-active {{
    background-color: {accent};
    color: {accent_text};
    border: {bw}px solid {accent};
}}
button.rice-swatch-btn {{
    padding: 2px;
    border: 2px solid {border};
    border-radius: {btn_radius}px;
    background-color: {canvas};
}}
button.rice-swatch-btn:hover {{
    border-color: {accent};
}}
button.rice-swatch-active {{
    border: 2px solid {accent};
    background-color: {accent_soft};
}}
button.rice-choice-card {{
    background-color: {canvas};
    border: {bw}px solid {border};
    border-radius: {card_radius}px;
    padding: 10px;
}}
button.rice-choice-card:hover {{
    border-color: {accent};
}}
button.rice-choice-card-active {{
    background-color: {accent_soft};
    border: 2px solid {accent};
    border-radius: {card_radius}px;
    padding: 9px;
}}
button.rice-mode-tile {{
    background-image: none;
    background-color: {canvas};
    color: {text};
    border: {bw}px solid {border};
    border-radius: {btn_radius}px;
    padding: 10px 12px;
}}
button.rice-mode-tile:hover {{
    background-color: {accent_soft};
    border-color: {accent};
}}
button.rice-mode-tile:checked {{
    background-color: {accent_soft};
    border: 2px solid {accent};
    color: {text};
}}
.rice-studio-canvas {{
    background-color: {"#14151a" if is_dark else "#e6e8ee"};
    border-top: {bw}px solid {border};
}}
.rice-xp-group {{
    background-color: {surface_alt};
    border: 1px solid #d0d0bf;
    border-radius: 4px;
    padding: 10px;
}}
button.rice-phantom-cta {{
    background-image: none;
    background-color: {accent};
    color: #ffffff;
    border: 2px solid {border};
    border-radius: 0px;
    font-family: "Anton", sans-serif;
    letter-spacing: 0.8px;
    font-size: 14px;
    padding: 8px 18px;
}}
button.rice-phantom-cta:hover {{
    background-color: #ff1f33;
    border-color: #ffffff;
}}
entry, searchentry, spinbutton {{
    background-color: {canvas};
    color: {text};
    border: {bw}px solid {border};
    border-radius: {btn_radius}px;
    padding: 4px 8px;
}}
entry:focus, searchentry:focus, spinbutton:focus {{
    border-color: {accent};
}}
textview, textview text {{
    background-color: {canvas};
    color: {text};
}}
switch {{
    background-color: {border};
    border-radius: 999px;
    border: 1px solid {border};
}}
switch:checked {{
    background-color: {accent};
    border-color: {accent};
}}
switch slider {{
    background-color: #ffffff;
    border-radius: 999px;
}}
scale trough {{
    background-color: {border};
    border-radius: {pill_radius}px;
    min-height: 4px;
}}
scale highlight {{
    background-color: {accent};
    border-radius: {pill_radius}px;
}}
scale slider {{
    background-color: {canvas};
    border: 2px solid {accent};
    border-radius: 999px;
    min-width: 14px;
    min-height: 14px;
}}
progressbar trough {{
    background-color: {border};
    border-radius: {pill_radius}px;
    min-height: 8px;
}}
progressbar progress {{
    background-color: {accent};
    border-radius: {pill_radius}px;
    min-height: 8px;
}}
notebook header {{
    background-color: {surface_alt};
    border-bottom: {bw}px solid {border};
}}
notebook tab {{
    color: {subtle};
    padding: 7px 14px;
    font-weight: 600;
    border-radius: {btn_radius}px {btn_radius}px 0 0;
}}
notebook tab:hover {{
    color: {text};
    background-color: {accent_soft};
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
row:hover {{
    background-color: {accent_soft};
}}
row:selected, treeview:selected {{
    background-color: {accent};
    color: {accent_text};
}}
treeview header button {{
    background-color: {surface_alt};
    color: {subtle};
    border-radius: 0px;
    border-width: 0 0 {bw}px 0;
    border-color: {border};
    font-size: 11px;
    font-weight: 700;
}}
calendar {{
    background-color: {canvas};
    color: {text};
    border: {bw}px solid {border};
    border-radius: {card_radius}px;
    padding: 4px;
}}
calendar:selected {{
    background-color: {accent};
    color: {accent_text};
    border-radius: {btn_radius}px;
}}
calendar.header {{
    color: {text};
    font-weight: 700;
}}
paned > separator {{
    background-color: {border};
    min-width: 1px;
    min-height: 1px;
}}
scrollbar slider {{
    background-color: {_hex_to_rgba(subtle, 0.42)};
    border-radius: {pill_radius}px;
    min-width: 6px;
    min-height: 6px;
}}
scrollbar slider:hover {{
    background-color: {accent};
}}
"""
    if base == "macos":
        track_off = "#555860" if is_dark else "#d1d1d6"
        btn_bg = "#36383e" if is_dark else "#ffffff"
        btn_edge = "#52545c" if is_dark else "#c7c7cc"
        btn_hover = "#42454c" if is_dark else "#f2f2f7"
        tab_bg = "#2b2d33" if is_dark else "#e5e5ea"
        sb_col = "rgba(255,255,255,0.28)" if is_dark else "rgba(0,0,0,0.24)"
        sb_hover = "rgba(255,255,255,0.44)" if is_dark else "rgba(0,0,0,0.40)"
        focus_ring = _hex_to_rgba(accent, 0.35)
        css += f"""
.rice-header {{
    padding: 12px 16px;
}}
.rice-card {{
    background-color: {canvas};
    border-radius: 10px;
}}
switch {{
    min-width: 38px;
    min-height: 22px;
    border-radius: 999px;
    background-color: {track_off};
    border: none;
    color: transparent;
    font-size: 1px;
}}
switch:checked {{
    background-color: {accent};
}}
switch slider {{
    min-width: 18px;
    min-height: 18px;
    margin: 2px;
    border-radius: 999px;
    background-color: #ffffff;
    border: 1px solid rgba(0, 0, 0, 0.08);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.22);
}}
button {{
    background-color: {btn_bg};
    border: 1px solid {btn_edge};
    border-radius: 6px;
    padding: 4px 12px;
}}
button:hover {{
    background-color: {btn_hover};
}}
button:focus,
entry:focus {{
    box-shadow: 0 0 0 3px {focus_ring};
    border-color: {accent};
}}
scale slider {{
    min-width: 18px;
    min-height: 18px;
    border-radius: 999px;
    background-color: #ffffff;
    border: 1px solid {btn_edge};
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.18);
}}
notebook header tabs {{
    background-color: {tab_bg};
    border-radius: 8px;
    padding: 2px;
}}
notebook tab {{
    border-radius: 6px;
    padding: 4px 12px;
    border: none;
}}
notebook tab:checked {{
    background-color: {btn_bg};
    color: {accent};
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14);
}}
scrollbar slider {{
    background-color: {sb_col};
    border-radius: 999px;
    min-width: 6px;
    min-height: 6px;
}}
scrollbar slider:hover {{
    background-color: {sb_hover};
}}
"""
    elif base == "windows10":
        sel_bg = "#333333" if is_dark else "#e6e6e6"
        track = "#666666" if is_dark else "#999999"
        btn_bg = "#333333" if is_dark else "#e1e1e1"
        btn_border = "#666666" if is_dark else "#adadad"
        input_border = "#666666" if is_dark else "#7a7a7a"
        sb_hover = "#6e6e6e" if is_dark else "#8c8c8c"
        css += f"""
button {{
    border-radius: 0px;
    background-image: none;
    background-color: {btn_bg};
    border: 2px solid transparent;
    box-shadow: none;
}}
button:hover {{
    background-color: {btn_bg};
    border-color: {btn_border};
}}
button:active, button:checked {{
    border-color: transparent;
}}
button.suggested-action {{
    background-color: {accent};
    border-color: {accent};
    color: {accent_text};
}}
entry, spinbutton {{
    border-radius: 0px;
    border: 2px solid {input_border};
    box-shadow: none;
}}
entry:focus, spinbutton:focus {{
    border-color: {accent};
}}
switch {{
    min-width: 44px;
    min-height: 20px;
    border-radius: 999px;
    background-image: none;
    background-color: transparent;
    border: 2px solid {track};
    color: transparent;
    font-size: 1px;
}}
switch slider {{
    min-width: 12px;
    min-height: 12px;
    margin: 2px 3px;
    border-radius: 999px;
    border: none;
    background-image: none;
    background-color: {text};
    box-shadow: none;
}}
switch:checked {{
    background-color: {accent};
    border-color: {accent};
}}
switch:checked slider {{
    background-color: {accent_text};
}}
scale trough {{
    border-radius: 0px;
    min-height: 2px;
    background-color: {track};
}}
scale highlight {{
    border-radius: 0px;
    min-height: 2px;
    background-color: {accent};
}}
scale slider {{
    min-width: 8px;
    min-height: 22px;
    border-radius: 2px;
    border: none;
    background-image: none;
    background-color: {accent};
    box-shadow: none;
}}
progressbar trough, progressbar progress {{
    min-height: 4px;
    border-radius: 0px;
}}
scrollbar slider {{
    border-radius: 0px;
    background-color: {track};
}}
scrollbar slider:hover {{
    background-color: {sb_hover};
}}
row:selected, list row:selected, .sidebar row:selected {{
    background-color: {sel_bg};
    color: {text};
    box-shadow: inset 4px 0 0 0 {accent};
}}
notebook tab:checked {{
    border-bottom: 3px solid {accent};
}}
button.rice-choice-card-active {{
    border-width: 2px;
    border-color: {accent};
}}
"""
    elif base == "xp-luna":
        if not is_dark:
            css += f"""
.rice-header {{
    background-image: linear-gradient(to bottom, #2f7df0, #1956c8 56%, #1143aa);
    border-bottom: 2px solid #0b2d7a;
}}
.rice-header .rice-title {{
    color: #ffffff;
    text-shadow: 1px 1px 1px #0a1883;
}}
.rice-header .rice-subtle {{
    color: #dceaff;
}}
.rice-header .rice-pill {{
    background-color: rgba(255, 255, 255, 0.22);
    color: #ffffff;
    border-color: rgba(255, 255, 255, 0.45);
}}
button {{
    background-image: linear-gradient(to bottom, #ffffff, #ecebe5 65%, #d6d0c5);
    border-color: #003c74;
    border-radius: 3px;
}}
button:hover {{
    background-image: linear-gradient(to bottom, #fffdf5, #f2efe4);
    border-color: #003c74;
    box-shadow: inset 0 2px #fdd889, inset 0 -2px #f8b330, inset 2px 0 #fdd889, inset -2px 0 #f8b330;
}}
button:active {{
    background-image: linear-gradient(to bottom, #d6d0c5, #e8e4da);
    border-color: #003c74;
    box-shadow: inset 1px 1px 2px rgba(0, 0, 0, 0.22);
}}
entry {{
    border: 1px solid #7f9db9;
    border-radius: 1px;
    background-color: #ffffff;
}}
progressbar trough {{
    background-color: #ffffff;
    border: 1px solid #686868;
    border-radius: 2px;
    min-height: 12px;
}}
progressbar progress {{
    background-image: repeating-linear-gradient(to right, #39c839 0px, #39c839 8px, #ffffff 8px, #ffffff 10px);
    border-radius: 0px;
}}
scale slider {{
    min-width: 11px;
    min-height: 19px;
    border-radius: 2px;
    border: 1px solid #003c74;
    background-image: linear-gradient(to bottom, #ffffff, #e2dfd6);
}}
scrollbar slider {{
    background-image: linear-gradient(to right, #d6e8ff, #b4d2f8);
    border: 1px solid #7a96df;
    border-radius: 2px;
    min-width: 12px;
    min-height: 12px;
}}
scrollbar slider:hover {{
    background-image: linear-gradient(to right, #e5f1ff, #c6dffa);
}}
button.suggested-action {{
    background-image: linear-gradient(to bottom, #4b94f7, #1c5bc4);
    border-color: #0e3d8c;
}}
button.rice-tool-btn {{
    background-image: none;
    background-color: transparent;
    border-color: transparent;
    color: {text};
}}
button.rice-tool-btn:hover {{
    background-image: linear-gradient(to bottom, #fff7df, #f5e2b3);
    border-color: #e68b2c;
    color: #1b2838;
}}
button.rice-tool-btn:checked, button.rice-tool-active {{
    background-image: linear-gradient(to bottom, #4b94f7, #1c5bc4);
    color: #ffffff;
    border-color: #0e3d8c;
}}
button.rice-mode-tile:checked, button.rice-luna-tile-active {{
    background-image: linear-gradient(to bottom, #fff5d6, #f5d88e);
    border: 2px solid #e68b2c;
    color: #1b2838;
}}
notebook tab:checked {{
    border-top: 3px solid #e68b2c;
    border-bottom: none;
    background-color: {canvas};
}}
"""
        else:
            css += f"""
.rice-header {{
    background-image: linear-gradient(to bottom, #2b4c80, #1a3057);
    border-bottom: 2px solid #4d6b99;
}}
notebook tab:checked {{
    border-top: 3px solid #e68b2c;
    border-bottom: none;
}}
"""
    elif base == "phantom":
        css += f"""
window, dialog {{
    border-radius: 0px;
}}
.rice-header {{
    background-color: #0a0a0c;
    border-bottom: 3px solid {accent};
    padding: 12px 16px;
}}
.rice-header .rice-title, .rice-title {{
    font-family: "Anton", sans-serif;
    letter-spacing: 0.8px;
    font-size: 17px;
    color: {"#ffffff" if is_dark else text};
}}
.rice-header .rice-subtle {{
    color: #d4d4dc;
}}
.rice-card {{
    border: 2px solid {border};
    border-radius: 0px;
    box-shadow: 3px 3px 0px {"#d90416" if is_dark else "#0a0a0c"};
}}
.rice-pill {{
    background-color: {accent};
    color: #ffffff;
    border: 2px solid {border};
    border-radius: 0px;
}}
button {{
    border: 2px solid {border};
    border-radius: 0px;
    font-weight: 700;
}}
button.suggested-action {{
    border: 2px solid {border};
    background-color: {accent};
    color: {accent_text};
}}
button.rice-tool-btn:checked, button.rice-tool-active {{
    border: 2px solid {border};
    background-color: {accent};
    color: {accent_text};
}}
button.rice-mode-tile {{
    background-color: #141418;
    border: 2px solid {border};
    border-radius: 0px;
    color: #ffffff;
}}
button.rice-mode-tile:checked {{
    background-color: {accent};
    border: 2px solid #ffffff;
    color: #ffffff;
}}
button.suggested-action:disabled {{
    background-color: #6b0912;
    color: #f3c8cc;
    border: 2px solid #c9c9d1;
    opacity: 1.0;
}}
button.destructive-action, button.rice-destructive {{
    background-color: #2f0a0f;
    color: #ff8591;
    border: 2px solid #ff1f33;
}}
button.destructive-action:disabled, button.rice-destructive:disabled {{
    background-color: #240c10;
    color: #f09aa3;
    border: 2px solid #c43b49;
    opacity: 1.0;
}}
notebook tab {{
    border-radius: 0px;
    font-weight: 700;
}}
notebook tab:checked {{
    background-color: {accent};
    color: {accent_text};
    border-bottom: 2px solid {border};
}}
"""
    return css.strip().encode("utf-8")


def _apply_window_classes(window: Any, base: str, mode: str) -> None:
    ctx = window.get_style_context()
    for name in (
        "rice-look-macos", "rice-look-windows10", "rice-look-xp-luna", "rice-look-phantom",
        "rice-mode-dark", "rice-mode-light",
    ):
        ctx.remove_class(name)
    ctx.add_class("rice-app")
    ctx.add_class(f"rice-look-{base}")
    ctx.add_class(f"rice-mode-{mode}")


def setup_window(
    window: Any,
    *,
    icon_name: str,
    app_id: str,
    Gtk: Any,
    Gdk: Any,
    GLib: Any | None = None,
    env: Mapping[str, str] | None = None,
    theme_override: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Configure window icon, prgname, CSS classes, and rice CSS (swappable for live preview)."""
    if GLib is not None and hasattr(GLib, "set_prgname"):
        try:
            GLib.set_prgname(app_id)
        except Exception:  # noqa: BLE001 - optional metadata
            pass
    if icon_name and hasattr(window, "set_icon_name"):
        try:
            window.set_icon_name(icon_name)
        except Exception:  # noqa: BLE001 - optional metadata
            pass
    theme = dict(theme_override) if theme_override is not None else resolve_theme(env)
    try:
        screen = window.get_screen() if hasattr(window, "get_screen") else Gdk.Screen.get_default()
        if screen is None:
            return theme
        old = getattr(window, "_rice_css_provider", None)
        if old is not None:
            Gtk.StyleContext.remove_provider_for_screen(screen, old)
        provider = Gtk.CssProvider()
        provider.load_from_data(build_css(theme))
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        window._rice_css_provider = provider
        _apply_window_classes(window, str(theme.get("base_theme", "windows10")), str(theme.get("color_mode", "dark")))
    except Exception:  # noqa: BLE001 - theming must never block opening a tool
        return theme
    try:
        from . import window_anim
        window_anim.attach(window, env=env)
    except Exception:  # noqa: BLE001 - animation must never block opening a tool
        pass
    return theme


def make_header(
    *,
    Gtk: Any,
    icon_name: str,
    title: str,
    subtitle: str = "",
    badge: str = "",
) -> tuple[Any, Any | None]:
    """Build a cohesive rice-styled header bar with themed icon, title, subtitle, and optional pill."""
    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    header.get_style_context().add_class("rice-header")

    if icon_name:
        try:
            img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.DND)
            img.set_pixel_size(32)
            header.pack_start(img, False, False, 0)
        except Exception:  # noqa: BLE001
            pass

    text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    title_lbl = Gtk.Label(xalign=0, label=title)
    title_lbl.get_style_context().add_class("rice-title")
    text_box.pack_start(title_lbl, False, False, 0)
    if subtitle:
        sub_lbl = Gtk.Label(xalign=0, label=subtitle)
        sub_lbl.get_style_context().add_class("rice-subtle")
        sub_lbl.set_line_wrap(True)
        text_box.pack_start(sub_lbl, False, False, 0)
    header.pack_start(text_box, True, True, 0)

    badge_lbl = None
    if badge:
        badge_lbl = Gtk.Label(label=badge)
        badge_lbl.get_style_context().add_class("rice-pill")
        badge_lbl.set_valign(Gtk.Align.CENTER)
        header.pack_end(badge_lbl, False, False, 0)

    return header, badge_lbl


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
