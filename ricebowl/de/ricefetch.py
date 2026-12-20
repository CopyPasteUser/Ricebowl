"""Lightweight, zero-dependency system-info greeter with original per-rice ANSI art.

No Microsoft or Apple trademarks, logos, or bundled assets are used. Every field
comes from a real local source and is omitted when unavailable (never faked).
"""
from __future__ import annotations

import getpass
import os
import re
import socket
from collections.abc import Mapping
from pathlib import Path

_RESET = "\x1b[0m"
_BOLD = "\x1b[1m"
_DIM = "\x1b[2m"

_RICE_NAMES = {
    "win10": "RiceBowl · Cobalt",
    "cobalt": "RiceBowl · Cobalt",
    "luna": "RiceBowl · Luna",
    "meridian": "RiceBowl · Meridian",
    "phantom": "RiceBowl · Phantom",
}

_LABELS = {
    "en": {
        "os": "OS",
        "rice": "Rice",
        "kernel": "Kernel",
        "wm": "WM",
        "shell": "Shell",
        "terminal": "Terminal",
        "cpu": "CPU",
        "memory": "Memory",
        "uptime": "Uptime",
    },
    "de": {
        "os": "OS",
        "rice": "Rice",
        "kernel": "Kernel",
        "wm": "WM",
        "shell": "Shell",
        "terminal": "Terminal",
        "cpu": "CPU",
        "memory": "Speicher",
        "uptime": "Laufzeit",
    },
}

# Original geometric / landscape ANSI emblems (width ~22 chars).
_LOGOS: dict[str, tuple[str, list[str]]] = {
    "win10": (
        "\x1b[38;2;0;120;215m",
        [
            "  \x1b[38;2;0;120;215m▄██████▄  \x1b[38;2;76;194;255m▄██████▄\x1b[0m  ",
            "  \x1b[38;2;0;120;215m████████  \x1b[38;2;76;194;255m████████\x1b[0m  ",
            "  \x1b[38;2;0;120;215m████████  \x1b[38;2;76;194;255m████████\x1b[0m  ",
            "  \x1b[38;2;0;120;215m▀██████▀  \x1b[38;2;76;194;255m▀██████▀\x1b[0m  ",
            "                    ",
            "  \x1b[38;2;0;99;177m▄██████▄  \x1b[38;2;40;155;230m▄██████▄\x1b[0m  ",
            "  \x1b[38;2;0;99;177m████████  \x1b[38;2;40;155;230m████████\x1b[0m  ",
            "  \x1b[38;2;0;99;177m████████  \x1b[38;2;40;155;230m████████\x1b[0m  ",
            "  \x1b[38;2;0;99;177m▀██████▀  \x1b[38;2;40;155;230m▀██████▀\x1b[0m  ",
        ],
    ),
    "luna": (
        "\x1b[94m",
        [
            "  \x1b[38;5;39m▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄\x1b[0m  ",
            "  \x1b[38;5;39m█████\x1b[38;5;226m ▄▄▄ \x1b[38;5;39m████████\x1b[0m  ",
            "  \x1b[38;5;39m████ \x1b[38;5;226m█████\x1b[38;5;39m ███████\x1b[0m  ",
            "  \x1b[38;5;75m█████\x1b[38;5;226m ▀▀▀ \x1b[38;5;75m████████\x1b[0m  ",
            "  \x1b[38;5;75m▄▄▄▄\x1b[38;5;70m▄▄▄▄▄\x1b[38;5;75m▄▄▄▄▄▄▄▄▄\x1b[0m  ",
            "  \x1b[38;5;70m███████████\x1b[38;5;40m███████\x1b[0m  ",
            "  \x1b[38;5;34m█████████████\x1b[38;5;40m█████\x1b[0m  ",
            "  \x1b[38;5;28m▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀\x1b[0m  ",
        ],
    ),
    "meridian": (
        "\x1b[38;5;110m",
        [
            "         \x1b[38;5;153m▄▄▄▄\x1b[0m         ",
            "      \x1b[38;5;110m▄▀▀\x1b[38;5;222m    \x1b[38;5;110m▀▀▄\x1b[0m      ",
            "     \x1b[38;5;110m█\x1b[38;5;222m   ▄▄▄▄   \x1b[38;5;110m█\x1b[0m     ",
            "    \x1b[38;5;74m█\x1b[38;5;222m  ▄██████▄  \x1b[38;5;74m█\x1b[0m    ",
            "  \x1b[38;5;74m──┴──────────────┴──\x1b[0m  ",
            "    \x1b[38;5;67m▀▀▄▄\x1b[38;5;103m ▀▀▀▀ \x1b[38;5;67m▄▄▀▀\x1b[0m    ",
            "       \x1b[38;5;67m▀▀▀▀▀▀▀▀\x1b[0m       ",
            "    \x1b[38;5;245mM E R I D I A N\x1b[0m   ",
        ],
    ),
    "phantom": (
        "\x1b[38;2;217;4;22m",
        [
            "         \x1b[38;2;255;255;255m▄▄\x1b[0m         ",
            "        \x1b[38;2;217;4;22m████\x1b[0m        ",
            "   \x1b[38;2;255;255;255m▄▄▄▄\x1b[38;2;217;4;22m██████\x1b[38;2;255;255;255m▄▄▄▄\x1b[0m   ",
            "     \x1b[38;2;217;4;22m▀████████▀\x1b[0m     ",
            "       \x1b[38;2;255;255;255m██\x1b[38;2;217;4;22m██\x1b[38;2;255;255;255m██\x1b[0m       ",
            "      \x1b[38;2;217;4;22m██▀  ▀██\x1b[0m      ",
            "    \x1b[38;2;255;255;255mP H A N T O M\x1b[0m   ",
        ],
    ),
}

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_PALETTE_BLOCKS = {
    "win10": ("0C0C0C", "C50F1F", "13A10E", "C19C00", "0078D7", "881798", "3A96DD", "CCCCCC"),
    "luna": ("000000", "800000", "008000", "808000", "245EDB", "800080", "008080", "C0C0C0"),
    "meridian": ("1E1E1E", "FF5F57", "5FD068", "E5C07B", "5EA2FF", "D38AEA", "4FC1D4", "EDEDED"),
    "phantom": ("0A0A0C", "D90416", "39D353", "E5A93C", "4A9EFF", "FF3B5C", "5AD2E6", "FFFFFF"),
}


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def _norm_look(look: str | None, env: Mapping[str, str]) -> str:
    token = (look or env.get("RICEBOWL_TERMINAL_LOOK") or "").strip().lower()
    if token == "cobalt":
        return "win10"
    if token in _LOGOS:
        return token
    if look is None:
        try:
            from . import terminal_skins
            detected = terminal_skins.current_look(None if env is os.environ else env)
            if detected in _LOGOS:
                return detected
        except Exception:  # noqa: BLE001 - fall back cleanly when outside a full DE session
            pass
    return "win10"


def _read_os_name(os_release: Path = Path("/etc/os-release")) -> str | None:
    try:
        for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"') or None
    except OSError:
        return None
    return None


def _read_cpu(cpuinfo: Path = Path("/proc/cpuinfo")) -> str | None:
    model = None
    try:
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("model name") and ":" in line:
                model = line.split(":", 1)[1].strip()
                break
    except OSError:
        model = None
    if not model:
        return None
    count = os.cpu_count()
    return f"{model} ({count})" if count else model


def _read_memory(meminfo: Path = Path("/proc/meminfo")) -> str | None:
    total = avail = None
    try:
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                total = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                avail = int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    if not total or avail is None:
        return None
    used_kib = max(0, total - avail)
    if total >= 1024 * 1024:
        return f"{used_kib / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} GiB"
    return f"{used_kib // 1024} / {total // 1024} MiB"


def _read_uptime(uptime_path: Path = Path("/proc/uptime")) -> str | None:
    try:
        seconds = int(float(uptime_path.read_text(encoding="utf-8").split()[0]))
    except (OSError, ValueError, IndexError):
        return None
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{mins}m")
    return " ".join(parts)


def _wm_name(env: Mapping[str, str]) -> str | None:
    if env.get("LABWC_PID"):
        return "labwc"
    desktop = env.get("XDG_CURRENT_DESKTOP", "").strip()
    if env.get("WAYLAND_DISPLAY") and not desktop:
        return "labwc"
    return desktop or None


def _terminal_name(env: Mapping[str, str]) -> str | None:
    return (
        env.get("RICEBOWL_TERMINAL_NAME")
        or env.get("TERM_PROGRAM")
        or env.get("TERM")
        or None
    )


def _hex_bg(hex_color: str) -> str:
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return f"\x1b[48;2;{r};{g};{b}m   {_RESET}"


def collect_info(look: str, env: Mapping[str, str], lang: str) -> list[tuple[str, str]]:
    labels = _LABELS.get(lang, _LABELS["en"])
    rows: list[tuple[str, str]] = []
    os_name = _read_os_name()
    if os_name:
        rows.append((labels["os"], os_name))
    rows.append((labels["rice"], _RICE_NAMES.get(look, "RiceBowl")))
    try:
        rows.append((labels["kernel"], os.uname().release))
    except OSError:
        pass
    wm = _wm_name(env)
    if wm:
        rows.append((labels["wm"], wm))
    shell = env.get("SHELL", "").strip()
    if shell:
        rows.append((labels["shell"], os.path.basename(shell)))
    term = _terminal_name(env)
    if term:
        rows.append((labels["terminal"], term))
    cpu = _read_cpu()
    if cpu:
        rows.append((labels["cpu"], cpu))
    mem = _read_memory()
    if mem:
        rows.append((labels["memory"], mem))
    up = _read_uptime()
    if up:
        rows.append((labels["uptime"], up))
    return rows


def render(
    look: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
    color: bool = True,
    lang: str | None = None,
) -> str:
    env = os.environ if env is None else env
    if lang is None:
        try:
            from . import ui_catalog
            lang = ui_catalog.language()
        except Exception:  # noqa: BLE001
            lang = "en"
    resolved = _norm_look(look, env)
    accent, logo_lines = _LOGOS[resolved]
    try:
        user = env.get("USER") or getpass.getuser()
    except Exception:  # noqa: BLE001
        user = "user"
    try:
        host = socket.gethostname() or "linux"
    except OSError:
        host = "linux"

    info_lines: list[str] = []
    header = f"{user}@{host}"
    if color:
        info_lines.append(f"{_BOLD}{accent}{header}{_RESET}")
        info_lines.append(f"{_DIM}{'─' * len(header)}{_RESET}")
    else:
        info_lines.append(header)
        info_lines.append("-" * len(header))

    for key, val in collect_info(resolved, env, lang):
        if color:
            info_lines.append(f"{_BOLD}{accent}{key}{_RESET}: {val}")
        else:
            info_lines.append(f"{key}: {val}")

    if color:
        swatches = "".join(_hex_bg(h) for h in _PALETTE_BLOCKS[resolved])
        info_lines.append("")
        info_lines.append(swatches)

    logo_width = max(len(_strip_ansi(line)) for line in logo_lines)
    total_rows = max(len(logo_lines), len(info_lines))
    out: list[str] = []
    for i in range(total_rows):
        left = logo_lines[i] if i < len(logo_lines) else ""
        if not color:
            left = _strip_ansi(left)
        pad = " " * max(0, logo_width - len(_strip_ansi(left)))
        right = info_lines[i] if i < len(info_lines) else ""
        out.append(f"{left}{pad}  {right}".rstrip())
    return "\n".join(out) + "\n"
