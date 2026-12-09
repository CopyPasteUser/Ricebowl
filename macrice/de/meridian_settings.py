"""Meridian System Settings view data, search, live preference I/O and styling (M8-3).

Reuses RiceBowl's existing service backends (settings_backend, notifications,
energy_policy, preferences, touch_settings, wayland_displays, audio_devices,
recipes) without duplicating any backend or faking hardware state.
"""

from __future__ import annotations

import json
import os
import platform
import socket
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import ui_catalog

MERIDIAN_SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("wifi", "Wi-Fi", "Wireless radio and nearby networks"),
    ("bluetooth", "Bluetooth", "Adapter power and paired devices"),
    ("network", "Network", "Wired and wireless connectivity"),
    ("notifications", "Notifications", "Notification banners and Do Not Disturb"),
    ("sound", "Sound", "Output volume, mute, and audio devices"),
    ("focus", "Focus", "Do Not Disturb and notification silencing"),
    ("displays", "Display", "Monitors, scaling, and arrangement"),
    ("wallpaper", "Wallpaper", "Light/Dark appearance and desktop wallpaper"),
    ("battery", "Battery", "Power mode, lid behavior, and display sleep"),
    ("lockscreen", "Lock Screen", "Screen lock timeout and lock security"),
    ("keyboard", "Keyboard", "Key repeat, layouts, and Meridian shortcuts"),
    ("trackpad", "Trackpad", "Pointer speed, tap-to-click, and natural scrolling"),
    ("timezone", "Date & Time", "Clock, timezone, and automatic time sync"),
    ("dock", "Dock & Menu Bar", "Dock size, edge, magnification, auto-hide, and Hot Corners"),
    ("about", "General · About", "Hardware, operating system, and RiceBowl version"),
)

PAGE_ALIASES: dict[str, str] = {
    "home": "wifi",
    "audio": "sound",
    "power": "battery",
    "input": "trackpad",
    "appearance": "wallpaper",
    "taskbar": "dock",
    "keybinds": "keyboard",
    "region": "keyboard",
    "accessibility": "displays",
    "users": "about",
    "updates": "about",
    "printers": "network",
    "defaults": "about",
    "help": "about",
}

_SEARCH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "wifi": ("wlan", "wireless", "ssid", "internet"),
    "bluetooth": ("headset", "audio", "wireless", "pair"),
    "network": ("ethernet", "vpn", "ip", "connection"),
    "notifications": ("alerts", "banners", "mako", "inbox"),
    "sound": ("audio", "volume", "speakers", "microphone", "mute"),
    "focus": ("dnd", "do not disturb", "quiet", "silence", "nicht stören"),
    "displays": ("monitor", "resolution", "scale", "hidpi", "screen"),
    "wallpaper": ("background", "dark mode", "light mode", "appearance", "theme", "rice"),
    "battery": ("power", "suspend", "sleep", "energy", "akku"),
    "lockscreen": ("lock", "password", "swaylock", "timeout", "sperrbildschirm"),
    "keyboard": ("shortcuts", "layout", "repeat", "typing", "tastatur"),
    "trackpad": ("touchpad", "mouse", "pointer", "scroll", "tap"),
    "timezone": ("clock", "time", "date", "ntp", "uhrzeit"),
    "dock": ("menubar", "menu bar", "magnification", "autohide", "hot corners", "leiste"),
    "about": ("general", "system", "hardware", "cpu", "ram", "memory", "kernel", "os", "über"),
}

DOCK_POSITIONS = ("bottom", "left", "right")
HOT_CORNER_ACTIONS = ("none", "mission-control", "launchpad", "show-desktop", "lock-screen")

MERIDIAN_LIGHT_CSS = """
window.ricespice-meridian { background: #f5f5f7; color: #1d1d1f; font-family: "Inter", sans-serif; }
window.ricespice-meridian .ricespice-nav { background: #ebebef; border-right: 1px solid #d4d4dc; padding: 12px 10px; }
window.ricespice-meridian .ricespice-nav togglebutton {
  background: transparent; color: #1d1d1f; border: none; border-radius: 7px;
  padding: 7px 10px; margin: 1px 0; font-weight: 500;
}
window.ricespice-meridian .ricespice-nav togglebutton:hover { background: rgba(0,0,0,0.06); }
window.ricespice-meridian .ricespice-nav togglebutton:checked { background: #2b6ef2; color: #ffffff; }
window.ricespice-meridian .meridian-search {
  background: #ffffff; color: #1d1d1f; border: 1px solid #cfd3dc; border-radius: 8px;
  padding: 5px 8px; margin-bottom: 10px;
}
window.ricespice-meridian .ricespice-content { background: #f5f5f7; padding: 20px 26px; }
window.ricespice-meridian .ricespice-title { color: #1d1d1f; font-size: 19px; font-weight: 700; }
window.ricespice-meridian .ricespice-desc { color: #5b6270; font-size: 12.5px; }
window.ricespice-meridian .ricespice-section { color: #1d1d1f; font-size: 13.5px; font-weight: 600; margin-top: 8px; }
window.ricespice-meridian .ricespice-note { color: #4f5664; font-size: 12.5px; }
window.ricespice-meridian .ricespice-card {
  background: #ffffff; border: 1px solid #dcdce2; border-radius: 10px; padding: 12px 14px;
}
window.ricespice-meridian button {
  background: #ffffff; color: #1d1d1f; border: 1px solid #c9cdd6; border-radius: 7px; padding: 6px 12px;
}
window.ricespice-meridian button.suggested-action {
  background: #2b6ef2; color: #ffffff; border-color: #1f5ad1;
}
window.ricespice-meridian .ricespice-state {
  background: #ebebef; color: #1d1d1f; border-top: 1px solid #d4d4dc; padding: 8px 16px;
}
"""

MERIDIAN_DARK_CSS = """
window.ricespice-meridian { background: #1e2128; color: #eef1f6; font-family: "Inter", sans-serif; }
window.ricespice-meridian .ricespice-nav { background: #262a33; border-right: 1px solid #383e4b; padding: 12px 10px; }
window.ricespice-meridian .ricespice-nav togglebutton {
  background: transparent; color: #e5e9f0; border: none; border-radius: 7px;
  padding: 7px 10px; margin: 1px 0; font-weight: 500;
}
window.ricespice-meridian .ricespice-nav togglebutton:hover { background: rgba(255,255,255,0.08); }
window.ricespice-meridian .ricespice-nav togglebutton:checked { background: #2b6ef2; color: #ffffff; }
window.ricespice-meridian .meridian-search {
  background: #1b1e24; color: #eef1f6; border: 1px solid #404756; border-radius: 8px;
  padding: 5px 8px; margin-bottom: 10px;
}
window.ricespice-meridian .ricespice-content { background: #1e2128; padding: 20px 26px; }
window.ricespice-meridian .ricespice-title { color: #f5f7fa; font-size: 19px; font-weight: 700; }
window.ricespice-meridian .ricespice-desc { color: #a7b0c0; font-size: 12.5px; }
window.ricespice-meridian .ricespice-section { color: #eef1f6; font-size: 13.5px; font-weight: 600; margin-top: 8px; }
window.ricespice-meridian .ricespice-note { color: #b4bccb; font-size: 12.5px; }
window.ricespice-meridian .ricespice-card {
  background: #272c36; border: 1px solid #39404e; border-radius: 10px; padding: 12px 14px;
}
window.ricespice-meridian button {
  background: #2f3542; color: #eef1f6; border: 1px solid #475062; border-radius: 7px; padding: 6px 12px;
}
window.ricespice-meridian button.suggested-action {
  background: #2b6ef2; color: #ffffff; border-color: #3d7cf5;
}
window.ricespice-meridian .ricespice-state {
  background: #262a33; color: #eef1f6; border-top: 1px solid #383e4b; padding: 8px 16px;
}
"""


def resolve_page(page: str) -> str:
    """Map any Meridian, Luna, or generic settings page key to a Meridian section key."""
    valid = {item[0] for item in MERIDIAN_SECTIONS}
    if page in valid:
        return page
    return PAGE_ALIASES.get(page, page)


def meridian_search_matches(query: str, *, lang: str | None = None) -> list[str]:
    """Return matching Meridian sidebar section keys for *query* (English and German)."""
    needle = " ".join(query.strip().lower().split())
    if not needle:
        return [key for key, _, _ in MERIDIAN_SECTIONS]
    active_lang = lang if lang is not None else ui_catalog.language()
    out: list[str] = []
    for key, title, desc in MERIDIAN_SECTIONS:
        haystack = " ".join((
            key,
            title.lower(),
            desc.lower(),
            ui_catalog.translate(title, active_lang).lower(),
            ui_catalog.translate(desc, active_lang).lower(),
            " ".join(_SEARCH_KEYWORDS.get(key, ())),
        ))
        if all(part in haystack for part in needle.split()):
            out.append(key)
    return out


def _config_dir(env: Mapping[str, str] | None = None, *, create: bool = False) -> Path | None:
    source = os.environ if env is None else env
    raw = source.get("XDG_CONFIG_HOME")
    if raw:
        root = Path(raw)
    else:
        home = source.get("HOME")
        if not home:
            return None
        root = Path(home) / ".config"
    if not root.is_absolute():
        return None
    target = root / "ricebowl"
    if create:
        target.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        info = os.lstat(target)
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        return None
    return target


def _read_private_json(path: Path, max_bytes: int = 4096) -> dict[str, Any] | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            meta = os.fstat(stream.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid()
                    or meta.st_mode & 0o077 or meta.st_size > max_bytes):
                return None
            data = json.loads(stream.read(max_bytes + 1).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_private_json(path: Path, payload: Mapping[str, Any]) -> None:
    raw = (json.dumps(payload, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.lexists(tmp_name):
            os.unlink(tmp_name)


def load_dock_prefs(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Read Meridian Dock preferences (meridian-dock-prefs.json) with safe defaults."""
    defaults = {
        "version": 1,
        "position": "bottom",
        "icon_size": 48,
        "magnification": True,
        "magnification_max": 1.6,
        "auto_hide": False,
    }
    cfg = _config_dir(env)
    if cfg is None:
        return defaults
    data = _read_private_json(cfg / "meridian-dock-prefs.json")
    if not data or data.get("version") != 1:
        return defaults
    pos = data.get("position")
    if pos in DOCK_POSITIONS:
        defaults["position"] = pos
    size = data.get("icon_size")
    if isinstance(size, int) and not isinstance(size, bool):
        defaults["icon_size"] = max(32, min(96, size))
    if isinstance(data.get("magnification"), bool):
        defaults["magnification"] = data["magnification"]
    mag_max = data.get("magnification_max")
    if isinstance(mag_max, (int, float)) and not isinstance(mag_max, bool):
        defaults["magnification_max"] = round(max(1.0, min(2.0, float(mag_max))), 2)
    if isinstance(data.get("auto_hide"), bool):
        defaults["auto_hide"] = data["auto_hide"]
    return defaults


def save_dock_prefs(prefs: Mapping[str, Any], env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Validate and atomically write meridian-dock-prefs.json (live-reloaded by RicePlate)."""
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    pos = str(prefs.get("position", "bottom"))
    if pos not in DOCK_POSITIONS:
        raise ValueError("Unsupported Dock position")
    icon_size = max(32, min(96, int(prefs.get("icon_size", 48))))
    cleaned = {
        "version": 1,
        "position": pos,
        "icon_size": icon_size,
        "magnification": bool(prefs.get("magnification", True)),
        "magnification_max": round(max(1.0, min(2.0, float(prefs.get("magnification_max", 1.6)))), 2),
        "auto_hide": bool(prefs.get("auto_hide", False)),
    }
    _write_private_json(cfg / "meridian-dock-prefs.json", cleaned)
    return cleaned


def load_hot_corners(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Read Meridian Hot Corners (meridian-hot-corners.json), defaulting all corners to none."""
    defaults = {
        "version": 1,
        "top_left": "none",
        "top_right": "none",
        "bottom_left": "none",
        "bottom_right": "none",
    }
    cfg = _config_dir(env)
    if cfg is None:
        return defaults
    data = _read_private_json(cfg / "meridian-hot-corners.json")
    if not data or data.get("version") != 1:
        return defaults
    for key in ("top_left", "top_right", "bottom_left", "bottom_right"):
        val = data.get(key)
        if val in HOT_CORNER_ACTIONS:
            defaults[key] = val
    return defaults


def save_hot_corners(corners: Mapping[str, Any], env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Validate and atomically save meridian-hot-corners.json."""
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    cleaned: dict[str, Any] = {"version": 1}
    for key in ("top_left", "top_right", "bottom_left", "bottom_right"):
        val = str(corners.get(key, "none"))
        if val not in HOT_CORNER_ACTIONS:
            raise ValueError(f"Unsupported hot-corner action: {val}")
        cleaned[key] = val
    _write_private_json(cfg / "meridian-hot-corners.json", cleaned)
    return cleaned


def load_appearance_mode(env: Mapping[str, str] | None = None) -> str:
    """Return 'system', 'light', or 'dark' from meridian-appearance.json."""
    cfg = _config_dir(env)
    if cfg is None:
        return "system"
    data = _read_private_json(cfg / "meridian-appearance.json")
    if data and data.get("version") == 1 and data.get("mode") in ("system", "light", "dark"):
        return str(data["mode"])
    return "system"


def save_appearance_mode(mode: str, env: Mapping[str, str] | None = None) -> str:
    """Atomically save Meridian light/dark/system preference (live-reloaded by RicePlate)."""
    if mode not in ("system", "light", "dark"):
        raise ValueError("Appearance mode must be system, light, or dark")
    cfg = _config_dir(env, create=True)
    if cfg is None:
        raise OSError("Owner-private RiceBowl config directory is unavailable")
    _write_private_json(cfg / "meridian-appearance.json", {"version": 1, "mode": mode})
    return mode


def about_info(env: Mapping[str, str] | None = None) -> list[tuple[str, str]]:
    """Read real read-only hardware/OS/session facts for General -> About (no faked fields)."""
    source = os.environ if env is None else env
    os_name = "Linux"
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("PRETTY_NAME="):
                os_name = line.split("=", 1)[1].strip().strip('"')
                break
    except OSError:
        pass
    cpu = "Unavailable"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            low = line.lower()
            if low.startswith("model name") or low.startswith("hardware"):
                parts = line.split(":", 1)
                if len(parts) == 2 and parts[1].strip():
                    cpu = parts[1].strip()
                    break
    except OSError:
        pass
    mem = "Unavailable"
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("memtotal:"):
                kb = int(line.split()[1])
                mem = f"{kb / (1024 * 1024):.1f} GiB"
                break
    except (OSError, ValueError, IndexError):
        pass
    running = source.get("RICEBOWL_DE_RECIPE") or "Not in RiceBowl Wayland session"
    if running.startswith("/"):
        running = Path(running).stem
    return [
        ("Computer Name", socket.gethostname()),
        ("Operating System", os_name),
        ("Kernel", platform.release()),
        ("Processor", cpu),
        ("Memory", mem),
        ("Desktop Session", source.get("XDG_SESSION_TYPE", "unknown")),
        ("Active Rice", running),
    ]


DEFAULT_SHORTCUTS: dict[str, str] = {
    "spotlight": "W-space",
    "control_center": "Control_R",
    "launchpad": "F4",
    "mission_control": "C-Up",
    "notif_center": "",
    "lock_screen": "W-C-q",
}
_SHORTCUT_KEY_ALLOWED = set(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_+"
)


def _valid_shortcut(value: object) -> bool:
    if not isinstance(value, str) or len(value) > 40:
        return False
    return all(ch in _SHORTCUT_KEY_ALLOWED for ch in value)


def load_shortcuts(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Read owner-private Meridian shortcuts override (`meridian-shortcuts.json`)."""
    result = dict(DEFAULT_SHORTCUTS)
    cfg = _config_dir(env)
    if cfg is None:
        return result
    data = _read_private_json(cfg / "meridian-shortcuts.json")
    if data is None:
        return result
    for key in DEFAULT_SHORTCUTS:
        val = data.get(key)
        if _valid_shortcut(val):
            result[key] = str(val)
    return result


def save_shortcuts(shortcuts: Mapping[str, str], env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Save owner-private Meridian shortcuts and reconfigure the active labwc session if running."""
    cfg = _config_dir(env)
    if cfg is None:
        raise RuntimeError("Owner-private RiceBowl config directory is unavailable")
    merged = load_shortcuts(env)
    for key in DEFAULT_SHORTCUTS:
        if key in shortcuts:
            val = str(shortcuts[key]).strip()
            if not _valid_shortcut(val):
                raise ValueError(f"Invalid shortcut key: {val}")
            merged[key] = val
    _write_private_json(cfg / "meridian-shortcuts.json", {"version": 1, **merged})
    apply_shortcuts_live(env)
    return merged


def apply_shortcuts_live(env: Mapping[str, str] | None = None) -> bool:
    """Update the running Meridian session's private rc.xml and call `labwc --reconfigure`."""
    import shutil
    import subprocess
    import xml.etree.ElementTree as ET
    from . import window_chrome

    source = os.environ if env is None else env
    raw_dir = source.get("RICEBOWL_DE_SESSION_CONFIG", "")
    if not raw_dir:
        return False
    cfg_dir = Path(raw_dir)
    rc_path = cfg_dir / "rc.xml"
    if not cfg_dir.is_absolute() or not cfg_dir.name.startswith("ricebowl-labwc-") or not rc_path.is_file():
        return False
    try:
        root = ET.fromstring(rc_path.read_text(encoding="utf-8"))
        keyboard = root.find("keyboard")
        if keyboard is None:
            keyboard = ET.SubElement(root, "keyboard")
        window_chrome._apply_meridian_keybinds(keyboard, env=source)
        text = ET.tostring(root, encoding="unicode")
        tmp = rc_path.with_name(".rc.xml.tmp")
        tmp.unlink(missing_ok=True)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, rc_path)
        labwc = shutil.which("labwc")
        if labwc:
            subprocess.run([labwc, "--reconfigure"], check=False, timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, ET.ParseError, subprocess.SubprocessError):
        return False
