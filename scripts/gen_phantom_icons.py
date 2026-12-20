#!/usr/bin/env python3
"""Generate original Noir-Comic icons, status glyphs, and GTK3/GTK4 theme for RiceBowl Phantom.

100% original geometric vector artwork using a strict 3-color comic-sticker palette:
obsidian (#0a0a0c), crisp white (#ffffff), and crimson (#d90416). No third-party logos,
characters, or copyrighted assets.
"""
from __future__ import annotations

import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICONS_DIR = ROOT / "assets" / "icons" / "RiceBowl-Phantom-Icons"
STATUS_DIR = ROOT / "assets" / "status" / "phantom"
THEME_DIR = ROOT / "assets" / "themes" / "RiceBowl-Phantom"

INK = "#0a0a0c"
CARD = "#141418"
WHITE = "#ffffff"
CRIMSON = "#d90416"
CRIMSON_HI = "#ff1f33"
MUTED = "#b8b8c0"


def _star_points(cx: float, cy: float, r_out: float, r_in: float, angle_deg: float = -18.0) -> str:
    pts = []
    for i in range(10):
        a = math.radians(angle_deg + i * 36.0)
        r = r_out if i % 2 == 0 else r_in
        pts.append(f"{cx + math.cos(a) * r:.1f},{cy + math.sin(a) * r:.1f}")
    return " ".join(pts)


def _sticker_svg(inner: str, *, tilt: float = -4.0, badge: bool = True, size: int = 64) -> str:
    star = (
        f'<polygon points="{_star_points(52, 13, 8.5, 3.3, 14)}" fill="{WHITE}" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>'
        f'<polygon points="{_star_points(52, 13, 5.2, 2.0, 14)}" fill="{CRIMSON}"/>'
        if badge
        else ""
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="{size}" height="{size}">'
        f'<g transform="rotate({tilt:.1f} 32 32)">'
        f'<polygon points="10,12 56,9 53,55 7,58" fill="{INK}" opacity="0.55" transform="translate(3,3)"/>'
        f'<polygon points="10,12 56,9 53,55 7,58" fill="{WHITE}" stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>'
        f'<polygon points="13,15 53,12 50.5,52 10.5,54.5" fill="{INK}"/>'
        f'<polygon points="13,47 51,44.5 50.5,52 10.5,54.5" fill="{CRIMSON}"/>'
        f"{inner}"
        f"</g>{star}</svg>\n"
    )


def _app_icons() -> dict[str, str]:
    return {
        "files": _sticker_svg(
            f'<path d="M18,24 H30 L33,28 H46 V43 H18 Z" fill="{WHITE}" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>'
            f'<rect x="18" y="30" width="28" height="13" fill="{CRIMSON}" stroke="{INK}" stroke-width="1.5"/>'
            f'<line x1="22" y1="35" x2="36" y2="35" stroke="{WHITE}" stroke-width="2.2"/>',
            tilt=-4.5,
        ),
        "terminal": _sticker_svg(
            f'<polyline points="20,25 30,33 20,41" fill="none" stroke="{CRIMSON_HI}" stroke-width="4.2" stroke-linecap="square" stroke-linejoin="miter"/>'
            f'<line x1="33" y1="41" x2="45" y2="41" stroke="{WHITE}" stroke-width="4.2" stroke-linecap="square"/>',
            tilt=3.5,
        ),
        "web-browser": _sticker_svg(
            f'<circle cx="32" cy="32" r="14" fill="none" stroke="{WHITE}" stroke-width="3"/>'
            f'<ellipse cx="32" cy="32" rx="6.5" ry="14" fill="none" stroke="{CRIMSON_HI}" stroke-width="2.4"/>'
            f'<line x1="18" y1="32" x2="46" y2="32" stroke="{WHITE}" stroke-width="2.2"/>'
            f'<polygon points="16,24 48,38 46,41 14,27" fill="{CRIMSON}" opacity="0.85"/>',
            tilt=-3.5,
        ),
        "settings": _sticker_svg(
            f'<circle cx="32" cy="32" r="11" fill="none" stroke="{WHITE}" stroke-width="5"/>'
            f'<circle cx="32" cy="32" r="5" fill="{CRIMSON}" stroke="{INK}" stroke-width="2"/>'
            f'<rect x="29" y="16" width="6" height="6" fill="{WHITE}"/>'
            f'<rect x="29" y="42" width="6" height="6" fill="{WHITE}"/>'
            f'<rect x="16" y="29" width="6" height="6" fill="{WHITE}"/>'
            f'<rect x="42" y="29" width="6" height="6" fill="{WHITE}"/>',
            tilt=4.0,
        ),
        "text-editor": _sticker_svg(
            f'<rect x="20" y="19" width="24" height="28" fill="{WHITE}" stroke="{INK}" stroke-width="2"/>'
            f'<line x1="24" y1="26" x2="40" y2="26" stroke="{INK}" stroke-width="2.6"/>'
            f'<line x1="24" y1="32" x2="40" y2="32" stroke="{INK}" stroke-width="2.6"/>'
            f'<line x1="24" y1="38" x2="34" y2="38" stroke="{CRIMSON}" stroke-width="3"/>'
            f'<polygon points="34,43 47,26 51,29 38,46" fill="{CRIMSON}" stroke="{INK}" stroke-width="1.5"/>',
            tilt=-3.0,
        ),
        "image-viewer": _sticker_svg(
            f'<rect x="18" y="21" width="28" height="22" fill="{WHITE}" stroke="{INK}" stroke-width="2"/>'
            f'<polygon points="20,41 29,29 36,37 40,33 44,41" fill="{INK}"/>'
            f'<circle cx="39" cy="27" r="3.5" fill="{CRIMSON}"/>',
            tilt=3.0,
        ),
        "calculator": _sticker_svg(
            f'<rect x="20" y="18" width="24" height="28" fill="{CARD}" stroke="{WHITE}" stroke-width="2"/>'
            f'<rect x="23" y="21" width="18" height="7" fill="{CRIMSON}"/>'
            f'<rect x="23" y="31" width="5" height="5" fill="{WHITE}"/>'
            f'<rect x="30" y="31" width="5" height="5" fill="{WHITE}"/>'
            f'<rect x="37" y="31" width="4" height="12" fill="{CRIMSON_HI}"/>'
            f'<rect x="23" y="38" width="12" height="5" fill="{WHITE}"/>',
            tilt=-4.0,
        ),
        "archive-manager": _sticker_svg(
            f'<rect x="19" y="21" width="26" height="23" fill="{WHITE}" stroke="{INK}" stroke-width="2"/>'
            f'<rect x="19" y="21" width="26" height="7" fill="{CRIMSON}"/>'
            f'<rect x="29" y="21" width="6" height="23" fill="{INK}"/>'
            f'<rect x="30.5" y="24" width="3" height="3" fill="{WHITE}"/>'
            f'<rect x="30.5" y="30" width="3" height="3" fill="{WHITE}"/>'
            f'<rect x="30.5" y="36" width="3" height="3" fill="{WHITE}"/>',
            tilt=2.5,
        ),
        "disk-usage": _sticker_svg(
            f'<path d="M32,32 L32,18 A14,14 0 0,1 45,38 Z" fill="{CRIMSON_HI}" stroke="{INK}" stroke-width="2"/>'
            f'<path d="M32,32 L45,38 A14,14 0 1,1 32,18 Z" fill="{WHITE}" stroke="{INK}" stroke-width="2"/>'
            f'<circle cx="32" cy="32" r="5" fill="{INK}"/>',
            tilt=-3.5,
        ),
        "system-monitor": _sticker_svg(
            f'<polyline points="17,35 24,35 28,22 33,43 38,28 42,35 47,35" fill="none" stroke="{CRIMSON_HI}" stroke-width="3.6" stroke-linejoin="miter"/>'
            f'<line x1="17" y1="43" x2="47" y2="43" stroke="{WHITE}" stroke-width="2"/>',
            tilt=4.0,
        ),
        "applications": _sticker_svg(
            f'<polygon points="{_star_points(32, 31, 14, 5.5, -18)}" fill="{CRIMSON_HI}" stroke="{WHITE}" stroke-width="2.4" stroke-linejoin="round"/>',
            tilt=-5.0,
            badge=False,
        ),
        "lock": _sticker_svg(
            f'<path d="M24,31 V25 A8,8 0 0,1 40,25 V31" fill="none" stroke="{WHITE}" stroke-width="4"/>'
            f'<rect x="20" y="31" width="24" height="15" fill="{CRIMSON}" stroke="{WHITE}" stroke-width="2"/>'
            f'<circle cx="32" cy="38.5" r="2.6" fill="{INK}"/>',
            tilt=-2.5,
        ),
        "logout": _sticker_svg(
            f'<rect x="19" y="20" width="14" height="24" fill="none" stroke="{WHITE}" stroke-width="3"/>'
            f'<polyline points="35,24 45,32 35,40" fill="none" stroke="{CRIMSON_HI}" stroke-width="3.8" stroke-linejoin="miter"/>'
            f'<line x1="27" y1="32" x2="44" y2="32" stroke="{CRIMSON_HI}" stroke-width="3.8"/>',
            tilt=3.0,
        ),
        "multimedia-player": _sticker_svg(
            f'<polygon points="23,19 46,32 23,45" fill="{CRIMSON_HI}" stroke="{WHITE}" stroke-width="2.4" stroke-linejoin="round"/>'
            f'<rect x="19" y="19" width="3" height="26" fill="{WHITE}"/>',
            tilt=-3.5,
        ),
        "code": _sticker_svg(
            f'<polyline points="26,23 17,32 26,41" fill="none" stroke="{WHITE}" stroke-width="3.4" stroke-linecap="square"/>'
            f'<polyline points="38,23 47,32 38,41" fill="none" stroke="{WHITE}" stroke-width="3.4" stroke-linecap="square"/>'
            f'<line x1="35" y1="20" x2="29" y2="44" stroke="{CRIMSON_HI}" stroke-width="3.4"/>',
            tilt=3.0,
        ),
        "internet-chat": _sticker_svg(
            f'<polygon points="17,20 47,20 45,38 29,38 21,46 23,38 17,38" fill="{WHITE}" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>'
            f'<rect x="23" y="26" width="18" height="3" fill="{CRIMSON}"/>'
            f'<rect x="23" y="32" width="12" height="3" fill="{INK}"/>',
            tilt=-3.0,
        ),
        "internet-mail": _sticker_svg(
            f'<rect x="17" y="22" width="30" height="22" fill="{WHITE}" stroke="{INK}" stroke-width="2"/>'
            f'<polyline points="17,22 32,35 47,22" fill="none" stroke="{CRIMSON}" stroke-width="3.4" stroke-linejoin="round"/>',
            tilt=2.5,
        ),
        "package-x-generic": _sticker_svg(
            f'<polygon points="32,17 47,25 47,41 32,49 17,41 17,25" fill="{WHITE}" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>'
            f'<polygon points="32,17 47,25 32,33 17,25" fill="{CRIMSON}"/>'
            f'<line x1="32" y1="33" x2="32" y2="49" stroke="{INK}" stroke-width="2.4"/>',
            tilt=-2.5,
        ),
    }


def _place_icons() -> dict[str, str]:
    return {
        "folder": _sticker_svg(
            f'<path d="M17,24 H29 L33,28 H47 V44 H17 Z" fill="{WHITE}" stroke="{INK}" stroke-width="2"/>'
            f'<polygon points="17,31 47,29 47,44 17,44" fill="{CRIMSON}"/>',
            tilt=-3.5,
        ),
        "computer": _sticker_svg(
            f'<rect x="18" y="20" width="28" height="19" fill="{CARD}" stroke="{WHITE}" stroke-width="2.6"/>'
            f'<polygon points="20,22 38,22 28,37 20,37" fill="{CRIMSON}" opacity="0.85"/>'
            f'<rect x="26" y="41" width="12" height="3.5" fill="{WHITE}"/>',
            tilt=2.5,
        ),
        "user-trash": _sticker_svg(
            f'<polygon points="22,25 42,25 39,45 25,45" fill="{WHITE}" stroke="{INK}" stroke-width="2"/>'
            f'<line x1="19" y1="22" x2="45" y2="22" stroke="{CRIMSON_HI}" stroke-width="3.5"/>'
            f'<line x1="28" y1="29" x2="29" y2="41" stroke="{INK}" stroke-width="2"/>'
            f'<line x1="36" y1="29" x2="35" y2="41" stroke="{INK}" stroke-width="2"/>',
            tilt=-2.5,
        ),
        "user-trash-full": _sticker_svg(
            f'<polygon points="22,26 42,26 39,45 25,45" fill="{CRIMSON}" stroke="{WHITE}" stroke-width="2"/>'
            f'<polygon points="23,24 31,17 37,22 41,19 42,26 22,26" fill="{WHITE}" stroke="{INK}" stroke-width="1.5"/>'
            f'<line x1="19" y1="25" x2="45" y2="25" stroke="{WHITE}" stroke-width="2.5"/>',
            tilt=3.5,
        ),
        "user-home": _sticker_svg(
            f'<polygon points="18,32 32,19 46,32 42,32 42,44 22,44 22,32" fill="{WHITE}" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>'
            f'<rect x="29" y="34" width="6" height="10" fill="{CRIMSON}"/>',
            tilt=-3.0,
        ),
    }


def _status_icons() -> dict[str, str]:
    def wrap(body: str) -> str:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">'
            f"{body}</svg>\n"
        )

    return {
        "wifi": wrap(
            f'<path d="M2,8 A16,16 0 0,1 22,8" fill="none" stroke="{WHITE}" stroke-width="2.5" stroke-linecap="square"/>'
            f'<path d="M5.5,12 A11,11 0 0,1 18.5,12" fill="none" stroke="{WHITE}" stroke-width="2.5" stroke-linecap="square"/>'
            f'<path d="M9,16 A6,6 0 0,1 15,16" fill="none" stroke="{CRIMSON_HI}" stroke-width="2.5" stroke-linecap="square"/>'
            f'<polygon points="12,17.5 14.5,20 12,22.5 9.5,20" fill="{WHITE}"/>'
        ),
        "bluetooth": wrap(
            f'<polyline points="7,7 17,16 12,21 12,3 17,8 7,17" fill="none" stroke="{WHITE}" stroke-width="2.3" stroke-linejoin="miter"/>'
            f'<circle cx="17" cy="8" r="1.8" fill="{CRIMSON_HI}"/>'
        ),
        "volume": wrap(
            f'<polygon points="3,9 8,9 14,4 14,20 8,15 3,15" fill="{WHITE}"/>'
            f'<path d="M17,8.5 A5,5 0 0,1 17,15.5" fill="none" stroke="{CRIMSON_HI}" stroke-width="2.4"/>'
            f'<path d="M19.5,5.5 A9,9 0 0,1 19.5,18.5" fill="none" stroke="{WHITE}" stroke-width="2"/>'
        ),
        "battery": wrap(
            f'<rect x="2" y="7" width="17" height="10" fill="none" stroke="{WHITE}" stroke-width="2.2"/>'
            f'<rect x="19" y="10" width="3" height="4" fill="{WHITE}"/>'
            f'<rect x="4.5" y="9.5" width="4" height="5" fill="{CRIMSON_HI}"/>'
            f'<rect x="9.5" y="9.5" width="4" height="5" fill="{WHITE}"/>'
            f'<rect x="14.5" y="9.5" width="2.5" height="5" fill="{WHITE}"/>'
        ),
        "search": wrap(
            f'<circle cx="10.5" cy="10.5" r="6" fill="none" stroke="{WHITE}" stroke-width="2.4"/>'
            f'<line x1="15" y1="15" x2="21" y2="21" stroke="{CRIMSON_HI}" stroke-width="3"/>'
        ),
        "notifications": wrap(
            f'<path d="M6,16 V11 A6,6 0 0,1 18,11 V16 L20,18 H4 Z" fill="{WHITE}"/>'
            f'<circle cx="12" cy="20" r="2" fill="{CRIMSON_HI}"/>'
        ),
        "launcher": wrap(
            f'<polygon points="{_star_points(12, 12, 10, 4, -18)}" fill="{CRIMSON_HI}" stroke="{WHITE}" stroke-width="1.6"/>'
        ),
        "power": wrap(
            f'<path d="M6.5,7 A8,8 0 1,0 17.5,7" fill="none" stroke="{WHITE}" stroke-width="2.4"/>'
            f'<line x1="12" y1="3" x2="12" y2="12" stroke="{CRIMSON_HI}" stroke-width="2.8"/>'
        ),
    }


GTK_CSS = """/* RiceBowl Phantom — original Noir-Comic GTK3/GTK4 theme (MIT). */
@define-color theme_bg_color #0a0a0c;
@define-color theme_fg_color #ffffff;
@define-color theme_base_color #141418;
@define-color theme_text_color #ffffff;
@define-color theme_selected_bg_color #d90416;
@define-color theme_selected_fg_color #ffffff;
@define-color accent_bg_color #d90416;
@define-color accent_fg_color #ffffff;
@define-color accent_color #ff1f33;
@define-color window_bg_color #0a0a0c;
@define-color window_fg_color #ffffff;
@define-color view_bg_color #141418;
@define-color view_fg_color #ffffff;
@define-color headerbar_bg_color #0a0a0c;
@define-color headerbar_fg_color #ffffff;
@define-color card_bg_color #141418;
@define-color card_fg_color #ffffff;
@define-color popover_bg_color #0a0a0c;
@define-color popover_fg_color #ffffff;
@define-color borders #ffffff;

window, dialog, .background {
    background-color: #0a0a0c;
    color: #ffffff;
}

headerbar, .titlebar {
    background-color: #0a0a0c;
    color: #ffffff;
    border-bottom: 3px solid #d90416;
    box-shadow: inset 0 -1px 0 #ffffff;
}

button {
    background-color: #141418;
    color: #ffffff;
    border: 2px solid #ffffff;
    border-radius: 0;
    font-weight: 700;
}

button:hover, button:focus {
    background-color: #d90416;
    color: #ffffff;
    border-color: #ffffff;
}

button:active, button:checked {
    background-color: #ffffff;
    color: #0a0a0c;
    border-color: #d90416;
}

entry, textview, treeview, list, listview {
    background-color: #141418;
    color: #ffffff;
    border: 1px solid #b8b8c0;
    border-radius: 0;
}

entry:focus {
    border-color: #d90416;
}

row:selected, treeview:selected, .view:selected, selection {
    background-color: #d90416;
    color: #ffffff;
}

switch {
    background-color: #141418;
    border: 2px solid #ffffff;
    border-radius: 0;
}

switch:checked {
    background-color: #d90416;
    border-color: #ffffff;
}

switch slider {
    background-color: #ffffff;
    border-radius: 0;
}

scrollbar slider {
    background-color: #d90416;
    border-radius: 0;
}

menu, popover, .menu {
    background-color: #0a0a0c;
    color: #ffffff;
    border: 2px solid #ffffff;
    border-radius: 0;
}

menuitem:hover, modelbutton:hover {
    background-color: #d90416;
    color: #ffffff;
}

notebook > header tab {
    background-color: #141418;
    color: #b8b8c0;
    border: 1px solid #44444c;
    border-radius: 0;
    font-weight: 700;
}

notebook > header tab:checked {
    background-color: #d90416;
    color: #ffffff;
    border-color: #ffffff;
}

progressbar trough, scale trough {
    background-color: #2b2b32;
    border: 1px solid #ffffff;
    border-radius: 0;
}

progressbar progress, scale highlight {
    background-color: #d90416;
    border-radius: 0;
}
"""

INDEX_THEME_ICONS = """[Icon Theme]
Name=RiceBowl-Phantom-Icons
Comment=Original Noir-Comic sticker icon theme for RiceBowl Phantom
Inherits=Papirus-Dark,Adwaita,hicolor
Directories=scalable/apps,scalable/places

[scalable/apps]
Size=64
MinSize=16
MaxSize=256
Type=Scalable
Context=Applications

[scalable/places]
Size=64
MinSize=16
MaxSize=256
Type=Scalable
Context=Places
"""

INDEX_THEME_GTK = """[Desktop Entry]
Type=X-GNOME-Metatheme
Name=RiceBowl-Phantom
Comment=Original Noir-Comic dark GTK theme for RiceBowl Phantom
Encoding=UTF-8

[X-GNOME-Metatheme]
GtkTheme=RiceBowl-Phantom
IconTheme=RiceBowl-Phantom-Icons
CursorTheme=RiceBowl-Phantom-Cursors
"""


def main() -> int:
    apps_dir = ICONS_DIR / "scalable" / "apps"
    places_dir = ICONS_DIR / "scalable" / "places"
    apps_dir.mkdir(parents=True, exist_ok=True)
    places_dir.mkdir(parents=True, exist_ok=True)
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    (THEME_DIR / "gtk-3.0").mkdir(parents=True, exist_ok=True)
    (THEME_DIR / "gtk-4.0").mkdir(parents=True, exist_ok=True)

    apps = _app_icons()
    # Alias Riceware & common freedesktop app names to original Phantom stickers.
    aliases = {
        "ricefield": "files",
        "system-file-manager": "files",
        "ricepaper": "text-editor",
        "riceview": "image-viewer",
        "ricecalc": "calculator",
        "accessories-calculator": "calculator",
        "ricebale": "archive-manager",
        "ricesack": "disk-usage",
        "taskotto": "system-monitor",
        "utilities-system-monitor": "system-monitor",
        "utilities-terminal": "terminal",
        "foot": "terminal",
        "kitty": "terminal",
        "alacritty": "terminal",
        "firefox": "web-browser",
        "chromium": "web-browser",
        "google-chrome": "web-browser",
        "preferences-system": "settings",
        "ricebowl-settings": "settings",
        "vlc": "multimedia-player",
        "discord": "internet-chat",
        "gimp": "image-viewer",
        "steam": "applications",
        "application-x-executable": "applications",
        "text-x-generic": "text-editor",
        "image-x-generic": "image-viewer",
        "audio-x-generic": "multimedia-player",
        "video-x-generic": "multimedia-player",
        "user-desktop": "files",
    }
    for name, svg in apps.items():
        (apps_dir / f"{name}.svg").write_text(svg, encoding="utf-8")
    for alias, target in aliases.items():
        (apps_dir / f"{alias}.svg").write_text(apps[target], encoding="utf-8")
    for name, svg in _place_icons().items():
        (places_dir / f"{name}.svg").write_text(svg, encoding="utf-8")
    (ICONS_DIR / "index.theme").write_text(INDEX_THEME_ICONS, encoding="utf-8")
    (ICONS_DIR / "PROVENANCE.md").write_text(
        "# Provenance\n\n"
        "Original Noir-Comic geometric sticker SVGs, status glyphs and GTK3/GTK4 theme "
        "generated in-repo by `scripts/gen_phantom_icons.py` (MIT). "
        "No third-party logos, characters or copyrighted assets.\n",
        encoding="utf-8",
    )

    for name, svg in _status_icons().items():
        (STATUS_DIR / f"{name}.svg").write_text(svg, encoding="utf-8")

    (THEME_DIR / "index.theme").write_text(INDEX_THEME_GTK, encoding="utf-8")
    (THEME_DIR / "gtk-3.0" / "gtk.css").write_text(GTK_CSS, encoding="utf-8")
    (THEME_DIR / "gtk-4.0" / "gtk.css").write_text(GTK_CSS, encoding="utf-8")

    print(
        f"Generated {len(apps) + len(aliases)} app icons, {len(_place_icons())} place icons, "
        f"{len(_status_icons())} status icons, and GTK3/GTK4 theme."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
