"""Per-rice Firefox & Waterfox browser skins (userChrome.css / userContent.css / user.js).

Opt-in theming for Gecko-based browsers (Waterfox, Firefox, LibreWolf, Flatpak/Snap
variants). Every rice supports BOTH Light and Dark mode driven by CSS custom properties
(``--rb-*``) plus ``@media (prefers-color-scheme: light/dark)`` so running browsers
follow live desktop Dark/Light switches.

Unmanaged ``userChrome.css``, ``userContent.css`` and ``user.js`` files are backed up
to ``*.ricebowl-backup`` once, and ``user.js`` preferences live inside explicit start/end
delimiters so user lines always survive.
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
    'user_pref("layout.css.prefers-color-scheme.content-override", 2);',
    'user_pref("browser.theme.toolbar-theme", 2);',
    'user_pref("browser.theme.content-theme", 2);',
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

    installs_ini = _read_ini(root / "installs.ini")
    if installs_ini is not None:
        for section in installs_ini.sections():
            raw = installs_ini.get(section, "Default", fallback="")
            resolved = _resolve_profile_dir(root, raw, is_relative=True)
            if resolved is not None and resolved not in seen:
                seen.add(resolved)
                install_defaults.append(resolved)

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


def _vars_block(tokens: Mapping[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{key}: {value};" for key, value in tokens.items())


def _emit_themed_vars(
    light: Mapping[str, str],
    dark: Mapping[str, str],
    *,
    is_dark: bool,
    follow_system: bool,
) -> str:
    active = dark if is_dark else light
    parts = [f":root {{\n{_vars_block(active)}\n}}"]
    if follow_system:
        parts.append(
            f"@media (prefers-color-scheme: light) {{\n  :root {{\n{_vars_block(light, '    ')}\n  }}\n}}"
        )
        parts.append(
            f"@media (prefers-color-scheme: dark) {{\n  :root {{\n{_vars_block(dark, '    ')}\n  }}\n}}"
        )
    return "\n\n".join(parts) + "\n\n"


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


def _win10_tokens(dark: bool, accent: str) -> dict[str, str]:
    acc = _safe_hex(accent, "#0078d7")
    acc_r, acc_g, acc_b = int(acc[1:3], 16), int(acc[3:5], 16), int(acc[5:7], 16)
    acc_text = "#111111" if (acc_r * 299 + acc_g * 587 + acc_b * 114) / 1000 > 155 else "#ffffff"
    if dark:
        return {
            "--rb-canvas": "#000000",
            "--rb-surface": "#1f1f1f",
            "--rb-surface-alt": "#2b2b2b",
            "--rb-urlbar": "#111111",
            "--rb-text": "#ffffff",
            "--rb-subtle": "#b8b8b8",
            "--rb-accent": acc,
            "--rb-accent-soft": _rgba(acc, 0.28),
            "--rb-accent-text": acc_text,
            "--rb-border": "#3a3a3a",
            "--rb-win-hover": "#333333",
            "--rb-newtab-bg": "#0f0f0f",
            "--rb-newtab-glow": _rgba(acc, 0.18),
            "--rb-radius": "0px",
            "--rb-border-width": "1px",
        }
    return {
        "--rb-canvas": "#e6e6e6",
        "--rb-surface": "#f2f2f2",
        "--rb-surface-alt": "#e2e2e2",
        "--rb-urlbar": "#ffffff",
        "--rb-text": "#111111",
        "--rb-subtle": "#555555",
        "--rb-accent": acc,
        "--rb-accent-soft": _rgba(acc, 0.24),
        "--rb-accent-text": acc_text,
        "--rb-border": "#c8c8c8",
        "--rb-win-hover": "#d6d6d6",
        "--rb-newtab-bg": "#f2f2f2",
        "--rb-newtab-glow": _rgba(acc, 0.14),
        "--rb-radius": "0px",
        "--rb-border-width": "1px",
    }


def _chrome_win10(dark: bool, accent: str, follow_system: bool) -> str:
    acc = _safe_hex(accent, "#0078d7")
    vars_css = _emit_themed_vars(
        _win10_tokens(False, acc),
        _win10_tokens(True, acc),
        is_dark=dark,
        follow_system=follow_system,
    )
    return vars_css + """/* Cobalt / Windows 10 Fluent sharp toolbox */
:root {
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
}

#navigator-toolbox {
  background-color: var(--rb-canvas) !important;
  border-bottom: 1px solid var(--rb-border) !important;
  box-shadow: none !important;
}

#TabsToolbar {
  background-color: var(--rb-canvas) !important;
  padding: 0 !important;
}

#nav-bar,
#PersonalToolbar {
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border-top: none !important;
  box-shadow: none !important;
}

.tabbrowser-tab .tab-background {
  border-radius: 0px !important;
  margin-block: 0 !important;
  box-shadow: none !important;
  border: none !important;
  border-right: 1px solid var(--rb-border) !important;
  background-color: transparent !important;
  color: var(--rb-subtle) !important;
}

.tabbrowser-tab:hover:not([selected]) .tab-background {
  background-color: var(--rb-surface-alt) !important;
}

.tabbrowser-tab[selected] .tab-background {
  background-color: var(--rb-surface) !important;
  box-shadow: inset 0 2px 0 var(--rb-accent) !important;
  color: var(--rb-text) !important;
}

.tabbrowser-tab .tab-label {
  color: var(--rb-subtle) !important;
}

.tabbrowser-tab[selected] .tab-label {
  color: var(--rb-text) !important;
  font-weight: 600 !important;
}

#urlbar-background,
#searchbar {
  background-color: var(--rb-urlbar) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 0px !important;
  box-shadow: none !important;
}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {
  border: 1px solid var(--rb-accent) !important;
  box-shadow: inset 0 0 0 1px var(--rb-accent) !important;
}

.urlbarView-row[selected] {
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  border-radius: 0px !important;
}

toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-text,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {
  border-radius: 0px !important;
  color: var(--rb-text) !important;
}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {
  background-color: var(--rb-surface-alt) !important;
}

.titlebar-buttonbox-container {
  align-items: stretch !important;
}

.titlebar-button {
  width: 46px !important;
  padding: 0 !important;
  border-radius: 0px !important;
  color: var(--rb-text) !important;
}

.titlebar-button:hover {
  background-color: var(--rb-win-hover) !important;
}

.titlebar-close:hover {
  background-color: #e81123 !important;
  color: #ffffff !important;
}

.titlebar-close:active {
  background-color: #c50f1f !important;
  color: #ffffff !important;
}

menupopup,
panelview,
#appMenu-popup panelmultiview {
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 0px !important;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.28) !important;
}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {
  background-color: var(--rb-win-hover) !important;
  color: var(--rb-text) !important;
  border-radius: 0px !important;
}

#tabbrowser-tabpanels {
  background-color: var(--rb-canvas) !important;
}
"""


def _luna_tokens(dark: bool) -> dict[str, str]:
    if dark:
        # XP Royale Noir / Luna Midnight
        return {
            "--rb-canvas": "#17191f",
            "--rb-surface": "#25272d",
            "--rb-surface-alt": "#2e313a",
            "--rb-urlbar": "#17191f",
            "--rb-text": "#f0f2f5",
            "--rb-subtle": "#a6aebc",
            "--rb-accent": "#3b82f6",
            "--rb-accent-soft": "rgba(59, 130, 246, 0.30)",
            "--rb-accent-text": "#ffffff",
            "--rb-border": "#4d6b99",
            "--rb-title-grad": "linear-gradient(180deg, #254b8c 0%, #173466 18%, #0f2247 62%, #0a1833 100%)",
            "--rb-title-edge": "#060e20",
            "--rb-nav-grad": "linear-gradient(180deg, #2f333c 0%, #25272d 100%)",
            "--rb-nav-top": "#3a3e48",
            "--rb-nav-bottom": "#121418",
            "--rb-tab-inactive-grad": "linear-gradient(180deg, #2d3545 0%, #202735 100%)",
            "--rb-tab-inactive-edge": "#43597e",
            "--rb-tab-active-grad": "linear-gradient(180deg, #323640 0%, #25272d 100%)",
            "--rb-tab-active-edge": "#5a657a",
            "--rb-tab-hover-grad": "linear-gradient(180deg, #4b3d20 0%, #362c18 100%)",
            "--rb-hover-border": "#d59e37",
            "--rb-menu-bg": "#1e2026",
            "--rb-menu-edge": "#4d5566",
            "--rb-win-grad": "linear-gradient(180deg, #3b6fc2 0%, #1f488c 55%, #132d5c 100%)",
            "--rb-win-close-grad": "linear-gradient(180deg, #d95d4c 0%, #b52f1e 55%, #8c1e12 100%)",
            "--rb-newtab-grad": "linear-gradient(180deg, #132b56 0%, #1b2230 42%, #17191f 100%)",
            "--rb-card-grad": "linear-gradient(180deg, #2b2f38 0%, #22252d 100%)",
            "--rb-radius": "3px",
            "--rb-border-width": "1px",
        }
    return {
        "--rb-canvas": "#ece9d8",
        "--rb-surface": "#ece9d8",
        "--rb-surface-alt": "#f5f3e7",
        "--rb-urlbar": "#ffffff",
        "--rb-text": "#111111",
        "--rb-subtle": "#444444",
        "--rb-accent": "#316ac5",
        "--rb-accent-soft": "rgba(49, 106, 197, 0.25)",
        "--rb-accent-text": "#ffffff",
        "--rb-border": "#7f9db9",
        "--rb-title-grad": "linear-gradient(180deg, #5798ed 0%, #3a81e8 18%, #1d64d1 62%, #1453b6 100%)",
        "--rb-title-edge": "#0831d9",
        "--rb-nav-grad": "linear-gradient(180deg, #f8f6ec 0%, #ece9d8 100%)",
        "--rb-nav-top": "#fffdf5",
        "--rb-nav-bottom": "#aca899",
        "--rb-tab-inactive-grad": "linear-gradient(180deg, #dbe6f6 0%, #b9d1ee 100%)",
        "--rb-tab-inactive-edge": "#0e4199",
        "--rb-tab-active-grad": "linear-gradient(180deg, #fbfaf4 0%, #ece9d8 100%)",
        "--rb-tab-active-edge": "#919b9c",
        "--rb-tab-hover-grad": "linear-gradient(180deg, #fffdf0 0%, #f9e9b0 100%)",
        "--rb-hover-border": "#d59e37",
        "--rb-menu-bg": "#ffffff",
        "--rb-menu-edge": "#aca899",
        "--rb-win-grad": "linear-gradient(180deg, #6db0f8 0%, #2a71db 55%, #1956b8 100%)",
        "--rb-win-close-grad": "linear-gradient(180deg, #f07e6c 0%, #d94127 55%, #b52a16 100%)",
        "--rb-newtab-grad": "linear-gradient(180deg, #5a9cf2 0%, #c8dcf8 38%, #ece9d8 100%)",
        "--rb-card-grad": "linear-gradient(180deg, #ffffff 0%, #ece9d8 100%)",
        "--rb-radius": "3px",
        "--rb-border-width": "1px",
    }


def _chrome_luna(dark: bool, follow_system: bool) -> str:
    vars_css = _emit_themed_vars(
        _luna_tokens(False),
        _luna_tokens(True),
        is_dark=dark,
        follow_system=follow_system,
    )
    return vars_css + """/* Windows XP Luna / Royale Noir */
:root {
  --toolbar-bgcolor: var(--rb-surface) !important;
  --toolbar-color: var(--rb-text) !important;
  --lwt-accent-color: var(--rb-title-edge) !important;
  --lwt-text-color: #ffffff !important;
  --toolbar-field-background-color: var(--rb-urlbar) !important;
  --toolbar-field-color: var(--rb-text) !important;
  --toolbar-field-border-color: var(--rb-border) !important;
  --toolbar-field-focus-border-color: var(--rb-accent) !important;
  --tab-border-radius: 4px !important;
  --toolbarbutton-border-radius: 3px !important;
  --arrowpanel-border-radius: 2px !important;
  --arrowpanel-background: var(--rb-surface) !important;
  --arrowpanel-color: var(--rb-text) !important;
  --arrowpanel-border-color: var(--rb-border) !important;
}

#navigator-toolbox {
  background: var(--rb-title-grad) !important;
  border-bottom: 1px solid var(--rb-nav-bottom) !important;
}

#TabsToolbar {
  background: var(--rb-title-grad) !important;
  border-bottom: 1px solid var(--rb-title-edge) !important;
  padding-top: 3px !important;
}

.tabbrowser-tab .tab-background {
  border-radius: 4px 4px 0 0 !important;
  margin-block: 2px 0 !important;
  border: 1px solid var(--rb-tab-inactive-edge) !important;
  border-bottom: none !important;
  background: var(--rb-tab-inactive-grad) !important;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.35) !important;
}

.tabbrowser-tab:hover:not([selected]) .tab-background {
  background: var(--rb-tab-hover-grad) !important;
  border-color: var(--rb-hover-border) !important;
}

.tabbrowser-tab[selected] .tab-background {
  background: var(--rb-tab-active-grad) !important;
  border-color: var(--rb-tab-active-edge) !important;
  box-shadow: inset 0 3px 0 #f49b24 !important;
}

.tabbrowser-tab .tab-label {
  color: var(--rb-text) !important;
}

.tabbrowser-tab[selected] .tab-label {
  font-weight: 700 !important;
}

#nav-bar,
#PersonalToolbar {
  background: var(--rb-nav-grad) !important;
  color: var(--rb-text) !important;
  border-top: 1px solid var(--rb-nav-top) !important;
  border-bottom: 1px solid var(--rb-nav-bottom) !important;
  box-shadow: none !important;
}

#urlbar-background,
#searchbar {
  background-color: var(--rb-urlbar) !important;
  color: var(--rb-text) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 0px !important;
  box-shadow: inset 1px 1px 2px rgba(0, 0, 0, 0.16) !important;
}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {
  border-color: var(--rb-accent) !important;
  box-shadow: inset 1px 1px 2px var(--rb-accent-soft) !important;
}

.urlbarView-row[selected] {
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
}

toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {
  border-radius: 3px !important;
  border: 1px solid transparent !important;
  color: var(--rb-text) !important;
}

#TabsToolbar .toolbarbutton-1 > .toolbarbutton-icon,
#TabsToolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {
  color: #ffffff !important;
  fill: #ffffff !important;
}

:root:-moz-window-inactive #navigator-toolbox,
:root:-moz-window-inactive #TabsToolbar {
  background: linear-gradient(180deg, #98b1e8, #7a96df 45%, #6a86d6) !important;
}

:root:-moz-window-inactive .titlebar-button {
  background: linear-gradient(180deg, #afc3f2, #8da7e8) !important;
  border-color: rgba(255, 255, 255, 0.55) !important;
}

:root:-moz-window-inactive .titlebar-close {
  background: linear-gradient(180deg, #e6b2a6, #cf8c7b) !important;
}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {
  background: var(--rb-tab-hover-grad) !important;
  border-color: var(--rb-hover-border) !important;
}

.titlebar-button {
  width: 26px !important;
  height: 22px !important;
  margin: 4px 2px !important;
  padding: 0 !important;
  border-radius: 3px !important;
  border: 1px solid rgba(255, 255, 255, 0.80) !important;
  background: var(--rb-win-grad) !important;
  color: #ffffff !important;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.45) !important;
}

.titlebar-button:hover {
  background: linear-gradient(180deg, #64a5ff, #2f71e5) !important;
}

.titlebar-button:active {
  background: linear-gradient(180deg, #1b4ca6, #2863cc) !important;
}

.titlebar-close {
  background: var(--rb-win-close-grad) !important;
  margin-right: 5px !important;
}

.titlebar-close:hover {
  background: linear-gradient(180deg, #f39579, #d84323) !important;
}

.titlebar-close:active {
  background: linear-gradient(180deg, #a62b10, #c83e1f) !important;
}

menupopup,
panelview {
  background-color: var(--rb-menu-bg) !important;
  color: var(--rb-text) !important;
  border: 1px solid var(--rb-menu-edge) !important;
  border-radius: 0px !important;
  box-shadow: 2px 2px 5px rgba(0, 0, 0, 0.28) !important;
}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
}

#tabbrowser-tabpanels {
  background-color: var(--rb-canvas) !important;
}
"""


def _meridian_tokens(dark: bool, accent: str | None) -> dict[str, str]:
    if dark:
        acc = _safe_hex(accent, "#3b82f6")
        return {
            "--rb-canvas": "#1c2028",
            "--rb-surface": "#232730",
            "--rb-surface-alt": "#2f3542",
            "--rb-urlbar": "#2a2f3a",
            "--rb-text": "#eef2f7",
            "--rb-subtle": "#9aa4b2",
            "--rb-accent": acc,
            "--rb-accent-soft": _rgba(acc, 0.34),
            "--rb-accent-text": "#ffffff",
            "--rb-border": "#3a4150",
            "--rb-tab-active-bg": "#2e3442",
            "--rb-tab-shadow": "0 1px 4px rgba(0, 0, 0, 0.45)",
            "--rb-newtab-bg": "#1c2028",
            "--rb-newtab-card": "#262b36",
            "--rb-newtab-glow": _rgba(acc, 0.20),
            "--rb-radius": "9px",
            "--rb-border-width": "1px",
        }
    acc = _safe_hex(accent, "#2b6ef2")
    return {
        "--rb-canvas": "#e8ecf2",
        "--rb-surface": "#f5f7fa",
        "--rb-surface-alt": "#e3e8f0",
        "--rb-urlbar": "#eef1f6",
        "--rb-text": "#1d232b",
        "--rb-subtle": "#5c6675",
        "--rb-accent": acc,
        "--rb-accent-soft": _rgba(acc, 0.30),
        "--rb-accent-text": "#ffffff",
        "--rb-border": "#cfd6e2",
        "--rb-tab-active-bg": "#ffffff",
        "--rb-tab-shadow": "0 1px 4px rgba(15, 23, 42, 0.14)",
        "--rb-newtab-bg": "#f2f4f8",
        "--rb-newtab-card": "#ffffff",
        "--rb-newtab-glow": _rgba(acc, 0.15),
        "--rb-radius": "9px",
        "--rb-border-width": "1px",
    }


def _chrome_meridian(
    dark: bool,
    accent: str | None,
    follow_system: bool,
    *,
    button_side: str = "right",
) -> str:
    side = "left" if str(button_side or "").strip().lower() == "left" else "right"
    vars_css = _emit_themed_vars(
        _meridian_tokens(False, accent),
        _meridian_tokens(True, accent),
        is_dark=dark,
        follow_system=follow_system,
    )
    if side == "left":
        controls_css = """/* Meridian / macOS traffic-light window controls (left side: red / yellow / green) */
.titlebar-buttonbox-container {
  order: -1 !important;
  margin-inline-start: 6px !important;
  margin-inline-end: 8px !important;
}

.titlebar-buttonbox {
  align-items: center !important;
  gap: 7px !important;
  padding-inline: 4px !important;
}

.titlebar-button {
  width: 13px !important;
  height: 13px !important;
  min-width: 13px !important;
  min-height: 13px !important;
  padding: 0 !important;
  margin: 0 !important;
  border-radius: 999px !important;
  border: 1px solid rgba(0, 0, 0, 0.16) !important;
  list-style-image: none !important;
}

.titlebar-button .toolbarbutton-icon {
  opacity: 0 !important;
  width: 9px !important;
  height: 9px !important;
}

.titlebar-buttonbox:hover .titlebar-button .toolbarbutton-icon {
  opacity: 0.78 !important;
}

:root:-moz-window-inactive .titlebar-close,
:root:-moz-window-inactive .titlebar-min,
:root:-moz-window-inactive .titlebar-max,
:root:-moz-window-inactive .titlebar-restore {
  background-color: #9e9ea4 !important;
}

.titlebar-close {
  order: 1 !important;
  background-color: #ff5f57 !important;
}

.titlebar-buttonbox:hover .titlebar-close .toolbarbutton-icon {
  list-style-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M3 3l6 6M9 3l-6 6' stroke='%234d0000' stroke-width='1.5' stroke-linecap='round'/%3E%3C/svg%3E") !important;
}

.titlebar-min {
  order: 2 !important;
  background-color: #febc2e !important;
}

.titlebar-buttonbox:hover .titlebar-min .toolbarbutton-icon {
  list-style-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M2.5 6h7' stroke='%23995700' stroke-width='1.5' stroke-linecap='round'/%3E%3C/svg%3E") !important;
}

.titlebar-max,
.titlebar-restore {
  order: 3 !important;
  background-color: #28c840 !important;
}

.titlebar-buttonbox:hover .titlebar-max .toolbarbutton-icon,
.titlebar-buttonbox:hover .titlebar-restore .toolbarbutton-icon {
  list-style-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M3 6h6M6 3v6' stroke='%23006500' stroke-width='1.5' stroke-linecap='round'/%3E%3C/svg%3E") !important;
}"""
    else:
        controls_css = """/* Meridian / macOS traffic-light window controls (right side: yellow / green / red) */
.titlebar-buttonbox-container {
  order: 100 !important;
  margin-inline-start: 8px !important;
  margin-inline-end: 6px !important;
}

.titlebar-buttonbox {
  align-items: center !important;
  gap: 7px !important;
  padding-inline: 4px !important;
}

.titlebar-button {
  width: 13px !important;
  height: 13px !important;
  min-width: 13px !important;
  min-height: 13px !important;
  padding: 0 !important;
  margin: 0 !important;
  border-radius: 999px !important;
  border: 1px solid rgba(0, 0, 0, 0.16) !important;
  list-style-image: none !important;
}

.titlebar-button .toolbarbutton-icon {
  opacity: 0 !important;
  width: 9px !important;
  height: 9px !important;
}

.titlebar-buttonbox:hover .titlebar-button .toolbarbutton-icon {
  opacity: 0.78 !important;
}

:root:-moz-window-inactive .titlebar-close,
:root:-moz-window-inactive .titlebar-min,
:root:-moz-window-inactive .titlebar-max,
:root:-moz-window-inactive .titlebar-restore {
  background-color: #9e9ea4 !important;
}

.titlebar-min {
  order: 1 !important;
  background-color: #febc2e !important;
}

.titlebar-buttonbox:hover .titlebar-min .toolbarbutton-icon {
  list-style-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M2.5 6h7' stroke='%23995700' stroke-width='1.5' stroke-linecap='round'/%3E%3C/svg%3E") !important;
}

.titlebar-max,
.titlebar-restore {
  order: 2 !important;
  background-color: #28c840 !important;
}

.titlebar-buttonbox:hover .titlebar-max .toolbarbutton-icon,
.titlebar-buttonbox:hover .titlebar-restore .toolbarbutton-icon {
  list-style-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M3 6h6M6 3v6' stroke='%23006500' stroke-width='1.5' stroke-linecap='round'/%3E%3C/svg%3E") !important;
}

.titlebar-close {
  order: 3 !important;
  background-color: #ff5f57 !important;
}

.titlebar-buttonbox:hover .titlebar-close .toolbarbutton-icon {
  list-style-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M3 3l6 6M9 3l-6 6' stroke='%234d0000' stroke-width='1.5' stroke-linecap='round'/%3E%3C/svg%3E") !important;
}"""
    body = vars_css + """/* Meridian / macOS unified top chrome */
:root {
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
}

#navigator-toolbox {
  background-color: var(--rb-canvas) !important;
  border-bottom: 1px solid var(--rb-border) !important;
  box-shadow: none !important;
}

#TabsToolbar {
  background-color: var(--rb-canvas) !important;
  padding-inline: 6px !important;
  padding-top: 3px !important;
}

#nav-bar,
#PersonalToolbar {
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border-top: none !important;
  box-shadow: none !important;
}

.tabbrowser-tab .tab-background {
  border-radius: 8px !important;
  margin-block: 4px !important;
  margin-inline: 2px !important;
  border: 1px solid transparent !important;
  background-color: transparent !important;
  box-shadow: none !important;
}

.tabbrowser-tab:hover:not([selected]) .tab-background {
  background-color: var(--rb-surface-alt) !important;
}

.tabbrowser-tab[selected] .tab-background {
  background-color: var(--rb-tab-active-bg) !important;
  border: 1px solid var(--rb-border) !important;
  box-shadow: var(--rb-tab-shadow) !important;
}

.tabbrowser-tab .tab-label {
  color: var(--rb-subtle) !important;
}

.tabbrowser-tab[selected] .tab-label {
  color: var(--rb-text) !important;
  font-weight: 600 !important;
}

#urlbar-background,
#searchbar {
  background-color: var(--rb-urlbar) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 10px !important;
  box-shadow: none !important;
}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {
  border-color: var(--rb-accent) !important;
  box-shadow: 0 0 0 3px var(--rb-accent-soft) !important;
}

.urlbarView-row[selected] {
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  border-radius: 6px !important;
}

toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {
  border-radius: 7px !important;
  color: var(--rb-text) !important;
}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {
  background-color: var(--rb-surface-alt) !important;
}

__RB_MERIDIAN_CONTROLS__

menupopup,
panelview,
#appMenu-popup panelmultiview {
  background-color: var(--rb-surface) !important;
  color: var(--rb-text) !important;
  border: 1px solid var(--rb-border) !important;
  border-radius: 10px !important;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.24) !important;
}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  border-radius: 6px !important;
}

#tabbrowser-tabpanels {
  background-color: var(--rb-canvas) !important;
}
"""
    return body.replace("__RB_MERIDIAN_CONTROLS__", controls_css)


def _phantom_tokens(dark: bool) -> dict[str, str]:
    if dark:
        return {
            "--rb-canvas": "#0a0a0c",
            "--rb-surface": "#141418",
            "--rb-surface-alt": "#1f1f26",
            "--rb-navbar": "#0e0e12",
            "--rb-urlbar": "#0a0a0c",
            "--rb-text": "#ffffff",
            "--rb-subtle": "#c8c8d0",
            "--rb-accent": "#d90416",
            "--rb-accent-bright": "#ff1f33",
            "--rb-accent-soft": "rgba(217, 4, 22, 0.35)",
            "--rb-accent-text": "#ffffff",
            "--rb-border": "#ffffff",
            "--rb-tab-inactive-border": "#3c3c44",
            "--rb-tab-hover-bg": "#24070a",
            "--rb-nav-sep": "#22222a",
            "--rb-stripe-a": "#0a0a0c",
            "--rb-stripe-b": "#141418",
            "--rb-shadow": "#000000",
            "--rb-newtab-slash": "linear-gradient(-22deg, #0a0a0c 58%, #d90416 58%, #d90416 61%, #141418 61%)",
            "--rb-radius": "0px",
            "--rb-border-width": "2px",
        }
    # Phantom Light — Persona 5 Calling-Card Paper
    return {
        "--rb-canvas": "#f4f4f6",
        "--rb-surface": "#ffffff",
        "--rb-surface-alt": "#e6e6ec",
        "--rb-navbar": "#f4f4f6",
        "--rb-urlbar": "#ffffff",
        "--rb-text": "#0a0a0c",
        "--rb-subtle": "#3c3c44",
        "--rb-accent": "#d90416",
        "--rb-accent-bright": "#ff1f33",
        "--rb-accent-soft": "rgba(217, 4, 22, 0.25)",
        "--rb-accent-text": "#ffffff",
        "--rb-border": "#0a0a0c",
        "--rb-tab-inactive-border": "#0a0a0c",
        "--rb-tab-hover-bg": "#ffe5e7",
        "--rb-nav-sep": "#0a0a0c",
        "--rb-stripe-a": "#f4f4f6",
        "--rb-stripe-b": "#e6e6ec",
        "--rb-shadow": "#0a0a0c",
        "--rb-newtab-slash": "linear-gradient(-22deg, #f4f4f6 58%, #d90416 58%, #d90416 61%, #ffffff 61%)",
        "--rb-radius": "0px",
        "--rb-border-width": "2px",
    }


def _chrome_phantom(dark: bool, follow_system: bool) -> str:
    vars_css = _emit_themed_vars(
        _phantom_tokens(False),
        _phantom_tokens(True),
        is_dark=dark,
        follow_system=follow_system,
    )
    return vars_css + """/* Phantom / Persona 5 Noir-Comic & Calling-Card Paper */
:root {
  --toolbar-bgcolor: var(--rb-surface) !important;
  --toolbar-color: var(--rb-text) !important;
  --lwt-accent-color: var(--rb-canvas) !important;
  --lwt-text-color: var(--rb-text) !important;
  --toolbar-field-background-color: var(--rb-urlbar) !important;
  --toolbar-field-color: var(--rb-text) !important;
  --toolbar-field-border-color: var(--rb-border) !important;
  --toolbar-field-focus-border-color: var(--rb-accent-bright) !important;
  --tab-border-radius: 0px !important;
  --toolbarbutton-border-radius: 0px !important;
  --arrowpanel-border-radius: 0px !important;
  --arrowpanel-background: var(--rb-canvas) !important;
  --arrowpanel-color: var(--rb-text) !important;
  --arrowpanel-border-color: var(--rb-border) !important;
}

#navigator-toolbox {
  background:
    repeating-linear-gradient(
      -55deg,
      var(--rb-stripe-a) 0px,
      var(--rb-stripe-a) 18px,
      var(--rb-stripe-b) 18px,
      var(--rb-stripe-b) 36px
    ) !important;
  border-bottom: 3px solid var(--rb-accent) !important;
  box-shadow: none !important;
}

#TabsToolbar {
  background: transparent !important;
  padding: 4px 8px 0 8px !important;
}

.tabbrowser-tab .tab-background {
  transform: skewX(-11deg) !important;
  border-radius: 0px !important;
  margin-block: 3px 2px !important;
  margin-inline: 3px !important;
  background-color: var(--rb-surface) !important;
  border: 2px solid var(--rb-tab-inactive-border) !important;
  box-shadow: 2px 2px 0 var(--rb-shadow) !important;
}

.tabbrowser-tab:hover:not([selected]) .tab-background {
  border-color: var(--rb-accent-bright) !important;
  background-color: var(--rb-tab-hover-bg) !important;
}

.tabbrowser-tab[selected] .tab-background {
  background-color: var(--rb-accent) !important;
  border: 2px solid var(--rb-border) !important;
  box-shadow: 3px 3px 0 var(--rb-shadow) !important;
}

.tabbrowser-tab .tab-label {
  color: var(--rb-text) !important;
  font-weight: 700 !important;
  letter-spacing: 0.02em !important;
}

.tabbrowser-tab[selected] .tab-label {
  color: var(--rb-accent-text) !important;
}

.tabbrowser-tab[selected] .tab-close-button {
  color: var(--rb-accent-text) !important;
  fill: var(--rb-accent-text) !important;
}

#nav-bar,
#PersonalToolbar {
  background-color: var(--rb-navbar) !important;
  color: var(--rb-text) !important;
  border-top: 2px solid var(--rb-nav-sep) !important;
  box-shadow: none !important;
}

#urlbar-background,
#searchbar {
  background-color: var(--rb-urlbar) !important;
  color: var(--rb-text) !important;
  border: 2px solid var(--rb-border) !important;
  border-radius: 0px !important;
  box-shadow: 2px 2px 0 var(--rb-shadow) !important;
}

#urlbar[focused="true"] > #urlbar-background,
#urlbar[open] > #urlbar-background {
  border-color: var(--rb-border) !important;
  box-shadow: 3px 3px 0 var(--rb-accent) !important;
}

.urlbarView-row[selected] {
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  font-weight: 700 !important;
  border-radius: 0px !important;
}

toolbar .toolbarbutton-1 > .toolbarbutton-icon,
toolbar .toolbarbutton-1 > .toolbarbutton-badge-stack {
  border-radius: 0px !important;
  border: 1px solid transparent !important;
  color: var(--rb-text) !important;
}

toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-icon,
toolbar .toolbarbutton-1:hover:not([disabled]) > .toolbarbutton-badge-stack {
  background-color: var(--rb-accent) !important;
  border-color: var(--rb-border) !important;
  color: var(--rb-accent-text) !important;
}

.titlebar-button {
  width: 36px !important;
  margin: 2px !important;
  border-radius: 0px !important;
  border: 1px solid var(--rb-border) !important;
  background-color: var(--rb-canvas) !important;
  color: var(--rb-text) !important;
}

.titlebar-button:hover {
  background-color: var(--rb-surface-alt) !important;
}

.titlebar-close:hover {
  background-color: var(--rb-accent) !important;
  border-color: var(--rb-border) !important;
  color: var(--rb-accent-text) !important;
}

menupopup,
panelview,
#appMenu-popup panelmultiview {
  background-color: var(--rb-canvas) !important;
  color: var(--rb-text) !important;
  border: 2px solid var(--rb-border) !important;
  border-left: 4px solid var(--rb-accent) !important;
  border-radius: 0px !important;
  box-shadow: 5px 5px 0 var(--rb-shadow) !important;
}

menu[_moz-menuactive="true"],
menuitem[_moz-menuactive="true"] {
  background-color: var(--rb-accent) !important;
  color: var(--rb-accent-text) !important;
  font-weight: 700 !important;
  border-radius: 0px !important;
}

#tabbrowser-tabpanels {
  background-color: var(--rb-canvas) !important;
}
"""


def render_user_chrome(
    look: str,
    *,
    dark: bool = True,
    accent: str | None = None,
    custom_palette: Mapping[str, Any] | None = None,
    follow_system: bool = True,
    button_side: str | None = None,
) -> str:
    """Render ``userChrome.css`` for the given RiceBowl look (Light & Dark aware)."""
    norm = _normalize_look(look)
    if norm == "win10":
        body = _chrome_win10(dark=dark, accent=accent or "#0078d7", follow_system=follow_system)
    elif norm == "luna":
        body = _chrome_luna(dark=dark, follow_system=follow_system)
    elif norm == "phantom":
        body = _chrome_phantom(dark=dark, follow_system=follow_system)
    else:
        body = _chrome_meridian(
            dark=dark,
            accent=accent,
            follow_system=follow_system,
            button_side=button_side or "right",
        )
    return _header(norm, dark=dark, kind="chrome") + body.lstrip() + _custom_palette_override(custom_palette)


def render_user_content(
    look: str,
    *,
    dark: bool = True,
    accent: str | None = None,
    custom_palette: Mapping[str, Any] | None = None,
    follow_system: bool = True,
) -> str:
    """Render ``userContent.css`` for ``about:newtab`` / ``about:home`` / ``about:privatebrowsing``."""
    norm = _normalize_look(look)
    if norm == "win10":
        acc = _safe_hex(accent, "#0078d7")
        vars_css = _emit_themed_vars(
            _win10_tokens(False, acc), _win10_tokens(True, acc), is_dark=dark, follow_system=follow_system
        )
        rules = """@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {
  body {
    background: linear-gradient(180deg, var(--rb-newtab-glow) 0%, var(--rb-newtab-bg) 180px) !important;
    color: var(--rb-text) !important;
  }
  .search-wrapper input,
  .search-handoff-button {
    border-radius: 0px !important;
    background-color: var(--rb-surface) !important;
    color: var(--rb-text) !important;
    border: 1px solid var(--rb-border) !important;
  }
  .search-wrapper input:focus,
  .search-handoff-button:focus {
    border-color: var(--rb-accent) !important;
    box-shadow: inset 0 0 0 1px var(--rb-accent) !important;
  }
  .top-site-outer .tile {
    border-radius: 0px !important;
    background-color: var(--rb-surface) !important;
    border: 1px solid var(--rb-border) !important;
  }
}
"""
    elif norm == "luna":
        vars_css = _emit_themed_vars(
            _luna_tokens(False), _luna_tokens(True), is_dark=dark, follow_system=follow_system
        )
        rules = """@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {
  body {
    background: var(--rb-newtab-grad) !important;
    color: var(--rb-text) !important;
  }
  .search-wrapper input,
  .search-handoff-button {
    border-radius: 0px !important;
    background-color: var(--rb-urlbar) !important;
    color: var(--rb-text) !important;
    border: 1px solid var(--rb-border) !important;
    box-shadow: inset 1px 1px 2px rgba(0, 0, 0, 0.14) !important;
  }
  .top-site-outer .tile {
    border-radius: 4px !important;
    background: var(--rb-card-grad) !important;
    border: 1px solid var(--rb-border) !important;
  }
}
"""
    elif norm == "phantom":
        vars_css = _emit_themed_vars(
            _phantom_tokens(False), _phantom_tokens(True), is_dark=dark, follow_system=follow_system
        )
        rules = """@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {
  body {
    background: var(--rb-newtab-slash) !important;
    color: var(--rb-text) !important;
  }
  .search-wrapper input,
  .search-handoff-button {
    border-radius: 0px !important;
    background-color: var(--rb-urlbar) !important;
    color: var(--rb-text) !important;
    border: 2px solid var(--rb-border) !important;
    box-shadow: 4px 4px 0 var(--rb-accent) !important;
  }
  .top-site-outer .tile {
    border-radius: 0px !important;
    background-color: var(--rb-surface) !important;
    border: 2px solid var(--rb-border) !important;
    box-shadow: 3px 3px 0 var(--rb-shadow) !important;
  }
  .top-site-outer:hover .tile {
    border-color: var(--rb-accent-bright) !important;
    box-shadow: 4px 4px 0 var(--rb-accent) !important;
  }
}
"""
    else:
        vars_css = _emit_themed_vars(
            _meridian_tokens(False, accent), _meridian_tokens(True, accent), is_dark=dark, follow_system=follow_system
        )
        rules = """@-moz-document url("about:newtab"), url("about:home"), url("about:privatebrowsing") {
  body {
    background: radial-gradient(circle at 50% 18%, var(--rb-newtab-glow) 0%, var(--rb-newtab-bg) 62%) !important;
    color: var(--rb-text) !important;
  }
  .search-wrapper input,
  .search-handoff-button {
    border-radius: 12px !important;
    background-color: var(--rb-newtab-card) !important;
    color: var(--rb-text) !important;
    border: 1px solid var(--rb-border) !important;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12) !important;
  }
  .top-site-outer .tile {
    border-radius: 14px !important;
    background-color: var(--rb-newtab-card) !important;
    border: 1px solid var(--rb-border) !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.10) !important;
  }
}
"""
    return _header(norm, dark=dark, kind="content") + vars_css + rules + _custom_palette_override(custom_palette)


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
    """Resolve live ``(look, dark, accent, custom_palette)`` from the active recipe & settings."""
    from . import active_theme, recipes as recipes_mod

    data: dict[str, Any] | None = None
    if recipe is not None:
        loaded = recipes_mod.load(recipe) if isinstance(recipe, str) else recipe
        data = active_theme.build_dict(loaded, env)
    else:
        try:
            recipe_id = recipes_mod.current_selection()[0]
            data = active_theme.build_dict(recipes_mod.load(recipe_id), env)
        except Exception:  # noqa: BLE001 - fall back to saved active-theme.toml
            data = active_theme.load_from(active_theme.active_theme_path(env))

    if data is None:
        return _normalize_look(look or "meridian"), True, None, None

    base = data.get("base_theme", "macos")
    dark = data.get("color_mode", "dark") == "dark"
    palette = data.get("palette") if isinstance(data.get("palette"), dict) else None
    accent = palette.get("accent") if palette else None
    custom_palette = palette if data.get("use_custom_palette") else None
    resolved_look = _normalize_look(look if look is not None else str(base))
    return resolved_look, dark, accent, custom_palette


def _tokens_for(
    look: str,
    *,
    dark: bool,
    accent: str | None = None,
) -> dict[str, str]:
    norm = _normalize_look(look)
    if norm == "win10":
        return _win10_tokens(dark, accent or "#0078d7")
    if norm == "luna":
        return _luna_tokens(dark)
    if norm == "phantom":
        return _phantom_tokens(dark)
    return _meridian_tokens(dark, accent)


def render_chromium_manifest(
    look: str,
    *,
    dark: bool = True,
    accent: str | None = None,
    custom_palette: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a Manifest V3 unpacked Chromium/Brave theme dict matching this rice."""
    norm = _normalize_look(look)
    tokens = _tokens_for(norm, dark=dark, accent=accent)
    canvas = (custom_palette or {}).get("canvas") or tokens["--rb-canvas"]
    surface = (custom_palette or {}).get("surface") or tokens["--rb-surface"]
    text = (custom_palette or {}).get("text") or tokens["--rb-text"]
    subtle = (custom_palette or {}).get("subtle") or tokens["--rb-subtle"]
    urlbar = tokens.get("--rb-urlbar") or surface
    acc = (custom_palette or {}).get("accent") or tokens["--rb-accent"]
    mode_label = "Dark" if dark else "Light"

    def _rgb(color: Any, fallback: str) -> list[int]:
        r, g, b = _hex_to_rgb(_safe_hex(color if isinstance(color, str) else None, fallback))
        return [r, g, b]

    frame_color = [0, 84, 227] if norm == "luna" else _rgb(canvas, "#1e1e1e")
    frame_inactive_color = [122, 150, 223] if norm == "luna" else _rgb(canvas, "#1e1e1e")
    return {
        "manifest_version": 3,
        "name": f"RiceBowl {norm.title()} ({mode_label})",
        "version": "1.0",
        "description": "Generated by RiceBowl from the active rice recipe.",
        "theme": {
            "colors": {
                "frame": frame_color,
                "frame_inactive": frame_inactive_color,
                "toolbar": _rgb(surface, "#2a2a2c"),
                "tab_text": _rgb(text, "#ffffff"),
                "tab_background_text": _rgb(subtle, "#a0a0a0"),
                "bookmark_text": _rgb(text, "#ffffff"),
                "ntp_background": _rgb(canvas, "#1e1e1e"),
                "ntp_text": _rgb(text, "#ffffff"),
                "omnibox_background": _rgb(urlbar, "#191919"),
                "omnibox_text": _rgb(text, "#ffffff"),
                "button_background": _rgb(acc, "#0078d7"),
                "toolbar_button_icon": _rgb(text, "#ffffff"),
            },
            "tints": {
                "buttons": [-1, -1, 0.9 if dark else 0.15],
            },
        },
    }


def chromium_theme_dir(env: Mapping[str, str] | None = None) -> Path:
    return _config_home(env) / "ricebowl" / "browser" / "chromium-theme"


def export_chromium_theme(
    look: str | None = None,
    *,
    recipe: Any = None,
    dark: bool | None = None,
    accent: str | None = None,
    custom_palette: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Atomically write an unpacked Chromium/Brave Manifest V3 theme directory."""
    if look is None or dark is None:
        r_look, r_dark, r_accent, r_custom = resolve_look_and_mode(recipe=recipe, look=look, env=env)
        look = r_look if look is None else look
        dark = r_dark if dark is None else dark
        accent = r_accent if accent is None else accent
        custom_palette = r_custom if custom_palette is None else custom_palette
    manifest = render_chromium_manifest(
        look, dark=bool(dark), accent=accent, custom_palette=custom_palette
    )
    out_dir = chromium_theme_dir(env)
    for parent in (out_dir.parent.parent, out_dir.parent, out_dir):
        if not parent.exists() and not parent.is_symlink():
            parent.mkdir(mode=0o700)
            os.chmod(parent, 0o700)
    manifest_path = out_dir / "manifest.json"
    _atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n", mode=0o644)
    return out_dir


def apply(
    look: str | None = None,
    *,
    recipe: Any = None,
    env: Mapping[str, str] | None = None,
    enable: bool = True,
    follow_system: bool = True,
) -> dict[str, Any]:
    """Apply the matching browser rice to all discovered Gecko profiles."""
    if enable:
        set_enabled(True, env)
    profiles = discover_profiles(env)
    resolved_look, dark, accent, custom_palette = resolve_look_and_mode(recipe=recipe, look=look, env=env)
    from . import meridian_appearance
    button_side = meridian_appearance.window_buttons_side(env)
    chrome_css = render_user_chrome(
        resolved_look,
        dark=dark,
        accent=accent,
        custom_palette=custom_palette,
        follow_system=follow_system,
        button_side=button_side,
    )
    content_css = render_user_content(
        resolved_look, dark=dark, accent=accent, custom_palette=custom_palette, follow_system=follow_system
    )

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

    chromium_dir = export_chromium_theme(
        resolved_look,
        dark=dark,
        accent=accent,
        custom_palette=custom_palette,
        env=env,
    )
    result = {
        "ok": True,
        "look": resolved_look,
        "dark": dark,
        "accent": accent,
        "enabled": enabled(env),
        "updated_profiles": updated,
        "skipped_profiles": skipped,
        "chromium_theme_dir": str(chromium_dir),
        "restart_required": bool(updated),
    }
    if resolved_look == "meridian":
        result["window_buttons"] = button_side
    return result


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
