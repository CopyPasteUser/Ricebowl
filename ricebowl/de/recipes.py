"""Data-only RicePlate panel recipes with a temporary Waybar rendering adapter.

Recipe files are deliberately not executable plugins. The v1 layout vocabulary
is independent of Waybar so a future native RicePlate renderer can consume it.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from . import helpers
from .trusted_source import writable_by_others


MAX_RECIPE_BYTES = 64 * 1024
MAX_SELECTION_BYTES = 2048
WIDGETS = frozenset(("launcher", "tasks", "clock", "network", "audio", "battery", "bluetooth", "tray"))
SECTIONS = ("start", "center", "end")
COLORS = ("background", "foreground", "active")
METRIC_DEFAULTS = (104, 164, 96)
METRIC_FIELDS = ("launcher_width", "task_width", "clock_width")
METRIC_LIMITS = ((64, 256), (96, 256), (64, 256))
MAX_LAYOUT_NODES = 24
MAX_LAYOUT_LABELS = 8
MAX_LAYOUT_ACTIONS = 6
MAX_LAYOUT_DEPTH = 3
MAX_LAYOUT_ROOTS = 8
MAX_LAYOUT_CHILDREN = 6
MAX_DESKTOP_ICONS = 8
MAX_DESKTOP_WIDGETS = 12
# Look of the rich desktop widgets (clock, calendar, vitals, media, weather,
# storage, net-speed, notes, timer, updates).
DESKTOP_WIDGET_STYLES = ("meridian", "luna", "cobalt", "comic")
MAX_COMPONENT_DEFINITIONS = 8
COMPONENT_STATUS_BINDINGS = frozenset(("clock", "network", "audio", "battery", "bluetooth"))
DESKTOP_WIDGET_KINDS = frozenset(("clock", "date", "system", "text",
                                  "analog-clock", "digital-clock", "calendar", "vitals",
                                  "media", "weather",
                                  "storage", "net-speed", "notes", "timer", "updates"))
DESKTOP_WIDGET_WIDTH = 200
DESKTOP_WIDGET_HEIGHT = 96
ICON_WIDTH = 104
ICON_HEIGHT = 88
ICON_ACTIONS = frozenset(("applications", "terminal", "lock", "trash",
                          "documents", "computer", "network", "internet"))
# Schema v13 XP-style Start menu vocabulary. Each entry is a fixed identifier
# that the native renderer maps to a real backend or an honest unavailable
# state; a recipe never supplies a command, path, URL or handler name.
START_MENU_ACTIONS = frozenset(("internet", "email", "recent-documents", "printers",
                                "search", "network", "turn-off", "log-off"))
# Session commands that only the Start footer may present.
START_FOOTER_ONLY_ACTIONS = frozenset(("turn-off", "log-off"))
START_FOOTER_ACTIONS = frozenset(("log-off", "turn-off", "lock", "logout"))
START_CONTENT_KINDS = ("pinned", "frequent")
MAX_START_GROUPS = 6
MAX_START_RIGHT_ACTIONS = 12
MAX_START_FOOTER_ACTIONS = 2
MAX_START_PINNED = 4
MAX_START_FREQUENT = 8
MAX_START_LEFT_ITEMS = 10
MENU_ACTIONS = frozenset(("applications", "terminal", "lock", "logout",
                          "documents", "computer", "pictures", "music",
                          "wifi-toggle", "bluetooth-toggle", "audio-mute", "audio-up", "audio-down",
                          "notifications", "settings", "clip-history", "help", "run")
                         ) | START_MENU_ACTIONS
# Only explicitly supported radio/audio controls work from a panel;
# recipes cannot provide arbitrary commands or backend arguments.
PANEL_ACTIONS = frozenset(("applications", "terminal", "settings", "lock",
                           "clip-history", "show-desktop"))
# Schema v13 Quick Launch entries resolved to the desktop's real web browser
# and mail client (or shown unavailable); never a recipe-supplied command.
QUICK_LAUNCH_ACTIONS = frozenset(("internet", "email"))


def panel_action_command(action: str) -> str:
    """The Waybar/labwc command for a panel action (never a rice-supplied string)."""
    helper = HELPER_PANEL_ACTIONS.get(action)
    if helper is not None:
        return helpers.helper_command(helper)
    return PANEL_ACTION_COMMANDS[action]


def panel_action_unavailable(action: str) -> str:
    """Why the action cannot start right now ("" when it can)."""
    helper = HELPER_PANEL_ACTIONS.get(action)
    if helper is None:
        return ""
    result = helpers.resolve(helper)
    return "" if result.ok else result.reason


def menu_actions_for(schema_version: int) -> frozenset[str]:
    """Menu action identifiers a recipe of this schema version may name."""
    return MENU_ACTIONS if schema_version >= 13 else MENU_ACTIONS - START_MENU_ACTIONS


def panel_actions_for(schema_version: int) -> frozenset[str]:
    """Panel action-button identifiers a recipe of this schema version may name."""
    return PANEL_ACTIONS | QUICK_LAUNCH_ACTIONS if schema_version >= 13 else PANEL_ACTIONS
PANEL_CONTROLS = frozenset(("wifi-toggle", "bluetooth-toggle", "audio-mute", "audio-up", "audio-down"))
# "applications" and "terminal" are not fixed commands: they come from the
# validated helper table (``helpers``), see ``panel_action_command``.
HELPER_PANEL_ACTIONS = {"applications": "launcher", "terminal": "terminal"}
PANEL_ACTION_COMMANDS = {
    "settings": "ricebowl de settings", "lock": "ricebowl de lock",
    "clip-history": "ricebowl de clip --clip-op gui",
}
WALLPAPERS = frozenset(("aero-seven-blue", "aero-seven-night", "luna-hills",
                        "classic-teal", "ten-blue", "ten-midnight", "chrome-pastel",
                        "frutiger-future", "aurora-day", "aurora-night",
                        "meridian-day", "meridian-night", "phantom-crimson"))
BUILTINS = {
    "classic": Path(__file__).resolve().parent / "resources/recipes/classic.json",
    "chrome": Path(__file__).resolve().parent / "resources/recipes/chrome.json",
}

# The opt-in Luna demo is shipped but not a RESERVED built-in identifier:
# existing owner-private XP Luna imports must retain priority and stay valid.
# Installer copies examples/wayland into its user-local bundle.
SHIPPED_PRESETS = {
    "xp-luna-columns": Path(__file__).resolve().parents[2]
                       / "examples/wayland/xp-luna-columns.json",
    "meridian": Path(__file__).resolve().parents[2]
                / "examples/wayland/meridian.json",
    "win10": Path(__file__).resolve().parents[2]
             / "examples/wayland/win10.json",
    "phantom": Path(__file__).resolve().parents[2]
               / "examples/wayland/phantom.json",
}

MAX_SHELL_FEATURES = 16
MAX_BARS = 4
BAR_EDGES = frozenset(("top", "bottom", "left", "right"))
BAR_OUTPUT_POLICIES = frozenset(("all", "primary"))
SHELL_PROFILES = frozenset(("generic", "xp-luna", "meridian", "win10", "phantom"))
THEME_MODES = frozenset(("system", "light", "dark"))
THEME_FONT_FAMILIES = frozenset(("Inter", "Liberation Sans"))
LUNA_ONLY_FEATURES = frozenset((
    "clock.luna_format",
    "desktop.xp_icons",
    "dialogs.xp_session",
    "hotkeys.luna",
    "lock.xp_scene",
    "menu.xp_context_menus",
    "start_menu.columns",
    "taskbar.quick_launch",
    "taskbar.xp_chrome",
    "tray.status_cards",
    "typography.proportional_ui",
    "window_chrome.luna",
))
SHELL_FEATURES = LUNA_ONLY_FEATURES | frozenset((
    "meridian.desktop",
    "meridian.dock",
    "meridian.menubar",
    "window_chrome.meridian",
    "win10.taskbar",
    "win10.start_menu",
    "win10.action_center",
    "window_chrome.win10",
    "phantom.desktop",
    "phantom.dock",
    "phantom.topbar",
    "window_chrome.phantom",
))
LUNA_PROFILE_FEATURES = tuple(sorted(LUNA_ONLY_FEATURES))


class RecipeError(ValueError):
    """Invalid or unsupported RicePlate recipe; no desktop changes made."""


class SelectionConflict(RecipeError):
    """Next-login selection changed since the caller last inspected it."""


class SelectionDamaged(RecipeError):
    """The saved selection is ours, but its content is no valid selection."""


class SelectionStateConflict(SelectionConflict):
    """A guarded live switch lost a complete-state race before writing."""


class RecipeFingerprintMismatch(RecipeError):
    """Recipe changed since Creator's semantic review."""


@dataclass(frozen=True)
class LayoutNode:
    """A bounded, typed, non-executable horizontal panel composition node."""

    kind: str
    value: str | int = ""
    gap: int = 0
    children: tuple[LayoutNode, ...] = ()
    label: str = ""


@dataclass(frozen=True)
class MenuContent:
    kind: str
    title: str
    limit: int


@dataclass(frozen=True)
class MenuGroup:
    title: str
    actions: tuple[str, ...]
    content: tuple[MenuContent, ...] | None = None


@dataclass(frozen=True)
class DesktopIcon:
    label: str
    action: str
    x: int
    y: int


@dataclass(frozen=True)
class DesktopWidget:
    widget_id: str
    kind: str
    x: int
    y: int
    component_ref: str | None = None
    text: str = ""


@dataclass(frozen=True)
class ComponentDefinition:
    component_id: str
    role: str
    binding: str
    label: str


@dataclass(frozen=True)
class Appearance:
    """Portable, bounded presentation values (never commands or file paths)."""

    font_scale: int
    font_weight: str
    item_spacing: int
    hover: str
    focus: str
    disabled: str


@dataclass(frozen=True)
class Artwork:
    """Only named content-addressed local assets; no paths or executable URLs."""

    font: str
    icons: tuple[str, str, str]


def builtin_fonts(schema_version: int) -> frozenset[str]:
    """Interface fonts that ship with RiceBowl; every other font is an asset."""
    if schema_version >= 14:
        return frozenset(("builtin", "builtin-luna-ui", "builtin-meridian-ui"))
    if schema_version >= 12:
        return frozenset(("builtin", "builtin-luna-ui"))
    return frozenset(("builtin",))


def _parse_artwork(raw: Any, *, schema_version: int = 11) -> Artwork:
    from .style_assets import FONT_ID, ICON_ID, ICON_ACTIONS
    data = _strict_keys(raw, {"font", "icons"}, "Artwork")
    names = _strict_keys(data["icons"], set(ICON_ACTIONS), "Desktop icon art")
    font = data["font"]
    if type(font) is not str or not (font in builtin_fonts(schema_version) or FONT_ID.fullmatch(font)):
        raise RecipeError("Font must name a builtin or content-addressed TrueType asset")
    icons = tuple(names[key] for key in ICON_ACTIONS)
    builtins = {"builtin", "builtin-luna"} if schema_version >= 12 else {"builtin"}
    if any(type(value) is not str or not (value in builtins or ICON_ID.fullmatch(value))
           for value in icons):
        raise RecipeError("Icons must name builtin or content-addressed PNG assets")
    return Artwork(font, icons)


def _parse_appearance(raw: Any) -> Appearance:
    data = _strict_keys(raw, {"font_scale", "font_weight", "item_spacing",
                              "hover", "focus", "disabled"}, "Appearance")
    if (type(data["font_scale"]) is not int or data["font_scale"] not in (1, 2)
            or data["font_weight"] not in ("regular", "bold")
            or type(data["item_spacing"]) is not int or
            not 0 <= data["item_spacing"] <= 16
            or any(type(data[key]) is not str or
                   re.fullmatch(r"#[0-9a-fA-F]{6}", data[key]) is None
                   for key in ("hover", "focus", "disabled"))):
        raise RecipeError("Invalid bounded appearance tokens")
    return Appearance(**data)


@dataclass(frozen=True)
class LauncherDecoration:
    label: str
    background: str
    foreground: str
    radius: int


@dataclass(frozen=True)
class MenuPalette:
    background: str
    foreground: str
    header: str
    header_foreground: str
    selection: str


def _parse_launcher(raw: Any) -> LauncherDecoration:
    data = _strict_keys(raw, {"label", "background", "foreground", "radius"},
                        "Launcher decoration")
    if (not _safe_label(data["label"], 16)
            or type(data["radius"]) is not int or not 0 <= data["radius"] <= 20
            or any(type(data[key]) is not str or
                   re.fullmatch(r"#[0-9a-fA-F]{6}", data[key]) is None
                   for key in ("background", "foreground"))):
        raise RecipeError("Invalid bounded launcher decoration")
    return LauncherDecoration(**data)


def _parse_menu_palette(raw: Any) -> MenuPalette:
    fields = set(MenuPalette.__dataclass_fields__)
    data = _strict_keys(raw, fields, "Menu palette")
    if any(type(data[key]) is not str or
           re.fullmatch(r"#[0-9a-fA-F]{6}", data[key]) is None for key in fields):
        raise RecipeError("Menu palette requires five hexadecimal colors")
    return MenuPalette(**data)


@dataclass(frozen=True)
class WindowRegion:
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class DesktopComposition:
    widgets: tuple[DesktopWidget, ...]
    window_region: WindowRegion
    compact_hide_widgets: tuple[str, ...]
    widget_style: str = "meridian"
    # Widgets that start switched off; Settings turns them on (desktop-widgets.json "enabled").
    default_off_widgets: tuple[str, ...] = ()


@dataclass(frozen=True)
class ShellConfig:
    profile: str
    features: tuple[str, ...]


def _parse_shell(raw: Any) -> ShellConfig:
    data = _strict_keys(raw, {"profile", "features"}, "Shell configuration")
    profile = data["profile"]
    features = data["features"]
    if type(profile) is not str or profile not in SHELL_PROFILES:
        raise RecipeError("Unknown RicePlate shell profile")
    if not isinstance(features, list) or len(features) > MAX_SHELL_FEATURES:
        raise RecipeError("Shell feature list must be a bounded array")
    seen: set[str] = set()
    parsed: list[str] = []
    for item in features:
        if type(item) is not str or item not in SHELL_FEATURES:
            raise RecipeError("Unknown RicePlate shell feature")
        if item in seen:
            raise RecipeError("Duplicate RicePlate shell feature")
        seen.add(item)
        parsed.append(item)
    return ShellConfig(profile, tuple(parsed))


@dataclass(frozen=True)
class BarSpec:
    bar_id: str
    edge: str
    height: int
    exclusive_zone: int
    outputs: str
    layout: tuple[tuple[LayoutNode, ...], ...]
    auto_hide: bool = False


def _parse_bars(raw: Any, *, schema_version: int,
                components: dict[str, ComponentDefinition]) -> tuple[BarSpec, ...]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_BARS:
        raise RecipeError("Bars list requires 1–4 entries")
    seen_ids: set[str] = set()
    parsed: list[BarSpec] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise RecipeError("Bar entry must be a JSON object")
        allowed = {"id", "edge", "height", "exclusive_zone", "outputs", "layout"}
        if "auto_hide" in entry:
            allowed.add("auto_hide")
        bar = _strict_keys(entry, allowed, "Bar")
        bar_id = bar["id"]
        if (type(bar_id) is not str
                or re.fullmatch(r"[a-z][a-z0-9-]{1,23}", bar_id) is None
                or bar_id in seen_ids):
            raise RecipeError("Invalid or duplicate bar ID")
        seen_ids.add(bar_id)
        edge = bar["edge"]
        if type(edge) is not str or edge not in BAR_EDGES:
            raise RecipeError("Bar edge must be top, bottom, left or right")
        height = bar["height"]
        if type(height) is not int or not 20 <= height <= 128:
            raise RecipeError("Bar height must be 20–128 logical pixels")
        exclusive_zone = bar["exclusive_zone"]
        if type(exclusive_zone) is not int or not -1 <= exclusive_zone <= 128:
            raise RecipeError("Bar exclusive_zone must be -1–128")
        outputs = bar["outputs"]
        if type(outputs) is not str or outputs not in BAR_OUTPUT_POLICIES:
            raise RecipeError("Bar outputs policy must be all or primary")
        auto_hide = bar.get("auto_hide", False)
        if type(auto_hide) is not bool:
            raise RecipeError("Bar auto_hide must be a boolean")
        layout_nodes, all_widgets = _parse_layout(bar["layout"], schema_version=schema_version,
                                                  components=components)
        if len(all_widgets) != len(set(all_widgets)):
            raise RecipeError("A bar widget may appear only once per bar")
        if all(not section for section in layout_nodes):
            raise RecipeError("Bar layout must contain at least one item")
        parsed.append(BarSpec(bar_id, edge, height, exclusive_zone, outputs,
                              layout_nodes, auto_hide))
    return tuple(parsed)


@dataclass(frozen=True)
class ThemePalette:
    bar_background: str
    bar_foreground: str
    bar_border: str
    dock_background: str
    dock_border: str
    surface: str
    surface_foreground: str
    surface_muted: str
    surface_border: str
    hover: str
    focus: str
    disabled: str
    wallpaper: str


@dataclass(frozen=True)
class ThemeRadii:
    bar: int
    dock: int
    tile: int
    card: int
    control: int
    window: int


@dataclass(frozen=True)
class ThemeMetrics:
    menubar_height: int
    dock_tile_size: int
    dock_tile_min: int
    dock_tile_max: int
    dock_padding: int
    dock_spacing: int
    menubar_item_spacing: int


@dataclass(frozen=True)
class ThemeWeights:
    regular: int
    medium: int
    semibold: int
    bold: int


@dataclass(frozen=True)
class ThemeTypography:
    family: str
    weights: ThemeWeights


@dataclass(frozen=True)
class ThemeTokens:
    mode: str
    accent: str
    light: ThemePalette
    dark: ThemePalette
    radii: ThemeRadii
    metrics: ThemeMetrics
    typography: ThemeTypography

    def palette(self, scheme: str) -> ThemePalette:
        return self.dark if scheme == "dark" else self.light


def _parse_hex_color(value: Any, label: str) -> str:
    if type(value) is not str or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise RecipeError(f"Invalid six-digit hexadecimal color: {label}")
    return value


def _parse_theme_palette(raw: Any, label: str) -> ThemePalette:
    color_keys = (
        "bar_background", "bar_foreground", "bar_border",
        "dock_background", "dock_border",
        "surface", "surface_foreground", "surface_muted", "surface_border",
        "hover", "focus", "disabled",
    )
    data = _strict_keys(raw, set(color_keys) | {"wallpaper"}, f"Theme {label} palette")
    parsed_colors = {key: _parse_hex_color(data[key], f"{label}.{key}") for key in color_keys}
    wallpaper = data["wallpaper"]
    if type(wallpaper) is not str or wallpaper not in WALLPAPERS:
        raise RecipeError("Theme palette wallpaper must name a bundled wallpaper")
    return ThemePalette(**parsed_colors, wallpaper=wallpaper)


def _parse_theme(raw: Any) -> ThemeTokens:
    data = _strict_keys(
        raw,
        {"mode", "accent", "light", "dark", "radii", "metrics", "typography"},
        "Theme design tokens",
    )
    mode = data["mode"]
    if type(mode) is not str or mode not in THEME_MODES:
        raise RecipeError("Theme mode must be system, light or dark")
    accent = _parse_hex_color(data["accent"], "theme.accent")
    light = _parse_theme_palette(data["light"], "light")
    dark = _parse_theme_palette(data["dark"], "dark")
    radii_keys = ("bar", "dock", "tile", "card", "control", "window")
    radii_raw = _strict_keys(data["radii"], set(radii_keys), "Theme radii")
    for key in radii_keys:
        val = radii_raw[key]
        if type(val) is not int or not 0 <= val <= 32:
            raise RecipeError("Theme corner radii must be 0–32 logical pixels")
    radii = ThemeRadii(**{key: radii_raw[key] for key in radii_keys})
    metrics_keys = (
        "menubar_height", "dock_tile_size", "dock_tile_min", "dock_tile_max",
        "dock_padding", "dock_spacing", "menubar_item_spacing",
    )
    m = _strict_keys(data["metrics"], set(metrics_keys), "Theme metrics")
    if any(type(m[key]) is not int for key in metrics_keys):
        raise RecipeError("Theme metrics must be integers")
    if (not 20 <= m["menubar_height"] <= 40
            or not 24 <= m["dock_tile_min"] <= 64
            or not 48 <= m["dock_tile_max"] <= 128
            or m["dock_tile_min"] > m["dock_tile_max"]
            or not m["dock_tile_min"] <= m["dock_tile_size"] <= m["dock_tile_max"]
            or not 0 <= m["dock_padding"] <= 24
            or not 0 <= m["dock_spacing"] <= 24
            or not 2 <= m["menubar_item_spacing"] <= 24):
        raise RecipeError("Theme metrics exceed bounded layout limits")
    metrics = ThemeMetrics(**{key: m[key] for key in metrics_keys})
    typo = _strict_keys(data["typography"], {"family", "weights"}, "Theme typography")
    family = typo["family"]
    if type(family) is not str or family not in THEME_FONT_FAMILIES:
        raise RecipeError("Theme typography family must be Inter or Liberation Sans")
    weight_keys = ("regular", "medium", "semibold", "bold")
    w = _strict_keys(typo["weights"], set(weight_keys), "Theme typography weights")
    if (any(type(w[key]) is not int or not 100 <= w[key] <= 900 for key in weight_keys)
            or not (w["regular"] <= w["medium"] <= w["semibold"] <= w["bold"])):
        raise RecipeError("Theme typography weights must be non-decreasing 100–900")
    weights = ThemeWeights(**{key: w[key] for key in weight_keys})
    return ThemeTokens(mode, accent, light, dark, radii, metrics, ThemeTypography(family, weights))


@dataclass(frozen=True)
class PanelRecipe:
    recipe_id: str
    name: str
    position: str
    height: int
    sections: tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]
    colors: tuple[str, str, str]
    metrics: tuple[int, int, int] | None = None
    layout: tuple[tuple[LayoutNode, ...], ...] | None = None
    schema_version: int = 1
    menu: tuple[str, tuple[MenuGroup, ...]] | None = None
    wallpaper: str | None = None
    tokens: tuple[int, int] | None = None
    compact: tuple[int, tuple[tuple[LayoutNode, ...], ...]] | None = None
    desktop_icons: tuple[DesktopIcon, ...] | None = None
    menu_presentation: str = "tabs"
    composition: DesktopComposition | None = None
    components: tuple[ComponentDefinition, ...] = ()
    appearance: Appearance | None = None
    artwork: Artwork | None = None
    launcher: LauncherDecoration | None = None
    menu_palette: MenuPalette | None = None
    shell: ShellConfig | None = None
    bars: tuple[BarSpec, ...] | None = None
    theme: ThemeTokens | None = None

    @property
    def effective_bars(self) -> tuple[BarSpec, ...]:
        if self.bars is not None:
            return self.bars
        layout = self.layout or tuple(
            tuple(LayoutNode("widget", widget) for widget in section)
            for section in self.sections
        )
        return (BarSpec("primary", self.position, self.height, self.height,
                        "all", layout, False),)

    @property
    def effective_shell(self) -> ShellConfig:
        if self.shell is not None:
            return self.shell
        if self.schema_version <= 13 and self.recipe_id == "xp-luna-columns":
            return ShellConfig("xp-luna", LUNA_PROFILE_FEATURES)
        return ShellConfig("generic", ())

    @property
    def shell_profile(self) -> str:
        return self.effective_shell.profile

    def has_feature(self, feature: str) -> bool:
        if feature not in SHELL_FEATURES:
            raise ValueError(f"Unknown shell feature: {feature!r}")
        return feature in self.effective_shell.features


def _parse_components(raw: Any) -> dict[str, ComponentDefinition]:
    """A bounded per-rice registry of bindings to existing native capabilities."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_COMPONENT_DEFINITIONS:
        raise RecipeError("Component library needs 1–8 definitions")
    result: dict[str, ComponentDefinition] = {}
    for entry in raw:
        entry = _strict_keys(entry, {"id", "role", "binding", "label"}, "Component definition")
        identifier, role, binding, label = (entry[key] for key in
                                             ("id", "role", "binding", "label"))
        if (type(identifier) is not str or
                re.fullmatch(r"[a-z][a-z0-9-]{1,23}", identifier) is None or
                type(role) is not str or type(binding) is not str or
                type(label) is not str or not _safe_label(label, 16) or
                (role == "status" and binding not in COMPONENT_STATUS_BINDINGS) or
                (role == "action" and binding not in PANEL_ACTIONS | PANEL_CONTROLS) or
                role not in ("status", "action") or identifier in result):
            raise RecipeError("Invalid or duplicate component capability binding")
        result[identifier] = ComponentDefinition(identifier, role, binding, label)
    return result


def _parse_composition(raw: Any, *, components: dict[str, ComponentDefinition] | None = None,
                       schema_version: int = 8
                       ) -> DesktopComposition:
    """Bounded desktop composition with validated shared status/action bindings."""
    style = "meridian"
    if type(raw) is dict and "widget_style" in raw:
        if schema_version < 9 or raw["widget_style"] not in DESKTOP_WIDGET_STYLES:
            raise RecipeError("Unknown or unsupported desktop widget style")
        style = raw["widget_style"]
        raw = {key: value for key, value in raw.items() if key != "widget_style"}
    default_off = ()
    if type(raw) is dict and "default_off_widgets" in raw:
        if schema_version < 9 or type(raw["default_off_widgets"]) is not list:
            raise RecipeError("Unsupported default-off widget list")
        default_off = tuple(raw["default_off_widgets"])
        raw = {key: value for key, value in raw.items() if key != "default_off_widgets"}
    data = _strict_keys(raw, {"widgets", "window_region", "compact_hide_widgets"},
                        "Desktop composition")
    raw_widgets = data["widgets"]
    if not isinstance(raw_widgets, list) or len(raw_widgets) > MAX_DESKTOP_WIDGETS:
        raise RecipeError(f"Desktop composition supports at most {MAX_DESKTOP_WIDGETS} widgets")
    widgets: list[DesktopWidget] = []
    for item in raw_widgets:
        component = type(item) is dict and item.get("kind") == "component"
        text = type(item) is dict and item.get("kind") == "text" and schema_version >= 9
        keys = ({"id", "kind", "ref", "x", "y"} if component else
                {"id", "kind", "text", "x", "y"} if text else {"id", "kind", "x", "y"})
        item = _strict_keys(item, keys, "Desktop widget")
        bound = components.get(item["ref"]) if component and components is not None \
            and type(item["ref"]) is str else None
        if (type(item["id"]) is not str or
                re.fullmatch(r"[a-z][a-z0-9-]{1,23}", item["id"]) is None or
                type(item["kind"]) is not str or
                not (item["kind"] in (DESKTOP_WIDGET_KINDS if schema_version >= 9 else
                                     ("clock", "date", "system")) or
                     component and bound is not None and bound.role in ("status", "action")
                     and schema_version >= 9) or
                (text and not _safe_label(item["text"], 22)) or
                type(item["x"]) is not int or type(item["y"]) is not int or
                not 0 <= item["x"] <= 16_384 or not 0 <= item["y"] <= 16_384):
            raise RecipeError("Invalid declarative desktop widget")
        if any(widget.widget_id == item["id"] for widget in widgets):
            raise RecipeError("Duplicate desktop widget ID")
        widgets.append(DesktopWidget(item["id"], bound.binding if component else item["kind"],
                                     item["x"], item["y"], item["ref"] if component else None,
                                     item["text"] if text else ""))
    region = _strict_keys(data["window_region"], {"x", "y", "width", "height"},
                          "Reserved window region")
    if (any(type(region[key]) is not int for key in ("x", "y", "width", "height")) or
            not 0 <= region["x"] <= 99 or not 0 <= region["y"] <= 99 or
            not 1 <= region["width"] <= 100 or not 1 <= region["height"] <= 100 or
            region["x"] + region["width"] > 100 or
            region["y"] + region["height"] > 100):
        raise RecipeError("Reserved window region must fit within 0–100 percent")
    hidden = data["compact_hide_widgets"]
    ids = {widget.widget_id for widget in widgets}
    if (not isinstance(hidden, list) or len(hidden) > MAX_DESKTOP_WIDGETS or
            any(type(item) is not str or item not in ids for item in hidden) or
            len(set(hidden)) != len(hidden)):
        raise RecipeError("Compact widget IDs must be unique members of the layout")
    if (len(default_off) > MAX_DESKTOP_WIDGETS or len(set(default_off)) != len(default_off) or
            any(type(item) is not str or item not in ids for item in default_off)):
        raise RecipeError("Default-off widget IDs must be unique members of the layout")
    return DesktopComposition(tuple(widgets), WindowRegion(**region), tuple(hidden), style,
                              default_off)


def _safe_label(value: Any, limit: int = 24) -> bool:
    return type(value) is str and re.fullmatch(
        rf"[A-Za-z0-9 ._:+-]{{1,{limit}}}", value) is not None


def is_start_menu(value: Any, schema_version: int) -> bool:
    """Schema v13 themed columns use the XP Start structure (see RICEPACK_SPEC)."""
    return (schema_version >= 13 and isinstance(value, dict)
            and value.get("presentation") == "columns" and "colors" in value)


def _parse_start_menu(value: dict[str, Any]) -> tuple[str, tuple[MenuGroup, ...]]:
    """XP Start: left programs column, separated right blocks, session footer.

    groups[0] holds pinned fixed actions followed by ``applications`` (All
    Programs) and ``pinned``/``frequent`` content sources; groups[1:-1] are
    right-column blocks drawn with a separator between them; groups[-1] is the
    footer. Titles are accessible group names, not painted headings.
    """
    data = _strict_keys(value, {"title", "presentation", "colors", "groups"}, "Menu")
    if not _safe_label(data["title"], 32):
        raise RecipeError("Menu title must be safe printable ASCII")
    groups = data["groups"]
    if not isinstance(groups, list) or not 3 <= len(groups) <= MAX_START_GROUPS:
        raise RecipeError("Start menu requires 3-6 groups")
    seen: set[str] = set()
    result: list[MenuGroup] = []
    right_total = 0
    for index, raw in enumerate(groups):
        left, footer = index == 0, index == len(groups) - 1
        group = _strict_keys(raw, {"title", "actions", "content"} if left
                             else {"title", "actions"}, "Start menu group")
        actions = group["actions"]
        limit = (MAX_START_PINNED + 1 if left else
                 MAX_START_FOOTER_ACTIONS if footer else MAX_START_RIGHT_ACTIONS)
        if (not _safe_label(group["title"]) or not isinstance(actions, list)
                or not 1 <= len(actions) <= limit
                or any(type(action) is not str or action not in MENU_ACTIONS
                       or action in seen
                       or (footer and action not in START_FOOTER_ACTIONS)
                       or (not footer and action in START_FOOTER_ONLY_ACTIONS)
                       for action in actions)
                or len(actions) != len(set(actions))):
            raise RecipeError("Start menu group uses unsupported or duplicate actions")
        seen.update(actions)
        if not left and not footer:
            right_total += len(actions)
        content = None
        if left:
            if actions[-1] != "applications":
                raise RecipeError("Start menu programs column must end with applications")
            sections = group["content"]
            if not isinstance(sections, list) or not 1 <= len(sections) <= 2:
                raise RecipeError("Start menu content requires one or two sections")
            parsed: list[MenuContent] = []
            for section in sections:
                section = _strict_keys(section, {"type", "title", "limit"}, "Menu content")
                kind, bound = section["type"], section["limit"]
                if (type(kind) is not str or kind not in START_CONTENT_KINDS
                        or any(item.kind == kind for item in parsed)
                        or (kind == "pinned" and parsed)
                        or not _safe_label(section["title"])
                        or type(bound) is not int or bound < 1
                        or bound > (MAX_START_PINNED if kind == "pinned" else MAX_START_FREQUENT)):
                    raise RecipeError("Invalid, repeated or out-of-order Start content")
                parsed.append(MenuContent(kind, section["title"], bound))
            pinned = next((item.limit for item in parsed if item.kind == "pinned"), 0)
            fixed = len(actions) - 1
            # Every fixed pinned action is visible; spare slots are reserved
            # for the user's own pins. Without a pinned area none may exist.
            if (fixed > pinned
                    or sum(item.limit for item in parsed) > MAX_START_LEFT_ITEMS):
                raise RecipeError("Start menu pinned/frequent budget is inconsistent")
            content = tuple(parsed)
        result.append(MenuGroup(group["title"], tuple(actions), content))
    if right_total > MAX_START_RIGHT_ACTIONS:
        raise RecipeError("Start menu right column exceeds twelve actions")
    return data["title"], tuple(result)


def _parse_menu(value: Any, *, schema_version: int = 4) -> tuple[str, tuple[MenuGroup, ...]]:
    if is_start_menu(value, schema_version):
        return _parse_start_menu(value)
    if schema_version >= 6 and isinstance(value, dict):
        allowed = {"title", "groups"}
        if "presentation" in value:
            if (type(value["presentation"]) is not str
                    or value["presentation"] not in ("tabs", "sidebar", "columns")
                    or value["presentation"] == "columns"
                    and (schema_version < 12 or len(value.get("groups", [])) != 3
                         or not isinstance(value["groups"][0], dict)
                         or "content" not in value["groups"][0]
                         or any(not isinstance(group, dict) or "content" in group
                                or not isinstance(group.get("actions"), list)
                                or len(group["actions"]) > (8 if "colors" in value else 2)
                                for group in value["groups"][1:])
                         or sum(len(group["actions"])
                                for group in value["groups"][1:]) > (10 if "colors" in value else 4))):
                raise RecipeError("Menu presentation requires a compatible bounded layout")
            allowed.add("presentation")
        if "colors" in value and schema_version >= 12:
            allowed.add("colors")
        _strict_keys(value, allowed, "Menu")
        data = value
    else:
        data = _strict_keys(value, {"title", "groups"}, "Menu")
    if not _safe_label(data["title"], 32):
        raise RecipeError("Menu title must be safe printable ASCII")
    groups = data["groups"]
    if not isinstance(groups, list) or not 1 <= len(groups) <= 4:
        raise RecipeError("Menu requires 1-4 groups")
    result: list[MenuGroup] = []
    seen: set[str] = set()
    for group_index, value in enumerate(groups):
        if isinstance(value, dict) and "content" in value and schema_version >= 6:
            group = _strict_keys(value, {"title", "actions", "content"}, "Menu group")
        else:
            group = _strict_keys(value, {"title", "actions"}, "Menu group")
        actions = group["actions"]
        # Rust and Creator share the same opt-in Luna shelf bounds.
        luna_columns = (schema_version >= 12 and
                        data.get("presentation") == "columns" and
                        "colors" in data)
        group_limit = (8 if luna_columns and group_index == 1
                       else 2 if luna_columns and group_index == 2
                       else 4)
        if (not _safe_label(group["title"]) or not isinstance(actions, list)
                or not 1 <= len(actions) <= group_limit or any(type(action) is not str
                or action not in MENU_ACTIONS or action in seen
                or action in START_MENU_ACTIONS
                or (action in ("run", "help") and not luna_columns)
                for action in actions)
                or len(actions) != len(set(actions))):
            raise RecipeError("Menu group uses unsupported or duplicate actions")
        seen.update(actions)
        content = None
        if "content" in group:
            sections = group["content"]
            if not isinstance(sections, list) or not 1 <= len(sections) <= 2:
                raise RecipeError("Menu content requires one or two sections")
            parsed: list[MenuContent] = []
            sources: set[str] = set()
            for section in sections:
                section = _strict_keys(section, {"type", "title", "limit"}, "Menu content")
                kind = section["type"]
                if (type(kind) is not str or kind not in
                    ("actions", "favorites", "apps-list", "apps-grid")
                    or kind in sources or not _safe_label(section["title"])
                    or type(section["limit"]) is not int or not 1 <= section["limit"] <= 4):
                    raise RecipeError("Invalid or repeated menu content source")
                sources.add(kind)
                parsed.append(MenuContent(kind, section["title"], section["limit"]))
            # X11-parity Luna columns reserve four real recent applications
            # and two action tiles. All other recipes retain the four-item cap.
            max_visible = 6 if luna_columns and group_index == 0 else 4
            if sum(section.limit for section in parsed) > max_visible:
                raise RecipeError("Menu content exceeds its presentation item budget")
            content = tuple(parsed)
        result.append(MenuGroup(group["title"], tuple(actions), content))
    return data["title"], tuple(result)


def _parse_desktop_icons(value: Any) -> tuple[DesktopIcon, ...]:
    """Only known actions and bounded, non-overlapping 104x88 icon regions."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_DESKTOP_ICONS:
        raise RecipeError("Desktop icon list must have 1-8 entries")
    result: list[DesktopIcon] = []
    for raw in value:
        icon = _strict_keys(raw, {"label", "action", "x", "y"}, "Desktop icon")
        if (not _safe_label(icon["label"], 12)
                or type(icon["action"]) is not str or icon["action"] not in ICON_ACTIONS):
            raise RecipeError("Unsupported desktop icon action or label")
        if (type(icon["x"]) is not int or not 0 <= icon["x"] <= 4096
                or type(icon["y"]) is not int or not 72 <= icon["y"] <= 4096):
            raise RecipeError("Desktop icon position must be x 0-4096 and y 72-4096")
        item = DesktopIcon(icon["label"], icon["action"], icon["x"], icon["y"])
        if any(abs(other.x - item.x) < ICON_WIDTH
               and abs(other.y - item.y) < ICON_HEIGHT for other in result):
            raise RecipeError("Desktop icon hit regions overlap")
        result.append(item)
    return tuple(result)


def _object_without_duplicates(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise RecipeError("Duplicate recipe key")
        result[key] = value
    return result


def _strict_keys(value: Any, keys: set[str], context: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        raise RecipeError(f"{context} must contain exactly: {', '.join(sorted(keys))}")
    return value


def _parse_layout_node(raw: Any, depth: int, counts: list[int], widgets: list[str],
                       actions: dict[str, str], *, schema_version: int,
                       components: dict[str, ComponentDefinition] | None = None) -> LayoutNode:
    """Validate one reusable primitive; never interpret fields as commands."""
    counts[0] += 1
    if depth > MAX_LAYOUT_DEPTH or counts[0] > MAX_LAYOUT_NODES:
        raise RecipeError("Panel layout exceeds bounded depth or node count")
    if not isinstance(raw, dict) or type(raw.get("type")) is not str:
        raise RecipeError("Panel layout node needs a known type")
    kind = raw["type"]
    if kind == "component":
        _strict_keys(raw, {"type", "ref"}, "Component reference")
        ref = raw["ref"]
        bound = components.get(ref) if type(ref) is str and components else None
        if schema_version < 9 or bound is None:
            raise RecipeError("Unknown or unsupported component reference")
        if bound.role == "status":
            widgets.append(bound.binding)
        else:
            if bound.binding in actions or len(actions) >= MAX_LAYOUT_ACTIONS:
                raise RecipeError("Duplicate or excessive component action binding")
            actions[bound.binding] = bound.label
        return LayoutNode(kind, ref)
    if kind == "widget":
        _strict_keys(raw, {"type", "id"}, "Widget node")
        if type(raw["id"]) is not str or raw["id"] not in WIDGETS:
            raise RecipeError("Unsupported panel widget ID")
        widgets.append(raw["id"])
        return LayoutNode(kind, raw["id"])
    if kind == "gap":
        _strict_keys(raw, {"type", "width"}, "Gap node")
        if type(raw["width"]) is not int or not 4 <= raw["width"] <= 64:
            raise RecipeError("Panel gap width must be 4-64 logical pixels")
        return LayoutNode(kind, raw["width"])
    if kind == "divider":
        _strict_keys(raw, {"type", "width"}, "Divider node")
        if type(raw["width"]) is not int or not 6 <= raw["width"] <= 32:
            raise RecipeError("Panel divider width must be 6-32 logical pixels")
        return LayoutNode(kind, raw["width"])
    if kind == "label":
        _strict_keys(raw, {"type", "text"}, "Label node")
        text = raw["text"]
        if (type(text) is not str or not re.fullmatch(r"[A-Za-z0-9 ._:+-]{1,24}", text)):
            raise RecipeError("Panel label must be 1-24 safe printable ASCII characters")
        counts[1] += 1
        if counts[1] > MAX_LAYOUT_LABELS:
            raise RecipeError("Too many panel labels")
        return LayoutNode(kind, text)
    if kind in ("action", "control"):
        _strict_keys(raw, {"type", "id", "label"}, "Panel button node")
        action_id, label = raw["id"], raw["label"]
        minimum = 7 if kind == "control" else 6
        allowed = PANEL_CONTROLS if kind == "control" else panel_actions_for(schema_version)
        if (schema_version < minimum or type(action_id) is not str
                or action_id not in allowed or not _safe_label(label, 16)):
            raise RecipeError("Panel button needs a supported schema, known ID and safe label")
        if action_id in actions:
            raise RecipeError("Duplicate panel button ID")
        if len(actions) >= MAX_LAYOUT_ACTIONS:
            raise RecipeError("Too many panel actions")
        actions[action_id] = label
        return LayoutNode(kind, action_id, label=label)
    if kind == "group":
        _strict_keys(raw, {"type", "gap", "children"}, "Group node")
        children = raw["children"]
        if (depth >= MAX_LAYOUT_DEPTH or type(raw["gap"]) is not int
                or not 0 <= raw["gap"] <= 32 or not isinstance(children, list)
                or not 1 <= len(children) <= MAX_LAYOUT_CHILDREN):
            raise RecipeError("Group needs 1-6 children, 0-32px gap and bounded depth")
        return LayoutNode(kind, gap=raw["gap"], children=tuple(
            _parse_layout_node(child, depth + 1, counts, widgets, actions,
                               schema_version=schema_version, components=components)
            for child in children))
    raise RecipeError("Unsupported panel layout node or action")


def _parse_layout(raw: Any, *, schema_version: int = 3,
                  components: dict[str, ComponentDefinition] | None = None
                  ) -> tuple[tuple[tuple[LayoutNode, ...], ...], list[str]]:
    layout = _strict_keys(raw, set(SECTIONS), "Panel layout")
    counts = [0, 0]
    widgets: list[str] = []
    actions: dict[str, str] = {}
    result = []
    for section in SECTIONS:
        entries = layout[section]
        if not isinstance(entries, list) or len(entries) > MAX_LAYOUT_ROOTS:
            raise RecipeError("Panel layout section has more than eight roots")
        result.append(tuple(_parse_layout_node(entry, 1, counts, widgets, actions,
                            schema_version=schema_version, components=components)
                            for entry in entries))
    return (result[0], result[1], result[2]), widgets


def layout_node_json(node: LayoutNode) -> dict[str, Any]:
    """Canonical data representation consumed by Creator review and Waybar."""
    if node.kind == "group":
        return {"type": "group", "gap": node.gap,
                "children": [layout_node_json(child) for child in node.children]}
    if node.kind == "widget":
        return {"type": "widget", "id": node.value}
    if node.kind == "component":
        return {"type": "component", "ref": node.value}
    if node.kind in ("action", "control"):
        return {"type": node.kind, "id": node.value, "label": node.label}
    if node.kind == "label":
        return {"type": "label", "text": node.value}
    if node.kind == "divider":
        return {"type": "divider", "width": node.value}
    return {"type": "gap", "width": node.value}


def parse(raw: bytes) -> PanelRecipe:
    """Validate a bounded, declarative schema with no commands or asset paths."""
    if len(raw) > MAX_RECIPE_BYTES:
        raise RecipeError("RicePlate recipe exceeds the 64 KiB limit")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object_without_duplicates)
    except (UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise RecipeError(f"Invalid RicePlate recipe JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RecipeError("Recipe must be a JSON object")
    version = data.get("schema_version")
    if type(version) is not int or version not in range(1, 15):
        raise RecipeError("Unsupported RicePlate recipe schema version")
    expected = {"schema_version", "id", "name", "panel", "colors"}
    if version >= 4:
        expected.update(("menu", "desktop", "tokens", "responsive"))
    if version >= 8:
        expected.add("composition")
    if version >= 9:
        expected.add("components")
    if version >= 10:
        expected.add("appearance")
    if version >= 11:
        expected.add("artwork")
    if version >= 14 and "shell" in data:
        expected.add("shell")
    if version >= 14 and "bars" in data:
        expected.add("bars")
    if version >= 14 and "theme" in data:
        expected.add("theme")
    data = _strict_keys(data, expected, "Recipe")
    shell = _parse_shell(data["shell"]) if "shell" in data else None
    components = _parse_components(data["components"]) if version >= 9 else {}
    bars = (_parse_bars(data["bars"], schema_version=version, components=components)
            if "bars" in data else None)
    theme = _parse_theme(data["theme"]) if "theme" in data else None
    appearance = _parse_appearance(data["appearance"]) if version >= 10 else None
    artwork = _parse_artwork(data["artwork"], schema_version=version) if version >= 11 else None
    recipe_id = data["id"]
    if not isinstance(recipe_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{1,31}", recipe_id):
        raise RecipeError("Recipe ID must contain 2-32 lowercase ASCII characters")
    name = data["name"]
    if (not isinstance(name, str) or not 1 <= len(name) <= 60
            or any(unicodedata.category(character) == "Cc" for character in name)):
        raise RecipeError("Recipe name must be 1-60 printable characters")
    panel_keys = {"position", "height", "layout" if version >= 3 else "sections"}
    if version >= 2:
        panel_keys.add("metrics")
    if version >= 12 and "launcher" in data["panel"]:
        panel_keys.add("launcher")
    panel = _strict_keys(data["panel"], panel_keys, "Panel")
    launcher = _parse_launcher(panel["launcher"]) if "launcher" in panel else None
    if panel["position"] not in ("top", "bottom"):
        raise RecipeError("Panel position must be top or bottom")
    if type(panel["height"]) is not int or not 28 <= panel["height"] <= 64:
        raise RecipeError("Panel height must be an integer between 28 and 64")
    metrics: tuple[int, int, int] | None = None
    if version >= 2:
        sizes = _strict_keys(panel["metrics"], set(METRIC_FIELDS), "Panel metrics")
        if any(type(sizes[key]) is not int or not lower <= sizes[key] <= upper
               for key, (lower, upper) in zip(METRIC_FIELDS, METRIC_LIMITS)):
            raise RecipeError("Panel metrics must be bounded integer widths in pixels")
        metrics = tuple(sizes[key] for key in METRIC_FIELDS)
    selected: list[tuple[str, ...]] = []
    all_widgets: list[str] = []
    layout_nodes = None
    if version >= 3:
        layout_nodes, all_widgets = _parse_layout(panel["layout"], schema_version=version,
                                                components=components)
        def widget_ids(nodes: tuple[LayoutNode, ...]) -> tuple[str, ...]:
            return tuple(item for node in nodes for item in (
                (node.value,) if node.kind == "widget" else
                (components[node.value].binding,) if node.kind == "component" and
                components[node.value].role == "status" else
                widget_ids(node.children) if node.kind == "group" else ()))
        selected = [widget_ids(nodes) for nodes in layout_nodes]
    else:
        sections = _strict_keys(panel["sections"], set(SECTIONS), "Panel sections")
        for section in SECTIONS:
            widgets = sections[section]
            if (not isinstance(widgets, list) or len(widgets) > 7
                    or any(not isinstance(widget, str) or widget not in WIDGETS
                           for widget in widgets)):
                raise RecipeError(f"Invalid widget list in panel section {section}")
            selected.append(tuple(widgets))
            all_widgets.extend(widgets)
    if len(all_widgets) != len(set(all_widgets)):
        raise RecipeError("A panel widget may appear only once")
    if not {"tasks", "launcher"} & set(all_widgets):
        raise RecipeError("Panel must provide tasks or an application launcher")
    colors = _strict_keys(data["colors"], set(COLORS), "Colors")
    for color in COLORS:
        if not isinstance(colors[color], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", colors[color]):
            raise RecipeError(f"Invalid six-digit hexadecimal color: {color}")
    menu = None
    wallpaper = None
    tokens = None
    compact = None
    desktop_icons = None
    composition = None
    menu_palette = None
    if version >= 4:
        if version >= 8:
            composition = _parse_composition(data["composition"], components=components,
                                             schema_version=version)
        menu = _parse_menu(data["menu"], schema_version=version)
        if "colors" in data["menu"]:
            menu_palette = _parse_menu_palette(data["menu"]["colors"])
        desktop = _strict_keys(data["desktop"],
                               {"wallpaper", "icons"} if version >= 5 else {"wallpaper"},
                               "Desktop")
        from .assets import ASSET_ID
        if (type(desktop["wallpaper"]) is not str
                or not (desktop["wallpaper"] in WALLPAPERS
                        or version >= 6 and ASSET_ID.fullmatch(desktop["wallpaper"]))):
            raise RecipeError("Desktop wallpaper must name a bundled or v6 content-addressed asset")
        wallpaper = desktop["wallpaper"]
        if version >= 5:
            desktop_icons = _parse_desktop_icons(desktop["icons"])
        visual = _strict_keys(data["tokens"], {"label_padding", "task_radius"}, "Tokens")
        if (type(visual["label_padding"]) is not int
                or not 0 <= visual["label_padding"] <= 16
                or type(visual["task_radius"]) is not int
                or not 0 <= visual["task_radius"] <= 12):
            raise RecipeError("Visual tokens must be bounded integer pixel values")
        tokens = visual["label_padding"], visual["task_radius"]
        responsive = _strict_keys(data["responsive"], {"compact_max_width", "compact_layout"},
                                  "Responsive layout")
        threshold = responsive["compact_max_width"]
        if type(threshold) is not int or not 480 <= threshold <= 1440:
            raise RecipeError("Compact breakpoint must be 480-1440 logical pixels")
        alternate, alternate_widgets = _parse_layout(responsive["compact_layout"],
                                                     schema_version=version,
                                                     components=components)
        if (len(alternate_widgets) != len(set(alternate_widgets))
                or not {"tasks", "launcher"} & set(alternate_widgets)):
            raise RecipeError("Compact layout requires unique widgets and launcher/tasks")
        def action_labels(sections: tuple[tuple[LayoutNode, ...], ...]) -> dict[str, str]:
            result: dict[str, str] = {}
            def visit(node: LayoutNode) -> None:
                if node.kind in ("action", "control"):
                    result[str(node.value)] = node.label
                if node.kind == "component" and components[node.value].role == "action":
                    binding = components[node.value]
                    result[binding.binding] = binding.label
                for child in node.children:
                    visit(child)
            for section in sections:
                for node in section:
                    visit(node)
            return result
        standard_actions = action_labels(layout_nodes)
        if any(standard_actions.get(action_id, label) != label
               for action_id, label in action_labels(alternate).items()):
            raise RecipeError("Panel action labels must match across responsive layouts")
        compact = threshold, alternate
    return PanelRecipe(recipe_id, name, panel["position"], panel["height"],
                       (selected[0], selected[1], selected[2]),
                       (colors["background"], colors["foreground"], colors["active"]),
                       metrics, layout_nodes, version, menu, wallpaper, tokens, compact,
                       desktop_icons,
                       data["menu"].get("presentation", "tabs") if version >= 6 else "tabs",
                       composition, tuple(components.values()), appearance, artwork,
                       launcher, menu_palette, shell, bars, theme)


def _unshadowed_shipped_preset(token: str) -> Path | None:
    """Use a shipped demo only when no owner-private recipe shadows its ID.

    lexists observes a broken/private symlink too: unsafe user state must
    continue to fail closed instead of silently selecting different artwork.
    """
    source = SHIPPED_PRESETS.get(token)
    if source is None:
        return None
    custom = _private_recipe_dir(create=False) / f"{token}.json"
    return None if os.path.lexists(custom) else source


def _trusted_installed_shipped_preset(token: str) -> bool:
    """Whether a shipped preset is protected by the system package tree.

    A package update may legitimately revise a shipped preset while preserving
    its ID. Keep the user's selected preset across that update. Imported
    recipes and developer-editable checkout presets still require their exact
    Creator-reviewed fingerprint.
    """
    source = _unshadowed_shipped_preset(token)
    if source is None:
        return False
    try:
        resolved = source.resolve(strict=True)
        if not resolved.is_relative_to(Path("/usr")):
            return False
        for path in (resolved, *resolved.parents):
            if not path.is_relative_to(Path("/usr")):
                break
            info = path.stat()
            if info.st_uid != 0 or info.st_mode & 0o022:
                return False
        return stat.S_ISREG(resolved.stat().st_mode)
    except OSError:
        return False


def load(token: str) -> PanelRecipe:
    """Read a bundled recipe or an explicit owner-private absolute JSON file."""
    if token in BUILTINS:
        raw = BUILTINS[token].read_bytes()
        result = parse(raw)
        if result.recipe_id != token:
            raise RecipeError("Bundled recipe ID does not match its name")
        return result
    shipped = _unshadowed_shipped_preset(token)
    if shipped is not None:
        result = parse(shipped.read_bytes())
        if result.recipe_id != token:
            raise RecipeError("Shipped recipe ID does not match its name")
        return result
    installed_id = bool(re.fullmatch(r"[a-z][a-z0-9-]{1,31}", token))
    path = _private_recipe_dir(create=False) / f"{token}.json" if installed_id else Path(token)
    if not path.is_absolute():
        raise RecipeError("Use a bundled recipe name or an absolute JSON file path")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as file:
            meta = os.fstat(file.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                    or meta.st_mode & 0o077):
                raise RecipeError("Custom recipe must be a private owner-only regular file")
            if meta.st_size > MAX_RECIPE_BYTES:
                raise RecipeError("RicePlate recipe exceeds the 64 KiB limit")
            raw = file.read(MAX_RECIPE_BYTES + 1)
    except OSError as exc:
        raise RecipeError("Custom recipe could not be opened safely") from exc
    # Creator snapshots use a canonical byte hash in their filename. Verify
    # every read, including ordinary review, preview and draft-edit calls.
    snapshot_name = re.fullmatch(r"snapshot-([0-9a-f]{64})\.json", path.name)
    if snapshot_name is not None and hashlib.sha256(raw).hexdigest() != snapshot_name.group(1):
        raise RecipeFingerprintMismatch("Creator snapshot content changed since publication")
    result = parse(raw)
    if installed_id and result.recipe_id != token:
        raise RecipeError("Imported recipe ID does not match its filename")
    return result


def _read_import_source(source: Path) -> bytes:
    """Read a bounded, owner-controlled data file once, without following links.

    Unlike an active recipe, an offline import may be world-readable (0644).
    World-writable files, group-writable files of a shared group and files owned by another user are rejected.
    """
    if not source.is_absolute() or source.suffix != ".json":
        raise RecipeError("Import requires an absolute .json file path")
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as file:
            meta = os.fstat(file.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                    or writable_by_others(meta)):
                raise RecipeError("Import source must be an owner-controlled regular file")
            if meta.st_size > MAX_RECIPE_BYTES:
                raise RecipeError("RicePlate recipe exceeds the 64 KiB limit")
            return file.read(MAX_RECIPE_BYTES + 1)
    except OSError as exc:
        raise RecipeError("Import source could not be opened safely") from exc


def _write_private_new(destination: Path, payload: bytes, *, suffix: str = ".json",
                       mode: int = 0o600) -> None:
    """Atomically publish a private 0600 (or sealed 0400) file; never overwrite."""
    if not destination.is_absolute() or destination.suffix != suffix:
        raise RecipeError(f"Output must be an absolute {suffix} file path")
    if mode not in (0o400, 0o600):
        raise RecipeError("Private output mode must be 0400 or 0600")
    descriptor, temporary = tempfile.mkstemp(prefix=".ricebowl-recipe-",
                                              dir=destination.parent)
    try:
        with os.fdopen(descriptor, "wb") as output:
            os.fchmod(output.fileno(), mode)
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        os.link(temporary, destination)
    finally:
        os.unlink(temporary)


def _private_recipe_dir(*, create: bool) -> Path:
    """Find the dedicated user-owned collection, never changing its permissions."""
    configured = os.environ.get("XDG_CONFIG_HOME")
    root = Path(configured) if configured else Path.home() / ".config"
    if not root.is_absolute():
        raise RecipeError("XDG_CONFIG_HOME must be an absolute directory")
    directory = root / "ricebowl" / "recipes"
    for path in (root, root / "ricebowl", directory):
        if create and not path.exists() and not path.is_symlink():
            path.mkdir(mode=0o700)
        try:
            meta = path.lstat()
        except FileNotFoundError:
            if not create:
                return directory
            raise RecipeError(f"Recipe directory is unavailable: {path}") from None
        if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.geteuid()
                or meta.st_mode & 0o022):
            raise RecipeError(f"Unsafe recipe configuration directory: {path}")
        # The collection itself must be private. An existing ~/.config/ricebowl
        # (created by older releases) may legitimately be 0755: it is safe as
        # long as others cannot WRITE it and the recipes subdir is 0700.
        if path == directory and meta.st_mode & 0o077:
            raise RecipeError(f"Recipe directory must be owner-only: {path}")
    return directory


def import_recipe(source: Path, *, expected_semantic_sha256: str | None = None
                  ) -> tuple[PanelRecipe, Path]:
    """Import validated offline JSON into the user collection, without applying it."""
    payload = _read_import_source(source)
    recipe = parse(payload)
    if expected_semantic_sha256 is not None:
        # Check the exact bytes read for installation, not an earlier review of
        # the source path: the Creator draft may have changed in between.
        from . import review
        actual = review._semantic_hash(review._manifest(recipe))
        if actual != expected_semantic_sha256:
            raise RecipeFingerprintMismatch("Recipe changed since Creator review")
    if recipe.recipe_id in BUILTINS:
        raise RecipeError("Cannot import a recipe with a reserved built-in ID")
    destination = _private_recipe_dir(create=True) / f"{recipe.recipe_id}.json"
    _write_private_new(destination, payload)
    return recipe, destination


def export_recipe(token: str, destination: Path) -> PanelRecipe:
    """Export a validated recipe as owner-private portable JSON; never overwrite."""
    installed_id = bool(re.fullmatch(r"[a-z][a-z0-9-]{1,31}", token))
    shipped = _unshadowed_shipped_preset(token)
    if token in BUILTINS:
        payload = BUILTINS[token].read_bytes()
    elif shipped is not None:
        payload = shipped.read_bytes()
    else:
        source = (_private_recipe_dir(create=False) / f"{token}.json"
                  if installed_id else Path(token))
        payload = _read_import_source(source)
    recipe = parse(payload)
    if token not in BUILTINS and installed_id and recipe.recipe_id != token:
        raise RecipeError("Imported recipe ID does not match its filename")
    _write_private_new(destination, payload)
    return recipe


def imported_recipes() -> list[tuple[PanelRecipe, Path]]:
    """Discover installed private recipes without creating files or directories."""
    directory = _private_recipe_dir(create=False)
    if not directory.exists():
        return []
    # RicePack import keeps data-only `.ricepack-provenance` receipts next to
    # recipes. They are not recipe candidates and must not consume the 128
    # validated-recipe slots or be accidentally parsed as recipe JSON.
    entries = sorted(path for path in directory.iterdir() if path.suffix == ".json")
    if len(entries) > 128:
        raise RecipeError("Too many imported recipes (limit 128)")
    found = []
    for path in entries:
        recipe = load(str(path))
        if recipe.recipe_id != path.stem or recipe.recipe_id in BUILTINS:
            raise RecipeError(f"Imported recipe ID does not match its filename: {path.name}")
        found.append((recipe, path))
    return found


def native_token(token: str) -> str:
    """Resolve an imported ID for native Rust, which accepts private abs paths."""
    if token in BUILTINS or _unshadowed_shipped_preset(token) is not None:
        return token
    if re.fullmatch(r"[a-z][a-z0-9-]{1,31}", token):
        return str(_private_recipe_dir(create=False) / f"{token}.json")
    return token


def _read_selection(directory: Path) -> dict[str, Any] | None:
    path = directory / ".active-recipe"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RecipeError("Cannot safely read the selected RicePlate recipe") from exc
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(stream.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                or meta.st_mode & 0o077 or meta.st_size > MAX_SELECTION_BYTES):
            raise RecipeError("Selected recipe state is not an owner-private bounded file")
        raw = stream.read(MAX_SELECTION_BYTES + 1)
    try:
        data = json.loads(raw, object_pairs_hook=_object_without_duplicates)
    except (UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise SelectionDamaged("Invalid selected recipe state") from exc
    try:
        return _validate_selection_state(data)
    except RecipeError as exc:
        raise SelectionDamaged(str(exc)) from exc


def set_damaged_selection_aside() -> bool:
    """Rename a selection with invalid content, so that a rice can be chosen again.

    Every later choice reads the old state first and would fail on it forever.
    The content stays beside it as ``.active-recipe.damaged``.
    """
    directory = _private_recipe_dir(create=False)
    descriptor = os.open(directory / ".active-recipe.lock",
                         os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "wb") as locked:
        fcntl.flock(locked.fileno(), fcntl.LOCK_EX)
        try:
            _read_selection(directory)
        except SelectionDamaged:
            os.replace(directory / ".active-recipe", directory / ".active-recipe.damaged")
            return True
    return False


def _validate_selection_state(data: Any) -> dict[str, Any]:
    """Validate an on-disk selection or a pinned pre-switch recovery snapshot."""
    if type(data) is not dict or type(data.get("schema_version")) is not int:
        raise RecipeError("Unsupported recipe selection version")
    version = data["schema_version"]
    if version == 1:
        fields = {"schema_version", "active", "previous"}
    elif version == 2:
        fields = {"schema_version", "active", "previous", "active_sha256", "previous_sha256"}
    else:
        raise RecipeError("Unsupported recipe selection version")
    _strict_keys(data, fields, "Selection")
    for field in ("active", "previous"):
        if (not isinstance(data[field], str)
                or not re.fullmatch(r"[a-z][a-z0-9-]{1,31}", data[field])):
            raise RecipeError("Recipe selection must contain only built-in/imported IDs")
    if version == 2:
        for field in ("active_sha256", "previous_sha256"):
            value = data[field]
            if value is not None and (type(value) is not str or
                                      not re.fullmatch(r"[0-9a-f]{64}", value)):
                raise RecipeError("Invalid pinned recipe selection fingerprint")
    return data


def current_selection() -> tuple[str, str | None]:
    """Read the next Wayland session's preference without any filesystem writes."""
    directory = _private_recipe_dir(create=False)
    if not directory.exists():
        return "classic", None
    state = _read_selection(directory)
    return (state["active"], state["previous"]) if state else ("classic", None)


def _selection_snapshot() -> dict[str, Any] | None:
    """Keep the exact validated login state for a compensating live rollback."""
    return _read_selection(_private_recipe_dir(create=False))


def _restore_failed_live_selection(token: str, digest: str,
                                   before: dict[str, Any] | None,
                                   implicit_active: str = "classic") -> bool:
    """Undo only our completed selection write after a later durability error.

    A concurrent Creator stage must win: never overwrite any state other than
    the precise v2 selection that this live switch would have committed.
    Caller already validated ``before`` through ``_selection_snapshot``.
    """
    directory = _private_recipe_dir(create=True)
    lock = directory / ".active-recipe.lock"
    descriptor = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "wb") as locked:
        meta = os.fstat(locked.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid() or meta.st_mode & 0o077:
            raise RecipeError("Selected recipe lock is not owner-private")
        fcntl.flock(locked.fileno(), fcntl.LOCK_EX)
        current = _read_selection(directory)
        if current == before:
            return False  # Selection write failed before the atomic replacement.
        original = before["active"] if before else implicit_active
        expected = {"schema_version": 2, "active": token, "previous": original,
                    "active_sha256": digest,
                    "previous_sha256": before.get("active_sha256") if before else None}
        if current != expected:
            raise SelectionConflict("Next-login selection changed during live recovery")

        path = directory / ".active-recipe"
        if before is None:
            path.unlink()
        else:
            payload = (json.dumps(before, separators=(",", ":")) + "\n").encode("utf-8")
            descriptor, temporary = tempfile.mkstemp(prefix=".ricebowl-recover-", dir=directory)
            try:
                with os.fdopen(descriptor, "wb") as output:
                    os.fchmod(output.fileno(), 0o600)
                    output.write(payload)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
        return True


def selected_recipe() -> str | None:
    """Return None for the unchanged default session, or a saved recipe ID."""
    directory = _private_recipe_dir(create=False)
    if not directory.exists():
        return None
    state = _read_selection(directory)
    if state is None:
        return None
    if (state["schema_version"] == 2 and state["active_sha256"] is not None
            and not _trusted_installed_shipped_preset(state["active"])):
        from . import review
        actual = review._semantic_hash(review._manifest(load(state["active"])))
        if actual != state["active_sha256"]:
            raise RecipeFingerprintMismatch("Saved recipe changed since Creator review")
    return state["active"]


_UNGUARDED_SELECTION = object()


def change_selection(token: str | None = None, *, restore: bool = False,
                     expected_active: str | None = None,
                     expected_semantic_sha256: str | None = None,
                     expected_selection_state: dict[str, Any] | None | object =
                     _UNGUARDED_SELECTION,
                     implicit_active: str = "classic") -> tuple[str, str]:
    """Change only the *next* Wayland session's recipe, with one-level undo.

    ``implicit_active`` is what a state-less profile means to the caller: the
    rice that session really started on (the first-login default is XP Luna),
    so the one-level undo points at it rather than at a rice the user never ran.

    The active compositor and every XFCE setting remain untouched. The
    collection lock serializes concurrent authors before reading/writing.
    """
    if (restore and token is not None) or (not restore and token is None):
        raise RecipeError("Provide exactly one of a recipe ID or restore")
    if (expected_active is not None and
            (type(expected_active) is not str or
             not re.fullmatch(r"[a-z][a-z0-9-]{1,31}", expected_active))):
        raise RecipeError("Expected active selection must be a valid recipe ID")
    if (expected_semantic_sha256 is not None and
            (restore or type(expected_semantic_sha256) is not str or
             not re.fullmatch(r"[0-9a-f]{64}", expected_semantic_sha256))):
        raise RecipeError("Expected recipe fingerprint must be a lowercase SHA-256")
    directory = _private_recipe_dir(create=True)
    lock = directory / ".active-recipe.lock"
    descriptor = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "wb") as locked:
        meta = os.fstat(locked.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                or meta.st_mode & 0o077):
            raise RecipeError("Selected recipe lock is not owner-private")
        fcntl.flock(locked.fileno(), fcntl.LOCK_EX)
        state = _read_selection(directory)
        if (expected_selection_state is not _UNGUARDED_SELECTION
                and state != expected_selection_state):
            # Includes undo history and both pinned hashes, not only active ID.
            # This is known to happen before writing anything in this call.
            raise SelectionStateConflict("Next-login selection state changed during review")
        active = state["active"] if state else implicit_active
        if expected_active is not None and active != expected_active:
            raise SelectionConflict("Next-login rice selection changed; review the current state")
        if restore:
            if not state:
                raise RecipeError("No previous RicePlate recipe selection to restore")
            target = state["previous"]
        else:
            assert token is not None
            target = token
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,31}", target):
            raise RecipeError("Select a built-in or imported recipe ID, not a file path")
        target_recipe = load(target)  # Refuse missing/corrupt recipes before changing state.
        expected_target_hash = expected_semantic_sha256
        if restore and state and state["schema_version"] == 2:
            expected_target_hash = state["previous_sha256"]
        if (expected_target_hash is not None
                and not _trusted_installed_shipped_preset(target)):
            # Check under the same selection lock as the write. This prevents
            # racing Creator stages from silently using a stale review.
            from . import review
            actual = review._semantic_hash(review._manifest(target_recipe))
            if actual != expected_target_hash:
                raise RecipeFingerprintMismatch("Recipe differs from the reviewed fingerprint")
        # Selecting the active ID again is a no-op unless its pinned fingerprint
        # no longer matches the file: then the next login would refuse it, so an
        # explicit selection drops the stale pin and keeps the undo target.
        pinned = state.get("active_sha256") if state else None
        stale_pin = (not restore and expected_semantic_sha256 is None
                     and target == active and pinned is not None)
        if stale_pin:
            from . import review
            stale_pin = review._semantic_hash(review._manifest(target_recipe)) != pinned
        if not stale_pin and target == active and (
                expected_semantic_sha256 is None or pinned == expected_semantic_sha256):
            return target, active
        if stale_pin:
            new_state = {**state, "active_sha256": None}
        elif expected_semantic_sha256 is not None or (restore and state and
                                                      state["schema_version"] == 2):
            if restore:
                next_hash = state["previous_sha256"]
                previous_hash = state["active_sha256"]
            else:
                next_hash = expected_semantic_sha256
                previous_hash = (state.get("active_sha256") if state and target != active
                                 else state.get("previous_sha256") if state else None)
            previous = (state["previous"] if target == active and state else active)
            new_state = {"schema_version": 2, "active": target, "previous": previous,
                         "active_sha256": next_hash, "previous_sha256": previous_hash}
        else:
            new_state = {"schema_version": 1, "active": target, "previous": active}
        payload = (json.dumps(new_state, separators=(",", ":")) + "\n").encode("utf-8")
        descriptor, temporary = tempfile.mkstemp(prefix=".ricebowl-selection-", dir=directory)
        try:
            with os.fdopen(descriptor, "wb") as output:
                os.fchmod(output.fileno(), 0o600)
                output.write(payload)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, directory / ".active-recipe")
            from . import active_theme
            active_theme.sync_best_effort(target_recipe)
            dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return target, active


def create_from_template(
    *, source: str, destination: Path, recipe_id: str, name: str,
    schema_version: int = 1,
) -> PanelRecipe:
    """Create one private editable recipe atomically, never replacing a file.

    Templates can change layout, but cannot inject commands, executable assets
    or unknown keys. Both native RicePlate and the Waybar adapter validate the
    same schema before using an authored recipe.
    """
    if not destination.is_absolute() or destination.suffix != ".json":
        raise RecipeError("New recipe output must be an absolute .json file path")
    result, payload = _prepare_template(source=source, recipe_id=recipe_id, name=name,
                                        schema_version=schema_version)
    # The temp file and destination share a directory/filesystem; os.link()
    # publishes a fully written file only when its final name is still free.
    _write_private_new(destination, payload)
    return result


def _prepare_template(*, source: str, recipe_id: str, name: str,
                      schema_version: int = 1) -> tuple[PanelRecipe, bytes]:
    """Build and validate an offline template before any destination is published."""
    if source not in BUILTINS:
        raise RecipeError("Choose a bundled classic or chrome template")
    data = json.loads(BUILTINS[source].read_text(encoding="utf-8"))
    if schema_version in range(2, 15):
        data["schema_version"] = schema_version
        data["panel"]["metrics"] = dict(zip(METRIC_FIELDS, METRIC_DEFAULTS))
        if schema_version >= 3:
            sections = data["panel"].pop("sections")
            data["panel"]["layout"] = {
                section: [{"type": "widget", "id": widget} for widget in sections[section]]
                for section in SECTIONS
            }
        if schema_version >= 4:
            data["menu"] = {"title": "RiceBowl", "groups": [
                {"title": "Applications", "actions": ["applications", "terminal"]},
                {"title": "Session", "actions": ["lock", "logout"]},
            ]}
            data["desktop"] = {"wallpaper": "aero-seven-blue"}
            if schema_version >= 5:
                data["desktop"]["icons"] = [
                    {"label": "Applications", "action": "applications", "x": 32, "y": 96},
                    {"label": "Terminal", "action": "terminal", "x": 32, "y": 208},
                ]
            data["tokens"] = {"label_padding": 8, "task_radius": 4}
            data["responsive"] = {
                "compact_max_width": 720,
                "compact_layout": {"start": [{"type": "widget", "id": "launcher"}],
                                   "center": [{"type": "widget", "id": "tasks"}],
                                   "end": [{"type": "widget", "id": "clock"}]},
            }
            if schema_version >= 8:
                data["composition"] = {
                    "widgets": [
                        {"id": "desk-clock", "kind": "clock", "x": 32, "y": 320},
                        {"id": "desk-system", "kind": "system", "x": 32, "y": 432},
                    ],
                    "window_region": {"x": 30, "y": 8, "width": 66, "height": 84},
                    "compact_hide_widgets": ["desk-system"],
                }
            if schema_version >= 9:
                data["components"] = [
                    {"id": "net-status", "role": "status", "binding": "network",
                     "label": "Network"},
                    {"id": "wifi-switch", "role": "action", "binding": "wifi-toggle",
                     "label": "Wi-Fi"},
                ]
                data["panel"]["layout"]["start"].append(
                    {"type": "component", "ref": "wifi-switch"})
                data["panel"]["layout"]["end"] = [
                    {"type": "component", "ref": "net-status"}
                    if node.get("id") == "network" else node
                    for node in data["panel"]["layout"]["end"]]
                data["responsive"]["compact_layout"]["end"].append(
                    {"type": "component", "ref": "net-status"})
                data["composition"]["widgets"][1] = {
                    "id": "desk-system", "kind": "component", "ref": "net-status",
                    "x": 32, "y": 432,
                }
            if schema_version >= 10:
                data["appearance"] = {
                    "font_scale": 1, "font_weight": "regular", "item_spacing": 4,
                    "hover": "#45769b", "focus": "#ffffff", "disabled": "#777777",
                }
            if schema_version >= 11:
                from .style_assets import ICON_ACTIONS
                data["artwork"] = {"font": "builtin",
                                   "icons": {action: "builtin" for action in ICON_ACTIONS}}
            if schema_version >= 12:
                data["panel"]["launcher"] = {"label": "Apps", "background": "#527a75",
                                             "foreground": "#ffffff", "radius": 4}
                data["menu"]["colors"] = {
                    "background": "#28353b", "foreground": "#eaf2ef",
                    "header": "#527a75", "header_foreground": "#ffffff",
                    "selection": "#45769b",
                }
    elif schema_version != 1:
        raise RecipeError("Unsupported RicePlate template schema version")
    data["id"] = recipe_id
    data["name"] = name
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    result = parse(payload)  # Validate *before* any filesystem mutation.
    return result, payload


def waybar_config(recipe: PanelRecipe, *, screen_width: int | None = None) -> tuple[str, str]:
    """Translate safe UI structure into Waybar's temporary JSON/CSS backend."""
    module_names = {
        "launcher": "custom/rice-launcher", "tasks": "wlr/taskbar",
        "clock": "clock", "network": "network", "audio": "pulseaudio",
        "battery": "battery", "bluetooth": "bluetooth", "tray": "tray",
    }
    generated_modules: dict[str, Any] = {}
    generated_css: list[str] = []
    layout = recipe.layout
    if (recipe.compact is not None and screen_width is not None
            and screen_width <= recipe.compact[0]):
        layout = recipe.compact[1]
    padding, radius = recipe.tokens if recipe.tokens is not None else (8, 4)
    appearance = recipe.appearance
    if layout is None:
        section_modules = [[module_names[widget] for widget in widgets]
                           for widgets in recipe.sections]
    else:
        counter = [0]
        definitions = {component.component_id: component for component in recipe.components}

        def generate_node(node: LayoutNode) -> list[str]:
            if node.kind == "component":
                bound = definitions[str(node.value)]
                return generate_node(LayoutNode(
                    "widget" if bound.role == "status" else
                    "control" if bound.binding in PANEL_CONTROLS else "action",
                    bound.binding, label=bound.label))
            if node.kind == "widget":
                return [module_names[str(node.value)]]
            if node.kind == "group":
                result: list[str] = []
                for index, child in enumerate(node.children):
                    if index and node.gap:
                        result.extend(generate_node(LayoutNode("gap", node.gap)))
                    result.extend(generate_node(child))
                return result
            index = counter[0]
            counter[0] += 1
            if node.kind == "gap":
                key = f"custom/rice-gap-{index}"
                generated_modules[key] = {"format": "", "tooltip": False}
                generated_css.append(f"#custom-rice-gap-{index} {{ min-width: {node.value}px; padding: 0; }}")
            elif node.kind == "divider":
                key = f"custom/rice-divider-{index}"
                generated_modules[key] = {"format": "", "tooltip": False}
                generated_css.append(
                    f"#custom-rice-divider-{index} {{ min-width: {node.value}px; "
                    f"border-left: 1px solid {recipe.colors[1]}; margin: 8px 0; padding: 0; }}")
            elif node.kind == "action":
                key = f"custom/rice-action-{index}"
                if node.value == "show-desktop":
                    # The wlr foreign-toplevel toggle is owned by native RicePlate.
                    # Waybar has no equivalent safely authenticated action.
                    generated_modules[key] = {"format": "Desktop (N/A)",
                                              "tooltip": True,
                                              "tooltip-format": "Requires native RicePlate"}
                    return [key]
                if node.value in QUICK_LAUNCH_ACTIONS:
                    # Default-handler resolution is owned by native RicePlate;
                    # the fallback never guesses a browser or mail command.
                    generated_modules[key] = {"format": f"{node.label} (N/A)",
                                              "tooltip": True,
                                              "tooltip-format": "Requires native RicePlate"}
                    return [key]
                missing = panel_action_unavailable(str(node.value))
                generated_modules[key] = {
                    "format": node.label, "tooltip": bool(missing),
                    "on-click": panel_action_command(str(node.value)),
                    **({"tooltip-format": missing} if missing else {}),
                }
                generated_css.append(
                    f"#custom-rice-action-{index} {{ background: {recipe.colors[2]}; "
                    f"border-radius: {radius}px; min-width: {len(node.label) * 8 + 8}px; "
                    f"padding: 0 {padding}px; }}")
                if appearance:
                    generated_css.append(
                        f"#custom-rice-action-{index}:hover {{ background: {appearance.hover}; }}")
                    generated_css.append(
                        f"#custom-rice-action-{index}:focus {{ outline: 2px solid {appearance.focus}; }}")
            elif node.kind == "control":
                # Waybar cannot share RicePlate's verified worker or its result
                # feedback. This is visibly disabled, never a fake toggle.
                key = f"custom/rice-control-{index}"
                generated_modules[key] = {
                    "format": f"{node.label} (N/A)",
                    "tooltip": True,
                    "tooltip-format": "Requires native RicePlate (Wayland)",
                }
                generated_css.append(
                    f"#custom-rice-control-{index} {{ "
                    + (f"color: {appearance.disabled}; " if appearance else "opacity: 0.55; ")
                    + f"padding: 0 {padding}px; }}")
            else:
                key = f"custom/rice-label-{index}"
                generated_modules[key] = {"format": str(node.value), "tooltip": False}
                generated_css.append(f"#custom-rice-label-{index} {{ min-width: {len(str(node.value)) * 8}px; padding: 0 {padding}px; }}")
            return [key]

        section_modules = [[name for node in nodes for name in generate_node(node)]
                           for nodes in layout]
    config: dict[str, Any] = {
        "layer": "top", "position": recipe.position, "height": recipe.height,
        "spacing": appearance.item_spacing if appearance else (0 if layout is not None else 8),
        **{f"modules-{side}": names
           for side, names in zip(("left", "center", "right"), section_modules)},
        "wlr/taskbar": {"format": "{icon}", "icon-size": 22,
                        "on-click": "minimize-raise", "tooltip-format": "{title}"},
        "custom/rice-launcher": {"format": recipe.launcher.label if recipe.launcher else "◈",
                                 "on-click": panel_action_command("applications"),
                                 "tooltip": True,
                                 "tooltip-format": (panel_action_unavailable("applications")
                                                    or "Applications")},
        "clock": {"format": "{:%a %d %b  %H:%M}"},
        # Waybar owns this read-only status in fallback mode; the native
        # verified Bluetooth toggle is deliberately not exposed as on-click.
        "bluetooth": {"format": "BT {status}", "format-on": "BT On",
                      "format-off": "BT Off", "format-disabled": "BT Disabled",
                      "format-connected": "BT {num_connections}",
                      "format-no-controller": "BT N/A"},
        **generated_modules,
    }
    background, foreground, active = recipe.colors
    typography = (f"* {{ font-family: monospace; font-size: "
                  f"{8 * appearance.font_scale}px; font-weight: "
                  f"{'bold' if appearance.font_weight == 'bold' else 'normal'}; }}\n"
                  if appearance else "* { font-family: sans-serif; font-size: 12px; }\n")
    css = (
        typography +
        f"window#waybar {{ background: {background}; color: {foreground}; }}\n"
        f"#taskbar button {{ border-radius: {radius}px; padding: 2px 7px; }}\n"
        f"#taskbar button.active {{ background: {active}; }}\n"
        "#clock, #network, #pulseaudio, #battery, #tray, #custom-rice-launcher "
        "{ padding: 0 8px; }\n"
    )
    if recipe.metrics is not None:
        launcher_width, task_width, clock_width = recipe.metrics
        css += (
            # GTK min-width excludes padding; account for padding already set above.
            f"#custom-rice-launcher {{ min-width: {launcher_width - 16}px; }}\n"
            f"#taskbar button {{ min-width: {task_width - 14}px; }}\n"
            f"#clock {{ min-width: {clock_width - 16}px; }}\n"
        )
    if recipe.launcher is not None:
        launch = recipe.launcher
        css += (f"#custom-rice-launcher {{ background: {launch.background}; "
                f"color: {launch.foreground}; border-radius: {launch.radius}px; "
                # Plain (not f-) string: a doubled brace here is a literal
                # stray '}' that GTK3 rejects, killing the rescue Waybar.
                "font-weight: bold; }\n")
    if generated_css:
        css += "\n".join(generated_css) + "\n"
    if appearance:
        css += (
            f"#taskbar button:hover, #custom-rice-launcher:hover {{ background: {appearance.hover}; }}\n"
            f"#taskbar button:focus, #custom-rice-launcher:focus {{ "
            f"outline: 2px solid {appearance.focus}; }}\n"
        )
    if recipe.launcher is not None:
        # A shared task hover token must not turn a green Start button blue.
        css += f"#custom-rice-launcher:hover {{ background: {recipe.launcher.background}; }}\n"
    return json.dumps(config, ensure_ascii=False, indent=2), css


def waybar_output_configs(recipe: PanelRecipe,
                          output_widths: dict[str, int]) -> tuple[str, str]:
    """Generate one width-aware Waybar instance per currently known output.

    A final catch-all bar is limited to outputs *not* present at compilation.
    Waybar can then follow hotplug without leaving newly connected monitors
    without a panel. A changed mode still needs a supervised refresh.
    """
    if (not output_widths or len(output_widths) > 8 or
            any(type(name) is not str or
                re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", name) is None or
                type(width) is not int or not 320 <= width <= 16_384
                for name, width in output_widths.items())):
        raise RecipeError("Invalid Waybar output inventory")
    bars = []
    styles = []
    for index, (name, width) in enumerate(sorted(output_widths.items())):
        config, css = waybar_config(recipe, screen_width=width)
        bar = json.loads(config)
        bar["output"] = name
        bar["name"] = f"rice-output-{index}"
        bars.append(bar)
        # Module IDs are scoped by their parent bar to avoid compact/full
        # variants overwriting one another's CSS when both are visible.
        scoped = css.replace("#custom-rice-", f"window#waybar.rice-output-{index} #custom-rice-")
        styles.append(scoped)
    # Waybar documents '!name' exclusions followed by '*' as a catch-all.
    # Make this bar compact: the width of a yet-unseen output is unknown.
    config, css = waybar_config(recipe, screen_width=320)
    fallback = json.loads(config)
    fallback["name"] = "rice-output-fallback"
    fallback["output"] = [*(f"!{name}" for name in sorted(output_widths)), "*"]
    bars.append(fallback)
    styles.append(css.replace("#custom-rice-",
                              "window#waybar.rice-output-fallback #custom-rice-"))
    return json.dumps(bars, ensure_ascii=False, indent=2), "\n".join(styles)


def wallpaper_path(recipe: PanelRecipe, *, scheme: str | None = None) -> Path:
    """Resolve bundled or private SHA-256 artwork, never recipe-supplied paths."""
    if scheme in ("light", "dark") and recipe.theme is not None:
        name = recipe.theme.palette(scheme).wallpaper
    else:
        name = recipe.wallpaper or "aero-seven-blue"
    if recipe.schema_version >= 6:
        from . import assets
        if assets.ASSET_ID.fullmatch(name):
            try:
                return assets.read(name)[0]  # Re-verify bytes before use by swaybg.
            except assets.AssetError as exc:
                raise RecipeError("Private wallpaper asset is missing or unsafe") from exc
    if name not in WALLPAPERS:
        raise RecipeError("Unknown bundled wallpaper")
    wall_dir = Path(__file__).resolve().parents[2] / "assets" / "wallpapers"
    for ext in (".jpg", ".png", ".webp", ".jpeg"):
        candidate = wall_dir / f"{name}{ext}"
        if candidate.is_file():
            return candidate
    return wall_dir / f"{name}.jpg"


def labwc_menu(recipe: PanelRecipe, *, nested: bool = False) -> str:
    """Compile the restricted menu vocabulary into real labwc root-menu XML.

    No string from a rice is ever interpreted as a command or XML markup.
    """
    if recipe.menu is None:
        raise RecipeError("Legacy panel recipe has no custom labwc menu")
    title, groups = recipe.menu
    root = ET.Element("openbox_menu")
    menu = ET.SubElement(root, "menu", {"id": "root-menu", "label": title})
    action_specs = {
        "applications": (
            "Applications" + (" (unavailable)" if panel_action_unavailable("applications") else ""),
            "Execute", panel_action_command("applications")),
        "terminal": (
            "Terminal" + (" (unavailable)" if panel_action_unavailable("terminal") else ""),
            "Execute", panel_action_command("terminal")),
        "settings": ("RiceSpice settings", "Execute", "ricebowl de settings"),
        "clip-history": ("RiceClip history", "Execute", "ricebowl de clip --clip-op gui"),
        "lock": ("Lock screen", "Execute", "ricebowl de lock"),
        "logout": ("Log out of RiceBowl", "Exit", None),
        # v13 Start footer identifier; labwc's root menu has no confirmation
        # dialog, so it compiles to the same direct Exit as logout.
        "log-off": ("Log Off", "Exit", None),
    }
    if recipe.has_feature("window_chrome.win10"):
        from . import ui_catalog
        tr = ui_catalog.translate
        for lbl, cmd in (
            (tr("Refresh"), "riceplate-native --desktop-command refresh"),
            (None, None),
            (tr("New") + " · " + tr("Folder"), "riceplate-native --desktop-command new-folder"),
            (tr("New") + " · " + tr("Text Document"), "riceplate-native --desktop-command new-text"),
            (tr("Open Terminal"), panel_action_command("terminal")),
            (None, None),
            (tr("Display settings"), "ricebowl de settings --page displays"),
            (tr("Personalize"), "ricebowl de settings --page appearance"),
            (tr("Switch Desktop Rice…"), "ricebowl de settings --page appearance"),
        ):
            if lbl is None:
                ET.SubElement(menu, "separator")
            else:
                entry = ET.SubElement(menu, "item", {"label": lbl})
                ET.SubElement(entry, "action", {"name": "Execute", "command": cmd})
        return ET.tostring(root, encoding="unicode")
    if recipe.has_feature("menu.xp_context_menus"):
        from . import ui_catalog
        tr = ui_catalog.translate

        def desktop_item(parent: ET.Element, label: str, operation: str) -> None:
            entry = ET.SubElement(parent, "item", {"label": tr(label)})
            ET.SubElement(entry, "action", {
                "name": "Execute",
                "command": f"riceplate-native --desktop-command {operation}",
            })

        arrange = ET.SubElement(menu, "menu", {"id": "luna-arrange-icons",
                                               "label": tr("Arrange Icons By")})
        desktop_item(arrange, "Name", "arrange")
        desktop_item(menu, "Refresh", "refresh")
        ET.SubElement(menu, "separator")
        if not nested:
            new = ET.SubElement(menu, "menu", {"id": "luna-new", "label": tr("New")})
            desktop_item(new, "Folder", "new-folder")
            desktop_item(new, "Text Document", "new-text-document")
            ET.SubElement(menu, "separator")
        desktop_item(menu, "Properties", "properties")
        ET.SubElement(menu, "separator")
        for lbl, cmd in (
            ("Open Terminal", panel_action_command("terminal")),
            ("Control Panel…", "ricebowl de settings --luna"),
            ("Desktop Icons & Apps…", "ricebowl de settings --luna --page appearance"),
            ("Switch Desktop Rice…", "ricebowl de settings --luna --page appearance"),
        ):
            it = ET.SubElement(menu, "item", {"label": tr(lbl)})
            ET.SubElement(it, "action", {"name": "Execute", "command": cmd})
        groups = ()
    for index, group in enumerate(groups):
        # RiceSpice quick actions belong to native RicePlate's bounded worker;
        # Waybar/labwc fallback does not pretend to provide an equivalent.
        supported = [action for action in group.actions if action in action_specs]
        if not supported:
            continue
        if menu.findall("menu"):
            ET.SubElement(menu, "separator")
        submenu = ET.SubElement(menu, "menu", {"id": f"rice-group-{index}",
                                                 "label": group.title})
        for action_id in supported:
            label, action, command = action_specs[action_id]
            item = ET.SubElement(submenu, "item", {"label": label})
            attributes = {"name": action}
            if command is not None:
                attributes["command"] = command
            ET.SubElement(item, "action", attributes)
    if not any({"logout", "log-off"} & set(group.actions) for group in groups):
        # A broken/mockup menu must never remove the only visible safe exit.
        from . import ui_catalog
        ET.SubElement(menu, "separator")
        emergency = ET.SubElement(menu, "item", {"label": ui_catalog.translate("Log out of RiceBowl")})
        ET.SubElement(emergency, "action", {"name": "Exit"})
    if recipe.has_feature("menu.xp_context_menus"):
        from . import ui_catalog
        tr = ui_catalog.translate
        client = ET.SubElement(root, "menu", {"id": "client-menu", "label": ""})
        for label, action in (("Restore", "ToggleMaximize"), ("Move", "Move"),
                              ("Size", "Resize"), ("Minimize", "Iconify"),
                              ("Maximize", "Maximize"), (None, None), ("Close", "Close")):
            if label is None:
                ET.SubElement(client, "separator")
                continue
            entry = ET.SubElement(client, "item", {"label": tr(label)})
            ET.SubElement(entry, "action", {"name": action})
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        root, encoding="unicode", short_empty_elements=True) + "\n"
