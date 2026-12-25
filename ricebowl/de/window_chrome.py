"""Compile opt-in, recipe-derived labwc server-side window decorations.

Only a bounded, validated recipe palette is used. The returned text is written
to an owner-private compositor config directory, never to the global theme.

labwc silently ignores unknown themerc keys, so every key emitted here must be
one that *both* supported compositors parse: Ubuntu 24.04 / Mint 22's labwc
0.7.1 and the 0.7.2 pin used by local CI. ``LABWC_THEMERC_KEYS`` is copied
from the ``match_glob(key, ...)`` table in ``src/theme.c`` of both releases
(0.7.1: Ubuntu ``labwc_0.7.1.orig.tar.gz``; 0.7.2: ``b41af54``), and a unit
test rejects any other key. labwc 0.7.x has no title gradients, no
``window.button.*`` geometry keys and a compile-time 26 px button slot.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path

from .recipes import PanelRecipe

# themerc keys parsed by labwc 0.7.1 ``src/theme.c`` (47 keys).
LABWC_071_THEMERC_KEYS = frozenset((
    "border.color", "border.width", "menu.items.active.bg.color",
    "menu.items.active.text.color", "menu.items.bg.color", "menu.items.padding.x",
    "menu.items.padding.y", "menu.items.text.color", "menu.overlap.x", "menu.overlap.y",
    "menu.separator.color", "menu.separator.padding.height", "menu.separator.padding.width",
    "menu.separator.width", "menu.width.max", "menu.width.min", "osd.bg.color",
    "osd.border.color", "osd.border.width", "osd.label.text.color",
    "osd.window-switcher.item.active.border.width", "osd.window-switcher.item.padding.x",
    "osd.window-switcher.item.padding.y", "osd.window-switcher.padding",
    "osd.window-switcher.width", "osd.workspace-switcher.boxes.height",
    "osd.workspace-switcher.boxes.width", "padding.height", "titlebar.height",
    "window.active.border.color", "window.active.button.close.unpressed.image.color",
    "window.active.button.iconify.unpressed.image.color",
    "window.active.button.max.unpressed.image.color",
    "window.active.button.menu.unpressed.image.color",
    "window.active.button.unpressed.image.color",
    "window.active.indicator.toggled-keybind.color", "window.active.label.text.color",
    "window.active.title.bg.color", "window.inactive.border.color",
    "window.inactive.button.close.unpressed.image.color",
    "window.inactive.button.iconify.unpressed.image.color",
    "window.inactive.button.max.unpressed.image.color",
    "window.inactive.button.menu.unpressed.image.color",
    "window.inactive.button.unpressed.image.color", "window.inactive.label.text.color",
    "window.inactive.title.bg.color", "window.label.text.justify",
))
# Keys only labwc 0.7.2 parses (shadows, snapping overlay, preview border).
# They are documented here so nobody "adds" them back: 0.7.1 ignores them.
LABWC_072_ONLY_THEMERC_KEYS = frozenset((
    "osd.window-switcher.preview.border.color", "osd.window-switcher.preview.border.width",
    "snapping.overlay.edge.bg.color", "snapping.overlay.edge.bg.enabled",
    "snapping.overlay.edge.border.color", "snapping.overlay.edge.border.enabled",
    "snapping.overlay.edge.border.width", "snapping.overlay.region.bg.color",
    "snapping.overlay.region.bg.enabled", "snapping.overlay.region.border.color",
    "snapping.overlay.region.border.enabled", "snapping.overlay.region.border.width",
    "window.active.shadow.color", "window.active.shadow.size",
    "window.inactive.shadow.color", "window.inactive.shadow.size",
))
LABWC_072_THEMERC_KEYS = LABWC_071_THEMERC_KEYS | LABWC_072_ONLY_THEMERC_KEYS
# The only keys RiceBowl may emit: understood by every supported labwc.
LABWC_THEMERC_KEYS = LABWC_071_THEMERC_KEYS & LABWC_072_THEMERC_KEYS

LUNA_THEME_NAME = "RiceBowl-Luna"
LUNA_THEME_SOURCE = (Path(__file__).resolve().parents[2] / "assets/themes"
                     / LUNA_THEME_NAME / "openbox-3")
MERIDIAN_THEME_NAME = "RiceBowl-Meridian"
MERIDIAN_DARK_THEME_NAME = "RiceBowl-Meridian-Dark"
MERIDIAN_THEME_SOURCE = (Path(__file__).resolve().parents[2] / "assets/themes"
                         / MERIDIAN_THEME_NAME / "openbox-3")
MERIDIAN_DARK_THEME_SOURCE = (Path(__file__).resolve().parents[2] / "assets/themes"
                              / MERIDIAN_DARK_THEME_NAME / "openbox-3")
# labwc 0.7.x button file schema "BUTTON[_toggled][_hover]-{active,inactive}.png"
# (theme.c load_buttons). There is no pressed state; SVG is not used because
# the pinned 0.7.2 build has librsvg disabled.
LUNA_BUTTONS = ("menu", "iconify", "max", "max_toggled", "close")
LUNA_BUTTON_IMAGES = tuple(
    f"{name}{hover}-{state}.png"
    for name in LUNA_BUTTONS for hover in ("", "_hover") for state in ("active", "inactive"))
LUNA_THEME_FILES = ("themerc", *LUNA_BUTTON_IMAGES)
_MAX_THEME_FILE = 64 * 1024

# Flat XP-era Luna palette: labwc 0.7.x draws one title colour only.
LUNA_ACTIVE_TITLE = "#2259d6"
LUNA_INACTIVE_TITLE = "#7a96df"
LUNA_TITLEBAR_HEIGHT = 28
LUNA_CORNER_RADIUS = 7
LUNA_TITLE_FONT = "Tahoma,Liberation Sans,DejaVu Sans"
LUNA_THEMERC_VALUES = (
    ("border.width", "2"),
    ("titlebar.height", str(LUNA_TITLEBAR_HEIGHT)),
    ("window.active.title.bg.color", LUNA_ACTIVE_TITLE),
    ("window.inactive.title.bg.color", LUNA_INACTIVE_TITLE),
    ("window.active.border.color", "#1846b8"),
    ("window.inactive.border.color", "#6f8bd8"),
    ("window.active.label.text.color", "#ffffff"),
    ("window.inactive.label.text.color", "#dfe7fa"),
    ("window.label.text.justify", "Left"),
    # Only used by labwc's XBM fallback when a PNG is missing.
    ("window.active.button.unpressed.image.color", "#ffffff"),
    ("window.inactive.button.unpressed.image.color", "#e6ecfb"),
    ("menu.items.bg.color", "#ffffff"),
    ("menu.items.text.color", "#000000"),
    ("menu.items.active.bg.color", "#316ac5"),
    ("menu.items.active.text.color", "#ffffff"),
    ("menu.items.padding.x", "12"),
    ("menu.items.padding.y", "4"),
    ("menu.separator.color", "#aca899"),
    ("menu.width.min", "160"),
    # Alt+Tab window switcher (text list only on labwc 0.7.x).
    ("osd.bg.color", "#e9eefb"),
    ("osd.border.color", "#1846b8"),
    ("osd.border.width", "2"),
    ("osd.label.text.color", "#0c2a6e"),
    ("osd.window-switcher.width", "420"),
    ("osd.window-switcher.padding", "6"),
    ("osd.window-switcher.item.padding.x", "8"),
    ("osd.window-switcher.item.padding.y", "5"),
    ("osd.window-switcher.item.active.border.width", "2"),
)


def luna_themerc() -> str:
    """The exact private XP Luna themerc (also the tracked theme's themerc)."""
    lines = ["# RiceBowl XP Luna: original, private labwc 0.7.x window chrome.",
             "# Flat title colours only: labwc 0.7.x has no title gradients."]
    lines += [f"{key}: {value}" for key, value in LUNA_THEMERC_VALUES]
    return "\n".join(lines) + "\n"


MERIDIAN_TITLEBAR_HEIGHT = 28
MERIDIAN_CORNER_RADIUS = 10
MERIDIAN_TITLE_FONT = "Inter,Liberation Sans,DejaVu Sans"
MERIDIAN_LIGHT_THEMERC_VALUES = (
    ("border.width", "1"),
    ("titlebar.height", str(MERIDIAN_TITLEBAR_HEIGHT)),
    ("window.active.title.bg.color", "#eceff4"),
    ("window.inactive.title.bg.color", "#f4f6f9"),
    ("window.active.border.color", "#c5ced9"),
    ("window.inactive.border.color", "#d6dde6"),
    ("window.active.label.text.color", "#1c222b"),
    ("window.inactive.label.text.color", "#6f7a8a"),
    ("window.label.text.justify", "Center"),
    ("window.active.button.unpressed.image.color", "#5b6676"),
    ("window.inactive.button.unpressed.image.color", "#9aa4b2"),
    ("menu.items.bg.color", "#f5f7fa"),
    ("menu.items.text.color", "#1c222b"),
    ("menu.items.active.bg.color", "#2b6ef2"),
    ("menu.items.active.text.color", "#ffffff"),
    ("menu.items.padding.x", "12"),
    ("menu.items.padding.y", "5"),
    ("menu.separator.color", "#d5dce5"),
    ("menu.width.min", "180"),
    ("osd.bg.color", "#f5f7fa"),
    ("osd.border.color", "#c5ced9"),
    ("osd.border.width", "1"),
    ("osd.label.text.color", "#1c222b"),
    ("osd.window-switcher.width", "440"),
    ("osd.window-switcher.padding", "8"),
    ("osd.window-switcher.item.padding.x", "10"),
    ("osd.window-switcher.item.padding.y", "6"),
    ("osd.window-switcher.item.active.border.width", "2"),
)
MERIDIAN_DARK_THEMERC_VALUES = (
    ("border.width", "1"),
    ("titlebar.height", str(MERIDIAN_TITLEBAR_HEIGHT)),
    ("window.active.title.bg.color", "#282f3b"),
    ("window.inactive.title.bg.color", "#212630"),
    ("window.active.border.color", "#424c5e"),
    ("window.inactive.border.color", "#323a48"),
    ("window.active.label.text.color", "#eef2f7"),
    ("window.inactive.label.text.color", "#8b96a8"),
    ("window.label.text.justify", "Center"),
    ("window.active.button.unpressed.image.color", "#aeb8c7"),
    ("window.inactive.button.unpressed.image.color", "#626d7f"),
    ("menu.items.bg.color", "#252b36"),
    ("menu.items.text.color", "#eef2f7"),
    ("menu.items.active.bg.color", "#3a7ff5"),
    ("menu.items.active.text.color", "#ffffff"),
    ("menu.items.padding.x", "12"),
    ("menu.items.padding.y", "5"),
    ("menu.separator.color", "#3c4657"),
    ("menu.width.min", "180"),
    ("osd.bg.color", "#252b36"),
    ("osd.border.color", "#424c5e"),
    ("osd.border.width", "1"),
    ("osd.label.text.color", "#eef2f7"),
    ("osd.window-switcher.width", "440"),
    ("osd.window-switcher.padding", "8"),
    ("osd.window-switcher.item.padding.x", "10"),
    ("osd.window-switcher.item.padding.y", "6"),
    ("osd.window-switcher.item.active.border.width", "2"),
)


# Soft window shadows exist from labwc 0.7.2 on; 0.7.1 would silently ignore the keys.
MERIDIAN_SHADOW_VALUES = (
    ("window.active.shadow.size", "40"),
    ("window.active.shadow.color", "#00000066"),
    ("window.inactive.shadow.size", "24"),
    ("window.inactive.shadow.color", "#00000033"),
)


def parse_labwc_version(text: str) -> tuple[int, int, int] | None:
    """``labwc 0.7.2 (+xwayland ...)`` -> ``(0, 7, 2)``; None when unreadable."""
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)


def installed_labwc_version() -> tuple[int, int, int] | None:
    """Version of the labwc a session would start (``RICEBOWL_LABWC_VERSION`` overrides)."""
    forced = os.environ.get("RICEBOWL_LABWC_VERSION")
    if forced is not None:
        return parse_labwc_version(forced)
    binary = shutil.which("labwc")
    if binary is None:
        return None
    try:
        done = subprocess.run([binary, "--version"], capture_output=True, text=True,
                              timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_labwc_version(done.stdout or done.stderr)


MERIDIAN_TITLEBAR_LAYOUT_RIGHT = "icon:iconify,max,close"
MERIDIAN_TITLEBAR_LAYOUT_LEFT = "close,iconify,max:"


def labwc_has_titlebar_layout(version: tuple[int, int, int] | None = None) -> bool:
    """labwc >= 0.8.0 supports ``<theme><titlebar><layout>`` for SSD button placement."""
    if version is None:
        version = installed_labwc_version()
    return version is not None and version >= (0, 8, 0)


def labwc_has_shadows(version: tuple[int, int, int] | None = None) -> bool:
    """True when the installed labwc supports window drop shadows (>= 0.7.2)."""
    ver = installed_labwc_version() if version is None else version
    return ver is not None and ver >= (0, 7, 2)


def labwc_has_on_release(version: tuple[int, int, int] | None = None) -> bool:
    """True when the installed labwc supports keybind onRelease="yes" (>= 0.7.2)."""
    ver = installed_labwc_version() if version is None else version
    return ver is not None and ver >= (0, 7, 2)
    if version is None:
        version = installed_labwc_version()
    return version is not None and version >= (0, 7, 2)


def meridian_themerc(*, dark: bool = False, shadows: bool = False) -> str:
    """Private Meridian labwc themerc; shadow keys only with ``shadows`` (labwc >= 0.7.2)."""
    label = "Dark" if dark else "Light"
    values = MERIDIAN_DARK_THEMERC_VALUES if dark else MERIDIAN_LIGHT_THEMERC_VALUES
    lines = [
        f"# RiceBowl Meridian ({label}): original, private labwc 0.7.x window chrome.",
        "# Traffic-light button images sit on the right under labwc 0.7.x (see roadmap §4).",
    ]
    lines += [f"{key}: {value}" for key, value in values]
    if shadows:
        lines.append("# Soft window shadows: labwc 0.7.2 and newer only.")
        lines += [f"{key}: {value}" for key, value in MERIDIAN_SHADOW_VALUES]
    return "\n".join(lines) + "\n"


def uses_meridian_theme(recipe: PanelRecipe | None) -> bool:
    return recipe is not None and recipe.has_feature("window_chrome.meridian")


def uses_win10_theme(recipe: PanelRecipe | None) -> bool:
    return recipe is not None and recipe.has_feature("window_chrome.win10")


def session_shows_win10(env: Mapping[str, str] | None = None) -> bool:
    """Follow the rice on screen, like Luna and Meridian; without a session its name."""
    source = os.environ if env is None else env
    if source.get("RICEBOWL_DE_SESSION_CONFIG"):
        from . import ten_chrome
        return _session_rc_theme_name(source) == ten_chrome.THEME_NAME
    token = str(source.get("RICEBOWL_DE_RECIPE", "") or "").strip().lower()
    return token == "win10"


def chrome_options(recipe: PanelRecipe | None,
                   env: Mapping[str, str] | None = None) -> dict[str, object]:
    """Saved colours of ``recipe`` as keyword arguments for :func:`labwc_chrome`."""
    if uses_win10_theme(recipe):
        from . import ten_chrome
        return ten_chrome.options(env)
    from . import meridian_appearance
    return {"dark": meridian_appearance.prefers_dark(recipe, env)}


def themerc_keys(text: str) -> list[str]:
    """Keys exactly as labwc's parse_config_line() reads them."""
    keys = []
    for line in text.splitlines():
        if not line or line.startswith("#") or ":" not in line:
            continue
        keys.append(line.split(":", 1)[0].strip())
    return keys


def uses_luna_theme(recipe: PanelRecipe | None) -> bool:
    return (recipe is not None and recipe.has_feature("window_chrome.luna")
            and recipe.menu_presentation == "columns" and recipe.menu_palette is not None)


def uses_phantom_theme(recipe: PanelRecipe) -> bool:
    return getattr(recipe, "recipe_id", None) == "phantom"


def phantom_themerc() -> str:
    return (
        "# RiceBowl Phantom Noir-Comic labwc theme; sharp comic frames, crimson & obsidian.\n"
        "border.width: 3\n"
        "padding.height: 8\n"
        "window.active.title.bg.color: #0a0a0c\n"
        "window.inactive.title.bg.color: #16161c\n"
        "window.active.border.color: #ffffff\n"
        "window.inactive.border.color: #44444c\n"
        "window.active.label.text.color: #ffffff\n"
        "window.inactive.label.text.color: #9e9ea8\n"
        "window.label.text.justify: Left\n"
        "window.active.button.unpressed.image.color: #ffffff\n"
        "window.active.button.close.unpressed.image.color: #d90416\n"
        "window.active.button.hover.bg.color: #d90416\n"
        "window.inactive.button.unpressed.image.color: #707078\n"
        "window.active.shadow.size: 16\n"
        "window.active.shadow.color: #000000cc\n"
        "window.inactive.shadow.size: 8\n"
        "window.inactive.shadow.color: #00000066\n"
    )


def labwc_chrome(recipe: PanelRecipe, *, dark: bool = False, titlebar_accent: bool = False, accent: str = "#0078d7") -> str | None:
    """Use matching compositor chrome for every rice that states its menu palette.

    Tabs/sidebar recipes before schema 14 retain labwc's usual theme. The palette has
    already been validated as six-digit hexadecimal colors by recipe parsing.
    Client-side decorated GTK/Qt windows remain outside labwc's control.
    """
    if uses_phantom_theme(recipe):
        return phantom_themerc()
    if uses_meridian_theme(recipe):
        return meridian_themerc(dark=dark, shadows=labwc_has_shadows())
    if uses_win10_theme(recipe):
        from . import ten_chrome
        return ten_chrome.themerc(dark=dark, titlebar_accent=titlebar_accent, accent=accent)
    palette = recipe.menu_palette
    if palette is None or (recipe.menu_presentation != "columns"
                           and recipe.schema_version < 14):
        return None
    if uses_luna_theme(recipe):
        # Same text as the named theme's themerc: colours still apply even
        # if the private theme directory were somehow not found.
        return luna_themerc()
    foreground, active_border = recipe.colors[1], recipe.colors[2]
    # Buttons sit on the title bar; from schema 14 they take its text colour.
    buttons = foreground if recipe.schema_version < 14 else palette.header_foreground
    return ("# RiceBowl private labwc chrome: recipe palette; no system theme writes.\n"
            "border.width: 2\n"
            f"window.active.title.bg.color: {palette.header}\n"
            f"window.inactive.title.bg.color: {palette.selection}\n"
            f"window.active.border.color: {active_border}\n"
            f"window.inactive.border.color: {palette.selection}\n"
            f"window.active.label.text.color: {palette.header_foreground}\n"
            f"window.inactive.label.text.color: {palette.foreground}\n"
            "window.label.text.justify: Left\n"
            f"window.active.button.unpressed.image.color: {buttons}\n"
            f"window.inactive.button.unpressed.image.color: {palette.foreground}\n")


def _luna_rc_elements() -> tuple[ET.Element, ET.Element, ET.Element]:
    theme = ET.Element("theme")
    ET.SubElement(theme, "name").text = LUNA_THEME_NAME
    ET.SubElement(theme, "cornerRadius").text = str(LUNA_CORNER_RADIUS)
    for place, size, weight in (("ActiveWindow", "10", "bold"),
                                ("InactiveWindow", "10", "bold"),
                                ("MenuItem", "9", "normal"), ("OSD", "9", "normal")):
        font = ET.SubElement(theme, "font", place=place)
        ET.SubElement(font, "name").text = LUNA_TITLE_FONT
        ET.SubElement(font, "size").text = size
        ET.SubElement(font, "slant").text = "normal"
        ET.SubElement(font, "weight").text = weight
    switcher = ET.Element("windowSwitcher", show="yes", preview="yes", outlines="yes")
    fields = ET.SubElement(switcher, "fields")
    ET.SubElement(fields, "field", content="title", width="100%")
    core = ET.Element("core")
    ET.SubElement(core, "decoration").text = "server"
    return theme, switcher, core


def _rc_root(source: str) -> ET.Element:
    if len(source) > 65_536:
        raise ValueError("Private labwc rc.xml exceeds maximum size")
    root = ET.fromstring(source)
    if root.tag != "labwc_config":
        raise ValueError("Unexpected labwc XML document")
    return root


def _is_owned(element: ET.Element, owned: ET.Element) -> bool:
    return ET.tostring(element) == ET.tostring(owned)


def without_luna_rc(source: str) -> str:
    """Remove only RiceBowl's exact Luna <theme>/<windowSwitcher>/<core>; else unchanged."""
    root = _rc_root(source)
    _theme, switcher, core = _luna_rc_elements()
    removed = False
    for child in list(root):
        if ((child.tag == "theme" and child.findtext("name") == LUNA_THEME_NAME)
                or (child.tag == "windowSwitcher" and _is_owned(child, switcher))
                or (child.tag == "core" and _is_owned(child, core))):
            root.remove(child)
            removed = True
    return ET.tostring(root, encoding="unicode") if removed else source


def _meridian_rc_elements(*, dark: bool = False, button_side: str = "right",
                          titlebar_layout: bool = False) -> tuple[ET.Element, ET.Element, ET.Element]:
    theme = ET.Element("theme")
    ET.SubElement(theme, "name").text = (MERIDIAN_DARK_THEME_NAME if dark else MERIDIAN_THEME_NAME)
    ET.SubElement(theme, "cornerRadius").text = str(MERIDIAN_CORNER_RADIUS)
    if titlebar_layout:
        titlebar = ET.SubElement(theme, "titlebar")
        ET.SubElement(titlebar, "layout").text = (
            MERIDIAN_TITLEBAR_LAYOUT_LEFT if button_side == "left" else MERIDIAN_TITLEBAR_LAYOUT_RIGHT
        )
    for place, size, weight in (("ActiveWindow", "10", "semibold"),
                                ("InactiveWindow", "10", "normal"),
                                ("MenuItem", "10", "normal"), ("OSD", "10", "normal")):
        font = ET.SubElement(theme, "font", place=place)
        ET.SubElement(font, "name").text = MERIDIAN_TITLE_FONT
        ET.SubElement(font, "size").text = size
        ET.SubElement(font, "slant").text = "normal"
        ET.SubElement(font, "weight").text = weight
    switcher = ET.Element("windowSwitcher", show="yes", preview="yes", outlines="yes")
    fields = ET.SubElement(switcher, "fields")
    ET.SubElement(fields, "field", content="title", width="100%")
    core = ET.Element("core")
    ET.SubElement(core, "decoration").text = "server"
    return theme, switcher, core


def labwc_rc(base: str, recipe: PanelRecipe | None, *, dark: bool = False,
             button_side: str | None = None, env: Mapping[str, str] | None = None) -> str:
    """Compile the rice's labwc <theme>/<windowSwitcher>/<core> into a private rc.

    Every rice without a dedicated compositor theme gets ``base`` back byte for
    byte, so switching away restores the earlier rc exactly.
    """
    if uses_luna_theme(recipe):
        theme, switcher, core = _luna_rc_elements()
    elif uses_meridian_theme(recipe):
        from . import meridian_appearance
        side = (button_side if button_side in meridian_appearance.WINDOW_BUTTON_SIDES
                else meridian_appearance.window_buttons_side(env))
        theme, switcher, core = _meridian_rc_elements(
            dark=dark, button_side=side, titlebar_layout=labwc_has_titlebar_layout())
    elif uses_win10_theme(recipe):
        from . import ten_chrome
        theme = ET.Element("theme")
        ET.SubElement(theme, "name").text = ten_chrome.THEME_NAME
        ET.SubElement(theme, "cornerRadius").text = "0"
        for place in ("ActiveWindow", "InactiveWindow", "MenuItem", "OSD"):
            font = ET.SubElement(theme, "font", place=place)
            ET.SubElement(font, "name").text = MERIDIAN_TITLE_FONT
            ET.SubElement(font, "size").text = "9"
            ET.SubElement(font, "slant").text = "normal"
            ET.SubElement(font, "weight").text = "normal"
        switcher = ET.Element("windowSwitcher", show="no")
        core = ET.Element("core")
        ET.SubElement(core, "decoration").text = "server"
    elif uses_phantom_theme(recipe):
        theme = ET.Element("theme")
        ET.SubElement(theme, "name").text = "RiceBowl-Phantom"
        ET.SubElement(theme, "cornerRadius").text = "0"
        for place in ("ActiveWindow", "InactiveWindow", "MenuItem", "OSD"):
            font = ET.SubElement(theme, "font", place=place)
            ET.SubElement(font, "name").text = MERIDIAN_TITLE_FONT
            ET.SubElement(font, "size").text = "10"
            ET.SubElement(font, "slant").text = "normal"
            ET.SubElement(font, "weight").text = "bold"
        switcher = ET.Element("windowSwitcher", show="no")
        core = ET.Element("core")
        ET.SubElement(core, "decoration").text = "server"
    else:
        return base
    from . import shell_keys
    root = _rc_root(base)
    for child in list(root):
        if child.tag in ("theme", "windowSwitcher", "core"):
            # A disposable RiceBowl copy of resources/labwc/rc.xml, never
            # the user's ~/.config/labwc; the rice owns these sections.
            root.remove(child)
    root.insert(0, core)
    root.insert(0, switcher)
    root.insert(0, theme)
    if uses_meridian_theme(recipe):
        # M5-4: centered window placement and 4 default Spaces (labwc 0.7.x XML).
        for child in list(root):
            if child.tag in ("placement", "desktops"):
                root.remove(child)
        placement = ET.Element("placement")
        ET.SubElement(placement, "policy").text = "center"
        desktops = ET.Element("desktops", number="4")
        ET.SubElement(desktops, "popupTime").text = "600"
        root.insert(3, placement)
        root.insert(4, desktops)

        keyboard = root.find("keyboard")
        if keyboard is None:
            keyboard = ET.SubElement(root, "keyboard")
        apply_rice_keybinds(keyboard, "meridian")
        shell_keys.apply(keyboard, "meridian")
    elif uses_win10_theme(recipe):
        for child in list(root):
            if child.tag in ("placement", "desktops"):
                root.remove(child)
        placement = ET.Element("placement")
        ET.SubElement(placement, "policy").text = "center"
        desktops = ET.Element("desktops", number="4")
        ET.SubElement(desktops, "popupTime").text = "600"
        root.insert(3, placement)
        root.insert(4, desktops)
        keyboard = root.find("keyboard")
        if keyboard is None:
            keyboard = ET.SubElement(root, "keyboard")
        apply_rice_keybinds(keyboard, "win10")
        shell_keys.apply(keyboard, "win10")
    elif uses_phantom_theme(recipe):
        for child in list(root):
            if child.tag in ("placement", "desktops", "resistance"):
                root.remove(child)
        placement = ET.Element("placement")
        ET.SubElement(placement, "policy").text = "center"
        desktops = ET.Element("desktops", number="4")
        ET.SubElement(desktops, "popupTime").text = "600"
        resistance = ET.Element("resistance")
        ET.SubElement(resistance, "screenEdgeStrength").text = "120"
        ET.SubElement(resistance, "windowEdgeStrength").text = "20"
        root.insert(3, placement)
        root.insert(4, desktops)
        root.insert(5, resistance)
        keyboard = root.find("keyboard")
        if keyboard is None:
            keyboard = ET.SubElement(root, "keyboard")
        apply_rice_keybinds(keyboard, "phantom")
        shell_keys.apply(keyboard, "phantom")
    return ET.tostring(root, encoding="unicode")


def apply_rice_keybinds(keyboard: ET.Element, rice: str) -> None:
    """The keys only this rice has (``shell_keys`` adds the ones all of them share)."""
    if rice == "meridian":
        _apply_meridian_keybinds(keyboard)
    elif rice == "win10":
        from . import ten_hotkeys
        ten_hotkeys.apply_win10_keybinds(keyboard)
    elif rice == "phantom":
        _apply_phantom_keybinds(keyboard)


def _kb_exec_cmd(kb: ET.Element) -> str | None:
    action = kb.find("action")
    if action is None or action.get("name") != "Execute":
        return None
    cmd = action.get("command")
    if cmd is None:
        child = action.find("command")
        cmd = child.text if child is not None else None
    return cmd.strip() if cmd else None


def _phantom_file_manager() -> str:
    for candidate in ("/usr/local/bin/ricefield", "/usr/bin/ricefield"):
        if Path(candidate).is_file():
            return candidate
    return "ricefield"


def phantom_keybinds() -> list[tuple[str, str, str, bool]]:
    """(key, labwc action, command or direction, only on release) of every Phantom shortcut."""
    from . import luna_hotkeys

    cli = _ricebowl_cli()
    binds: list[tuple[str, str, str, bool]] = [
        ("W-space", "Execute", "riceplate-native --desktop-command start-menu", False),
        ("W-s", "Execute", "riceplate-native --desktop-command start-menu", False),
        ("W-a", "Execute", "riceplate-native --desktop-command control-center", False),
        ("W-e", "Execute", _phantom_file_manager(), False),
        ("W-i", "Execute", f"{cli} de settings", False),
        ("W-l", "Execute", f"{cli} de lock", False),
        ("W-d", "Execute", "riceplate-native --desktop-command show-desktop", False),
        ("W-Return", "Execute", f"{cli} de terminal --look phantom", False),
        ("A-Tab", "Execute", "riceplate-native --desktop-command app-switcher-alt", False),
        ("A-S-Tab", "Execute", "riceplate-native --desktop-command app-switcher-alt-back", False),
        ("W-Left", "SnapToEdge", "left", False),
        ("W-Right", "SnapToEdge", "right", False),
        ("W-Up", "SnapToEdge", "up", False),
        ("W-Down", "SnapToEdge", "down", False),
        ("Print", "Execute", f"{cli} de screenshot --shot-ui", False),
        ("W-S-s", "Execute", f"{cli} de screenshot --shot-ui", False),
        ("W-v", "Execute", f"{cli} de clip --clip-op gui", False),
        ("W-period", "Execute", f"{cli} de emoji", False),
    ]
    binds.insert(0, ("Super_L", "Execute", SUPER_TAP_COMMAND, False))
    binds.insert(1, ("Super_R", "Execute", SUPER_TAP_COMMAND, False))
    # Only on release: on press it would also fire on every right-Ctrl combination.
    if labwc_has_on_release():
        binds.append(("Control_R", "Execute", "riceplate-native --desktop-command control-center", True))
    manager = luna_hotkeys.task_manager()
    if manager:
        binds.append(("C-S-Escape", "Execute", manager, False))
    return binds


def _apply_phantom_keybinds(keyboard: ET.Element) -> None:
    """Attach Phantom Noir-Comic keybinds to a labwc <keyboard> element."""
    from . import helpers

    replaced = {
        "W-space": helpers.known_commands("launcher"),
        "W-Return": {"ricebowl de terminal"},
        "Print": {"ricebowl de shot --clipboard"},
    }
    existing: dict[str, list[ET.Element]] = {}
    for kb in list(keyboard.findall("keybind")):
        key = kb.get("key")
        if key:
            existing.setdefault(key, []).append(kb)

    for key, action_name, target, on_release in phantom_keybinds():
        if key in existing:
            old_cmd = replaced.get(key)
            if old_cmd and all(_kb_exec_cmd(kb) in old_cmd for kb in existing[key]):
                for kb in existing.pop(key):
                    keyboard.remove(kb)
            else:
                continue
        attrs = {"key": key}
        if on_release:
            attrs["onRelease"] = "yes"
        kb = ET.SubElement(keyboard, "keybind", **attrs)
        action = ET.SubElement(kb, "action", name=action_name)
        if action_name == "Execute":
            ET.SubElement(action, "command").text = target
        elif action_name == "SnapToEdge":
            ET.SubElement(action, "direction").text = target

    _add_super_cancel(keyboard)


def _ricebowl_cli() -> str:
    if Path("/usr/bin/ricebowl-wayland-app").is_file():
        return "/usr/bin/ricebowl-wayland-app"
    return "ricebowl"


# M5-1 Meridian shell shortcuts (Super as Cmd, labwc 0.7.x compatible).
# Never emitted for XP Luna or Classic profiles (Gate G-LUNA).
# No bare Super_L default: labwc 0.7.x fires a modifier-only keybind on PRESS (no
# onRelease), so it also fired on Super+Left/Right/Enter (S1.2). The Spotlight key Super_L is
# written as a deferred tap; Super+Space also opens Spotlight, Super+E the Finder.
MERIDIAN_EXECUTE_KEYBINDS: tuple[tuple[str, str], ...] = (
    ("C-F3", "riceplate-native --desktop-command focus-dock"),
    ("C-F2", "riceplate-native --desktop-command focus-menubar"),
    ("F10", "riceplate-native --desktop-command focus-menubar"),
    ("W-space", "riceplate-native --desktop-command spotlight"),
    ("Control_R", "riceplate-native --desktop-command control-center"),
    ("W-Tab", "riceplate-native --desktop-command app-switcher"),
    ("A-Tab", "riceplate-native --desktop-command app-switcher-alt"),
    ("A-S-Tab", "riceplate-native --desktop-command app-switcher-alt-back"),
    ("W-grave", "riceplate-native --desktop-command next-app-window"),
    ("W-q", "riceplate-native --desktop-command quit-app"),
    ("W-h", "riceplate-native --desktop-command hide-app"),
    ("W-A-Escape", "riceplate-native --desktop-command force-quit"),
    ("C-Up", "riceplate-native --desktop-command mission-control"),
    ("F4", "riceplate-native --desktop-command launchpad"),
    ("W-C-q", "ricebowl de lock"),
    ("W-S-3", "ricebowl de screenshot"),
    ("W-S-4", "ricebowl de screenshot --window"),
)

# A bare Super press: labwc 0.7.x has no release-only binds, so the shell opens Spotlight only
# after a short settle time. Every Super combination first sends the cancel command, which is
# why a tap opens Spotlight and Super+Left, Super+Q and the like do not.
BARE_SUPER_KEYS = ("Super_L", "Super_R")
# Other modifiers that can be bound alone. Fired on release, Right Ctrl+C stays a copy.
BARE_MODIFIER_KEYS = ("Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R")
SUPER_TAP_COMMAND = "riceplate-native --desktop-command super-tap"
SUPER_CANCEL_COMMAND = "riceplate-native --desktop-command super-cancel"
# labwc's own Super defaults, re-bound with the cancel step while a bare Super is in use.
SUPER_DEFAULT_ACTIONS: tuple[tuple[str, str, dict[str, str]], ...] = (
    ("W-a", "ToggleMaximize", {}),
    ("W-Left", "SnapToEdge", {"direction": "left"}),
    ("W-Right", "SnapToEdge", {"direction": "right"}),
    ("W-Up", "SnapToEdge", {"direction": "up"}),
    ("W-Down", "SnapToEdge", {"direction": "down"}),
)

MERIDIAN_LABWC_KEYBINDS: tuple[tuple[str, str, dict[str, str]], ...] = (
    ("W-w", "Close", {}),
    ("W-m", "Iconify", {}),
    ("W-Return", "ToggleMaximize", {}),
    ("C-W-f", "ToggleFullscreen", {}),
    ("C-Left", "GoToDesktop", {"to": "left", "wrap": "no"}),
    ("C-Right", "GoToDesktop", {"to": "right", "wrap": "no"}),
    ("C-S-Left", "SendToDesktop", {"to": "left", "follow": "yes", "wrap": "no"}),
    ("C-S-Right", "SendToDesktop", {"to": "right", "follow": "yes", "wrap": "no"}),
    ("W-A-Left", "SnapToEdge", {"direction": "left"}),
    ("W-A-Right", "SnapToEdge", {"direction": "right"}),
)


def _meridian_execute_keybinds(env: Mapping[str, str] | None = None, *,
                               include_custom: bool = True) -> list[tuple[str, str]]:
    """Build Meridian execute keybinds honoring owner overrides in meridian-shortcuts.json."""
    from . import meridian_settings

    custom = meridian_settings.load_shortcuts(env)
    cli = _ricebowl_cli()
    binds: list[tuple[str, str]] = [
        ("C-F3", "riceplate-native --desktop-command focus-dock"),
        ("C-F2", "riceplate-native --desktop-command focus-menubar"),
        ("F10", "riceplate-native --desktop-command focus-menubar"),
        ("W-Tab", "riceplate-native --desktop-command app-switcher"),
        ("W-S-Tab", "riceplate-native --desktop-command app-switcher-alt-back"),
        ("W-comma", f"{cli} de settings"),
        ("A-Tab", "riceplate-native --desktop-command app-switcher-alt"),
        ("A-S-Tab", "riceplate-native --desktop-command app-switcher-alt-back"),
        ("W-grave", "riceplate-native --desktop-command next-app-window"),
        ("W-q", "riceplate-native --desktop-command quit-app"),
        ("W-h", "riceplate-native --desktop-command hide-app"),
        ("W-A-Escape", "riceplate-native --desktop-command force-quit"),
        # Print opens the Shift+Super+5 panel: area, window or whole screen (owner, 19.12.).
        ("Print", f"{cli} de screenshot --shot-ui"),
        ("S-Print", f"{cli} de screenshot --window"),
        ("A-Print", f"{cli} de screenshot --window"),
        ("W-S-3", f"{cli} de screenshot"),
        ("W-S-4", f"{cli} de screenshot --window"),
        ("W-S-5", f"{cli} de screenshot --shot-ui"),
        ("W-S-v", f"{cli} de clip --clip-op gui"),
        ("C-W-space", f"{cli} de emoji"),
        ("W-space", "riceplate-native --desktop-command spotlight"),
    ]
    from . import luna_hotkeys

    # Ctrl+Shift+Esc opens the task manager in every rice; Taskotto when present.
    manager = luna_hotkeys.task_manager()
    if manager:
        binds.append(("C-S-Escape", manager))
    configurable = (
        ("finder", "riceplate-native --desktop-command finder"),
        ("ricebowl_menu", "riceplate-native --desktop-command focus-menubar"),
        ("spotlight", "riceplate-native --desktop-command spotlight"),
        ("control_center", "riceplate-native --desktop-command control-center"),
        ("launchpad", "riceplate-native --desktop-command launchpad"),
        ("mission_control", "riceplate-native --desktop-command mission-control"),
        ("notif_center", "riceplate-native --desktop-command notif-center"),
        ("lock_screen", f"{cli} de lock"),
    )
    seen_keys = {k for k, _ in binds}
    for slot, cmd in configurable:
        key = custom.get(slot, "").strip()
        if key in BARE_SUPER_KEYS:
            if slot != "spotlight":
                continue  # a bare Super tap belongs to Spotlight / App Finder only
            if not labwc_has_on_release():
                cmd = SUPER_TAP_COMMAND
        if key and key not in seen_keys:
            binds.append((key, cmd))
            seen_keys.add(key)
    for item in (meridian_settings.load_custom_shortcuts(env) if include_custom else ()):
        if item["key"] not in seen_keys:
            binds.append((item["key"], meridian_settings.CUSTOM_SHORTCUT_MARKER + item["command"]))
            seen_keys.add(item["key"])
    return binds


def meridian_settings_marker() -> str:
    from . import meridian_settings

    return meridian_settings.CUSTOM_SHORTCUT_MARKER


def _has_super_modifier(key: str) -> bool:
    return any(part == "W" for part in key.split("-")[:-1])


def _add_super_cancel(keyboard: ET.Element) -> None:
    """Put the cancel step first in every Super combination (see ``SUPER_TAP_COMMAND``)."""
    for key, action_name, attrs in SUPER_DEFAULT_ACTIONS:
        if keyboard.find(f"./keybind[@key='{key}']") is None:
            kb = ET.SubElement(keyboard, "keybind", key=key)
            ET.SubElement(kb, "action", name=action_name, **attrs)
    for kb in keyboard.findall("keybind"):
        key = kb.get("key", "")
        if not _has_super_modifier(key) or key in BARE_SUPER_KEYS:
            continue
        first = kb.find("action")
        if first is not None and first.get("name") == "Execute":
            existing = first.find("command")
            if existing is not None and (existing.text or "").strip() == SUPER_CANCEL_COMMAND:
                continue
        cancel = ET.Element("action", name="Execute")
        ET.SubElement(cancel, "command").text = SUPER_CANCEL_COMMAND
        kb.insert(0, cancel)


def _apply_meridian_keybinds(keyboard: ET.Element, env: Mapping[str, str] | None = None) -> None:
    """Insert or replace Meridian M5/M12 keybinds inside ``<keyboard>``."""
    execute_binds = _meridian_execute_keybinds(env)
    managed_cmds = {cmd for _, cmd in execute_binds} | {cmd for _, cmd in MERIDIAN_EXECUTE_KEYBINDS}
    owned_keys = (
        {k for k, _ in execute_binds}
        | {k for k, _ in MERIDIAN_EXECUTE_KEYBINDS}
        | {k for k, _, _ in MERIDIAN_LABWC_KEYBINDS}
        | {k for k, _, _ in SUPER_DEFAULT_ACTIONS}
    )
    for existing in list(keyboard):
        if existing.tag != "keybind":
            continue
        # A Super combination carries a leading cancel step, so look at every command.
        cmd_texts = [(el.text or "").strip()
                     for el in existing.findall("./action[@name='Execute']/command")]
        if (existing.get("key") in owned_keys
                or any(text in managed_cmds or text.startswith(meridian_settings_marker())
                       for text in cmd_texts)):
            keyboard.remove(existing)
    for key, cmd in execute_binds:
        attrs = {"key": key}
        if (key in BARE_SUPER_KEYS and cmd != SUPER_TAP_COMMAND) or (
                key in BARE_MODIFIER_KEYS and labwc_has_on_release()):
            attrs["onRelease"] = "yes"
        kb = ET.SubElement(keyboard, "keybind", **attrs)
        action = ET.SubElement(kb, "action", name="Execute")
        ET.SubElement(action, "command").text = cmd
    for key, action_name, attrs in MERIDIAN_LABWC_KEYBINDS:
        kb = ET.SubElement(keyboard, "keybind", key=key)
        ET.SubElement(kb, "action", name=action_name, **attrs)
    if any(cmd == SUPER_TAP_COMMAND for _, cmd in execute_binds):
        _add_super_cancel(keyboard)


def _session_rc_theme_name(env: Mapping[str, str]) -> str | None:
    """Read ``<theme><name>`` from the private session ``rc.xml``; fail safe to None."""
    raw = env.get("RICEBOWL_DE_SESSION_CONFIG", "")
    config = Path(raw)
    if not raw or not config.is_absolute() or not config.name.startswith("ricebowl-labwc-"):
        return None
    try:
        descriptor = os.open(config / "rc.xml",
                             os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o022):
                return None
            data = stream.read(65_537)
        root = _rc_root(data.decode("utf-8"))
    except (OSError, ValueError, ET.ParseError):
        return None
    theme = root.find("theme")
    return theme.findtext("name") if theme is not None else None


def session_shows_luna(env: Mapping[str, str]) -> bool:
    """True only while the running session's private labwc rc carries Luna.

    The live switch rewrites ``$RICEBOWL_DE_SESSION_CONFIG/rc.xml`` for every
    rice, so this follows the rice on screen even for long-lived children
    (swayidle, labwc key bindings) whose environment predates the switch.
    Any doubt (no session, symlink, foreign owner, oversize, bad XML) is
    ``False``: callers then use their non-Luna default, never fail.
    """
    return _session_rc_theme_name(env) == LUNA_THEME_NAME


def session_shows_meridian(env: Mapping[str, str]) -> bool:
    """True only while the running session's private labwc rc carries Meridian."""
    return _session_rc_theme_name(env) in (MERIDIAN_THEME_NAME, MERIDIAN_DARK_THEME_NAME)


def session_shows_phantom(env: Mapping[str, str]) -> bool:
    """Follow the rice on screen; without a session its name."""
    if env.get("RICEBOWL_DE_SESSION_CONFIG"):
        return _session_rc_theme_name(env) == PHANTOM_THEME_NAME
    return env.get("RICEBOWL_DE_RECIPE") == "phantom"


def private_data_dir(config: Path) -> Path:
    """Session-only XDG data dir inside the marked private labwc config."""
    return config / "share"


def session_data_dirs(config: Path, current: str | None) -> str:
    """Prepend the private data dir; keep the XDG default when unset."""
    rest = current if current else "/usr/local/share:/usr/share"
    return f"{private_data_dir(config)}:{rest}"


def install_private_theme(config: Path, source: Path | None = None) -> Path:
    """Copy the reviewed Luna theme into ``<config>/share/themes`` (owner-only).

    Only the fixed file list is copied, each a bounded regular file (no
    symlinks). labwc finds it through the session-only XDG_DATA_DIRS prepend;
    nothing is written to ~/.themes, ~/.local/share or /usr/share.
    """
    source = LUNA_THEME_SOURCE if source is None else source
    share = private_data_dir(config)
    target = share / "themes" / LUNA_THEME_NAME / "openbox-3"
    for directory in (share, share / "themes", target.parent, target):
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        info = os.lstat(directory)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
            raise OSError(f"Unsafe private theme directory: {directory}")
    for name in LUNA_THEME_FILES:
        origin = source / name
        info = os.lstat(origin)
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_THEME_FILE:
            raise OSError(f"Luna theme file is not a bounded regular file: {name}")
        temporary = target / f".{name}.tmp"
        temporary.unlink(missing_ok=True)
        with origin.open("rb") as reader, os.fdopen(os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
                "wb") as writer:
            shutil.copyfileobj(reader, writer)
        os.replace(temporary, target / name)
    write_luna_lock_backdrop(config / "luna-lock.png")
    return target


def write_luna_lock_backdrop(target: Path, width: int = 320, height: int = 180) -> Path:
    """Write a small, original XP-welcome-style navy/blue lock backdrop PNG (stdlib only)."""
    import struct
    import zlib

    top_end = int(height * 0.13)
    bot_start = int(height * 0.86)
    cx, cy = width // 2, height // 2
    card_x0, card_x1 = cx + 10, min(width - 14, cx + 116)
    card_y0, card_y1 = cy - 26, cy + 26
    avatar_x0, avatar_x1 = card_x0 + 6, card_x0 + 38
    avatar_y0, avatar_y1 = cy - 16, cy + 16
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        if y < top_end:
            rows.extend(bytes((0x00, 0x30, 0x9C)) * width)
            continue
        if y < top_end + 2:
            rows.extend(bytes((0x7D, 0xA9, 0xF7)) * width)
            continue
        if y >= bot_start:
            rows.extend(bytes((0x00, 0x30, 0x9C)) * width)
            continue
        if y >= bot_start - 2:
            rows.extend(bytes((0xE6, 0x8B, 0x2C)) * width)
            continue
        t = (y - top_end) / max(1, bot_start - top_end)
        glow = max(0.0, 1.0 - abs(t - 0.35) * 2.2)
        base = (
            min(255, int(0x52 + glow * 0x28)),
            min(255, int(0x76 + glow * 0x2C)),
            min(255, int(0xD4 + glow * 0x1A)),
        )
        line = bytearray(bytes(base) * width)
        # Vertical soft white XP Welcome divider left of center
        if top_end + 14 <= y <= bot_start - 14:
            off = cx * 3
            line[off:off + 3] = bytes((0xB8, 0xCE, 0xF8))
        # Active XP user tile on the right side
        if card_y0 <= y <= card_y1:
            is_border = y in (card_y0, card_y1)
            for x in range(card_x0, card_x1 + 1):
                off = x * 3
                if is_border or x in (card_x0, card_x1):
                    line[off:off + 3] = bytes((0xD6, 0xE6, 0xFF))
                elif avatar_x0 <= x <= avatar_x1 and avatar_y0 <= y <= avatar_y1:
                    if x in (avatar_x0, avatar_x1) or y in (avatar_y0, avatar_y1):
                        line[off:off + 3] = bytes((0xFF, 0xD2, 0x7A))
                    else:
                        line[off:off + 3] = bytes((0x3A, 0x6E, 0xC8))
                else:
                    line[off:off + 3] = bytes((0x2B, 0x55, 0xC0))
        rows.extend(line)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack("!I", len(payload)) + tag + payload
                + struct.pack("!I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n"
           + _chunk(b"IHDR", ihdr)
           + _chunk(b"IDAT", zlib.compress(bytes(rows), 6))
           + _chunk(b"IEND", b""))
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                           0o600), "wb") as handle:
        handle.write(png)
    os.replace(temporary, target)
    return target


def private_theme_installed(config: Path) -> bool:
    target = private_data_dir(config) / "themes" / LUNA_THEME_NAME / "openbox-3"
    return all((target / name).is_file() for name in LUNA_THEME_FILES)


def install_private_meridian_theme(config: Path, *, dark: bool = False,
                                   source: Path | None = None) -> Path:
    """Copy a reviewed Meridian labwc theme into ``<config>/share/themes`` (owner-only)."""
    theme_name = MERIDIAN_DARK_THEME_NAME if dark else MERIDIAN_THEME_NAME
    if source is None:
        source = MERIDIAN_DARK_THEME_SOURCE if dark else MERIDIAN_THEME_SOURCE
    share = private_data_dir(config)
    target = share / "themes" / theme_name / "openbox-3"
    for directory in (share, share / "themes", target.parent, target):
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        info = os.lstat(directory)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
            raise OSError(f"Unsafe private Meridian theme directory: {directory}")
    for name in LUNA_THEME_FILES:
        origin = source / name
        info = os.lstat(origin)
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_THEME_FILE:
            raise OSError(f"Meridian theme file is not a bounded regular file: {name}")
        temporary = target / f".{name}.tmp"
        temporary.unlink(missing_ok=True)
        with origin.open("rb") as reader, os.fdopen(os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
                "wb") as writer:
            shutil.copyfileobj(reader, writer)
        os.replace(temporary, target / name)
    return target


def private_meridian_theme_installed(config: Path, *, dark: bool = False) -> bool:
    theme_name = MERIDIAN_DARK_THEME_NAME if dark else MERIDIAN_THEME_NAME
    target = private_data_dir(config) / "themes" / theme_name / "openbox-3"
    return all((target / name).is_file() for name in LUNA_THEME_FILES)


PHANTOM_THEME_NAME = "RiceBowl-Phantom"
_PHANTOM_XBMS: dict[str, str] = {
    "close.xbm": (
        "#define close_width 12\n#define close_height 12\n"
        "static unsigned char close_bits[] = {\n"
        "  0x06,0x06, 0x0f,0x0f, 0x9e,0x07, 0xfc,0x03, 0xf8,0x01, 0xf0,0x00,\n"
        "  0xf0,0x00, 0xf8,0x01, 0xfc,0x03, 0x9e,0x07, 0x0f,0x0f, 0x06,0x06\n};\n"
    ),
    "max.xbm": (
        "#define max_width 12\n#define max_height 12\n"
        "static unsigned char max_bits[] = {\n"
        "  0xfe,0x07, 0xfe,0x07, 0xfe,0x07, 0x06,0x06, 0x06,0x06, 0x06,0x06,\n"
        "  0x06,0x06, 0x06,0x06, 0x06,0x06, 0xfe,0x07, 0xfe,0x07, 0x00,0x00\n};\n"
    ),
    "max_toggled.xbm": (
        "#define max_toggled_width 12\n#define max_toggled_height 12\n"
        "static unsigned char max_toggled_bits[] = {\n"
        "  0xf8,0x07, 0xf8,0x07, 0x08,0x04, 0xfe,0x04, 0xfe,0x04, 0x86,0x07,\n"
        "  0x86,0x00, 0x86,0x00, 0x86,0x00, 0xfe,0x00, 0xfe,0x00, 0x00,0x00\n};\n"
    ),
    "iconify.xbm": (
        "#define iconify_width 12\n#define iconify_height 12\n"
        "static unsigned char iconify_bits[] = {\n"
        "  0x00,0x00, 0x00,0x00, 0x00,0x00, 0x00,0x00, 0x00,0x00, 0x00,0x00,\n"
        "  0x00,0x00, 0x00,0x00, 0xfe,0x07, 0xfe,0x07, 0xfe,0x07, 0x00,0x00\n};\n"
    ),
}


def install_private_phantom_theme(config: Path) -> Path:
    """Install the Noir-Comic Phantom labwc theme and crisp 12x12 XBM buttons privately."""
    share = private_data_dir(config)
    target = share / "themes" / PHANTOM_THEME_NAME / "openbox-3"
    for directory in (share, share / "themes", target.parent, target):
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        info = os.lstat(directory)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
            raise OSError(f"Unsafe private Phantom theme directory: {directory}")
    files = {"themerc": phantom_themerc(), **_PHANTOM_XBMS}
    for name, content in files.items():
        temporary = target / f".{name}.tmp"
        temporary.unlink(missing_ok=True)
        with os.fdopen(
            os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600),
            "w", encoding="utf-8",
        ) as writer:
            writer.write(content)
        os.replace(temporary, target / name)
    return target


def private_phantom_theme_installed(config: Path) -> bool:
    target = private_data_dir(config) / "themes" / PHANTOM_THEME_NAME / "openbox-3"
    return all((target / name).is_file() for name in ("themerc", *_PHANTOM_XBMS))
