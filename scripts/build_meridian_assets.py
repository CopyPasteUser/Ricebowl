#!/usr/bin/env python3
"""Generate RiceBowl's original Meridian wallpapers, glyphs and labwc chrome (M2-2).

Everything is synthesized deterministically offline from pure math, geometry and
RiceBowl's Meridian palette (no photographs, no AI inference, no Apple logos,
icons, wallpapers or font assets). All outputs are original RiceBowl work under
the repository's MIT licence.

Outputs:
  * assets/wallpapers/meridian-day.jpg          (1920x1080 light coastal ridge)
  * assets/wallpapers/meridian-night.jpg        (1920x1080 dark twilight ridge)
  * assets/status/meridian/*.svg                (12 original 24x24 system glyphs)
  * assets/themes/RiceBowl-Meridian/openbox-3/  (light labwc 0.7.x theme + 20 PNGs)
  * assets/themes/RiceBowl-Meridian-Dark/openbox-3/ (dark labwc 0.7.x theme + 20 PNGs)

Usage:
    python3 scripts/build_meridian_assets.py           # regenerate tracked files
    python3 scripts/build_meridian_assets.py --check   # exit 1 if assets differ
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402
from ricebowl.de.window_chrome import meridian_themerc  # noqa: E402

WALLPAPER_DIR = ROOT / "assets/wallpapers"
GLYPH_DIR = ROOT / "assets/status/meridian"
ICON_THEME_ROOT = ROOT / "assets/icons/RiceBowl-Meridian-Icons"
LIGHT_THEME_ROOT = ROOT / "assets/themes/RiceBowl-Meridian"
DARK_THEME_ROOT = ROOT / "assets/themes/RiceBowl-Meridian-Dark"
LIGHT_THEME_DIR = LIGHT_THEME_ROOT / "openbox-3"
DARK_THEME_DIR = DARK_THEME_ROOT / "openbox-3"

def _squircle_svg(grad_top: str, grad_bot: str, inner: str, *, border: str = "rgba(255,255,255,0.28)") -> str:
    """Original 64x64 Big-Sur-inspired squircle plate for places/devices icons (MIT, zero Apple assets).

    Every plate gets a faint top gloss. App icons use ``app_icon_svg`` instead.
    """
    glyph = inner
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">\n'
        '  <defs>\n'
        '    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{grad_top}"/>\n'
        f'      <stop offset="100%" stop-color="{grad_bot}"/>\n'
        '    </linearGradient>\n'
        '    <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0" stop-color="#ffffff" stop-opacity="0.30"/>\n'
        '      <stop offset="1" stop-color="#ffffff" stop-opacity="0"/>\n'
        '    </linearGradient>\n'
        '    <clipPath id="plate"><rect x="4" y="4" width="56" height="56" rx="13.5"/></clipPath>\n'
        '    <filter id="soft" x="-20%" y="-20%" width="140%" height="150%">'
        '<feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000000" flood-opacity="0.28"/></filter>\n'
        '  </defs>\n'
        '  <rect x="4" y="5" width="56" height="56" rx="13.5" fill="#000000" fill-opacity="0.16"/>\n'
        '  <rect x="4" y="4" width="56" height="56" rx="13.5" fill="url(#bg)"/>\n'
        '  <g clip-path="url(#plate)"><rect x="4" y="4" width="56" height="26" fill="url(#gloss)"/></g>\n'
        f'  <rect x="4.75" y="4.75" width="54.5" height="54.5" rx="12.75" fill="none" stroke="{border}" stroke-width="1.5"/>\n'
        f'{glyph}\n'
        '</svg>\n'
    )


# Meridian app icons, approved by the owner on 14 Dec 2026 from the draft contact sheet
# (docs/meridian-icon-drafts/contact-sheet.png). Original hand-authored SVG geometry; no glyph
# imitates a proprietary icon. Entries: (icon name, label, gradient top, gradient bottom, glyph
# drawn on 64x64). scripts/gen_meridian_icon_drafts.py renders its contact sheet from this list.
APP_ICON_SPEC = [
    ("web-browser", "Browser", "#5ab0ff", "#1f5fe0", """
      <circle cx="32" cy="32" r="18" fill="none" stroke="#fff" stroke-width="2.6"/>
      <ellipse cx="32" cy="32" rx="8" ry="18" fill="none" stroke="#fff" stroke-width="2.2" stroke-opacity=".9"/>
      <path d="M14 32h36M17.5 22h29M17.5 42h29" stroke="#fff" stroke-width="2" stroke-opacity=".85" fill="none"/>"""),
    ("system-file-manager", "Files", "#62b6ff", "#2468e8", """
      <path d="M11 21c0-3 2-5 5-5h9l4 4h19c3 0 5 2 5 5v3H11z" fill="#fff" fill-opacity=".55"/>
      <rect x="11" y="25" width="42" height="24" rx="5" fill="#fff"/>
      <rect x="17" y="31" width="14" height="2.6" rx="1.3" fill="#2468e8" fill-opacity=".35"/>"""),
    ("utilities-terminal", "Terminal", "#4a4f5e", "#1b1e27", """
      <path d="M17 22l11 10-11 10" fill="none" stroke="#7dffb2" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      <rect x="31" y="40" width="16" height="4" rx="2" fill="#fff" fill-opacity=".85"/>"""),
    ("preferences-system", "Settings", "#9aa3b5", "#4d5668", """
      <circle cx="32" cy="32" r="8" fill="none" stroke="#fff" stroke-width="3.4"/>
      <g stroke="#fff" stroke-width="5" stroke-linecap="round">
        <path d="M32 13v6M32 45v6M13 32h6M45 32h6M18.6 18.6l4.2 4.2M41.2 41.2l4.2 4.2M45.4 18.6l-4.2 4.2M22.8 41.2l-4.2 4.2"/>
      </g>"""),
    ("mail-client", "Mail", "#58c8ff", "#1c7fe0", """
      <rect x="12" y="19" width="40" height="27" rx="5" fill="#fff"/>
      <path d="M14 23l18 13 18-13" fill="none" stroke="#1c7fe0" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>"""),
    ("office-calendar", "Calendar", "#ffffff", "#e9edf4", """
      <rect x="12" y="14" width="40" height="38" rx="6" fill="#fff"/>
      <path d="M12 20c0-3.3 2.7-6 6-6h28c3.3 0 6 2.7 6 6v7H12z" fill="#ff5a4f"/>
      <g fill="#3a4152"><circle cx="22" cy="36" r="2.4"/><circle cx="32" cy="36" r="2.4"/><circle cx="42" cy="36" r="2.4"/>
      <circle cx="22" cy="44" r="2.4"/><circle cx="32" cy="44" r="2.4"/></g>"""),
    ("multimedia-audio-player", "Music", "#ff6f8e", "#d6246a", """
      <path d="M26 41V19l20-5v22" fill="none" stroke="#fff" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
      <ellipse cx="22" cy="42" rx="6.5" ry="5" fill="#fff"/><ellipse cx="42" cy="37" rx="6.5" ry="5" fill="#fff"/>"""),
    ("image-viewer", "Photos", "#ffd36a", "#ff8a3d", """
      <rect x="12" y="15" width="40" height="34" rx="6" fill="#fff" fill-opacity=".95"/>
      <circle cx="42" cy="25" r="4" fill="#ffb02e"/>
      <path d="M12 43l11-12 9 9 6-6 14 14v1c0 3.3-2.7 6-6 6H18c-3.3 0-6-2.7-6-6z" fill="#2fbf8a"/>"""),
    ("accessories-text-editor", "Notes", "#53d6c2", "#0f9a8c", """
      <rect x="15" y="13" width="34" height="38" rx="5" fill="#fff"/>
      <g stroke="#0f9a8c" stroke-width="2.6" stroke-linecap="round" stroke-opacity=".7">
        <path d="M21 23h22M21 30h22M21 37h13"/></g>
      <path d="M38 46l11-11 4 4-11 11-5 1z" fill="#ffb02e"/>"""),
    ("accessories-calculator", "Calculator", "#5b6275", "#262a36", """
      <rect x="14" y="13" width="36" height="38" rx="6" fill="#fff" fill-opacity=".12"/>
      <rect x="18" y="17" width="28" height="9" rx="3" fill="#fff" fill-opacity=".9"/>
      <g fill="#fff"><rect x="18" y="30" width="7" height="6" rx="2"/><rect x="28.5" y="30" width="7" height="6" rx="2"/>
      <rect x="39" y="30" width="7" height="6" rx="2" fill="#ffb02e"/>
      <rect x="18" y="39" width="7" height="6" rx="2"/><rect x="28.5" y="39" width="7" height="6" rx="2"/>
      <rect x="39" y="39" width="7" height="6" rx="2" fill="#ffb02e"/></g>"""),
    ("view-app-grid", "Launcher", "#8a7bff", "#4a3fd6", """
      <g fill="#fff"><rect x="16" y="16" width="13" height="13" rx="4"/><rect x="35" y="16" width="13" height="13" rx="4" fill-opacity=".85"/>
      <rect x="16" y="35" width="13" height="13" rx="4" fill-opacity=".85"/><rect x="35" y="35" width="13" height="13" rx="4"/></g>"""),
]


def app_icon_svg(top: str, bottom: str, glyph: str) -> str:
    """Second-generation 64x64 Meridian app icon: squircle plate, gloss, hairlines, soft glyph shadow."""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>
    <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".42"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
    <filter id="soft" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="1.2" stdDeviation="1.1" flood-color="#000" flood-opacity=".28"/></filter>
    <clipPath id="plate"><rect x="4" y="4" width="56" height="56" rx="14"/></clipPath>
  </defs>
  <rect x="4" y="5.5" width="56" height="56" rx="14" fill="#000" fill-opacity=".20"/>
  <rect x="4" y="4" width="56" height="56" rx="14" fill="url(#bg)"/>
  <g clip-path="url(#plate)"><rect x="4" y="4" width="56" height="26" fill="url(#gloss)"/></g>
  <rect x="4.6" y="4.6" width="54.8" height="54.8" rx="13.4" fill="none" stroke="#fff" stroke-opacity=".30" stroke-width="1.2"/>
  <rect x="4" y="4" width="56" height="56" rx="14" fill="none" stroke="#000" stroke-opacity=".12" stroke-width=".8"/>
  <g filter="url(#soft)">{glyph}</g>
</svg>
"""


def render_icon_theme(*, dark: bool = False) -> dict[str, str]:
    """Original RiceBowl-Meridian-Icons squircle icon theme inheriting Papirus/Adwaita (O-M3)."""
    inherits = (
        "Papirus-Dark,Papirus,Adwaita,hicolor"
        if dark
        else "Papirus,Adwaita,hicolor"
    )
    index_theme = (
        "[Icon Theme]\n"
        "Name=RiceBowl Meridian Icons\n"
        "Comment=Original RiceBowl Meridian squircle icons; inherits Papirus and Adwaita fallbacks\n"
        f"Inherits={inherits}\n"
        "Directories=scalable/apps,scalable/places,scalable/devices\n\n"
        "[scalable/apps]\n"
        "Size=64\n"
        "Context=Applications\n"
        "Type=Scalable\n"
        "MinSize=16\n"
        "MaxSize=256\n\n"
        "[scalable/places]\n"
        "Size=64\n"
        "Context=Places\n"
        "Type=Scalable\n"
        "MinSize=16\n"
        "MaxSize=256\n\n"
        "[scalable/devices]\n"
        "Size=64\n"
        "Context=Devices\n"
        "Type=Scalable\n"
        "MinSize=16\n"
        "MaxSize=256\n"
    )
    return {
        "index.theme": index_theme,
        **{f"scalable/apps/{name}.svg": app_icon_svg(top, bottom, glyph)
           for name, _label, top, bottom, glyph in APP_ICON_SPEC},
        "scalable/places/folder.svg": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">\n'
            '  <defs>\n'
            '    <linearGradient id="fbg" x1="0" y1="0" x2="0" y2="1">\n'
            '      <stop offset="0%" stop-color="#68b6ff"/>\n'
            '      <stop offset="100%" stop-color="#2b74e8"/>\n'
            '    </linearGradient>\n'
            '  </defs>\n'
            '  <path d="M7 16 A5 5 0 0 1 12 11 H25 L30 16 H52 A5 5 0 0 1 57 21 V26 H7 Z" fill="#3a86ef"/>\n'
            '  <rect x="6" y="19" width="52" height="35" rx="7" fill="url(#fbg)"/>\n'
            '  <rect x="6.75" y="19.75" width="50.5" height="33.5" rx="6.25" fill="none" stroke="rgba(255,255,255,0.32)" stroke-width="1.5"/>\n'
            '</svg>\n'
        ),
        "scalable/places/user-trash.svg": _squircle_svg(
            "#e8edf4", "#c5d0df",
            '  <path d="M21 21 H43 L40.5 48 A3 3 0 0 1 37.5 50.5 H26.5 A3 3 0 0 1 23.5 48 Z" fill="#f7f9fc" stroke="#64748b" stroke-width="2.2"/>\n'
            '  <line x1="19" y1="21" x2="45" y2="21" stroke="#475569" stroke-width="2.6" stroke-linecap="round"/>\n'
            '  <line x1="28" y1="27" x2="29" y2="44" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/>\n'
            '  <line x1="36" y1="27" x2="35" y2="44" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/>',
            border="rgba(15,23,42,0.12)",
        ),
        "scalable/places/user-trash-full.svg": _squircle_svg(
            "#e8edf4", "#c5d0df",
            '  <polygon points="24,15 34,13 39,21 25,21" fill="#ffffff" stroke="#94a3b8" stroke-width="1.4"/>\n'
            '  <path d="M21 21 H43 L40.5 48 A3 3 0 0 1 37.5 50.5 H26.5 A3 3 0 0 1 23.5 48 Z" fill="#f7f9fc" stroke="#475569" stroke-width="2.2"/>\n'
            '  <line x1="19" y1="21" x2="45" y2="21" stroke="#334155" stroke-width="2.6" stroke-linecap="round"/>\n'
            '  <line x1="28" y1="27" x2="29" y2="44" stroke="#64748b" stroke-width="2" stroke-linecap="round"/>\n'
            '  <line x1="36" y1="27" x2="35" y2="44" stroke="#64748b" stroke-width="2" stroke-linecap="round"/>',
            border="rgba(15,23,42,0.12)",
        ),
        "scalable/devices/drive-removable-media.svg": _squircle_svg(
            "#e4e9f0", "#b6c0cf",
            '  <rect x="13" y="23" width="38" height="20" rx="5.5" fill="#f8fafc" stroke="#64748b" stroke-width="2"/>\n'
            '  <line x1="19" y1="36" x2="35" y2="36" stroke="#94a3b8" stroke-width="2.2" stroke-linecap="round"/>\n'
            '  <circle cx="43.5" cy="36" r="2.6" fill="#2b6ef2"/>',
            border="rgba(15,23,42,0.12)",
        ),
    }


def render_gtk_files(*, dark: bool) -> dict[str, str]:
    """Original lightweight GTK3/GTK4 Meridian accent overlays (MIT, no third-party theme)."""
    name = "RiceBowl-Meridian-Dark" if dark else "RiceBowl-Meridian"
    comment = (
        "Original RiceBowl Meridian dark GTK3/GTK4 accent overlay over Adwaita."
        if dark
        else "Original RiceBowl Meridian light GTK3/GTK4 accent overlay over Adwaita."
    )
    index_theme = (
        "[Desktop Entry]\n"
        "Type=X-GNOME-Metatheme\n"
        f"Name={name}\n"
        f"Comment={comment}\n"
        "Encoding=UTF-8\n\n"
        "[X-GNOME-Metatheme]\n"
        f"GtkTheme={name}\n"
    )
    if dark:
        gtk3 = (
            '/* Original RiceBowl Meridian Dark GTK3 overlay (MIT) */\n'
            '@import url("resource:///org/gtk/libgtk/theme/Adwaita/gtk-dark.css");\n\n'
            '@define-color theme_bg_color #232730;\n'
            '@define-color theme_fg_color #eef2f7;\n'
            '@define-color theme_base_color #1c2028;\n'
            '@define-color theme_text_color #eef2f7;\n'
            '@define-color theme_selected_bg_color #2b6ef2;\n'
            '@define-color theme_selected_fg_color #ffffff;\n'
            '@define-color borders #3a4150;\n'
            '@define-color accent_bg_color #2b6ef2;\n'
            '@define-color accent_color #5a96ff;\n'
            '@define-color accent_fg_color #ffffff;\n\n'
            'selection, *:selected { background-color: #2b6ef2; color: #ffffff; }\n'
            'button.suggested-action { background-image: none; background-color: #2b6ef2; color: #ffffff; border-color: #1f5ad1; }\n'
            'switch:checked { background-color: #2b6ef2; border-color: #1f5ad1; }\n'
            'check:checked, radio:checked { background-image: none; background-color: #2b6ef2; border-color: #1f5ad1; }\n'
            'headerbar, .titlebar { background-image: none; background-color: #2a2f3a; color: #eef2f7; border-bottom-color: #3a4150; }\n'
            'headerbar button.titlebutton.close, headerbar button.titlebutton.minimize, headerbar button.titlebutton.maximize {\n'
            '  min-width: 14px; min-height: 14px; padding: 0; margin: 0 3px; border-radius: 9999px; border: 1px solid rgba(0,0,0,0.28); background-image: none; box-shadow: none;\n'
            '}\n'
            'headerbar button.titlebutton.close { background-color: #ff5f57; color: transparent; }\n'
            'headerbar button.titlebutton.close:hover { color: #5c0c08; }\n'
            'headerbar button.titlebutton.minimize { background-color: #febc2e; color: transparent; }\n'
            'headerbar button.titlebutton.minimize:hover { color: #634200; }\n'
            'headerbar button.titlebutton.maximize { background-color: #28c840; color: transparent; }\n'
            'headerbar button.titlebutton.maximize:hover { color: #0b4f15; }\n'
        )
        gtk4 = (
            '/* Original RiceBowl Meridian Dark GTK4 overlay (MIT) */\n'
            '@define-color window_bg_color #232730;\n'
            '@define-color window_fg_color #eef2f7;\n'
            '@define-color view_bg_color #1c2028;\n'
            '@define-color view_fg_color #eef2f7;\n'
            '@define-color headerbar_bg_color #2a2f3a;\n'
            '@define-color headerbar_fg_color #eef2f7;\n'
            '@define-color card_bg_color #2a2f3a;\n'
            '@define-color card_fg_color #eef2f7;\n'
            '@define-color popover_bg_color #2a2f3a;\n'
            '@define-color popover_fg_color #eef2f7;\n'
            '@define-color accent_bg_color #2b6ef2;\n'
            '@define-color accent_color #5a96ff;\n'
            '@define-color accent_fg_color #ffffff;\n'
            '@define-color theme_selected_bg_color #2b6ef2;\n'
            '@define-color theme_selected_fg_color #ffffff;\n\n'
            'window, .background { background-color: @window_bg_color; color: @window_fg_color; }\n'
            'headerbar { background-color: @headerbar_bg_color; color: @headerbar_fg_color; }\n'
            'windowcontrols button { min-width: 14px; min-height: 14px; padding: 0; margin: 0 3px; border-radius: 9999px; }\n'
            'windowcontrols button.close { background-color: #ff5f57; color: transparent; }\n'
            'windowcontrols button.close:hover { color: #5c0c08; }\n'
            'windowcontrols button.minimize { background-color: #febc2e; color: transparent; }\n'
            'windowcontrols button.minimize:hover { color: #634200; }\n'
            'windowcontrols button.maximize { background-color: #28c840; color: transparent; }\n'
            'windowcontrols button.maximize:hover { color: #0b4f15; }\n'
            'textview, textview text { background-color: @view_bg_color; color: @view_fg_color; }\n'
            'selection { background-color: @accent_bg_color; color: @accent_fg_color; }\n'
        )
    else:
        gtk3 = (
            '/* Original RiceBowl Meridian Light GTK3 overlay (MIT) */\n'
            '@import url("resource:///org/gtk/libgtk/theme/Adwaita/gtk.css");\n\n'
            '@define-color theme_bg_color #f5f7fa;\n'
            '@define-color theme_fg_color #1c222b;\n'
            '@define-color theme_base_color #ffffff;\n'
            '@define-color theme_text_color #1c222b;\n'
            '@define-color theme_selected_bg_color #2b6ef2;\n'
            '@define-color theme_selected_fg_color #ffffff;\n'
            '@define-color borders #d2d7e0;\n'
            '@define-color accent_bg_color #2b6ef2;\n'
            '@define-color accent_color #1e5ae0;\n'
            '@define-color accent_fg_color #ffffff;\n\n'
            'selection, *:selected { background-color: #2b6ef2; color: #ffffff; }\n'
            'button.suggested-action { background-image: none; background-color: #2b6ef2; color: #ffffff; border-color: #1f5ad1; }\n'
            'switch:checked { background-color: #2b6ef2; border-color: #1f5ad1; }\n'
            'check:checked, radio:checked { background-image: none; background-color: #2b6ef2; border-color: #1f5ad1; }\n'
            'headerbar, .titlebar { background-image: none; background-color: #eceff4; color: #1c222b; border-bottom-color: #d2d7e0; }\n'
            'headerbar button.titlebutton.close, headerbar button.titlebutton.minimize, headerbar button.titlebutton.maximize {\n'
            '  min-width: 14px; min-height: 14px; padding: 0; margin: 0 3px; border-radius: 9999px; border: 1px solid rgba(0,0,0,0.16); background-image: none; box-shadow: none;\n'
            '}\n'
            'headerbar button.titlebutton.close { background-color: #ff5f57; color: transparent; }\n'
            'headerbar button.titlebutton.close:hover { color: #5c0c08; }\n'
            'headerbar button.titlebutton.minimize { background-color: #febc2e; color: transparent; }\n'
            'headerbar button.titlebutton.minimize:hover { color: #634200; }\n'
            'headerbar button.titlebutton.maximize { background-color: #28c840; color: transparent; }\n'
            'headerbar button.titlebutton.maximize:hover { color: #0b4f15; }\n'
        )
        gtk4 = (
            '/* Original RiceBowl Meridian Light GTK4 overlay (MIT) */\n'
            '@define-color window_bg_color #f5f7fa;\n'
            '@define-color window_fg_color #1c222b;\n'
            '@define-color view_bg_color #ffffff;\n'
            '@define-color view_fg_color #1c222b;\n'
            '@define-color headerbar_bg_color #eceff4;\n'
            '@define-color headerbar_fg_color #1c222b;\n'
            '@define-color card_bg_color #ffffff;\n'
            '@define-color card_fg_color #1c222b;\n'
            '@define-color popover_bg_color #ffffff;\n'
            '@define-color popover_fg_color #1c222b;\n'
            '@define-color accent_bg_color #2b6ef2;\n'
            '@define-color accent_color #1e5ae0;\n'
            '@define-color accent_fg_color #ffffff;\n'
            '@define-color theme_selected_bg_color #2b6ef2;\n'
            '@define-color theme_selected_fg_color #ffffff;\n\n'
            'window, .background { background-color: @window_bg_color; color: @window_fg_color; }\n'
            'headerbar { background-color: @headerbar_bg_color; color: @headerbar_fg_color; }\n'
            'windowcontrols button { min-width: 14px; min-height: 14px; padding: 0; margin: 0 3px; border-radius: 9999px; }\n'
            'windowcontrols button.close { background-color: #ff5f57; color: transparent; }\n'
            'windowcontrols button.close:hover { color: #5c0c08; }\n'
            'windowcontrols button.minimize { background-color: #febc2e; color: transparent; }\n'
            'windowcontrols button.minimize:hover { color: #634200; }\n'
            'windowcontrols button.maximize { background-color: #28c840; color: transparent; }\n'
            'windowcontrols button.maximize:hover { color: #0b4f15; }\n'
            'textview, textview text { background-color: @view_bg_color; color: @view_fg_color; }\n'
            'selection { background-color: @accent_bg_color; color: @accent_fg_color; }\n'
        )
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from gen_meridian_gtk_controls import controls_css
    return {
        "index.theme": index_theme,
        "gtk-3.0/gtk.css": gtk3 + "\n" + controls_css(dark=dark, gtk4=False),
        "gtk-4.0/gtk.css": gtk4 + "\n" + controls_css(dark=dark, gtk4=True),
    }

WALLPAPER_SIZE = (1920, 1080)
BUTTON_SIZE = 21
BUTTON_SS = 4

BUTTONS = ("menu", "iconify", "max", "max_toggled", "close")
BUTTON_IMAGES = tuple(
    f"{name}{hover}-{state}.png"
    for name in BUTTONS
    for hover in ("", "_hover")
    for state in ("active", "inactive")
)

MERIDIAN_LIGHT_THEMERC = meridian_themerc(dark=False)
MERIDIAN_DARK_THEMERC = meridian_themerc(dark=True)


def _lerp_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def _bilinear_rgb(
    tl: tuple[int, int, int],
    tr: tuple[int, int, int],
    bl: tuple[int, int, int],
    br: tuple[int, int, int],
    u: float,
    v: float,
) -> tuple[int, int, int]:
    top = _lerp_rgb(tl, tr, u)
    bot = _lerp_rgb(bl, br, u)
    return _lerp_rgb(top, bot, v)


def _mesh_gradient(
    size: tuple[int, int],
    grid_size: tuple[int, int],
    tl: tuple[int, int, int],
    tr: tuple[int, int, int],
    bl: tuple[int, int, int],
    br: tuple[int, int, int],
    *,
    mid_left: tuple[int, int, int] | None = None,
    mid_right: tuple[int, int, int] | None = None,
) -> Image.Image:
    gw, gh = grid_size
    buf = bytearray(gw * gh * 3)
    idx = 0
    for y in range(gh):
        v = y / max(1, gh - 1)
        for x in range(gw):
            u = x / max(1, gw - 1)
            if mid_left is not None and mid_right is not None:
                if v < 0.55:
                    c = _bilinear_rgb(tl, tr, mid_left, mid_right, u, v / 0.55)
                else:
                    c = _bilinear_rgb(mid_left, mid_right, bl, br, u, (v - 0.55) / 0.45)
            else:
                c = _bilinear_rgb(tl, tr, bl, br, u, v)
            buf[idx] = c[0]
            buf[idx + 1] = c[1]
            buf[idx + 2] = c[2]
            idx += 3
    small = Image.frombytes("RGB", (gw, gh), bytes(buf))
    return small.resize(size, Image.Resampling.BICUBIC)


def _micro_dither(image: Image.Image) -> Image.Image:
    """Deterministic 4x4 Bayer-like micro-dither (±1) to eliminate 8-bit JPEG banding."""
    w, h = image.size
    tile = Image.new("RGB", (4, 4))
    px = tile.load()
    pattern = (
        (0, 2, 0, 2),
        (3, 1, 3, 1),
        (0, 2, 0, 2),
        (3, 1, 3, 1),
    )
    for y in range(4):
        for x in range(4):
            d = pattern[y][x]
            px[x, y] = (d, d, d)
    tiled = Image.new("RGB", (w, h))
    for ty in range(0, h, 4):
        for tx in range(0, w, 4):
            tiled.paste(tile, (tx, ty))
    return ImageChops.add(image, tiled, scale=1, offset=-1)


def _render_wallpaper(*, dark: bool) -> Image.Image:
    """Original Big-Sur-inspired layered abstract coastal-wave wallpaper (1920x1080)."""
    width, height = WALLPAPER_SIZE

    if dark:
        base = _mesh_gradient(
            (width, height),
            (240, 135),
            tl=(12, 18, 36),
            tr=(26, 36, 68),
            mid_left=(24, 34, 64),
            mid_right=(54, 62, 108),
            bl=(14, 20, 40),
            br=(22, 32, 58),
        ).convert("RGBA")
        halo_specs = (
            (540, (96, 128, 224, 42)),
            (320, (148, 166, 245, 48)),
            (160, (196, 208, 255, 44)),
        )
        # (base_y, amp, f1, p1, f2, p2, tl, tr, bl, br, rim_rgba)
        ribbons = (
            (0.42, 0.075, 0.85, 0.3, 1.7, 1.1, (76, 66, 132), (124, 96, 168), (42, 46, 88), (58, 56, 108), (186, 174, 240, 90)),
            (0.51, 0.085, 1.10, 1.5, 2.1, 0.4, (112, 58, 124), (164, 78, 136), (48, 40, 86), (72, 52, 106), (222, 146, 204, 88)),
            (0.60, 0.080, 0.95, 2.7, 1.9, 2.2, (54, 78, 142), (96, 120, 188), (28, 44, 88), (44, 64, 118), (156, 186, 245, 92)),
            (0.69, 0.070, 1.25, 3.8, 2.4, 1.5, (30, 96, 146), (52, 132, 182), (18, 52, 92), (28, 72, 120), (126, 204, 236, 86)),
            (0.78, 0.058, 1.05, 4.9, 2.0, 3.1, (22, 54, 110), (38, 78, 144), (14, 30, 68), (22, 44, 92), (102, 152, 224, 80)),
            (0.87, 0.044, 1.35, 0.8, 2.5, 4.2, (16, 32, 72), (28, 50, 102), (10, 18, 42), (14, 26, 58), (82, 118, 186, 72)),
        )
    else:
        base = _mesh_gradient(
            (width, height),
            (240, 135),
            tl=(88, 158, 226),
            tr=(148, 202, 244),
            mid_left=(184, 214, 242),
            mid_right=(252, 216, 188),
            bl=(128, 174, 220),
            br=(186, 198, 226),
        ).convert("RGBA")
        halo_specs = (
            (580, (255, 228, 196, 92)),
            (340, (255, 244, 224, 105)),
            (170, (255, 252, 244, 118)),
        )
        ribbons = (
            (0.42, 0.075, 0.85, 0.3, 1.7, 1.1, (246, 198, 186), (255, 222, 194), (218, 162, 178), (236, 182, 176), (255, 246, 236, 135)),
            (0.51, 0.085, 1.10, 1.5, 2.1, 0.4, (242, 138, 142), (255, 174, 132), (196, 94, 134), (228, 128, 126), (255, 230, 214, 125)),
            (0.60, 0.080, 0.95, 2.7, 1.9, 2.2, (192, 112, 168), (234, 136, 172), (118, 86, 162), (156, 102, 168), (248, 214, 240, 120)),
            (0.69, 0.070, 1.25, 3.8, 2.4, 1.5, (86, 176, 224), (132, 212, 242), (48, 118, 192), (76, 148, 212), (220, 246, 255, 125)),
            (0.78, 0.058, 1.05, 4.9, 2.0, 3.1, (48, 116, 204), (82, 152, 228), (28, 74, 158), (46, 102, 186), (176, 216, 255, 115)),
            (0.87, 0.044, 1.35, 0.8, 2.5, 4.2, (32, 72, 148), (52, 102, 184), (18, 44, 106), (30, 66, 138), (138, 182, 242, 105)),
        )

    # Soft atmospheric sun/moon glow behind the upper ridges.
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    cx, cy = int(width * 0.66), int(height * 0.34)
    for radius, rgba in halo_specs:
        gdraw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=rgba)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=68))
    image = Image.alpha_composite(base, glow)

    step = 8
    for base_y, amp, f1, p1, f2, p2, tl, tr, bl, br, rim_rgba in ribbons:
        crest: list[tuple[int, int]] = []
        for x in range(0, width + step, step):
            nx = x / width
            envelope = 0.72 + 0.28 * math.sin(nx * math.pi)
            wave = (
                math.sin(nx * math.tau * f1 + p1) * 0.65
                + math.cos(nx * math.tau * f2 - p2) * 0.35
            ) * envelope
            y = int(round((base_y + amp * wave) * height))
            crest.append((x, y))
        polygon = [(0, height)] + crest + [(width, height)]

        # Soft ambient occlusion shadow cast onto the ribbon behind.
        shadow_mask = Image.new("L", (width, height), 0)
        sdraw = ImageDraw.Draw(shadow_mask)
        sdraw.polygon([(px, py + 12) for px, py in polygon], fill=110)
        shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(radius=16))
        shadow_layer = Image.new("RGBA", (width, height), (8, 12, 24, 0))
        shadow_layer.putalpha(shadow_mask)
        image = Image.alpha_composite(image, shadow_layer)

        # Anti-aliased ribbon silhouette mask + 2D internal shading gradient.
        mask = Image.new("L", (width, height), 0)
        mdraw = ImageDraw.Draw(mask)
        mdraw.polygon(polygon, fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(radius=1.5))

        fill_rgb = _mesh_gradient((width, height), (160, 90), tl=tl, tr=tr, bl=bl, br=br).convert("RGBA")
        fill_rgb.putalpha(mask)
        image = Image.alpha_composite(image, fill_rgb)

        # Luminous specular rim highlight along the sunlit crest.
        rim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        rdraw = ImageDraw.Draw(rim)
        rdraw.line(crest, fill=rim_rgba, width=7)
        rim = rim.filter(ImageFilter.GaussianBlur(radius=3))
        rim_alpha = ImageChops.darker(rim.getchannel("A"), mask)
        rim.putalpha(rim_alpha)
        image = Image.alpha_composite(image, rim)

    return _micro_dither(image.convert("RGB"))


def _s(value: float) -> int:
    return int(round(value * BUTTON_SS))


def _traffic_button(kind: str, state: str, hover: bool, *, dark: bool) -> Image.Image:
    """Original anti-aliased circular traffic-light button for labwc 0.7.x."""
    size = BUTTON_SIZE * BUTTON_SS
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0

    if kind == "menu":
        # Subtle window-menu disc on the left of labwc's titlebar.
        radius = _s(4.6)
        if state == "active":
            fill = (165, 176, 194, 150) if dark else (120, 132, 150, 130)
            if hover:
                fill = (196, 206, 222, 220) if dark else (86, 98, 118, 210)
        else:
            fill = (110, 120, 136, 95) if dark else (164, 172, 184, 95)
            if hover:
                fill = (145, 156, 172, 165) if dark else (130, 140, 154, 165)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=fill)
        inner = _s(1.6)
        dot = (40, 47, 59, 230) if dark else (245, 247, 250, 235)
        draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=dot)
        out = image.resize((BUTTON_SIZE, BUTTON_SIZE), Image.Resampling.LANCZOS)
        return _clean_alpha(out)

    # Traffic-light colours (original matte coral/amber/emerald tones).
    if state == "inactive" and not hover:
        fill = (74, 82, 96, 255) if dark else (198, 204, 212, 255)
        rim = (58, 66, 78, 255) if dark else (175, 182, 192, 255)
        glyph_color = (0, 0, 0, 0)
    else:
        palette = {
            "close": ((232, 86, 74, 255), (201, 64, 53, 255), (92, 20, 14, 230)),
            "iconify": ((229, 169, 53, 255), (196, 139, 31, 255), (104, 68, 8, 230)),
            "max": ((60, 184, 87, 255), (40, 153, 65, 255), (14, 82, 28, 230)),
            "max_toggled": ((60, 184, 87, 255), (40, 153, 65, 255), (14, 82, 28, 230)),
        }
        fill, rim, glyph_color = palette[kind]

    radius = _s(6.2)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=rim)
    inner_r = _s(5.3)
    draw.ellipse((cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r), fill=fill)

    if hover and glyph_color[3] > 0:
        stroke = max(1, _s(1.35))
        if kind == "close":
            d = _s(2.4)
            draw.line([(cx - d, cy - d), (cx + d, cy + d)], fill=glyph_color, width=stroke)
            draw.line([(cx + d, cy - d), (cx - d, cy + d)], fill=glyph_color, width=stroke)
        elif kind == "iconify":
            d = _s(2.9)
            draw.line([(cx - d, cy), (cx + d, cy)], fill=glyph_color, width=stroke)
        elif kind == "max":
            d = _s(2.6)
            draw.polygon([(cx - d, cy - d), (cx + d * 0.4, cy - d), (cx - d, cy + d * 0.4)],
                         fill=glyph_color)
            draw.polygon([(cx + d, cy + d), (cx - d * 0.4, cy + d), (cx + d, cy - d * 0.4)],
                         fill=glyph_color)
        elif kind == "max_toggled":
            d = _s(2.6)
            draw.polygon([(cx - d * 0.2, cy - d * 0.2), (cx - d, cy - d * 0.2),
                          (cx - d * 0.2, cy - d)], fill=glyph_color)
            draw.polygon([(cx + d * 0.2, cy + d * 0.2), (cx + d, cy + d * 0.2),
                          (cx + d * 0.2, cy + d)], fill=glyph_color)

    out = image.resize((BUTTON_SIZE, BUTTON_SIZE), Image.Resampling.LANCZOS)
    return _clean_alpha(out)


def _clean_alpha(image: Image.Image) -> Image.Image:
    alpha = image.getchannel("A").point(lambda v: 0 if v < 12 else v)
    image.putalpha(alpha)
    return image


def render_theme_buttons(*, dark: bool) -> dict[str, Image.Image]:
    images: dict[str, Image.Image] = {}
    for name in BUTTON_IMAGES:
        stem, state = name[:-len(".png")].rsplit("-", 1)
        hover = stem.endswith("_hover")
        kind = stem[:-len("_hover")] if hover else stem
        images[name] = _traffic_button(kind, state, hover, dark=dark)
    return images


def _svg(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">\n'
        f"  <title>RiceBowl Meridian {title}</title>\n"
        f"{body}\n"
        "</svg>\n"
    )


def render_glyphs() -> dict[str, str]:
    """Twelve original geometric system glyphs for Meridian (MIT, repo-owned)."""
    return {
        "wifi.svg": _svg(
            "Wi-Fi",
            '  <g fill="none" stroke="#1c222b" stroke-width="1.8" stroke-linecap="round">\n'
            '    <path d="M3.5 9.2a12.2 12.2 0 0 1 17 0"/>\n'
            '    <path d="M6.8 12.6a7.6 7.6 0 0 1 10.4 0"/>\n'
            '    <path d="M9.8 15.8a3.2 3.2 0 0 1 4.4 0"/>\n'
            '  </g>\n'
            '  <circle cx="12" cy="18.6" r="1.4" fill="#1c222b"/>',
        ),
        "bluetooth.svg": _svg(
            "Bluetooth",
            '  <path fill="none" stroke="#1c222b" stroke-width="1.8" stroke-linecap="round" '
            'stroke-linejoin="round" d="M7.5 7.5L16.5 16l-4.5 4V4l4.5 4-9 8.5"/>',
        ),
        "battery.svg": _svg(
            "Battery",
            '  <rect x="2.5" y="7" width="16.5" height="10" rx="2.4" fill="none" '
            'stroke="#1c222b" stroke-width="1.7"/>\n'
            '  <rect x="4.8" y="9.3" width="10.2" height="5.4" rx="1.1" fill="#1c222b"/>\n'
            '  <rect x="20.2" y="10" width="1.8" height="4" rx="0.9" fill="#1c222b"/>',
        ),
        "volume.svg": _svg(
            "Volume",
            '  <path fill="#1c222b" d="M4 9.5h3.6L12 5.8v12.4l-4.4-3.7H4a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z"/>\n'
            '  <g fill="none" stroke="#1c222b" stroke-width="1.7" stroke-linecap="round">\n'
            '    <path d="M15.2 9.1a4.2 4.2 0 0 1 0 5.8"/>\n'
            '    <path d="M17.8 6.8a7.4 7.4 0 0 1 0 10.4"/>\n'
            '  </g>',
        ),
        "brightness.svg": _svg(
            "Brightness",
            '  <circle cx="12" cy="12" r="4.1" fill="none" stroke="#1c222b" stroke-width="1.8"/>\n'
            '  <g stroke="#1c222b" stroke-width="1.8" stroke-linecap="round">\n'
            '    <line x1="12" y1="3" x2="12" y2="5.2"/>\n'
            '    <line x1="12" y1="18.8" x2="12" y2="21"/>\n'
            '    <line x1="3" y1="12" x2="5.2" y2="12"/>\n'
            '    <line x1="18.8" y1="12" x2="21" y2="12"/>\n'
            '    <line x1="5.6" y1="5.6" x2="7.2" y2="7.2"/>\n'
            '    <line x1="16.8" y1="16.8" x2="18.4" y2="18.4"/>\n'
            '    <line x1="18.4" y1="5.6" x2="16.8" y2="7.2"/>\n'
            '    <line x1="7.2" y1="16.8" x2="5.6" y2="18.4"/>\n'
            '  </g>',
        ),
        "control-center.svg": _svg(
            "Control Center",
            '  <rect x="3" y="5" width="18" height="5.5" rx="2.75" fill="none" '
            'stroke="#1c222b" stroke-width="1.6"/>\n'
            '  <circle cx="15.5" cy="7.75" r="2.1" fill="#2b6ef2"/>\n'
            '  <rect x="3" y="13.5" width="18" height="5.5" rx="2.75" fill="none" '
            'stroke="#1c222b" stroke-width="1.6"/>\n'
            '  <circle cx="8.5" cy="16.25" r="2.1" fill="#1c222b"/>',
        ),
        "search.svg": _svg(
            "Search",
            '  <circle cx="10.6" cy="10.6" r="6.1" fill="none" stroke="#1c222b" stroke-width="1.9"/>\n'
            '  <line x1="15.2" y1="15.2" x2="20.2" y2="20.2" stroke="#1c222b" '
            'stroke-width="2" stroke-linecap="round"/>',
        ),
        "trash-empty.svg": _svg(
            "Trash Empty",
            '  <path fill="none" stroke="#1c222b" stroke-width="1.7" stroke-linecap="round" '
            'stroke-linejoin="round" d="M4.5 6.5h15M9 6.5V4.8a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v1.7'
            'M6.5 6.5l1 13a1.5 1.5 0 0 0 1.5 1.4h6a1.5 1.5 0 0 0 1.5-1.4l1-13"/>\n'
            '  <line x1="10" y1="10.2" x2="10.4" y2="17.2" stroke="#1c222b" stroke-width="1.5" '
            'stroke-linecap="round"/>\n'
            '  <line x1="14" y1="10.2" x2="13.6" y2="17.2" stroke="#1c222b" stroke-width="1.5" '
            'stroke-linecap="round"/>',
        ),
        "trash-full.svg": _svg(
            "Trash Full",
            '  <path fill="#dce5f2" stroke="#1c222b" stroke-width="1.4" stroke-linejoin="round" '
            'd="M7.5 6.5l2.2-2.6 2.8 1.3 2.5-1.6 1.6 2.9z"/>\n'
            '  <path fill="none" stroke="#1c222b" stroke-width="1.7" stroke-linecap="round" '
            'stroke-linejoin="round" d="M4.5 6.5h15M6.5 6.5l1 13a1.5 1.5 0 0 0 1.5 1.4h6'
            'a1.5 1.5 0 0 0 1.5-1.4l1-13"/>\n'
            '  <path fill="#9aa4b2" d="M8.3 10.5h7.4l-.6 7.8H8.9z"/>',
        ),
        "launchpad.svg": _svg(
            "Launchpad",
            '  <rect x="3" y="3" width="5" height="5" rx="1.4" fill="#2b6ef2"/>\n'
            '  <rect x="9.5" y="3" width="5" height="5" rx="1.4" fill="#46a6c9"/>\n'
            '  <rect x="16" y="3" width="5" height="5" rx="1.4" fill="#3cb857"/>\n'
            '  <rect x="3" y="9.5" width="5" height="5" rx="1.4" fill="#7c6be6"/>\n'
            '  <rect x="9.5" y="9.5" width="5" height="5" rx="1.4" fill="#5b6676"/>\n'
            '  <rect x="16" y="9.5" width="5" height="5" rx="1.4" fill="#e5a935"/>\n'
            '  <rect x="3" y="16" width="5" height="5" rx="1.4" fill="#e8564a"/>\n'
            '  <rect x="9.5" y="16" width="5" height="5" rx="1.4" fill="#d46aa8"/>\n'
            '  <rect x="16" y="16" width="5" height="5" rx="1.4" fill="#4d8af0"/>',
        ),
        "files.svg": _svg(
            "Files",
            '  <path fill="#4d8af0" d="M3 6.6A2.1 2.1 0 0 1 5.1 4.5h4.2l1.8 2h7.8'
            'A2.1 2.1 0 0 1 21 8.6v9.8a2.1 2.1 0 0 1-2.1 2.1H5.1A2.1 2.1 0 0 1 3 18.4z"/>\n'
            '  <rect x="3" y="8.8" width="18" height="11.7" rx="2.1" fill="#2b6ef2"/>\n'
            '  <rect x="6" y="12.2" width="12" height="1.5" rx="0.75" fill="#dce8ff"/>\n'
            '  <rect x="6" y="15.3" width="8.2" height="1.5" rx="0.75" fill="#bfd6ff"/>',
        ),
        "settings.svg": _svg(
            "Settings",
            '  <circle cx="12" cy="12" r="3.1" fill="none" stroke="#1c222b" stroke-width="1.8"/>\n'
            '  <path fill="none" stroke="#1c222b" stroke-width="1.7" stroke-linejoin="round" '
            'd="M10.4 3.4h3.2l.6 2.2 1.8.8 2-1.1 2.2 2.2-1.1 2 .8 1.8 2.2.6v3.2l-2.2.6-.8 1.8 '
            '1.1 2-2.2 2.2-2-1.1-1.8.8-.6 2.2h-3.2l-.6-2.2-1.8-.8-2 1.1-2.2-2.2 1.1-2-.8-1.8 '
            '-2.2-.6v-3.2l2.2-.6.8-1.8-1.1-2 2.2-2.2 2 1.1 1.8-.8z"/>',
        ),
    }


def _same_image(a: Image.Image, b: Image.Image) -> bool:
    return a.size == b.size and ImageChops.difference(
        a.convert("RGBA"), b.convert("RGBA")
    ).getbbox() is None


def _check_all() -> int:
    stale: list[str] = []
    for name, dark in (("meridian-day.jpg", False), ("meridian-night.jpg", True)):
        path = WALLPAPER_DIR / name
        if not path.is_file():
            stale.append(str(path.relative_to(ROOT)))
        else:
            with Image.open(path) as tracked:
                if tracked.size != WALLPAPER_SIZE or tracked.format != "JPEG":
                    stale.append(str(path.relative_to(ROOT)))

    for name, svg in render_glyphs().items():
        path = GLYPH_DIR / name
        if not path.is_file() or path.read_text(encoding="utf-8") != svg:
            stale.append(str(path.relative_to(ROOT)))

    for root_dir, folder, themerc, dark in (
        (LIGHT_THEME_ROOT, LIGHT_THEME_DIR, MERIDIAN_LIGHT_THEMERC, False),
        (DARK_THEME_ROOT, DARK_THEME_DIR, MERIDIAN_DARK_THEMERC, True),
    ):
        merc = folder / "themerc"
        if not merc.is_file() or merc.read_text(encoding="utf-8") != themerc:
            stale.append(str(merc.relative_to(ROOT)))
        for name, img in render_theme_buttons(dark=dark).items():
            path = folder / name
            try:
                with Image.open(path) as tracked:
                    if not _same_image(tracked, img):
                        stale.append(str(path.relative_to(ROOT)))
            except OSError:
                stale.append(str(path.relative_to(ROOT)))
        for rel, expected in render_gtk_files(dark=dark).items():
            path = root_dir / rel
            if not path.is_file() or path.read_text(encoding="utf-8") != expected:
                stale.append(str(path.relative_to(ROOT)))

    for rel, expected in render_icon_theme().items():
        path = ICON_THEME_ROOT / rel
        if not path.is_file() or path.read_text(encoding="utf-8") != expected:
            stale.append(str(path.relative_to(ROOT)))

    if stale:
        print("Meridian assets are stale: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


def _write_all() -> int:
    WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
    for name, dark in (("meridian-day.jpg", False), ("meridian-night.jpg", True)):
        _render_wallpaper(dark=dark).save(
            WALLPAPER_DIR / name, format="JPEG", quality=92, optimize=True
        )

    GLYPH_DIR.mkdir(parents=True, exist_ok=True)
    for name, svg in render_glyphs().items():
        (GLYPH_DIR / name).write_text(svg, encoding="utf-8")

    for root_dir, folder, themerc, dark in (
        (LIGHT_THEME_ROOT, LIGHT_THEME_DIR, MERIDIAN_LIGHT_THEMERC, False),
        (DARK_THEME_ROOT, DARK_THEME_DIR, MERIDIAN_DARK_THEMERC, True),
    ):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "themerc").write_text(themerc, encoding="utf-8")
        for name, img in render_theme_buttons(dark=dark).items():
            img.save(folder / name, format="PNG", optimize=True)
        for rel, text in render_gtk_files(dark=dark).items():
            out_path = root_dir / rel
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8")
    for rel, text in render_icon_theme().items():
        out_path = ICON_THEME_ROOT / rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    return _check_all() if args.check else _write_all()


if __name__ == "__main__":
    raise SystemExit(main())
