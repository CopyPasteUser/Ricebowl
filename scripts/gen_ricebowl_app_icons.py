#!/usr/bin/env python3
"""Generate original 4-style application icons for RiceBowl utilities and Riceware apps.

100% original geometric vector artwork authored in-repo (MIT licence). Every SVG
uses ``viewBox="0 0 64 64"`` with zero ``<text>``, ``<use>``, ``<image>``,
``<script>``, ``<foreignObject>``, ``href``, ``data:``, or ``base64`` content.

Existing icons owned by ``scripts/build_meridian_assets.py`` (``ricebowl-settings.svg``)
and ``scripts/gen_phantom_icons.py`` (``ricebowl-settings.svg`` and the 7 Riceware SVGs)
are intentionally skipped so each file has exactly one generator.

Usage:
    python3 scripts/gen_ricebowl_app_icons.py          # write all owned SVGs
    python3 scripts/gen_ricebowl_app_icons.py --check  # exit 1 if any file differs
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICONS_ROOT = ROOT / "assets" / "icons"

MERIDIAN_DIR = ICONS_ROOT / "RiceBowl-Meridian-Icons" / "scalable" / "apps"
COBALT_DIR = ICONS_ROOT / "RiceHub-Ten-Penguin" / "scalable" / "apps"
LUNA_DIR = ICONS_ROOT / "RiceHub-Luna-Icons" / "scalable" / "apps"
PHANTOM_DIR = ICONS_ROOT / "RiceBowl-Phantom-Icons" / "scalable" / "apps"

# All 15 RiceBowl + Riceware application icons.
ALL_STEMS: tuple[str, ...] = (
    # Built-in RiceBowl utilities (8)
    "ricebowl-clock",
    "ricebowl-color-picker",
    "ricebowl-font-viewer",
    "ricebowl-welcome",
    "ricebowl-screenshot",
    "ricebowl-clip",
    "ricebowl-emoji",
    "ricebowl-settings",
    # Riceware suite (7)
    "ricefield",
    "taskotto",
    "ricepaper",
    "riceview",
    "ricecalc",
    "ricebale",
    "ricesack",
)

# Owned by other generators (never overwritten here).
MERIDIAN_SKIP = frozenset({"ricebowl-settings"})
PHANTOM_SKIP = frozenset({
    "ricebowl-settings",
    "ricefield",
    "taskotto",
    "ricepaper",
    "riceview",
    "ricecalc",
    "ricebale",
    "ricesack",
})


def _star_points(cx: float, cy: float, r_out: float, r_in: float, angle_deg: float = -18.0) -> str:
    pts = []
    for i in range(10):
        a = math.radians(angle_deg + i * 36.0)
        r = r_out if i % 2 == 0 else r_in
        pts.append(f"{cx + math.cos(a) * r:.1f},{cy + math.sin(a) * r:.1f}")
    return " ".join(pts)


# ---------------------------------------------------------------------------
# Color palettes per icon across styles
# ---------------------------------------------------------------------------
# (meridian_top, meridian_bot, cobalt_bg, cobalt_accent, luna_top, luna_mid, luna_bot, luna_stroke)
PALETTES: dict[str, tuple[str, str, str, str, str, str, str, str]] = {
    "ricebowl-clock": ("#ff9f43", "#d64526", "#d83b01", "#ffb900", "#fff4c2", "#f5a623", "#c9580e", "#7a3006"),
    "ricebowl-color-picker": ("#c471ed", "#6236ff", "#8764b8", "#00cc6a", "#f2dcff", "#9b64e8", "#552ca6", "#311666"),
    "ricebowl-font-viewer": ("#5c6b7f", "#242b38", "#3a4556", "#0099bc", "#f2f5fa", "#98adc9", "#4f6787", "#2c3d54"),
    "ricebowl-welcome": ("#38bdf8", "#0b63e5", "#0078d7", "#ffd866", "#d9f3ff", "#49a6f5", "#1557b0", "#0c3570"),
    "ricebowl-screenshot": ("#2dd4bf", "#0d7377", "#0099bc", "#e3008c", "#d6fff9", "#37bfb0", "#0c756c", "#064741"),
    "ricebowl-clip": ("#f6b73c", "#b86d10", "#ca5010", "#ffe08a", "#fff3cc", "#eab85c", "#a36818", "#5c390a"),
    "ricebowl-emoji": ("#ffe066", "#f08c00", "#e69f00", "#e74856", "#fff8cc", "#ffd23f", "#d48400", "#7d4b00"),
    "ricebowl-settings": ("#9aa3b5", "#4d5668", "#4c4a48", "#0078d7", "#f0f5fc", "#7ba6d9", "#2459a6", "#143769"),
    "ricefield": ("#62b6ff", "#2468e8", "#0063b1", "#50b8ff", "#fff0a8", "#f3be36", "#c98512", "#7a4e05"),
    "taskotto": ("#34d399", "#065f46", "#107c10", "#6ccb5f", "#d6ffe6", "#3bc46c", "#147a38", "#0a4720"),
    "ricepaper": ("#60a5fa", "#1d4ed8", "#2b579a", "#78b4ff", "#e8f2ff", "#5c96e6", "#1c4ea6", "#102f66"),
    "riceview": ("#fb923c", "#ea580c", "#e74856", "#ffb900", "#ffe8d6", "#ff944d", "#cc4318", "#7a2308"),
    "ricecalc": ("#4ade80", "#15803d", "#1e7145", "#a3e635", "#e2ffe8", "#4dbf6b", "#187834", "#0b421b"),
    "ricebale": ("#a78bfa", "#5b21b6", "#5c2d91", "#c4b5fd", "#f0e6ff", "#9466d9", "#4f2694", "#2e125c"),
    "ricesack": ("#f59e0b", "#b45309", "#8e562e", "#fbbf24", "#ffefc9", "#d9923f", "#8f5116", "#542c08"),
}

# Tilt angle for Phantom stickers
PHANTOM_TILTS: dict[str, float] = {
    "ricebowl-clock": -3.5,
    "ricebowl-color-picker": 3.5,
    "ricebowl-font-viewer": -3.0,
    "ricebowl-welcome": 3.0,
    "ricebowl-screenshot": -4.0,
    "ricebowl-clip": 3.5,
    "ricebowl-emoji": -3.0,
}


# ---------------------------------------------------------------------------
# Pure geometric glyphs (64x64 coordinate space, centered roughly around 32,32)
# ---------------------------------------------------------------------------
def _glyph(stem: str, mode: str) -> str:
    """Return crisp geometric SVG markup for ``stem`` in style ``mode``."""
    is_phantom = mode == "phantom"
    ink = "#0a0a0c"
    fg = "#ffffff"
    acc = "#ff1f33" if is_phantom else "#ffd866"
    sub = "#d90416" if is_phantom else "rgba(255,255,255,0.45)"

    if stem == "ricebowl-clock":
        return (
            f'<circle cx="32" cy="32" r="16" fill="{ink if is_phantom else "none"}" stroke="{fg}" stroke-width="3.2"/>'
            f'<circle cx="32" cy="18.8" r="1.4" fill="{fg}"/>'
            f'<circle cx="32" cy="45.2" r="1.4" fill="{fg}"/>'
            f'<circle cx="18.8" cy="32" r="1.4" fill="{fg}"/>'
            f'<circle cx="45.2" cy="32" r="1.4" fill="{fg}"/>'
            f'<path d="M32 32V22" fill="none" stroke="{fg}" stroke-width="3.2" stroke-linecap="round"/>'
            f'<path d="M32 32L40 36.5" fill="none" stroke="{acc}" stroke-width="2.8" stroke-linecap="round"/>'
            f'<circle cx="32" cy="32" r="2.4" fill="{acc}"/>'
        )
    if stem == "ricebowl-color-picker":
        c1 = "#ff1f33" if is_phantom else "#ff5f56"
        c2 = "#ffffff" if is_phantom else "#34d399"
        c3 = "#d90416" if is_phantom else "#38bdf8"
        return (
            f'<circle cx="24" cy="38" r="8.5" fill="{c1}" stroke="{fg}" stroke-width="1.8"/>'
            f'<circle cx="40" cy="38" r="8.5" fill="{c2}" stroke="{fg}" stroke-width="1.8"/>'
            f'<circle cx="32" cy="24" r="8.5" fill="{c3}" stroke="{fg}" stroke-width="1.8"/>'
            f'<path d="M40 16l8 8-3 3-8-8z" fill="{fg}"/>'
            f'<path d="M29 36l9-9 4 4-9 9-5 1z" fill="{fg}" stroke="{ink}" stroke-width="1.2" stroke-linejoin="round"/>'
        )
    if stem == "ricebowl-font-viewer":
        # Pure geometric 'Aa' letterforms (no <text> tag).
        return (
            f'<path d="M16 44L25 20h4l9 24h-4.6l-2-5.6H21.6l-2 5.6zm7-9.6h7.2L26.6 24.8z" fill="{fg}"/>'
            f'<circle cx="43.5" cy="37" r="6.2" fill="none" stroke="{acc if is_phantom else fg}" stroke-width="3.6"/>'
            f'<rect x="47.8" y="30.2" width="3.8" height="13.8" rx="1.2" fill="{acc if is_phantom else fg}"/>'
        )
    if stem == "ricebowl-welcome":
        # Original stylized RiceBowl mark + rising star sparkle.
        return (
            f'<path d="M15 33h34c0 9.5-7.6 15.5-17 15.5S15 42.5 15 33z" fill="{fg}"/>'
            f'<rect x="23" y="47" width="18" height="3.2" rx="1.5" fill="{fg}"/>'
            f'<path d="M18 31c1-6 6-9 14-9s13 3 14 9z" fill="{acc if is_phantom else "#fff7d6"}" stroke="{fg}" stroke-width="1.5"/>'
            f'<polygon points="{_star_points(32, 16, 5.2, 2.1, -18)}" fill="{acc}"/>'
        )
    if stem == "ricebowl-screenshot":
        # Viewfinder brackets + camera shutter ring.
        return (
            f'<path d="M15 24v-7h7M49 24v-7h-7M15 40v7h7M49 40v7h-7" fill="none" stroke="{fg}" stroke-width="3.4" stroke-linecap="square" stroke-linejoin="miter"/>'
            f'<circle cx="32" cy="32" r="9.5" fill="none" stroke="{fg}" stroke-width="3"/>'
            f'<circle cx="32" cy="32" r="4.5" fill="{acc}"/>'
        )
    if stem == "ricebowl-clip":
        # Clipboard + stacked history lines.
        return (
            f'<rect x="18" y="18" width="28" height="32" rx="3" fill="{fg}"/>'
            f'<rect x="24" y="13" width="16" height="8" rx="2.5" fill="{acc if is_phantom else "#e5e7eb"}" stroke="{ink}" stroke-width="1.6"/>'
            f'<rect x="23" y="27" width="18" height="3" rx="1.2" fill="{sub}"/>'
            f'<rect x="23" y="34" width="14" height="3" rx="1.2" fill="{ink}" opacity="0.65"/>'
            f'<rect x="23" y="41" width="11" height="3" rx="1.2" fill="{ink}" opacity="0.45"/>'
        )
    if stem == "ricebowl-emoji":
        # Expressive geometric smiley badge.
        face_fill = fg
        eye_fill = ink
        mouth = acc if is_phantom else ink
        return (
            f'<circle cx="32" cy="32" r="16.5" fill="{face_fill}" stroke="{ink}" stroke-width="1.8"/>'
            f'<circle cx="26" cy="27.5" r="2.6" fill="{eye_fill}"/>'
            f'<circle cx="38" cy="27.5" r="2.6" fill="{eye_fill}"/>'
            f'<path d="M23.5 35.5c2.2 6 14.8 6 17 0" fill="none" stroke="{mouth}" stroke-width="3.2" stroke-linecap="round"/>'
        )
    if stem == "ricebowl-settings":
        # Clean 8-tooth gear.
        return (
            f'<circle cx="32" cy="32" r="8.5" fill="none" stroke="{fg}" stroke-width="4.2"/>'
            f'<g stroke="{fg}" stroke-width="5.2" stroke-linecap="round">'
            f'<path d="M32 14v5M32 45v5M14 32h5M45 32h5M19.3 19.3l3.6 3.6M41.1 41.1l3.6 3.6M44.7 19.3l-3.6 3.6M22.9 41.1l-3.6 3.6"/>'
            f'</g>'
        )
    if stem == "ricefield":
        # Layered folder with crisp accent tab.
        return (
            f'<path d="M12 22c0-2.5 2-4.5 4.5-4.5H27l4 4.5h16.5c2.5 0 4.5 2 4.5 4.5v2H12z" fill="{sub}"/>'
            f'<rect x="12" y="25" width="40" height="23" rx="4" fill="{fg}"/>'
            f'<rect x="18" y="31" width="16" height="3" rx="1.5" fill="{ink}" opacity="0.28"/>'
        )
    if stem == "taskotto":
        # Live activity pulse wave inside monitor frame.
        return (
            f'<rect x="13" y="16" width="38" height="26" rx="3.5" fill="none" stroke="{fg}" stroke-width="3"/>'
            f'<path d="M17 31h6l3.5-8 5 14 4-9 2.5 3h9" fill="none" stroke="{fg}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<rect x="24" y="45" width="16" height="3.2" rx="1.5" fill="{fg}"/>'
        )
    if stem == "ricepaper":
        # Document sheet with crisp lines + folded corner.
        return (
            f'<path d="M18 13h20l10 10v28H18z" fill="{fg}"/>'
            f'<path d="M38 13v10h10z" fill="{ink}" opacity="0.2"/>'
            f'<rect x="23" y="28" width="19" height="2.8" rx="1.2" fill="{ink}" opacity="0.55"/>'
            f'<rect x="23" y="34" width="19" height="2.8" rx="1.2" fill="{ink}" opacity="0.45"/>'
            f'<rect x="23" y="40" width="13" height="2.8" rx="1.2" fill="{ink}" opacity="0.35"/>'
        )
    if stem == "riceview":
        # Landscape photo card with sun & peaks.
        return (
            f'<rect x="13" y="16" width="38" height="32" rx="4" fill="{fg}"/>'
            f'<circle cx="41" cy="25.5" r="4" fill="#f59e0b"/>'
            f'<path d="M15 44l10-12 8 8 6-6 10 10z" fill="#0f766e"/>'
        )
    if stem == "ricecalc":
        # Compact 2x2/grid spreadsheet + header bar.
        return (
            f'<rect x="14" y="16" width="36" height="32" rx="3" fill="{fg}"/>'
            f'<rect x="14" y="16" width="36" height="8" rx="3" fill="#15803d"/>'
            f'<rect x="14" y="21" width="36" height="3" fill="#15803d"/>'
            f'<path d="M26 24v24M38 24v24M14 32h36M14 40h36" fill="none" stroke="#15803d" stroke-width="1.8" opacity="0.55"/>'
        )
    if stem == "ricebale":
        # Bound archive crate with zipper/strap.
        return (
            f'<rect x="15" y="16" width="34" height="32" rx="4" fill="{fg}"/>'
            f'<rect x="15" y="16" width="34" height="10" rx="4" fill="{ink}" opacity="0.22"/>'
            f'<rect x="28" y="16" width="8" height="32" fill="{ink}" opacity="0.72"/>'
            f'<rect x="30" y="20" width="4" height="3.5" rx="1" fill="{fg}"/>'
            f'<rect x="30" y="27" width="4" height="3.5" rx="1" fill="{fg}"/>'
            f'<rect x="30" y="34" width="4" height="3.5" rx="1" fill="{fg}"/>'
        )
    if stem == "ricesack":
        # Tied package/software pouch.
        return (
            f'<path d="M24 19l8-4 8 4-3 5H27z" fill="{fg}"/>'
            f'<rect x="22" y="23" width="20" height="3.2" rx="1.5" fill="{ink}" opacity="0.45"/>'
            f'<path d="M21 26h22c4 5 7 10 7 16 0 4.5-3.5 7-8 7H22c-4.5 0-8-2.5-8-7 0-6 3-11 7-16z" fill="{fg}"/>'
            f'<circle cx="32" cy="37.5" r="5" fill="{ink}" opacity="0.18"/>'
            f'<path d="M29.5 37.5l2 2 4-4" fill="none" stroke="{ink}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" opacity="0.7"/>'
        )
    raise ValueError(f"Unknown icon stem: {stem}")


# ---------------------------------------------------------------------------
# Style wrappers
# ---------------------------------------------------------------------------
def render_meridian(stem: str) -> str:
    top, bot = PALETTES[stem][0], PALETTES[stem][1]
    inner = _glyph(stem, "meridian")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">\n'
        '  <defs>\n'
        '    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{top}"/>\n'
        f'      <stop offset="100%" stop-color="{bot}"/>\n'
        '    </linearGradient>\n'
        '    <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0" stop-color="#ffffff" stop-opacity="0.30"/>\n'
        '      <stop offset="1" stop-color="#ffffff" stop-opacity="0"/>\n'
        '    </linearGradient>\n'
        '    <clipPath id="plate"><rect x="4" y="4" width="56" height="56" rx="13.5"/></clipPath>\n'
        '  </defs>\n'
        '  <rect x="4" y="5" width="56" height="56" rx="13.5" fill="#000000" fill-opacity="0.18"/>\n'
        '  <rect x="4" y="4" width="56" height="56" rx="13.5" fill="url(#bg)"/>\n'
        '  <g clip-path="url(#plate)"><rect x="4" y="4" width="56" height="25" fill="url(#gloss)"/></g>\n'
        '  <rect x="4.75" y="4.75" width="54.5" height="54.5" rx="12.75" fill="none" stroke="rgba(255,255,255,0.32)" stroke-width="1.5"/>\n'
        f'  {inner}\n'
        '</svg>\n'
    )


def render_cobalt(stem: str) -> str:
    bg, accent = PALETTES[stem][2], PALETTES[stem][3]
    inner = _glyph(stem, "cobalt")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">\n'
        f'  <rect x="4" y="4" width="56" height="56" fill="{bg}"/>\n'
        f'  <rect x="4" y="55" width="56" height="5" fill="{accent}"/>\n'
        '  <polygon points="46,4 60,4 60,18" fill="#ffffff" fill-opacity="0.16"/>\n'
        f'  {inner}\n'
        '</svg>\n'
    )


def render_luna(stem: str) -> str:
    top, mid, bot, stroke = PALETTES[stem][4:8]
    inner = _glyph(stem, "luna")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">\n'
        '  <defs>\n'
        '    <radialGradient id="sh" cx="0.5" cy="0.5" r="0.5">\n'
        '      <stop offset="0" stop-color="#000000" stop-opacity="0.36"/>\n'
        '      <stop offset="1" stop-color="#000000" stop-opacity="0"/>\n'
        '    </radialGradient>\n'
        '    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{top}"/>\n'
        f'      <stop offset="48%" stop-color="{mid}"/>\n'
        f'      <stop offset="100%" stop-color="{bot}"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
        '  <ellipse cx="32" cy="57.5" rx="22" ry="3.8" fill="url(#sh)"/>\n'
        f'  <rect x="5" y="5" width="54" height="52" rx="10" fill="url(#bg)" stroke="{stroke}" stroke-width="2.2"/>\n'
        '  <path d="M10 13Q32 4 54 13" fill="none" stroke="#ffffff" stroke-width="3.2" stroke-linecap="round" opacity="0.62"/>\n'
        f'  {inner}\n'
        '</svg>\n'
    )


def render_phantom(stem: str) -> str:
    tilt = PHANTOM_TILTS.get(stem, -3.5)
    inner = _glyph(stem, "phantom")
    star = (
        f'<polygon points="{_star_points(52, 13, 8.5, 3.3, 14)}" fill="#ffffff" stroke="#0a0a0c" stroke-width="2" stroke-linejoin="round"/>'
        f'<polygon points="{_star_points(52, 13, 5.2, 2.0, 14)}" fill="#d90416"/>'
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">\n'
        f'  <g transform="rotate({tilt:.1f} 32 32)">\n'
        '    <polygon points="10,12 56,9 53,55 7,58" fill="#0a0a0c" opacity="0.55" transform="translate(3,3)"/>\n'
        '    <polygon points="10,12 56,9 53,55 7,58" fill="#ffffff" stroke="#0a0a0c" stroke-width="3" stroke-linejoin="round"/>\n'
        '    <polygon points="13,15 53,12 50.5,52 10.5,54.5" fill="#0a0a0c"/>\n'
        '    <polygon points="13,47 51,44.5 50.5,52 10.5,54.5" fill="#d90416"/>\n'
        f'    {inner}\n'
        '  </g>\n'
        f'  {star}\n'
        '</svg>\n'
    )


def build_outputs() -> dict[Path, str]:
    """Return mapping of absolute output path -> exact SVG text."""
    out: dict[Path, str] = {}
    for stem in ALL_STEMS:
        if stem not in MERIDIAN_SKIP:
            out[MERIDIAN_DIR / f"{stem}.svg"] = render_meridian(stem)
        out[COBALT_DIR / f"{stem}.svg"] = render_cobalt(stem)
        out[LUNA_DIR / f"{stem}.svg"] = render_luna(stem)
        if stem not in PHANTOM_SKIP:
            out[PHANTOM_DIR / f"{stem}.svg"] = render_phantom(stem)
    return out


def owned_relpaths() -> frozenset[str]:
    return frozenset(p.relative_to(ROOT).as_posix() for p in build_outputs())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if any icon differs")
    args = parser.parse_args(argv)
    outputs = build_outputs()
    if args.check:
        stale = [
            p.relative_to(ROOT).as_posix()
            for p, content in sorted(outputs.items())
            if not p.is_file() or p.read_text(encoding="utf-8") != content
        ]
        if stale:
            print(f"stale app icons ({len(stale)}): {', '.join(stale[:8])}", file=sys.stderr)
            return 1
        return 0
    for path, content in sorted(outputs.items()):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    print(f"wrote {len(outputs)} original 4-style app icons")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
