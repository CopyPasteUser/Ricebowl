"""Protect hand-curated RiceBowl vector icons during development asset regeneration.

The 42 design-reviewed SVGs are source assets checked into git, not outputs of
the legacy generic-art generator. Never replace them with its old placeholders.
"""
from __future__ import annotations
from pathlib import Path

CURATED_ICONS = frozenset({
    "apps/system-file-manager.svg",
    "apps/preferences-system.svg",
    "apps/web-browser.svg",
    "apps/utilities-terminal.svg",
    "places/folder.svg",
    "places/user-home.svg",
    "places/user-trash.svg",
})


# Heritage icons every heritage theme keeps hand-curated.
_SHARED_HERITAGE_ICONS = frozenset({
    "places/folder-documents.svg",
    "places/folder-download.svg",
    "places/folder-music.svg",
    "places/folder-pictures.svg",
    "places/folder-videos.svg",
    "places/user-desktop.svg",
    "devices/computer.svg",
    "devices/drive-harddisk.svg",
    "places/network-workgroup.svg",
})

# Luna's hand-redrawn flat icons (commit 17a78246) beyond the shared set.
_LUNA_REDRAWN_ICONS = frozenset({
    "apps/accessories-calculator.svg",
    "apps/accessories-text-editor.svg",
    "apps/applications-other.svg",
    "apps/help-browser.svg",
    "apps/system-file-manager.svg",
    "apps/utilities-terminal.svg",
    "apps/web-browser.svg",
    "places/computer.svg",
    "places/folder.svg",
    "places/user-home.svg",
    "places/user-trash.svg",
})

# Per-theme protected heritage icons, keyed by the theme name passed to
# write_generated_icon(theme=...). Every heritage theme keeps the shared set.
CURATED_HERITAGE_ICONS_BY_THEME = {
    "Luna": _SHARED_HERITAGE_ICONS | _LUNA_REDRAWN_ICONS,
    "Classic": _SHARED_HERITAGE_ICONS,
    "Chrome": _SHARED_HERITAGE_ICONS,
    "Frutiger": _SHARED_HERITAGE_ICONS,
}

# Theme-independent view of the shared set (kept for existing callers).
CURATED_HERITAGE_ICONS = _SHARED_HERITAGE_ICONS


def protected_heritage_icons(theme: str | None) -> frozenset[str]:
    """Heritage icons the generator must never regenerate for this theme.

    An unknown or absent theme falls back to the shared set, never less.
    """
    if theme is None:
        return CURATED_HERITAGE_ICONS
    return CURATED_HERITAGE_ICONS_BY_THEME.get(theme, CURATED_HERITAGE_ICONS)


def write_generated_icon(target: Path, relative: str, svg: str, *,
                         heritage: bool = False, theme: str | None = None) -> bool:
    """Write generator-owned icons only; fail if a curated source is missing.

    Returns True if written. This is deliberately strict: a fresh source
    checkout carries curated SVGs; missing ones mean a corrupt build tree.
    """
    if relative in CURATED_ICONS or (heritage and relative in protected_heritage_icons(theme)):
        if not target.is_file() or target.is_symlink():
            raise FileNotFoundError(
                f"Missing hand-curated RiceBowl artwork: {target}. "
                "Restore the source asset from git; do not generate a placeholder."
            )
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(svg, encoding="utf-8")
    return True
