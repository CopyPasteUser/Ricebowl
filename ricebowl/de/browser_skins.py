"""Per-rice Firefox & Waterfox browser skins (userChrome.css / userContent.css / user.js).

Opt-in theming for Gecko-based browsers (Waterfox, Firefox, LibreWolf, Flatpak/Snap
variants). Keeps user edits safe: unmanaged ``userChrome.css``, ``userContent.css``
and ``user.js`` files are backed up to ``*.ricebowl-backup`` once, and ``user.js``
preferences are kept inside explicit start/end delimiters so user lines survive.
"""

from __future__ import annotations

import configparser
import json
import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANAGED_HEADER_PREFIX = "/* RiceBowl managed browser rice"
USER_JS_START = "// >>> RiceBowl managed prefs (do not edit)"
USER_JS_END = "// <<< RiceBowl managed prefs"
BACKUP_SUFFIX = ".ricebowl-backup"

SUPPORTED_LOOKS = ("win10", "luna", "meridian", "phantom")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_MANAGED_PREFS = (
    'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);',
    'user_pref("svg.context-properties.content.enabled", true);',
    'user_pref("browser.tabs.inTitlebar", 1);',
)


@dataclass(frozen=True)
class BrowserProfile:
    """A discovered Gecko browser profile directory."""

    browser: str
    path: Path
    is_default: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "browser": self.browser,
            "path": str(self.path),
            "is_default": self.is_default,
        }


def _home_dir(env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    raw = source.get("HOME")
    return Path(raw) if raw else Path.home()


def _config_home(env: Mapping[str, str] | None = None) -> Path:
    source = os.environ if env is None else env
    xdg = source.get("XDG_CONFIG_HOME")
    if xdg and os.path.isabs(xdg):
        return Path(xdg)
    return _home_dir(env) / ".config"


def config_path(env: Mapping[str, str] | None = None) -> Path:
    """Path to ``~/.config/ricebowl/browser.json``."""
    return _config_home(env) / "ricebowl" / "browser.json"


def enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return True when automatic browser rice syncing is enabled (default: False)."""
    path = config_path(env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return bool(data.get("enabled", False))
    except (OSError, json.JSONDecodeError, AttributeError):
        return False


def _atomic_write_text(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)


def set_enabled(value: bool, env: Mapping[str, str] | None = None) -> Path:
    """Persist opt-in browser theming preference atomically (0600)."""
    target = config_path(env)
    for parent in (target.parent.parent, target.parent):
        if not parent.exists() and not parent.is_symlink():
            parent.mkdir(mode=0o700)
            os.chmod(parent, 0o700)
    payload = json.dumps({"enabled": bool(value)}, indent=2) + "\n"
    _atomic_write_text(target, payload, mode=0o600)
    return target


def _browser_roots(env: Mapping[str, str] | None = None) -> list[tuple[str, Path]]:
    home = _home_dir(env)
    return [
        ("waterfox", home / ".waterfox"),
        ("waterfox-flatpak", home / ".var/app/net.waterfox.waterfox/.waterfox"),
        ("firefox", home / ".mozilla/firefox"),
        ("firefox-flatpak", home / ".var/app/org.mozilla.firefox/.mozilla/firefox"),
        ("firefox-snap", home / "snap/firefox/common/.mozilla/firefox"),
        ("librewolf", home / ".librewolf"),
    ]


def _resolve_profile_dir(base: Path, raw_path: str, is_relative: bool) -> Path | None:
    raw_path = raw_path.strip()
    if not raw_path:
        return None
    candidate = (base / raw_path) if is_relative else Path(raw_path)
    try:
        if candidate.is_symlink():
            return None
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_dir():
        return None
    return resolved


def _read_ini(path: Path) -> configparser.ConfigParser | None:
    if not path.is_file() or path.is_symlink():
        return None
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # preserve case
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error):
        return None
    return parser


def _profiles_in_root(browser: str, root: Path) -> list[BrowserProfile]:
    if not root.is_dir() or root.is_symlink():
        return []
    seen: set[Path] = set()
    install_defaults: list[Path] = []
    profile_defaults: list[Path] = []
    others: list[Path] = []

    # 1. installs.ini (highest priority — actual active profile per install hash)
    installs_ini = _read_ini(root / "installs.ini")
    if installs_ini is not None:
        for section in installs_ini.sections():
            raw = installs_ini.get(section, "Default", fallback="")
            resolved = _resolve_profile_dir(root, raw, is_relative=True)
            if resolved is not None and resolved not in seen:
                seen.add(resolved)
                install_defaults.append(resolved)

    # 2. profiles.ini: [Install*] first, then [Profile*] Default=1, then rest
    profiles_ini = _read_ini(root / "profiles.ini")
    if profiles_ini is not None:
        for section in profiles_ini.sections():
            if section.startswith("Install"):
                raw = profiles_ini.get(section, "Default", fallback="")
                resolved = _resolve_profile_dir(root, raw, is_relative=True)
                if resolved is not None and resolved not in seen:
                    seen.add(resolved)
                    install_defaults.append(resolved)

        for section in profiles_ini.sections():
            if not section.startswith("Profile"):
                continue
            raw = profiles_ini.get(section, "Path", fallback="")
            is_rel = profiles_ini.get(section, "IsRelative", fallback="1").strip() != "0"
            resolved = _resolve_profile_dir(root, raw, is_relative=is_rel)
            if resolved is None or resolved in seen:
                continue
            seen.add(resolved)
            is_def = profiles_ini.get(section, "Default", fallback="0").strip() == "1"
            if is_def:
                profile_defaults.append(resolved)
            else:
                others.append(resolved)

    result: list[BrowserProfile] = []
    for path in install_defaults:
        result.append(BrowserProfile(browser=browser, path=path, is_default=True))
    has_install = bool(install_defaults)
    for path in profile_defaults:
        result.append(BrowserProfile(browser=browser, path=path, is_default=not has_install))
    for path in others:
        result.append(BrowserProfile(browser=browser, path=path, is_default=False))
    return result


def discover_profiles(env: Mapping[str, str] | None = None) -> list[BrowserProfile]:
    """Discover Gecko browser profiles, preferring ``installs.ini`` / ``[Install*]`` defaults."""
    found: list[BrowserProfile] = []
    for browser, root in _browser_roots(env):
        found.extend(_profiles_in_root(browser, root))
    return found


def _safe_hex(value: str | None, fallback: str) -> str:
    if isinstance(value, str) and _HEX_RE.match(value.strip()):
        return value.strip().lower()
    return fallback


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = _safe_hex(color, "#0078d7")
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _rgba(color: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(color)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def _normalize_look(look: str) -> str:
    low = (look or "").strip().lower()
    if low in ("phantom", "persona", "p5"):
        return "phantom"
    if low in ("luna", "xp", "xp-luna", "xp_luna"):
        return "luna"
    if low in ("meridian", "macos", "osx", "mac"):
        return "meridian"
    if low in ("win10", "cobalt", "windows10", "windows-10"):
        return "win10"
    return "meridian"


def _header(look: str, *, dark: bool, kind: str) -> str:
    mode = "dark" if dark else "light"
    return f"{MANAGED_HEADER_PREFIX} v1: {look} ({mode}) [{kind}] */\n"


def _custom_palette_override(custom_palette: Mapping[str, Any] | None) -> str:
    if not custom_palette:
        return ""
    canvas = _safe_hex(custom_palette.get("canvas"), "")
    surface = _safe_hex(custom_palette.get("surface"), "")
    surface_alt = _safe_hex(custom_palette.get("surface_alt"), "")
    text = _safe_hex(custom_palette.get("text"), "")
    subtle = _safe_hex(custom_palette.get("subtle"), "")
    accent = _safe_hex(custom_palette.get("accent"), "")
    accent_text = _safe_hex(custom_palette.get("accent_text"), "#ffffff")
    border = _safe_hex(custom_palette.get("border"), "")
    radius = custom_palette.get("corner_radius")
    bw = custom_palette.get("border_width")
    decls = []
    if canvas:
        decls.append(f"  --rb-canvas: {canvas};")
    if surface:
        decls.append(f"  --rb-surface: {surface};")
    if surface_alt:
        decls.append(f"  --rb-surface-alt: {surface_alt};")
    if text:
        decls.append(f"  --rb-text: {text};")
    if subtle:
        decls.append(f"  --rb-subtle: {subtle};")
    if accent:
        decls.append(f"  --rb-accent: {accent};")
        decls.append(f"  --rb-accent-soft: {_rgba(accent, 0.28)};")
        decls.append(f"  --rb-accent-text: {accent_text};")
    if border:
        decls.append(f"  --rb-border: {border};")
    if isinstance(radius, int) and 0 <= radius <= 24:
        decls.append(f"  --rb-radius: {radius}px;")
    if isinstance(bw, int) and 0 <= bw <= 6:
        decls.append(f"  --rb-border-width: {bw}px;")
    if not decls:
        return ""
    return "\n/* Custom active-theme.toml palette override */\n:root {\n" + "\n".join(decls) + "\n}\n"


def _chrome_win10(dark: bool, accent: str) -> str:
    acc = _safe_hex(accent, "#0078d7")
    if dark:
        canvas, surface, surface_alt = "#000000", "#1f1f1f", "#2b2b2b"
        urlbar_bg, text, subtle, border = "#111111", "#ffffff", "#b8b8b8", "#3a3a3a"
        win_btn_hover = "#333333"
    else:
        canvas, surface, surface_alt = "#e6e6e6", "#f2f2f2", "#e2e2e2"
        urlbar_bg, text, subtle, border = "#ffffff", "#111111", "#555555", "#c8c8c8"
        win_btn_hover = "#d6d6d6"
    return f"""
:root {{
  --rb-canvas: {canvas};
  --rb-surface: {surface};
  --rb-surface-alt: {surface_alt};
  --rb-urlbar: {urlbar_bg};
  --rb-text: {text};
  --rb-subtle: {subtle};
  --rb-accent: {acc};
  --rb-accent-soft: {_rgba(acc, 0.28)};
  --rb-accent-text: #ffffff;
  --rb-border: {border};
  --rb-radius: 0px;
  --rb-border-width: 1px;
  --toolbar-bgcolor: var(--rb-surface) !important;
  --toolbar-color: var(--rb-text) !important;
  --lwt-accent-color: var(--rb-canvas) !important;
  --lwt-text-color: var(--rb-text) !important;
  --toolbar-field-background-color: var(--rb-urlbar) !important;
  --toolbar-field-color: var(--rb-text) !important;
  --toolbar-field-border-color: var(--rb-border) !important;
  --toolbar-field-focus-border-color: var(--rb-accent) !important;
  --tab-border-radius: 0px !important;
  --toolbarbutton-border-radius: 0px !important;
  --arrowpanel-border-radius: 0px !important;
  --arrowpanel-background: var(--rb-surface) !important;
  --arrowpanel-color: var(--rb-text) !important;
  --arrowpanel-border-color: var(--rb-border) !important;
  --tabs-navbar-separator-color: var(--rb-border) !important;
}}

/* Cobalt / Windows 10 Fluent sharp toolbox */
#navigator-toolbox {{
  background-color: var(--rb-canvas) !important;
  border-bottom: 1px solid var(--rb-border) !important;
  box-shadow: none !important;
}}

#TabsToolbar {{
  background-color: var(--rb-canvas) !important;
  padding: 0 !important;
}}

#nav-bar,
#PersonalToolbar {{
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border-top: none !important;
  box-shadow: none !important;
}}

/* Sharp rectangular Fluent tabs with top accent bar */
.tabbrowser-tab .tab-background {{
  border-radius: 0px !important;
  margin-block: 0 !important;
  box-shadow: none !important;
  border: none !important;
  border-right: 1px solid var(--rb-border) !important;
  background-color: transparent !important;
  color: var(--rb-subtle) !important;
}}

.tabbrowser-tab:hover:not([selected]) .tab-background {{
  background-color: var(--rb-surface-alt) !important;
}}

.tabbrowser-tab[selected] .tab-background {{
  background-color: var(--rb-surface) !important;
  box-shadow: inset 0 2px 0 var(--rb-accent) !important;
  color: var(--rb-text) !important;
}}

.tabbrowser-tab[selected] .tab-label {{
  color: var(--rb-text) !important;
  font-weight: 600 !important;
}}

/* Square URL bar with crisp accent focus */
#urlbar-background,
#searchbar {{
  background-color: var(--rb-urlbar) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 0px !important;
  box-shadow: none !important;
}}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {{
  border: 1px solid var(--rb-accent) !important;
  box-shadow: inset 0 0 0 1px var(--rb-accent) !important;
}}

.urlbarView-row[selected] {{
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  border-radius: 0px !important;
}}

/* Square toolbar buttons */
toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-text,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {{
  border-radius: 0px !important;
}}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {{
  background-color: var(--rb-surface-alt) !important;
}}

/* Windows 10 rectangular caption buttons */
.titlebar-buttonbox-container {{
  align-items: stretch !important;
}}

.titlebar-button {{
  width: 46px !important;
  padding: 0 !important;
  border-radius: 0px !important;
  color: var(--rb-text) !important;
}}

.titlebar-button:hover {{
  background-color: {win_btn_hover} !important;
}}

.titlebar-close:hover {{
  background-color: #e81123 !important;
  color: #ffffff !important;
}}

/* Sharp menus & popups */
menupopup,
panelview,
#appMenu-popup panelmultiview {{
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 0px !important;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.28) !important;
}}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {{
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  border-radius: 0px !important;
}}

#tabbrowser-tabpanels {{
  background-color: var(--rb-canvas) !important;
}}
"""


def _chrome_luna() -> str:
    return """
:root {
  --rb-canvas: #ece9d8;
  --rb-surface: #ece9d8;
  --rb-surface-alt: #f5f3e7;
  --rb-urlbar: #ffffff;
  --rb-text: #111111;
  --rb-subtle: #444444;
  --rb-accent: #316ac5;
  --rb-accent-soft: rgba(49, 106, 197, 0.25);
  --rb-accent-text: #ffffff;
  --rb-border: #7f9db9;
  --rb-radius: 3px;
  --rb-border-width: 1px;
  --toolbar-bgcolor: #ece9d8 !important;
  --toolbar-color: #111111 !important;
  --lwt-accent-color: #1d64d1 !important;
  --lwt-text-color: #ffffff !important;
  --toolbar-field-background-color: #ffffff !important;
  --toolbar-field-color: #111111 !important;
  --toolbar-field-border-color: #7f9db9 !important;
  --toolbar-field-focus-border-color: #316ac5 !important;
  --tab-border-radius: 4px !important;
  --toolbarbutton-border-radius: 3px !important;
  --arrowpanel-border-radius: 2px !important;
  --arrowpanel-background: #ece9d8 !important;
  --arrowpanel-color: #111111 !important;
  --arrowpanel-border-color: #7f9db9 !important;
}

/* Windows XP Luna glossy royal-blue titlebar */
#navigator-toolbox {
  background: linear-gradient(180deg, #5798ed 0%, #3a81e8 12%, #1d64d1 55%, #1453b6 100%) !important;
  border-bottom: 1px solid #aca899 !important;
}

#TabsToolbar {
  background: linear-gradient(180deg, #5798ed 0%, #3a81e8 18%, #1d64d1 70%, #1453b6 100%) !important;
  border-bottom: 1px solid #0831d9 !important;
  padding-top: 3px !important;
}

/* Classic rounded-top XP tabs with orange active crown */
.tabbrowser-tab .tab-background {
  border-radius: 4px 4px 0 0 !important;
  margin-block: 2px 0 !important;
  border: 1px solid #0e4199 !important;
  border-bottom: none !important;
  background: linear-gradient(180deg, #dbe6f6 0%, #b9d1ee 100%) !important;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.75) !important;
}

.tabbrowser-tab:hover:not([selected]) .tab-background {
  background: linear-gradient(180deg, #fffdf0 0%, #f9e9b0 100%) !important;
  border-color: #d59e37 !important;
}

.tabbrowser-tab[selected] .tab-background {
  background: linear-gradient(180deg, #fbfaf4 0%, #ece9d8 100%) !important;
  border-color: #919b9c !important;
  box-shadow: inset 0 3px 0 #f49b24 !important;
}

.tabbrowser-tab .tab-label {
  color: #111111 !important;
}

.tabbrowser-tab[selected] .tab-label {
  font-weight: 700 !important;
}

/* Parchment navigation & bookmarks bars */
#nav-bar,
#PersonalToolbar {
  background: linear-gradient(180deg, #f8f6ec 0%, #ece9d8 100%) !important;
  color: #111111 !important;
  border-top: 1px solid #fffdf5 !important;
  border-bottom: 1px solid #aca899 !important;
  box-shadow: none !important;
}

/* Classic sunken white address bar */
#urlbar-background,
#searchbar {
  background-color: #ffffff !important;
  color: #111111 !important;
  border: 1px solid #7f9db9 !important;
  border-radius: 0px !important;
  box-shadow: inset 1px 1px 2px rgba(0, 0, 0, 0.14) !important;
}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {
  border-color: #316ac5 !important;
  box-shadow: inset 1px 1px 2px rgba(49, 106, 197, 0.25) !important;
}

.urlbarView-row[selected] {
  background-color: #316ac5 !important;
  color: #ffffff !important;
}

/* Golden XP hover toolbar buttons */
toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {
  border-radius: 3px !important;
  border: 1px solid transparent !important;
}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {
  background: linear-gradient(180deg, #fffdf0 0%, #f5e2a4 100%) !important;
  border-color: #d59e37 !important;
}

/* Classic glossy blue/red XP caption buttons */
.titlebar-button {
  width: 26px !important;
  height: 22px !important;
  margin: 4px 2px !important;
  padding: 0 !important;
  border-radius: 3px !important;
  border: 1px solid rgba(255, 255, 255, 0.85) !important;
  background: linear-gradient(180deg, #6db0f8 0%, #2a71db 55%, #1956b8 100%) !important;
  color: #ffffff !important;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.55) !important;
}

.titlebar-button:hover {
  filter: brightness(1.12);
}

.titlebar-close {
  background: linear-gradient(180deg, #f07e6c 0%, #d94127 55%, #b52a16 100%) !important;
  margin-right: 5px !important;
}

/* Classic XP menus */
menupopup,
panelview {
  background-color: #ffffff !important;
  color: #111111 !important;
  border: 1px solid #aca899 !important;
  border-radius: 0px !important;
  box-shadow: 2px 2px 5px rgba(0, 0, 0, 0.28) !important;
}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {
  background-color: #316ac5 !important;
  color: #ffffff !important;
}

#tabbrowser-tabpanels {
  background-color: #ece9d8 !important;
}
"""


def _chrome_meridian(dark: bool) -> str:
    if dark:
        canvas, surface, surface_alt = "#1c2028", "#232730", "#2f3542"
        urlbar_bg, text, subtle, border = "#2a2f3a", "#eef2f7", "#9aa4b2", "#3a4150"
        accent = "#3b82f6"
        tab_active_bg = "#2e3442"
        shadow = "0 1px 4px rgba(0, 0, 0, 0.45)"
    else:
        canvas, surface, surface_alt = "#e8ecf2", "#f5f7fa", "#e3e8f0"
        urlbar_bg, text, subtle, border = "#eef1f6", "#1d232b", "#5c6675", "#cfd6e2"
        accent = "#2b6ef2"
        tab_active_bg = "#ffffff"
        shadow = "0 1px 4px rgba(15, 23, 42, 0.14)"
    return f"""
:root {{
  --rb-canvas: {canvas};
  --rb-surface: {surface};
  --rb-surface-alt: {surface_alt};
  --rb-urlbar: {urlbar_bg};
  --rb-text: {text};
  --rb-subtle: {subtle};
  --rb-accent: {accent};
  --rb-accent-soft: {_rgba(accent, 0.32)};
  --rb-accent-text: #ffffff;
  --rb-border: {border};
  --rb-radius: 9px;
  --rb-border-width: 1px;
  --toolbar-bgcolor: var(--rb-surface) !important;
  --toolbar-color: var(--rb-text) !important;
  --lwt-accent-color: var(--rb-canvas) !important;
  --lwt-text-color: var(--rb-text) !important;
  --toolbar-field-background-color: var(--rb-urlbar) !important;
  --toolbar-field-color: var(--rb-text) !important;
  --toolbar-field-border-color: transparent !important;
  --toolbar-field-focus-border-color: var(--rb-accent) !important;
  --tab-border-radius: 8px !important;
  --toolbarbutton-border-radius: 7px !important;
  --arrowpanel-border-radius: 10px !important;
  --arrowpanel-background: var(--rb-surface) !important;
  --arrowpanel-color: var(--rb-text) !important;
  --arrowpanel-border-color: var(--rb-border) !important;
}}

/* Meridian / macOS unified top chrome */
#navigator-toolbox {{
  background-color: var(--rb-canvas) !important;
  border-bottom: 1px solid var(--rb-border) !important;
  box-shadow: none !important;
}}

#TabsToolbar {{
  background-color: var(--rb-canvas) !important;
  padding-inline: 6px !important;
  padding-top: 3px !important;
}}

#nav-bar,
#PersonalToolbar {{
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border-top: none !important;
  box-shadow: none !important;
}}

/* Floating rounded pill tabs */
.tabbrowser-tab .tab-background {{
  border-radius: 8px !important;
  margin-block: 4px !important;
  margin-inline: 2px !important;
  border: 1px solid transparent !important;
  background-color: transparent !important;
  box-shadow: none !important;
}}

.tabbrowser-tab:hover:not([selected]) .tab-background {{
  background-color: var(--rb-surface-alt) !important;
}}

.tabbrowser-tab[selected] .tab-background {{
  background-color: {tab_active_bg} !important;
  border: 1px solid var(--rb-border) !important;
  box-shadow: {shadow} !important;
}}

.tabbrowser-tab[selected] .tab-label {{
  color: var(--rb-text) !important;
  font-weight: 600 !important;
}}

/* Rounded URL capsule with soft blue focus halo */
#urlbar-background,
#searchbar {{
  background-color: var(--rb-urlbar) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 10px !important;
  box-shadow: none !important;
}}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {{
  border-color: var(--rb-accent) !important;
  box-shadow: 0 0 0 3px var(--rb-accent-soft) !important;
}}

.urlbarView-row[selected] {{
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  border-radius: 6px !important;
}}

/* Soft rounded toolbar buttons */
toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {{
  border-radius: 7px !important;
}}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {{
  background-color: var(--rb-surface-alt) !important;
}}

/* Authentic macOS traffic-light window controls */
.titlebar-buttonbox {{
  align-items: center !important;
  gap: 7px !important;
  padding-inline: 8px !important;
}}

.titlebar-button {{
  width: 13px !important;
  height: 13px !important;
  min-width: 13px !important;
  min-height: 13px !important;
  padding: 0 !important;
  margin: 0 !important;
  border-radius: 999px !important;
  border: 1px solid rgba(0, 0, 0, 0.16) !important;
  list-style-image: none !important;
}}

.titlebar-button .toolbarbutton-icon {{
  opacity: 0 !important;
  width: 9px !important;
  height: 9px !important;
}}

.titlebar-button:hover .toolbarbutton-icon {{
  opacity: 0.75 !important;
}}

.titlebar-close {{
  background-color: #ff5f57 !important;
}}

.titlebar-min {{
  background-color: #febc2e !important;
}}

.titlebar-max,
.titlebar-restore {{
  background-color: #28c840 !important;
}}

/* Floating rounded menus & popups */
menupopup,
panelview,
#appMenu-popup panelmultiview {{
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 10px !important;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.24) !important;
}}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {{
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  border-radius: 6px !important;
}}

#tabbrowser-tabpanels {{
  background-color: var(--rb-canvas) !important;
}}
"""


def _chrome_phantom() -> str:
    return """
:root {
  --rb-canvas: #0a0a0c;
  --rb-surface: #141418;
  --rb-surface-alt: #1f1f26;
  --rb-urlbar: #0a0a0c;
  --rb-text: #ffffff;
  --rb-subtle: #c8c8d0;
  --rb-accent: #d90416;
  --rb-accent-bright: #ff1f33;
  --rb-accent-soft: rgba(217, 4, 22, 0.35);
  --rb-accent-text: #ffffff;
  --rb-border: #ffffff;
  --rb-radius: 0px;
  --rb-border-width: 2px;
  --toolbar-bgcolor: #141418 !important;
  --toolbar-color: #ffffff !important;
  --lwt-accent-color: #0a0a0c !important;
  --lwt-text-color: #ffffff !important;
  --toolbar-field-background-color: #0a0a0c !important;
  --toolbar-field-color: #ffffff !important;
  --toolbar-field-border-color: #ffffff !important;
  --toolbar-field-focus-border-color: #ff1f33 !important;
  --tab-border-radius: 0px !important;
  --toolbarbutton-border-radius: 0px !important;
  --arrowpanel-border-radius: 0px !important;
  --arrowpanel-background: #0a0a0c !important;
  --arrowpanel-color: #ffffff !important;
  --arrowpanel-border-color: #ffffff !important;
}

/* Phantom / Persona 5 Noir-Comic diagonal-striped toolbox */
#navigator-toolbox {
  background:
    repeating-linear-gradient(
      -55deg,
      #0a0a0c 0px,
      #0a0a0c 18px,
      #141418 18px,
      #141418 36px
    ) !important;
  border-bottom: 3px solid var(--rb-accent) !important;
  box-shadow: none !important;
}

#TabsToolbar {
  background: transparent !important;
  padding: 4px 8px 0 8px !important;
}

/* Iconic slanted Noir-Comic parallelogram tabs */
.tabbrowser-tab .tab-background {
  transform: skewX(-11deg) !important;
  border-radius: 0px !important;
  margin-block: 3px 2px !important;
  margin-inline: 3px !important;
  background-color: #141418 !important;
  border: 2px solid #3c3c44 !important;
  box-shadow: 2px 2px 0 #000000 !important;
}

.tabbrowser-tab:hover:not([selected]) .tab-background {
  border-color: var(--rb-accent-bright) !important;
  background-color: #24070a !important;
}

.tabbrowser-tab[selected] .tab-background {
  background-color: var(--rb-accent) !important;
  border: 2px solid #ffffff !important;
  box-shadow: 3px 3px 0 #000000 !important;
}

.tabbrowser-tab .tab-label {
  color: #ffffff !important;
  font-weight: 700 !important;
  letter-spacing: 0.02em !important;
}

#nav-bar,
#PersonalToolbar {
  background-color: #0e0e12 !important;
  color: #ffffff !important;
  border-top: 2px solid #22222a !important;
  box-shadow: none !important;
}

/* Cut-paper high-contrast URL bar */
#urlbar-background,
#searchbar {
  background-color: #0a0a0c !important;
  color: #ffffff !important;
  border: 2px solid #ffffff !important;
  border-radius: 0px !important;
  box-shadow: 2px 2px 0 #000000 !important;
}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {
  border-color: #ffffff !important;
  box-shadow: 3px 3px 0 var(--rb-accent) !important;
}

.urlbarView-row[selected] {
  background-color: var(--rb-accent) !important;
  color: #ffffff !important;
  font-weight: 700 !important;
  border-radius: 0px !important;
}

/* Square crimson-flash toolbar buttons */
toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {
  border-radius: 0px !important;
  border: 1px solid transparent !important;
  color: #ffffff !important;
}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {
  background-color: var(--rb-accent) !important;
  border-color: #ffffff !important;
}

/* Stark square Noir-Comic window controls */
.titlebar-button {
  width: 36px !important;
  margin: 2px !important;
  border-radius: 0px !important;
  border: 1px solid #ffffff !important;
  background-color: #0a0a0c !important;
  color: #ffffff !important;
}

.titlebar-button:hover {
  background-color: #1f1f26 !important;
}

.titlebar-close:hover {
  background-color: var(--rb-accent) !important;
  border-color: #ffffff !important;
  color: #ffffff !important;
}

/* Hard-shadow comic menus & popups */
menupopup,
panelview,
#appMenu-popup panelmultiview {
  background-color: #0a0a0c !important;
  color: #ffffff !important;
  border: 2px solid #ffffff !important;
  border-left: 4px solid var(--rb-accent) !important;
  border-radius: 0px !important;
  box-shadow: 5px 5px 0 #000000 !important;
}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {
  background-color: var(--rb-accent) !important;
  color: #ffffff !important;
  font-weight: 700 !important;
  border-radius: 0px !important;
}

#tabbrowser-tabpanels {
  background-color: #0a0a0c !important;
}
"""


def render_user_chrome(
    look: str,
    *,
    dark: bool = True,
    accent: str | None = None,
    custom_palette: Mapping[str, Any] | None = None,
) -> str:
    """Render ``userChrome.css`` for the given RiceBowl look."""
    norm = _normalize_look(look)
    if norm == "win10":
        body = _chrome_win10(dark=dark, accent=accent or "#0078d7")
    elif norm == "luna":
        body = _chrome_luna()
    elif norm == "phantom":
        body = _chrome_phantom()
    else:
        body = _chrome_meridian(dark=dark)
    return _header(norm, dark=dark, kind="chrome") + body.lstrip() + _custom_palette_override(custom_palette)


def render_user_content(
    look: str,
    *,
    dark: bool = True,
    accent: str | None = None,
    custom_palette: Mapping[str, Any] | None = None,
) -> str:
    """Render ``userContent.css`` for ``about:newtab`` / ``about:home`` / ``about:privatebrowsing``."""
    norm = _normalize_look(look)
    acc = _safe_hex(accent, "#d90416" if norm == "phantom" else "#316ac5" if norm == "luna" else "#0078d7")
    if norm == "win10":
        if dark:
            bg, card, text, border = "#0f0f0f", "#1f1f1f", "#ffffff", "#3a3a3a"
        else:
            bg, card, text, border = "#f2f2f2", "#ffffff", "#111111", "#cccccc"
        extra = f"""
@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {{
  body {{
    background: linear-gradient(180deg, {_rgba(acc, 0.16)} 0%, {bg} 180px) !important;
    color: {text} !important;
  }}
  .search-wrapper input,
  .search-handoff-button {{
    border-radius: 0px !important;
    background-color: {card} !important;
    color: {text} !important;
    border: 1px solid {border} !important;
  }}
  .search-wrapper input:focus,
  .search-handoff-button:focus {{
    border-color: {acc} !important;
    box-shadow: inset 0 0 0 1px {acc} !important;
  }}
  .top-site-outer .tile {{
    border-radius: 0px !important;
    background-color: {card} !important;
    border: 1px solid {border} !important;
  }}
}}
"""
    elif norm == "luna":
        extra = """
@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {
  body {
    background: linear-gradient(180deg, #5a9cf2 0%, #c8dcf8 38%, #ece9d8 100%) !important;
    color: #111111 !important;
  }
  .search-wrapper input,
  .search-handoff-button {
    border-radius: 0px !important;
    background-color: #ffffff !important;
    color: #111111 !important;
    border: 1px solid #7f9db9 !important;
    box-shadow: inset 1px 1px 2px rgba(0, 0, 0, 0.14) !important;
  }
  .top-site-outer .tile {
    border-radius: 4px !important;
    background: linear-gradient(180deg, #ffffff 0%, #ece9d8 100%) !important;
    border: 1px solid #7f9db9 !important;
  }
}
"""
    elif norm == "phantom":
        extra = """
@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {
  body {
    background:
      linear-gradient(-22deg, #0a0a0c 58%, #d90416 58%, #d90416 61%, #141418 61%) !important;
    color: #ffffff !important;
  }
  .search-wrapper input,
  .search-handoff-button {
    border-radius: 0px !important;
    background-color: #0a0a0c !important;
    color: #ffffff !important;
    border: 2px solid #ffffff !important;
    box-shadow: 4px 4px 0 #d90416 !important;
  }
  .top-site-outer .tile {
    border-radius: 0px !important;
    background-color: #141418 !important;
    border: 2px solid #ffffff !important;
    box-shadow: 3px 3px 0 #000000 !important;
  }
  .top-site-outer:hover .tile {
    border-color: #ff1f33 !important;
    box-shadow: 4px 4px 0 #d90416 !important;
  }
}
"""
    else:
        if dark:
            bg, card, text, border, glow = "#1c2028", "#262b36", "#eef2f7", "#3a4150", "rgba(59, 130, 246, 0.18)"
        else:
            bg, card, text, border, glow = "#f2f4f8", "#ffffff", "#1d232b", "#d0d7e2", "rgba(43, 110, 242, 0.14)"
        extra = f"""
@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {{
  body {{
    background: radial-gradient(circle at 50% 18%, {glow} 0%, {bg} 62%) !important;
    color: {text} !important;
  }}
  .search-wrapper input,
  .search-handoff-button {{
    border-radius: 12px !important;
    background-color: {card} !important;
    color: {text} !important;
    border: 1px solid {border} !important;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12) !important;
  }}
  .top-site-outer .tile {{
    border-radius: 14px !important;
    background-color: {card} !important;
    border: 1px solid {border} !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.10) !important;
  }}
}}
"""
    return _header(norm, dark=dark, kind="content") + extra.lstrip() + _custom_palette_override(custom_palette)


def _merge_user_js(existing: str) -> str:
    """Insert or replace the RiceBowl delimited block while keeping all user lines."""
    block = "\n".join((USER_JS_START, *_MANAGED_PREFS, USER_JS_END))
    pattern = re.compile(
        rf"{re.escape(USER_JS_START)}.*?{re.escape(USER_JS_END)}",
        re.DOTALL,
    )
    if pattern.search(existing):
        return pattern.sub(block, existing)
    stripped = existing.rstrip("\n")
    if stripped:
        return f"{stripped}\n\n{block}\n"
    return f"{block}\n"


def _strip_user_js(existing: str) -> str:
    pattern = re.compile(
        rf"\n*{re.escape(USER_JS_START)}.*?{re.escape(USER_JS_END)}\n*",
        re.DOTALL,
    )
    cleaned = pattern.sub("\n", existing).strip()
    return f"{cleaned}\n" if cleaned else ""


def _backup_if_unmanaged(path: Path) -> None:
    if not path.is_file() or path.is_symlink():
        return
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if backup.exists():
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.name in ("userChrome.css", "userContent.css"):
        if text.startswith(MANAGED_HEADER_PREFIX):
            return
    elif path.name == "user.js":
        if USER_JS_START in text and USER_JS_END in text:
            return
    _atomic_write_text(backup, text, mode=0o600)


def resolve_look_and_mode(
    recipe: Any = None,
    look: str | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[str, bool, str | None, dict[str, Any] | None]:
    """Resolve ``(look, dark, accent, custom_palette)`` from a recipe or active-theme state."""
    from . import active_theme, recipes as recipes_mod

    data: dict[str, Any] | None = None
    if recipe is not None:
        if isinstance(recipe, str):
            loaded = recipes_mod.load(recipe)
        else:
            loaded = recipe
        data = active_theme.build_dict(loaded, env)
    else:
        theme_file = active_theme.active_theme_path(env)
        data = active_theme.load_from(theme_file)
        if data is None:
            recipe_id = recipes_mod.current_selection()[0]
            data = active_theme.build_dict(recipes_mod.load(recipe_id), env)

    base = data.get("base_theme", "macos")
    dark = data.get("color_mode", "dark") == "dark"
    palette = data.get("palette") if isinstance(data.get("palette"), dict) else None
    accent = palette.get("accent") if palette else None
    custom_palette = palette if data.get("use_custom_palette") else None
    resolved_look = _normalize_look(look if look is not None else str(base))
    return resolved_look, dark, accent, custom_palette


def apply(
    look: str | None = None,
    *,
    recipe: Any = None,
    env: Mapping[str, str] | None = None,
    enable: bool = True,
) -> dict[str, Any]:
    """Apply the matching browser rice to all discovered Gecko profiles."""
    if enable:
        set_enabled(True, env)
    profiles = discover_profiles(env)
    resolved_look, dark, accent, custom_palette = resolve_look_and_mode(recipe=recipe, look=look, env=env)
    chrome_css = render_user_chrome(resolved_look, dark=dark, accent=accent, custom_palette=custom_palette)
    content_css = render_user_content(resolved_look, dark=dark, accent=accent, custom_palette=custom_palette)

    updated: list[str] = []
    skipped: list[str] = []
    for prof in profiles:
        chrome_dir = prof.path / "chrome"
        if chrome_dir.is_symlink():
            skipped.append(str(prof.path))
            continue
        chrome_dir.mkdir(parents=True, exist_ok=True)
        for filename, content in (
            ("userChrome.css", chrome_css),
            ("userContent.css", content_css),
        ):
            target = chrome_dir / filename
            if target.is_symlink():
                continue
            _backup_if_unmanaged(target)
            _atomic_write_text(target, content, mode=0o644)

        user_js = prof.path / "user.js"
        if not user_js.is_symlink():
            _backup_if_unmanaged(user_js)
            existing = user_js.read_text(encoding="utf-8", errors="replace") if user_js.is_file() else ""
            _atomic_write_text(user_js, _merge_user_js(existing), mode=0o644)
        updated.append(str(prof.path))

    return {
        "ok": True,
        "look": resolved_look,
        "dark": dark,
        "accent": accent,
        "enabled": enabled(env),
        "updated_profiles": updated,
        "skipped_profiles": skipped,
        "restart_required": bool(updated),
    }


def restore(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Restore original browser files (or remove RiceBowl-managed files) and disable sync."""
    set_enabled(False, env)
    profiles = discover_profiles(env)
    restored: list[str] = []
    for prof in profiles:
        changed = False
        chrome_dir = prof.path / "chrome"
        for filename in ("userChrome.css", "userContent.css"):
            target = chrome_dir / filename
            backup = target.with_name(target.name + BACKUP_SUFFIX)
            if backup.is_file() and not backup.is_symlink():
                _atomic_write_text(target, backup.read_text(encoding="utf-8", errors="replace"), mode=0o644)
                backup.unlink()
                changed = True
            elif target.is_file() and not target.is_symlink():
                text = target.read_text(encoding="utf-8", errors="replace")
                if text.startswith(MANAGED_HEADER_PREFIX):
                    target.unlink()
                    changed = True

        user_js = prof.path / "user.js"
        user_js_backup = user_js.with_name(user_js.name + BACKUP_SUFFIX)
        if user_js_backup.is_file() and not user_js_backup.is_symlink():
            _atomic_write_text(user_js, user_js_backup.read_text(encoding="utf-8", errors="replace"), mode=0o644)
            user_js_backup.unlink()
            changed = True
        elif user_js.is_file() and not user_js.is_symlink():
            text = user_js.read_text(encoding="utf-8", errors="replace")
            if USER_JS_START in text and USER_JS_END in text:
                cleaned = _strip_user_js(text)
                if cleaned:
                    _atomic_write_text(user_js, cleaned, mode=0o644)
                else:
                    user_js.unlink()
                changed = True

        if changed:
            restored.append(str(prof.path))

    return {
        "ok": True,
        "enabled": False,
        "restored_profiles": restored,
        "restart_required": bool(restored),
    }


def status(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Return current browser theming status and discovered profiles."""
    profiles = discover_profiles(env)
    details = []
    for prof in profiles:
        uc = prof.path / "chrome" / "userChrome.css"
        managed = False
        if uc.is_file() and not uc.is_symlink():
            managed = uc.read_text(encoding="utf-8", errors="replace").startswith(MANAGED_HEADER_PREFIX)
        details.append({**prof.as_dict(), "managed": managed})
    return {
        "enabled": enabled(env),
        "config_path": str(config_path(env)),
        "profiles": details,
    }


def sync_if_enabled(recipe: Any, env: Mapping[str, str] | None = None) -> bool:
    """Best-effort hook called by ``active_theme.sync()`` when opt-in is enabled."""
    try:
        if not enabled(env):
            return False
        apply(recipe=recipe, env=env, enable=False)
        return True
    except Exception:  # noqa: BLE001 - never break desktop theme sync
        return False
