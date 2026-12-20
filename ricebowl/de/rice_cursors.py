"""The original RiceBowl cursor theme of each rice, for this session only.

``scripts/gen_rice_cursors.py`` draws one XCursor theme per rice into
``assets/cursors``. A session links the theme of its rice into the private
``share/icons`` dir of its config and points ``XCURSOR_THEME``/``XCURSOR_PATH``
of the programs it starts at it. A live rice switch also writes both variables
into the labwc ``environment`` file of the session config dir: labwc reads it
again on ``--reconfigure`` and loads the new pointer at once.

Nothing outside the session config dir is written; the system cursor theme
and ``XCURSOR_SIZE`` stay untouched.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Mapping

from . import window_chrome

ASSETS = Path(__file__).resolve().parents[2] / "assets" / "cursors"
THEMES = {
    "meridian": "RiceBowl-Meridian-Cursors",
    "win10": "RiceBowl-Win10-Cursors",
    "luna": "RiceBowl-Luna-Cursors",
    "phantom": "RiceBowl-Phantom-Cursors",
}
DEFAULT_PATH = "~/.local/share/icons:~/.icons:/usr/share/icons:/usr/share/pixmaps"
KEYS = ("XCURSOR_THEME", "XCURSOR_PATH")
# What labwc gets for a rice without its own theme: the system default.
SYSTEM_THEME = "default"


def available(look: str) -> bool:
    name = THEMES.get(look)
    return bool(name) and (ASSETS / name / "cursors" / "left_ptr").is_file()


def install(config: Path, look: str) -> Path | None:
    """Link the theme of ``look`` into ``<config>/share/icons``; return that dir.

    ``None`` when the rice has no own theme or it is not installed. An older
    private copy of the theme (earlier RiceBowl releases copied it) is
    replaced by the link.
    """
    from .luna_appearance import _link, _private_dir
    if not available(look):
        return None
    name = THEMES[look]
    icons = _private_dir(_private_dir(window_chrome.private_data_dir(config)) / "icons")
    target = icons / name
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    _link(target, ASSETS / name)
    return icons


def values(config: Path, look: str, base: Mapping[str, str]) -> dict[str, str]:
    """``XCURSOR_THEME``/``XCURSOR_PATH`` for the programs of ``look``, or ``{}``."""
    icons = install(config, look)
    if icons is None:
        return {}
    rest = base.get("XCURSOR_PATH") or DEFAULT_PATH
    return {"XCURSOR_THEME": THEMES[look], "XCURSOR_PATH": f"{icons}:{rest}"}


def environment_text(old: str | None, cursor: Mapping[str, str]) -> str:
    """The labwc ``environment`` file ``old`` with the cursor lines of ``cursor``.

    Every other line (the keyboard layout) is kept. An empty ``cursor`` sets
    the system default theme: labwc never unsets a variable it once read.
    """
    kept = [line for line in (old or "").splitlines()
            if line.strip() and line.split("=", 1)[0].strip() not in KEYS]
    theme = cursor.get("XCURSOR_THEME") or SYSTEM_THEME
    lines = [*kept, f"XCURSOR_THEME={theme}"]
    if cursor.get("XCURSOR_PATH"):
        lines.append(f"XCURSOR_PATH={cursor['XCURSOR_PATH']}")
    return "\n".join(lines) + "\n"


def cursor_lines(text: str | None) -> list[str]:
    """The cursor lines of an ``environment`` file, to keep them across rewrites."""
    return [line for line in (text or "").splitlines()
            if line.split("=", 1)[0].strip() in KEYS]


def write_environment(config: Path, cursor: Mapping[str, str]) -> None:
    """Rewrite the cursor lines of ``<config>/environment`` atomically."""
    from .session import _atomic_labwc_text
    target = config / "environment"
    try:
        old = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        old = None
    _atomic_labwc_text(target, environment_text(old, cursor))


def look_of(env: Mapping[str, str]) -> str:
    """The look whose cursor theme ``env`` uses, or ``""``."""
    theme = env.get("XCURSOR_THEME", "")
    return next((look for look, name in THEMES.items() if name == theme), "")

