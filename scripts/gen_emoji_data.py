#!/usr/bin/env python3
"""Generate ricebowl/de/emoji_data.py for the Meridian Emoji & Symbols picker.

Names come from the Unicode Character Database that ships with Python
(``unicodedata``, Unicode License). The list is restricted to single code points
that the installed Noto Color Emoji font (SIL OFL 1.1, not redistributed here)
really has, read with ``fc-query``. Categories are assigned from code point
ranges, so a few emoji can sit in a neighbouring category; nothing is invented.

    python3 scripts/gen_emoji_data.py [--check]
"""
from __future__ import annotations

import subprocess
import sys
import unicodedata
from pathlib import Path

FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
OUT = Path(__file__).resolve().parents[1] / "ricebowl" / "de" / "emoji_data.py"

CATEGORIES = ("Smileys & People", "Animals & Nature", "Food & Drink", "Activities",
              "Travel & Places", "Objects", "Symbols")
# (first, last, category index); the first matching range wins.
RANGES = (
    (0x1F600, 0x1F64F, 0), (0x1F910, 0x1F92F, 0), (0x1F970, 0x1F97F, 0), (0x1F440, 0x1F450, 0),
    (0x1F466, 0x1F487, 0), (0x1F4AA, 0x1F4AA, 0), (0x1F574, 0x1F57A, 0), (0x1F590, 0x1F596, 0),
    (0x1F9B0, 0x1F9BF, 0), (0x1F9D0, 0x1F9DF, 0), (0x1F930, 0x1F93A, 0), (0x1FAE0, 0x1FAEF, 0),
    (0x1F480, 0x1F485, 0), (0x1F4A9, 0x1F4A9, 0), (0x261D, 0x261D, 0), (0x263A, 0x263A, 0),
    (0x270A, 0x270D, 0), (0x1F6B4, 0x1F6B6, 0), (0x1F6C0, 0x1F6C0, 0), (0x1F6CC, 0x1F6CC, 0),
    (0x1F400, 0x1F43F, 1), (0x1F980, 0x1F9AF, 1), (0x1F330, 0x1F344, 1), (0x1F490, 0x1F490, 1),
    (0x1F4AE, 0x1F4AE, 1), (0x1F577, 0x1F578, 1), (0x1F54A, 0x1F54A, 1), (0x2618, 0x2618, 1),
    (0x1F940, 0x1F940, 1), (0x1F345, 0x1F37F, 2), (0x1F950, 0x1F96F, 2), (0x1F9C0, 0x1F9CB, 2),
    (0x1F95C, 0x1F96B, 2), (0x2615, 0x2615, 2), (0x1F374, 0x1F37D, 2),
    (0x1F380, 0x1F3CA, 3), (0x1F3CB, 0x1F3CE, 3), (0x1F3D3, 0x1F3D3, 3), (0x1F3F8, 0x1F3F9, 3),
    (0x26BD, 0x26BE, 3), (0x26F3, 0x26F4, 3), (0x1F93B, 0x1F94F, 3), (0x1F9E7, 0x1F9FF, 3),
    (0x1F3CF, 0x1F3D2, 3), (0x265F, 0x265F, 3), (0x1F0CF, 0x1F0CF, 3), (0x1F004, 0x1F004, 3),
    (0x1F300, 0x1F32C, 4), (0x1F3D4, 0x1F3F7, 4), (0x1F680, 0x1F6C5, 4), (0x1F5FA, 0x1F5FF, 4),
    (0x1F6CB, 0x1F6D2, 4), (0x1F6D5, 0x1F6FF, 4), (0x26E9, 0x26FA, 4), (0x2693, 0x2693, 4),
    (0x2708, 0x2708, 4), (0x1F30D, 0x1F320, 4), (0x2600, 0x2604, 4), (0x2614, 0x2614, 4),
    (0x2744, 0x2744, 4), (0x1F4A1, 0x1F4FF, 5), (0x1F507, 0x1F53D, 6), (0x1F500, 0x1F506, 6),
    (0x1F50A, 0x1F5FF, 5), (0x1F9E0, 0x1F9FF, 5), (0x1F6D0, 0x1F6D4, 6),
    (0x231A, 0x23FA, 5), (0x260E, 0x260E, 5), (0x2692, 0x2699, 5), (0x2702, 0x2712, 5),
    (0x1FA70, 0x1FAFF, 5),
    (0x1F7E0, 0x1F7EB, 6), (0x2190, 0x2BFF, 6), (0x2600, 0x27BF, 6), (0x1F493, 0x1F4A0, 6),
    (0x1F4AB, 0x1F4AD, 6), (0x1F4AF, 0x1F4AF, 6), (0x1F4A2, 0x1F4A8, 6),
)
BMP_OK = ((0xA9, 0xAE), (0x203C, 0x203C), (0x2049, 0x2049), (0x2122, 0x2122), (0x2139, 0x2139),
          (0x2194, 0x21AA), (0x231A, 0x23FA), (0x24C2, 0x24C2), (0x25AA, 0x25FE), (0x2600, 0x27BF),
          (0x2934, 0x2935), (0x2B05, 0x2B55), (0x3030, 0x3030), (0x303D, 0x303D), (0x3297, 0x3299))
# Emoji_Modifier_Base: the emoji that accept a skin tone (Unicode emoji-data).
TONE_BASES = ((0x261D, 0x261D), (0x26F9, 0x26F9), (0x270A, 0x270D), (0x1F385, 0x1F385),
              (0x1F3C2, 0x1F3C4), (0x1F3C7, 0x1F3C7), (0x1F3CA, 0x1F3CC), (0x1F442, 0x1F443),
              (0x1F446, 0x1F450), (0x1F466, 0x1F478), (0x1F47C, 0x1F47C), (0x1F481, 0x1F483),
              (0x1F485, 0x1F487), (0x1F4AA, 0x1F4AA), (0x1F574, 0x1F575), (0x1F57A, 0x1F57A),
              (0x1F590, 0x1F590), (0x1F595, 0x1F596), (0x1F645, 0x1F647), (0x1F64B, 0x1F64F),
              (0x1F6A3, 0x1F6A3), (0x1F6B4, 0x1F6B6), (0x1F6C0, 0x1F6C0), (0x1F6CC, 0x1F6CC),
              (0x1F90C, 0x1F90C), (0x1F90F, 0x1F90F), (0x1F918, 0x1F91F), (0x1F926, 0x1F926),
              (0x1F930, 0x1F939), (0x1F93C, 0x1F93E), (0x1F977, 0x1F977), (0x1F9B5, 0x1F9B6),
              (0x1F9B8, 0x1F9B9), (0x1F9BB, 0x1F9BB), (0x1F9CD, 0x1F9CF), (0x1F9D1, 0x1F9DD),
              (0x1FAC3, 0x1FAC5), (0x1FAF0, 0x1FAF8))


def covered() -> set[int]:
    text = subprocess.run(["fc-query", "--format", "%{charset}", FONT], capture_output=True,
                          text=True, check=True).stdout.split()
    found: set[int] = set()
    for part in text:
        low, _, high = part.partition("-")
        found.update(range(int(low, 16), int(high or low, 16) + 1))
    return found


def in_ranges(cp: int, ranges) -> bool:
    return any(low <= cp <= high for low, high in ranges)


def category(cp: int) -> int:
    for low, high, index in RANGES:
        if low <= cp <= high:
            return index
    return 6


def build() -> str:
    rows = []
    for cp in sorted(covered()):
        if cp < 0x80 and cp not in (0xA9, 0xAE):
            continue
        if cp < 0x10000 and not in_ranges(cp, BMP_OK):
            continue
        if cp in range(0x1F1E6, 0x1F200) or cp in range(0x1F3FB, 0x1F400) or cp in range(0xE0000, 0xE0080):
            continue
        char = chr(cp)
        if unicodedata.category(char) not in ("So", "Sm"):
            continue
        try:
            name = unicodedata.name(char).lower()
        except ValueError:
            continue
        tone = "1" if in_ranges(cp, TONE_BASES) else ""
        face = 0 if 0x1F600 <= cp <= 0x1F64F else 1  # faces lead their category
        text = char if cp >= 0x10000 else char + "\ufe0f"
        rows.append((category(cp), face, cp, text, name, tone))
    rows.sort()
    rows = [(text, name, cat, tone) for cat, _face, _cp, text, name, tone in rows]
    lines = [
        '"""Emoji list for the Meridian picker. GENERATED by scripts/gen_emoji_data.py: do not edit.',
        "",
        "Names: Unicode Character Database via Python's unicodedata. Coverage: Noto Color Emoji",
        'via fc-query. Rows are (text, English name, category index, takes a skin tone)."""',
        "",
        f"CATEGORIES = {CATEGORIES!r}",
        "EMOJI = (",
    ]
    for text, name, cat, tone in rows:
        lines.append(f"    ({text!r}, {name!r}, {cat}, {bool(tone)}),")
    lines.append(")")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    data = build()
    if "--check" in sys.argv[1:]:
        raise SystemExit(0 if OUT.is_file() and OUT.read_text(encoding="utf-8") == data else 1)
    OUT.write_text(data, encoding="utf-8")
    print(f"wrote {OUT} ({data.count(chr(10))} lines)")
