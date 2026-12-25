"""Windows 10 window frames for labwc 0.7.x.

The button glyphs are original one-pixel drawings. They are written as XBM files
into the private session folder, so labwc paints them in the colour of the
current themerc: dark, light and accent title bars share one theme, and a change
of the Windows 10 settings only rewrites ``themerc-override``. Only the red
close button under the pointer needs real colours and is a small PNG.
"""
from __future__ import annotations

import os
import re
import stat
import struct
import sys
import zlib
from collections.abc import Mapping
from pathlib import Path

THEME_NAME = "RiceBowl-Ten"
TITLEBAR_HEIGHT = 30
BUTTON_WIDTH = 26  # fixed in labwc 0.7.x
CLOSE_HOVER = (0xE8, 0x11, 0x23)

_CLOSE = ("#........#", ".#......#.", "..#....#..", "...#..#...", "....##....",
          "....##....", "...#..#...", "..#....#..", ".#......#.", "#........#")
GLYPHS = {
    "menu": ("##########", "#........#", "##########", "#........#", "#........#",
             "#........#", "#........#", "#........#", "#........#", "##########"),
    "iconify": ("..........",) * 4 + ("##########",) + ("..........",) * 5,
    "max": ("##########", *("#........#",) * 8, "##########"),
    "max_toggled": ("..########", "..#......#", "########.#", "#......#.#", "#......#.#",
                    "#......#.#", "#......#.#", "#......###", "#......#..", "########.."),
    "close": _CLOSE,
}


def xbm(name: str, rows: tuple[str, ...]) -> str:
    """One bit per pixel, lowest bit first, as labwc's XBM reader expects."""
    width = len(rows[0])
    data = []
    for row in rows:
        for start in range(0, width, 8):
            data.append(sum(1 << bit for bit, mark in enumerate(row[start:start + 8]) if mark == "#"))
    body = ", ".join(f"0x{value:02x}" for value in data)
    return (f"#define {name}_width {width}\n#define {name}_height {len(rows)}\n"
            f"static unsigned char {name}_bits[] = {{ {body} }};\n")


def close_hover_png() -> bytes:
    """White cross on the red button face, the full size of one button."""
    left, top = (BUTTON_WIDTH - 10) // 2, (TITLEBAR_HEIGHT - 10) // 2
    raw = bytearray()
    for y in range(TITLEBAR_HEIGHT):
        raw.append(0)
        for x in range(BUTTON_WIDTH):
            inside = 0 <= y - top < 10 and 0 <= x - left < 10
            raw += bytes((255, 255, 255) if inside and _CLOSE[y - top][x - left] == "#" else CLOSE_HOVER)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack("!I", len(payload)) + tag + payload
                + struct.pack("!I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack("!IIBBBBB", BUTTON_WIDTH, TITLEBAR_HEIGHT, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def theme_files() -> dict[str, bytes]:
    files = {f"{name}.xbm": xbm(name, rows).encode("ascii") for name, rows in GLYPHS.items()}
    hover = close_hover_png()
    files.update({"close_hover-active.png": hover, "close_hover-inactive.png": hover,
                  "themerc": themerc().encode("ascii")})
    return files


def install(config: Path) -> Path:
    """Write the theme into the private session folder (owner-only)."""
    from . import window_chrome
    share = window_chrome.private_data_dir(config)
    target = share / "themes" / THEME_NAME / "openbox-3"
    for directory in (share, share / "themes", target.parent, target):
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        info = os.lstat(directory)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
            raise OSError(f"Unsafe private Windows 10 theme directory: {directory}")
    for name, data in theme_files().items():
        temporary = target / f".{name}.tmp"
        temporary.unlink(missing_ok=True)
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                               0o600), "wb") as writer:
            writer.write(data)
        os.replace(temporary, target / name)
    return target


def install_or_warn(config: Path) -> None:
    """Without the theme labwc draws its own glyphs; the session still starts."""
    try:
        install(config)
    except OSError as error:
        print(f"RiceBowl: Windows 10 window buttons unavailable, using labwc glyphs: {error}",
              file=sys.stderr)


def themerc(*, dark: bool = True, titlebar_accent: bool = False, accent: str = "#0078d7") -> str:
    """Flat title bar with a one-pixel border; only keys every supported labwc reads."""
    from .ten_settings import contrast
    if dark:
        title, inactive, border, inactive_border = "#000000", "#2b2b2b", "#3a3a3a", "#2d2d2d"
        text, inactive_text = "#ffffff", "#999999"
        menu, menu_text, hover, line = "#2b2b2b", "#ffffff", "#414141", "#4d4d4d"
    else:
        title, inactive, border, inactive_border = "#ffffff", "#f3f3f3", "#707070", "#cccccc"
        text, inactive_text = "#111111", "#666666"
        menu, menu_text, hover, line = "#eeeeee", "#111111", "#dadada", "#c4c4c4"
    if titlebar_accent:
        title = border = accent
        text = "#ffffff" if contrast("#ffffff", accent) >= 3 else "#111111"
    values = (
        ("border.width", "1"),
        ("titlebar.height", str(TITLEBAR_HEIGHT)),
        ("window.active.title.bg.color", title),
        ("window.inactive.title.bg.color", inactive),
        ("window.active.border.color", border),
        ("window.inactive.border.color", inactive_border),
        ("window.active.label.text.color", text),
        ("window.inactive.label.text.color", inactive_text),
        ("window.label.text.justify", "Left"),
        ("window.active.button.unpressed.image.color", text),
        ("window.inactive.button.unpressed.image.color", inactive_text),
        ("menu.items.bg.color", menu),
        ("menu.items.text.color", menu_text),
        ("menu.items.active.bg.color", hover),
        ("menu.items.active.text.color", menu_text),
        ("menu.items.padding.x", "12"),
        ("menu.items.padding.y", "5"),
        ("menu.separator.color", line),
        ("osd.bg.color", menu),
        ("osd.border.color", line),
        ("osd.border.width", "1"),
        ("osd.label.text.color", menu_text),
    )
    return "# RiceBowl private Win10 labwc chrome\n" + "".join(
        f"{key}: {value}\n" for key, value in values)


def options(env: Mapping[str, str] | None = None) -> dict[str, object]:
    """The saved Windows 10 colours as arguments for :func:`themerc`."""
    from . import ten_settings
    prefs = ten_settings.load_win10_prefs(env)
    accent = str(prefs.get("accent", ""))
    return {"dark": bool(prefs.get("dark_mode", True)),
            "titlebar_accent": bool(prefs.get("titlebar_accent", False)),
            "accent": accent if re.fullmatch(r"#[0-9a-fA-F]{6}", accent) else "#0078d7"}


def refresh(env: Mapping[str, str] | None = None) -> bool:
    """Bring the frames of the running Windows 10 session up to the saved colours."""
    from . import rust_supervisor, session, window_chrome
    source = dict(os.environ if env is None else env)
    if window_chrome._session_rc_theme_name(source) != THEME_NAME:
        return False
    target = Path(source["RICEBOWL_DE_SESSION_CONFIG"]) / "themerc-override"
    text = themerc(**options(source))
    if target.is_file() and target.read_text(encoding="utf-8") == text:
        return False
    session._atomic_labwc_text(target, text)
    rust_supervisor._reconfigure(source)
    return True
