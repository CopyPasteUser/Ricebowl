#!/usr/bin/env python3
"""Draw the original desktop icons of the Windows 10 and Meridian rices.

Two separate sets: "ten" is flat with square edges and yellow folders,
"meridian" is soft with round edges and blue folders. XP Luna keeps its own
drawings. Every icon is hand-authored SVG geometry; nothing is copied from
Microsoft or Apple.

Writes SVG sources and 192 px PNGs to assets/icons/RiceBowl-*-Desktop. The PNGs
are compiled into RicePlate, so a build needs neither this script nor
rsvg-convert. Run with --check to verify that the SVG files are current.
"""
import pathlib
import subprocess
import sys

ICONS = pathlib.Path(__file__).resolve().parent.parent / "assets/icons"


def grad(name: str, top: str, bottom: str, diagonal: bool = False) -> str:
    return (f'<linearGradient id="{name}" x1="0" y1="0" x2="{int(diagonal)}" y2="1">'
            f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>')


def rows(x: int, top: float, step: float, widths: tuple, height: float, colour: str, round_: float = 0) -> str:
    return "".join(f'<rect x="{x}" y="{top + step * i}" width="{w}" height="{height}" rx="{round_}" fill="{colour}"/>'
                   for i, w in enumerate(widths))


# Signs on a 20x14 plate whose middle is (0, 0), drawn in one colour.
SIGNS = {
    "person": '<circle cy="-3.200" r="3.800" fill="{c}"/><path d="M-7 8a7 6.500 0 0 1 14 0z" fill="{c}"/>',
    "lines": '<path d="M-7-4H7M-7 0H7M-7 4H1" stroke="{c}" stroke-width="1.900" fill="none"/>',
    "arrow": '<path d="M0-7V5M-5 .5L0 5.500 5 .5" stroke="{c}" stroke-width="2.600" fill="none"/>',
    "image": '<path d="M-8.500 6l6-8 4 4.500 3-3 4.500 6.500z" fill="{c}"/><circle cx="4.500" cy="-4" r="1.900" fill="{c}"/>',
    "note": '<path d="M-3 4.500V-5l8-1.800v9.300" fill="none" stroke="{c}" stroke-width="2"/>'
            '<ellipse cx="-5" cy="4.500" rx="2.600" ry="2.100" fill="{c}"/><ellipse cx="3" cy="2.500" rx="2.600" ry="2.100" fill="{c}"/>',
    "play": '<path d="M-4-5.500V5.500L6 0z" fill="{c}"/>',
    "grid": '<path d="M-8-5H8V5H-8zM-8 0H8M-2.700-5V5M2.700-5V5" fill="none" stroke="{c}" stroke-width="1.500"/>',
    "bars": '<path d="M-6 5.500V1M-2 5.500V-4M2 5.500V-1M6 5.500V-5.500" stroke="{c}" stroke-width="2.500" fill="none"/>',
    "code": '<path d="M-4.500-4L-8.500 0l4 4M4.500-4L8.500 0l-4 4M1.500-5L-1.500 5" stroke="{c}" stroke-width="1.800" fill="none"/>',
}


def sign(name: str, x: float, y: float, colour: str, scale: float = 1) -> str:
    return f'<g transform="translate({x} {y}) scale({scale})">{SIGNS[name].format(c=colour)}</g>'


KINDS = {"image": ("image", "#0f8a5f"), "audio": ("note", "#c2397a"), "video": ("play", "#7440bf"),
         "pdf": ("lines", "#d1342f"), "sheet": ("grid", "#157a41"), "slides": ("bars", "#cc5524"),
         "writing": ("lines", "#1f5fb4"), "code": ("code", "#46576a")}
FOLDERS = {"home": "person", "documents": "lines", "downloads": "arrow", "pictures": "image", "music": "note"}


def ten() -> dict[str, str]:
    """Flat, square, high contrast."""
    defs = grad("s", "#3cc0f5", "#0873cf", True)

    def folder(body: str = "") -> str:
        return ('<path d="M3 8h15l3.500 4H45v27H3z" fill="#e3a12c"/><path d="M5 14h38v4H5z" fill="#fffdf6"/>'
                '<path d="M3 17h42v23H3z" fill="#ffd667"/><path d="M3 17h42v1.200H3z" fill="#ffebb0"/>'
                '<path d="M3 38.500h42V40H3z" fill="#f0bd45"/>' + body)

    def page(body: str = "") -> str:
        return ('<path d="M9 2h21.500L40 11.500V46H9z" fill="#7d8894"/><path d="M10 3h20l9 9v33H10z" fill="#fff"/>'
                '<path d="M30 3l9 9h-9z" fill="#c9d1da"/>' + body)

    def can(paper: str = "") -> str:
        return (paper + '<path d="M8 11h32l-4.500 34h-23z" fill="#e9f2f8" fill-opacity=".9"/>'
                '<path d="M24 11h16l-4.500 34H24z" fill="#b7cfe0" fill-opacity=".9"/>'
                '<path d="M8 11h32l-.7 5H8.700z" fill="#fff"/><path d="M8 11h32l-4.500 34h-23z" fill="none" stroke="#6f8ba1"/>'
                '<path d="M15 21l2 19M24 21v19M33 21l-2 19" stroke="#7f9db4" stroke-width="1.500"/>')

    def screen(x: float, y: float, w: float, h: float) -> str:
        return (f'<path d="M{x} {y}h{w}v{h}h-{w}z" fill="#2c343d"/>'
                f'<path d="M{x + 1.5} {y + 1.5}h{w - 3}v{h - 3}h-{w - 3}z" fill="url(#s)"/>'
                f'<path d="M{x + w / 2 - 3} {y + h}h6v4h-6z" fill="#8a96a3"/>'
                f'<path d="M{x + w / 4} {y + h + 4}h{w / 2}v2h-{w / 2}z" fill="#c8d0d8"/>')

    icons = {
        "computer": screen(2, 6, 44, 30), "folder": folder(),
        "network": '<circle cx="29" cy="18" r="15" fill="#0f7fd8"/><path d="M14 18h30M29 3c-9 8-9 22 0 30M29 3c9 8 9 22 0 30'
                   'M16.500 10.500h25M16.500 25.500h25" fill="none" stroke="#bfe6ff" stroke-width="1.300"/>' + screen(2, 22, 24, 17),
        "bin": can(), "bin-full": can('<path d="M11 12l4-9 9 3-2 7z" fill="#fff" stroke="#a5b4c1" stroke-width=".8"/>'
                                      '<path d="M22 12l5-10 10 4-4 7z" fill="#e4ecf3" stroke="#a5b4c1" stroke-width=".8"/>'),
        "file": page(), "text": page(rows(14, 17, 5, (21, 21, 21, 21, 12), 1.8, "#8b98a6")),
        "archive": folder('<path d="M22 17h4v3h-4zM22 23h4v3h-4z" fill="#7c5412"/><path d="M19 20h4v3h-4zM25 20h4v3h-4z" fill="#b67f1f"/>'
                          '<path d="M20 27h8v8h-8z" fill="#7c5412"/><path d="M22.500 30h3v3.500h-3z" fill="#ffd667"/>'),
        "app": '<path d="M4 7h40v34H4z" fill="#2c343d"/><path d="M5.500 14h37v25.500h-37z" fill="#fff"/>'
               '<path d="M33 10.500h2M36.500 10.500h2M40 10.500h2" stroke="#fff" stroke-width="1.500"/>'
               '<path d="M9 18h12v8H9z" fill="#0f7fd8"/><path d="M9 28h12v8H9z" fill="#ffd667"/>'
               + rows(24, 19, 5, (15, 15, 15, 9), 1.8, "#8b98a6"),
        "drive": '<path d="M8 13h32l6 12H2z" fill="#cfd7df"/><path d="M2 25h44v13H2z" fill="#8f9ba8"/><path d="M2 25h44v1.200H2z" fill="#eef2f6"/>'
                 '<path d="M6 31h16v1.800H6z" fill="#56626f"/><path d="M38 30h4v4h-4z" fill="#19b36b"/>',
        "link": '<path d="M1 31h16v16H1z" fill="#fff" stroke="#7d8894"/>'
                '<path d="M4.500 43.500c0-5 2.500-7 8-7M9.500 33l3.500 3.500L9.500 40" fill="none" stroke="#0f6fc8" stroke-width="2"/>',
    }
    for name, kind in FOLDERS.items():
        icons[name] = folder(sign(kind, 33.5, 30, "#1069bd", .95))
    for name, (kind, colour) in KINDS.items():
        icons[name] = page(rows(14, 9, 4.500, (12, 12), 1.6, "#a3afbb")
                           + f'<path d="M3 21h31v17H3z" fill="{colour}"/>' + sign(kind, 18.5, 29.5, "#fff"))
    return {name: f"<defs>{defs}</defs>{body}" for name, body in icons.items()}


def meridian() -> dict[str, str]:
    """Soft, round, blue folders with a tone-on-tone sign."""
    defs = (grad("b", "#4a9bf5", "#2f7de6") + grad("f", "#8cc6ff", "#3f93f3") + grad("p", "#ffffff", "#edf1f6")
            + grad("m", "#f3f5f8", "#b4bdc9") + grad("s", "#7a5cf0", "#23a6e8", True) + grad("g", "#6fd0ff", "#1d74e8")
            + grad("c", "#f4f8fb", "#c3d0dc"))

    def folder(body: str = "") -> str:
        return ('<path d="M3 12a4 4 0 0 1 4-4h10c1.500 0 2.500.6 3.500 1.600L23 12h18a4 4 0 0 1 4 4v10H3z" fill="url(#b)"/>'
                '<rect x="3" y="14.500" width="42" height="26.500" rx="4" fill="url(#f)"/>'
                '<path d="M7 14.500h34a4 4 0 0 1 4 4v.9a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v-.9a4 4 0 0 1 4-4z" fill="#d2eaff"/>' + body)

    def page(body: str = "") -> str:
        return ('<path d="M12 2.500h15.500L39 14v28a3.500 3.500 0 0 1-3.500 3.500H12A3.500 3.500 0 0 1 8.500 42V6A3.500 3.500 0 0 1 12 2.500z"'
                ' fill="url(#p)" stroke="#b5bfcb" stroke-width=".9"/>'
                '<path d="M27.500 2.500L39 14h-8a3.500 3.500 0 0 1-3.500-3.500z" fill="#d5dde6" stroke="#b5bfcb" stroke-width=".9" stroke-linejoin="round"/>' + body)

    def can(paper: str = "") -> str:
        ribs = "".join(f'<path d="M{24 + d * 8} 17L{24 + d * 6.300} 41" stroke="#8fa0b2" stroke-width="1.600" stroke-linecap="round"/>'
                       for d in (-1, -.5, 0, .5, 1))
        return (paper + '<path d="M10.500 12h27l-2.600 29.500a4 4 0 0 1-4 3.600H17.100a4 4 0 0 1-4-3.600z" fill="url(#c)" fill-opacity=".94" stroke="#8fa0b2" stroke-width=".9"/>'
                + ribs + '<ellipse cx="24" cy="12" rx="14.500" ry="3" fill="#fbfdff" stroke="#8fa0b2" stroke-width="1.100"/>'
                + ('' if paper else '<ellipse cx="24" cy="12.200" rx="11.800" ry="1.700" fill="#a9b8c6"/>'))

    icons = {
        "computer": '<rect x="2.500" y="5" width="43" height="30" rx="3.500" fill="#1d2129"/><rect x="4.200" y="6.700" width="39.600" height="23.600" rx="2" fill="url(#s)"/>'
                    '<path d="M4.200 30.300V22c10-8 20 4 39.600-5v13.300z" fill="#fff" opacity=".2"/><path d="M2.500 30.300h43V31.500a3.500 3.500 0 0 1-3.500 3.500H6a3.500 3.500 0 0 1-3.500-3.500z" fill="url(#m)"/>'
                    '<path d="M19.500 35h9l1 6h-11z" fill="#a9b3c0"/><rect x="14.500" y="40.500" width="19" height="2" rx="1" fill="url(#m)"/>',
        "folder": folder(),
        "network": '<circle cx="24" cy="24" r="20.500" fill="url(#g)"/><path d="M3.500 24h41M24 3.500c-12 11-12 30 0 41M24 3.500c12 11 12 30 0 41M7 13.500c9 4 25 4 34 0M7 34.500c9-4 25-4 34 0"'
                   ' fill="none" stroke="#fff" stroke-width="1.500" opacity=".8"/><circle cx="24" cy="24" r="20" fill="none" stroke="#fff" opacity=".35"/>',
        "bin": can(), "bin-full": can('<path d="M13 12l3-7.500 8 2 1 6z" fill="#fff" stroke="#b5bfcb" stroke-width=".8" stroke-linejoin="round"/>'
                                      '<path d="M22 12.500l5-9.500 8 4-1.500 6z" fill="#eef3f8" stroke="#b5bfcb" stroke-width=".8" stroke-linejoin="round"/>'),
        "file": page(), "text": page(rows(14, 19, 4.800, (20, 20, 20, 20, 12), 1.7, "#a7b3c0", .8)),
        "archive": page('<rect x="19.500" y="3" width="3" height="2.600" fill="#8e9aa8"/><rect x="22.500" y="6" width="3" height="2.600" fill="#8e9aa8"/>'
                        '<rect x="19.500" y="9" width="3" height="2.600" fill="#8e9aa8"/><rect x="22.500" y="12" width="3" height="2.600" fill="#8e9aa8"/>'
                        '<rect x="19.500" y="15" width="3" height="2.600" fill="#8e9aa8"/><rect x="18.500" y="19" width="8" height="10" rx="2.500" fill="#66727f"/>'
                        '<rect x="21" y="23" width="3" height="4" rx="1" fill="#fff"/><rect x="15" y="35" width="17" height="2" rx="1" fill="#c3ccd6"/>'),
        "app": '<rect x="4" y="4" width="40" height="40" rx="9.500" fill="url(#s)"/><rect x="11" y="13" width="26" height="22" rx="3" fill="#fff" opacity=".95"/>'
               '<path d="M11 19h26" stroke="#c8d2de" stroke-width="1"/><circle cx="14.500" cy="16" r="1.100" fill="#8fa0b2"/><circle cx="18" cy="16" r="1.100" fill="#8fa0b2"/>'
               + rows(15, 23, 4, (18, 11), 1.8, "#a7b3c0", .9),
        "drive": '<rect x="5" y="9" width="38" height="30" rx="5" fill="url(#m)" stroke="#97a2b0" stroke-width=".8"/><path d="M5.400 29h37.200v5a4.600 4.600 0 0 1-4.600 4.600H10A4.600 4.600 0 0 1 5.400 34z" fill="#9ba6b4"/>'
                 '<circle cx="37" cy="34" r="1.500" fill="#4fd08a"/><rect x="10" y="33" width="13" height="2" rx="1" fill="#6b7786"/>',
        "link": '<circle cx="9.500" cy="38.500" r="8" fill="#fff" stroke="#b5bfcb"/>'
                '<path d="M6 42c0-4.500 2-6 6.500-6M10.200 33.200L13 36l-2.800 2.800" fill="none" stroke="#2f7de6" stroke-width="1.800" stroke-linecap="round" stroke-linejoin="round"/>',
    }
    for name, kind in FOLDERS.items():
        icons[name] = folder(sign(kind, 24, 28.500, "#1f66c9", 1.050))
    for name, (kind, colour) in KINDS.items():
        icons[name] = page(sign(kind, 23.800, 28, colour, 1.250))
    return {name: f"<defs>{defs}</defs>{body}" for name, body in icons.items()}


SETS = {"RiceBowl-Ten-Desktop": ten, "RiceBowl-Meridian-Desktop": meridian}


def main() -> int:
    check = sys.argv[1:] == ["--check"]
    stale = []
    for folder, draw in SETS.items():
        out = ICONS / folder
        out.mkdir(parents=True, exist_ok=True)
        for name, body in draw().items():
            source = out / f"{name}.svg"
            text = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">{body}</svg>\n'
            if check:
                if not source.is_file() or source.read_text(encoding="utf-8") != text or not source.with_suffix(".png").is_file():
                    stale.append(f"{folder}/{name}")
                continue
            source.write_text(text, encoding="utf-8")
            subprocess.run(["rsvg-convert", "-w", "192", "-h", "192", str(source), "-o", str(source.with_suffix(".png"))], check=True)
    if stale:
        print("stale:", *stale, file=sys.stderr)
    return bool(stale)


if __name__ == "__main__":
    sys.exit(main())
