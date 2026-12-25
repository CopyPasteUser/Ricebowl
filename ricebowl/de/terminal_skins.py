"""Per-rice terminal skins: colors, font and shell prompt for foot, as plain generated files.

Everything lives under ``$XDG_CONFIG_HOME/ricebowl/terminal/``; the user's own
``~/.bashrc``, ``~/.zshrc`` and foot config are never edited. A skinned terminal is
``foot --config <look>.ini`` running the user's shell through a small wrapper that
first sources the user's own rc file and then a prompt snippet that only acts when
``RICEBOWL_TERMINAL_LOOK`` is set. Switching the skin off (``terminal.json``) or
deleting the directory is the rollback: plain foot, unchanged shell.

Looks: ``win10`` (classic cmd, Campbell palette), ``luna`` (XP cmd, VGA palette),
``meridian`` (light terminal profile with a zsh-style prompt).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

LOOKS = ("win10", "luna", "meridian", "phantom")
SKINNED_TERMINALS = ("foot", "kitty", "alacritty")
SETTINGS_VERSION = 1
MAX_BYTES = 4096

_ANSI_NAMES = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")
_DESKTOP_TO_TERMINAL = {
    "foot.desktop": "foot",
    "org.codeberg.dnkl.foot.desktop": "foot",
    "kitty.desktop": "kitty",
    "alacritty.desktop": "alacritty",
    "Alacritty.desktop": "alacritty",
}

_CAMPBELL = ("0C0C0C", "C50F1F", "13A10E", "C19C00", "0037DA", "881798", "3A96DD", "CCCCCC",
             "767676", "E74856", "16C60C", "F9F1A5", "3B78FF", "B4009E", "61D6D6", "F2F2F2")
_VGA = ("000000", "800000", "008000", "808000", "000080", "800080", "008080", "C0C0C0",
        "808080", "FF0000", "00FF00", "FFFF00", "0000FF", "FF00FF", "00FFFF", "FFFFFF")
_LIGHT = ("000000", "C0392B", "1E8A3C", "9A7B00", "2B5FD9", "A63BB8", "17808F", "B8B8B8",
          "666666", "E5493A", "2FB350", "B89B16", "4A7DF0", "C45BD6", "2AA0B3", "E0E0E0")

# Meridian: a dark, slightly translucent "Pro"-style profile (owner: white was ugly).
_DARK_PRO = ("1E1E1E", "FF5F57", "5FD068", "E5C07B", "5EA2FF", "D38AEA", "4FC1D4", "C7C7C7",
             "6E6E6E", "FF7B72", "7EE787", "F2CC60", "79B8FF", "E2A8F5", "76E3EA", "FFFFFF")

# Phantom: Noir-Comic crimson, obsidian & crisp white.
_PHANTOM = ("0A0A0C", "D90416", "39D353", "E5A93C", "4A9EFF", "FF3B5C", "5AD2E6", "F5F5F5",
            "5A5A64", "FF2E40", "5AF070", "FFD166", "75B8FF", "FF6B85", "8CE8F5", "FFFFFF")

# Columns and lines of a new window: room for the greeting's picture and text.
WINDOW_CELLS = (82, 26)

SKINS: dict[str, dict] = {
    "win10": {"bg": "0C0C0C", "fg": "CCCCCC", "palette": _CAMPBELL, "cursor": "underline",
              "blink": True, "fonts": ("Cascadia Mono", "Liberation Mono", "DejaVu Sans Mono"),
              "size": (11, 11), "home": "C:\\Users\\{user}"},
    "luna": {"bg": "000000", "fg": "C0C0C0", "palette": _VGA, "cursor": "underline",
             "blink": True, "fonts": ("Lucida Console", "Liberation Mono", "DejaVu Sans Mono"), "size": (10, 10),
             "home": "C:\\Documents and Settings\\{user}"},
    "meridian": {"bg": "1E1E1E", "fg": "EDEDED", "palette": _DARK_PRO, "cursor": "block",
                 "blink": False, "fonts": ("SF Mono", "JetBrains Mono", "Liberation Mono", "DejaVu Sans Mono"), "size": (12, 12),
                 "home": None, "alpha": "0.94", "pad": "12x10", "cursor_color": "A0A0A0 1E1E1E"},
    "phantom": {"bg": "0A0A0C", "fg": "F5F5F5", "palette": _PHANTOM, "cursor": "block",
                "blink": True, "fonts": ("JetBrains Mono", "DejaVu Sans Mono"), "size": (11, 11),
                "home": None, "alpha": "0.95", "pad": "10x8", "cursor_color": "D90416 0A0A0C"},
}


def config_root(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or ""
    root = Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / ".config"
    return root / "ricebowl"


def skin_dir(env: Mapping[str, str] | None = None) -> Path:
    return config_root(env) / "terminal"


# ---- the on/off switch -----------------------------------------------------------------

def enabled(env: Mapping[str, str] | None = None) -> bool:
    """On unless ``terminal.json`` says ``"rice_style": false``."""
    path = config_root(env) / "terminal.json"
    try:
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return True
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    return not (isinstance(data, dict) and data.get("rice_style") is False)


def set_enabled(value: bool, env: Mapping[str, str] | None = None) -> None:
    path = config_root(env) / "terminal.json"
    _atomic_write(path, json.dumps({"version": SETTINGS_VERSION, "rice_style": bool(value)},
                                   indent=1) + "\n")


def _atomic_write(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        if path.read_text(encoding="utf-8") == text:
            return
    except OSError:
        pass
    fd, temporary = tempfile.mkstemp(prefix=".term-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


# ---- fonts -----------------------------------------------------------------------------

def installed_families(run: Callable[..., object] = subprocess.run) -> set[str]:
    """Lower-cased font family names from ``fc-list`` (empty when fontconfig is missing)."""
    try:
        done = run(["fc-list", "-f", "%{family}\\n"], capture_output=True, text=True,
                   timeout=10, check=False)
        text = done.stdout or ""
    except (OSError, subprocess.SubprocessError, AttributeError):
        return set()
    names = set()
    for line in text.splitlines():
        for part in line.split(","):
            if part.strip():
                names.add(part.strip().lower())
    return names


def pick_font_parts(look: str, families: set[str] | None = None) -> tuple[str, int]:
    """Return ``(font_family, point_size)`` for ``look``."""
    skin = SKINS[look]
    families = installed_families() if families is None else families
    fonts = skin["fonts"]
    for candidate in fonts[:-1]:
        if candidate.lower() in families:
            return candidate, int(skin["size"][0])
    return fonts[-1], int(skin["size"][1])


def pick_font(look: str, families: set[str] | None = None) -> str:
    """foot ``font=`` value: the look's first choice if installed, else the monospace fallback."""
    name, size = pick_font_parts(look, families)
    return f"{name}:size={size}"


def _pad_xy(look: str) -> tuple[int, int]:
    raw = SKINS[look].get("pad", "6x4")
    x, _, y = raw.partition("x")
    return int(x or 6), int(y or 4)


# ---- generated files -------------------------------------------------------------------

def foot_ini(look: str, families: set[str] | None = None) -> str:
    skin = SKINS[look]
    lines = ["# Generated by RiceBowl (ricebowl de terminal). Edits are overwritten.",
             "[main]", f"font={pick_font(look, families)}", f"pad={skin.get('pad', '6x4')}",
             "initial-window-size-chars={}x{}".format(*WINDOW_CELLS), "",
             "[cursor]", f"style={skin['cursor']}", f"blink={'yes' if skin['blink'] else 'no'}"]
    if "cursor_color" in skin:
        lines.append(f"color={skin['cursor_color']}")
    lines += ["", "[colors]", f"background={skin['bg']}", f"foreground={skin['fg']}"]
    if "alpha" in skin:
        lines.append(f"alpha={skin['alpha']}")
    for index, value in enumerate(skin["palette"][:8]):
        lines.append(f"regular{index}={value}")
    for index, value in enumerate(skin["palette"][8:]):
        lines.append(f"bright{index}={value}")
    return "\n".join(lines) + "\n"


def kitty_conf(look: str, families: set[str] | None = None) -> str:
    skin = SKINS[look]
    font_name, font_size = pick_font_parts(look, families)
    px, py = _pad_xy(look)
    lines = [
        "# Generated by RiceBowl (ricebowl de terminal). Edits are overwritten.",
        f"font_family {font_name}",
        f"font_size {font_size}",
        f"window_padding_width {py} {px}",
        "remember_window_size no",
        f"initial_window_width {WINDOW_CELLS[0]}c",
        f"initial_window_height {WINDOW_CELLS[1]}c",
        f"background #{skin['bg']}",
        f"foreground #{skin['fg']}",
        f"cursor_shape {skin['cursor']}",
        f"cursor_blink_interval {'0.5' if skin['blink'] else '0'}",
    ]
    if "alpha" in skin:
        lines.append(f"background_opacity {skin['alpha']}")
    if "cursor_color" in skin:
        fg_c, text_c = skin["cursor_color"].split()[:2]
        lines.append(f"cursor #{fg_c}")
        lines.append(f"cursor_text_color #{text_c}")
    for index, value in enumerate(skin["palette"]):
        lines.append(f"color{index} #{value}")
    return "\n".join(lines) + "\n"


def alacritty_toml(look: str, families: set[str] | None = None) -> str:
    skin = SKINS[look]
    font_name, font_size = pick_font_parts(look, families)
    px, py = _pad_xy(look)
    lines = [
        "# Generated by RiceBowl (ricebowl de terminal). Edits are overwritten.",
        "[window]",
        f"padding = {{ x = {px}, y = {py} }}",
        f"dimensions = {{ columns = {WINDOW_CELLS[0]}, lines = {WINDOW_CELLS[1]} }}",
        f"opacity = {skin.get('alpha', '1.0')}",
        "",
        "[font]",
        f"size = {float(font_size)}",
        "",
        "[font.normal]",
        f'family = "{font_name}"',
        "",
        "[cursor.style]",
        f'shape = "{"Underline" if skin["cursor"] == "underline" else "Block"}"',
        f'blinking = "{"Always" if skin["blink"] else "Never"}"',
        "",
        "[colors.primary]",
        f'background = "#{skin["bg"]}"',
        f'foreground = "#{skin["fg"]}"',
        "",
        "[colors.normal]",
    ]
    for name, value in zip(_ANSI_NAMES, skin["palette"][:8]):
        lines.append(f'{name} = "#{value}"')
    lines += ["", "[colors.bright]"]
    for name, value in zip(_ANSI_NAMES, skin["palette"][8:]):
        lines.append(f'{name} = "#{value}"')
    return "\n".join(lines) + "\n"


def map_path(look: str, path: str, home: str, user: str) -> str:
    """The prompt's directory text for ``path`` (mirrors the shell function below)."""
    skin = SKINS[look]
    home = home.rstrip("/") or "/"
    if skin["home"] is None:
        if path == home:
            return "~"
        return path.rsplit("/", 1)[-1] or "/"
    base = skin["home"].format(user=user)
    if path == home:
        return base
    if path.startswith(home + "/"):
        return base + "\\" + path[len(home) + 1:].replace("/", "\\")
    return "C:" + (path.replace("/", "\\") if path != "/" else "\\")


_PROMPT_DOS = r'''# Generated by RiceBowl. Only acts inside a RiceBowl-skinned terminal.
if [ "$RICEBOWL_TERMINAL_LOOK" = "@LOOK@" ]; then
  __ricebowl_cwd() {
    local p=$PWD h=$HOME b='@HOME@' u=${USER:-${LOGNAME:-user}}
    b=${b//@USER@/$u}
    if [ "$p" = "$h" ]; then printf '%s' "$b"
    elif [ "$p" = "/" ]; then printf '%s' 'C:\'
    elif [ -n "$h" ] && [ "${p#"$h"/}" != "$p" ]; then
      p=${p#"$h"/}; printf '%s' "$b"'\'"${p//\//\\}"
    else printf '%s' 'C:'"${p//\//\\}"; fi
  }
  if [ -n "$ZSH_VERSION" ]; then setopt prompt_subst; PROMPT='$(__ricebowl_cwd)>'
  else PS1='$(__ricebowl_cwd)>'; fi
fi
'''

_PROMPT_MAC = r'''# Generated by RiceBowl. Only acts inside a RiceBowl-skinned terminal.
if [ "$RICEBOWL_TERMINAL_LOOK" = "meridian" ]; then
  __ricebowl_cwd() {
    local p=$PWD
    if [ "$p" = "$HOME" ]; then printf '%s' '~'
    elif [ "$p" = "/" ]; then printf '%s' '/'
    else printf '%s' "${p##*/}"; fi
  }
  if [ -n "$ZSH_VERSION" ]; then setopt prompt_subst; PROMPT='%n@%m $(__ricebowl_cwd) %# '
  else PS1='\u@\h $(__ricebowl_cwd) % '; fi
fi
'''


_PROMPT_PHANTOM = r'''# Generated by RiceBowl. Only acts inside a RiceBowl-skinned terminal.
if [ "$RICEBOWL_TERMINAL_LOOK" = "phantom" ]; then
  if [ -n "$ZSH_VERSION" ]; then
    PROMPT='%F{196}[PHANTOM%f %F{255}%n@%m %1~%F{196}]%f %F{196}★%f '
  else
    PS1='\[\e[38;2;217;4;22m\][PHANTOM\[\e[0m\] \[\e[1;37m\]\u@\h \W\[\e[38;2;217;4;22m\]] \[\e[1;38;2;217;4;22m\]★\[\e[0m\] '
  fi
fi
'''


def prompt_snippet(look: str) -> str:
    if look == "phantom":
        return _PROMPT_PHANTOM
    if SKINS[look]["home"] is None:
        return _PROMPT_MAC
    home = SKINS[look]["home"].replace("{user}", "@USER@")
    return _PROMPT_DOS.replace("@LOOK@", look).replace("@HOME@", home)


# System-info greeters in the owner's rc files are muted in the rice terminal
# (only there, only while the rc file loads); the rice banner replaces them.
GREETERS = ("neofetch", "fastfetch", "screenfetch", "pokemon-colorscripts")
_MUTE = "".join(f"{name}() {{ :; }}\n" for name in GREETERS)
_UNMUTE = "unset -f " + " ".join(GREETERS) + " 2>/dev/null\n"

_KERNEL = "$(uname -r | cut -d- -f1)"
BANNERS = {
    "en": {
        "win10": (f"RiceBowl Cobalt [Version 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. All rights reserved.", ""),
        "luna": (f"RiceBowl Luna [Version 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Last login: $(LC_TIME=C date "+%a %b %e %H:%M:%S") on ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Session active.", ""),
    },
    "de": {
        "win10": (f"RiceBowl Cobalt [Version 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Alle Rechte vorbehalten.", ""),
        "luna": (f"RiceBowl Luna [Version 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Letzte Anmeldung: $(LC_TIME=de_DE.UTF-8 date "+%a %e. %b %H:%M:%S") '
                     'auf ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Sitzung aktiv.", ""),
    },
    "ro": {
        "win10": (f"RiceBowl Cobalt [Version 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Toate drepturile rezervate.", ""),
        "luna": (f"RiceBowl Luna [Version 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Ultima autentificare: $(LC_TIME=C date "+%d.%m. %H:%M:%S") '
                     'pe ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Sesiune activă.", ""),
    },
    "fr": {
        "win10": (f"RiceBowl Cobalt [Version 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Tous droits réservés.", ""),
        "luna": (f"RiceBowl Luna [Version 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Dernière connexion : $(LC_TIME=C date "+%a %e %b %H:%M:%S") '
                     'sur ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Session active.", ""),
    },
    "es": {
        "win10": (f"RiceBowl Cobalt [Versión 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Todos los derechos reservados.", ""),
        "luna": (f"RiceBowl Luna [Versión 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Último inicio: $(LC_TIME=C date "+%a %e %b %H:%M:%S") '
                     'en ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Sesión activa.", ""),
    },
    "it": {
        "win10": (f"RiceBowl Cobalt [Versione 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Tutti i diritti riservati.", ""),
        "luna": (f"RiceBowl Luna [Versione 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Ultimo accesso: $(LC_TIME=C date "+%a %e %b %H:%M:%S") '
                     'su ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Sessione attiva.", ""),
    },
    "pt": {
        "win10": (f"RiceBowl Cobalt [Versão 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Todos os direitos reservados.", ""),
        "luna": (f"RiceBowl Luna [Versão 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Último acesso: $(LC_TIME=C date "+%a %e %b %H:%M:%S") '
                     'em ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Sessão ativa.", ""),
    },
    "nl": {
        "win10": (f"RiceBowl Cobalt [Versie 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Alle rechten voorbehouden.", ""),
        "luna": (f"RiceBowl Luna [Versie 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Laatste aanmelding: $(LC_TIME=C date "+%a %e %b %H:%M:%S") '
                     'op ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Sessie actief.", ""),
    },
    "pl": {
        "win10": (f"RiceBowl Cobalt [Wersja 10.0 · Linux {_KERNEL}]",
                  "(c) RiceBowl. Wszelkie prawa zastrzeżone.", ""),
        "luna": (f"RiceBowl Luna [Wersja 5.1 · Linux {_KERNEL}]",
                 "(C) Copyright RiceBowl.", ""),
        "meridian": ('Ostatnie logowanie: $(LC_TIME=C date "+%a %e %b %H:%M:%S") '
                     'na ttys$(printf %03d "$(basename "$(tty)")" 2>/dev/null)',),
        "phantom": (f"PHANTOM // TERMINAL [Linux {_KERNEL}]", "Sesja aktywna.", ""),
    },
}


def banner_snippet(look: str, lang: str | None = None) -> str:
    """The rice's greeting in the desktop language (English where it has none)."""
    if lang is None:
        from . import ui_catalog
        lang = ui_catalog.language()
    lines = BANNERS.get(lang, BANNERS["en"]).get(look, ())
    return "".join(f'printf "%s\\n" "{line}"\n' for line in lines)


def _greeting_snippet(look: str) -> str:
    return (
        '__rb_fetch() {\n'
        '  if [ -x /usr/bin/ricebowl-wayland-app ]; then\n'
        f'    /usr/bin/ricebowl-wayland-app de fetch --look {look} 2>/dev/null\n'
        '  elif command -v ricebowl >/dev/null 2>&1; then\n'
        f'    ricebowl de fetch --look {look} 2>/dev/null\n'
        '  else\n'
        '    return 1\n'
        '  fi\n'
        '}\n'
        'if [ -n "$RICEBOWL_NO_FETCH" ] || ! __rb_fetch; then\n'
        + "".join(f"  {line}\n" for line in banner_snippet(look).splitlines())
        + 'fi\nunset -f __rb_fetch 2>/dev/null\n'
    )


def _bash_wrapper(look: str, directory: Path) -> str:
    return ('# Generated by RiceBowl: your own ~/.bashrc first, then the rice prompt.\n'
            + _MUTE +
            '[ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"\n'
            + _UNMUTE + _greeting_snippet(look) +
            f'. "{directory}/prompt-{look}.sh"\n')


def _zsh_files(look: str, directory: Path) -> dict[str, str]:
    head = ('# Generated by RiceBowl: the user\'s own file first.\n'
            '__rb_z=${RICEBOWL_USER_ZDOTDIR:-$HOME}\n')
    return {
        ".zshenv": head + '[ -f "$__rb_z/.zshenv" ] && . "$__rb_z/.zshenv"\n',
        ".zshrc": head + 'ZDOTDIR=$RICEBOWL_USER_ZDOTDIR\n'
                  '[ -z "$ZDOTDIR" ] && unset ZDOTDIR\n'
                  + _MUTE +
                  '[ -f "$__rb_z/.zshrc" ] && . "$__rb_z/.zshrc"\n'
                  'unset __rb_z\n'
                  + _UNMUTE + _greeting_snippet(look) +
                  f'. "{directory}/prompt-{look}.sh"\n',
    }


def ensure_files(look: str, env: Mapping[str, str] | None = None,
                 families: set[str] | None = None) -> Path:
    """(Re)write the generated files of ``look`` when their content changed; returns the dir."""
    directory = skin_dir(env)
    _atomic_write(directory / f"{look}.ini", foot_ini(look, families))
    _atomic_write(directory / f"{look}.kitty.conf", kitty_conf(look, families))
    _atomic_write(directory / f"{look}.alacritty.toml", alacritty_toml(look, families))
    _atomic_write(directory / f"prompt-{look}.sh", prompt_snippet(look))
    _atomic_write(directory / f"bashrc-{look}", _bash_wrapper(look, directory))
    for name, text in _zsh_files(look, directory).items():
        _atomic_write(directory / f"zsh-{look}" / name, text)
    return directory


# ---- launching -------------------------------------------------------------------------

def current_look(env: Mapping[str, str] | None = None) -> str | None:
    from . import rice_sounds
    look = rice_sounds.current_look(env)
    if look:
        return look
    if env is None:
        try:
            from . import wallpaper_prefs
            return rice_sounds.look_from_token(wallpaper_prefs.running_rice())
        except Exception:  # noqa: BLE001 - no live rice known: plain terminal
            return None
    return None


TITLES = {
    "en": {"win10": "Command Prompt", "luna": "Command Prompt", "meridian": "Terminal", "phantom": "Terminal"},
    "de": {"win10": "Eingabeaufforderung", "luna": "Eingabeaufforderung", "meridian": "Terminal", "phantom": "Terminal"},
    "ro": {"win10": "Linie de comandă", "luna": "Linie de comandă", "meridian": "Terminal", "phantom": "Terminal"},
    "fr": {"win10": "Invite de commandes", "luna": "Invite de commandes", "meridian": "Terminal", "phantom": "Terminal"},
    "es": {"win10": "Símbolo del sistema", "luna": "Símbolo del sistema", "meridian": "Terminal", "phantom": "Terminal"},
    "it": {"win10": "Prompt dei comandi", "luna": "Prompt dei comandi", "meridian": "Terminale", "phantom": "Terminale"},
    "pt": {"win10": "Linha de comandos", "luna": "Linha de comandos", "meridian": "Terminal", "phantom": "Terminal"},
    "nl": {"win10": "Opdrachtprompt", "luna": "Opdrachtprompt", "meridian": "Terminal", "phantom": "Terminal"},
    "pl": {"win10": "Wiersz polecenia", "luna": "Wiersz polecenia", "meridian": "Terminal", "phantom": "Terminal"},
}


def window_title(look: str, lang: str | None = None) -> str:
    if lang is None:
        from . import ui_catalog
        lang = ui_catalog.language()
    return TITLES.get(lang, TITLES["en"]).get(look, "Terminal")


def choose_terminal(
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> str | None:
    """Select the preferred skinned terminal (foot, kitty, alacritty) that is installed."""
    env = os.environ if env is None else env
    override = env.get("RICEBOWL_TERMINAL", "").strip().lower()
    if override in SKINNED_TERMINALS and which(override) is not None:
        return override
    try:
        from . import default_apps
        installed = default_apps.installed_applications(env, which)
        pref = default_apps.terminal_preference(installed, env)
        mapped = _DESKTOP_TO_TERMINAL.get(pref or "")
        if mapped in SKINNED_TERMINALS and which(mapped) is not None:
            return mapped
    except Exception:  # noqa: BLE001 - fall back to PATH probe
        pass
    for candidate in SKINNED_TERMINALS:
        if which(candidate) is not None:
            return candidate
    return None


def _shell_argv_and_env(
    look: str, directory: Path, env: Mapping[str, str], shell: str | None = None
) -> tuple[list[str], dict[str, str]]:
    extra = {"RICEBOWL_TERMINAL_LOOK": look}
    shell = shell or env.get("SHELL", "")
    name = os.path.basename(shell)
    if name == "bash":
        return [shell, "--rcfile", str(directory / f"bashrc-{look}"), "-i"], extra
    if name == "zsh":
        extra["RICEBOWL_USER_ZDOTDIR"] = env.get("ZDOTDIR", "")
        extra["ZDOTDIR"] = str(directory / f"zsh-{look}")
        return [shell], extra
    return [], extra


def skinned_argv(look: str, cwd: str | None, env: Mapping[str, str],
                 shell: str | None = None, terminal: str = "foot") -> tuple[list[str], dict[str, str]]:
    """(terminal argv, extra environment) for a skinned terminal."""
    directory = skin_dir(env)
    shell_argv, extra = _shell_argv_and_env(look, directory, env, shell)
    extra["RICEBOWL_TERMINAL_NAME"] = terminal
    if terminal == "kitty":
        argv = ["kitty", "--config", str(directory / f"{look}.kitty.conf"), "--title", window_title(look)]
        if cwd:
            argv += ["--directory", cwd]
        if shell_argv:
            argv += shell_argv
        return argv, extra
    if terminal == "alacritty":
        argv = ["alacritty", "--config-file", str(directory / f"{look}.alacritty.toml"),
                "--title", window_title(look)]
        if cwd:
            argv += ["--working-directory", cwd]
        if shell_argv:
            argv += ["-e", *shell_argv]
        return argv, extra
    argv = ["foot", "--config", str(directory / f"{look}.ini"), "--title", window_title(look)]
    if cwd:
        argv += ["--working-directory", cwd]
    if shell_argv:
        argv += ["--", *shell_argv]
    return argv, extra


def plain_argv(cwd: str | None, terminal: str = "foot") -> list[str]:
    if terminal == "kitty":
        return ["kitty"] + (["--directory", cwd] if cwd else [])
    return [terminal] + (["--working-directory", cwd] if cwd else [])


def plan(cwd: str | None = None, look: str | None = None, env: Mapping[str, str] | None = None,
         which: Callable[[str], str | None] = shutil.which,
         families: set[str] | None = None) -> tuple[list[str], dict[str, str]]:
    """What ``ricebowl de terminal`` runs: skinned foot/kitty/alacritty, plain, or helper fallback."""
    env = os.environ if env is None else env
    terminal = choose_terminal(env, which)
    if terminal is None:
        from . import helpers
        result = helpers.resolve("terminal", env=env, which=which)
        if not result.ok:
            raise helpers.HelperError(result.reason)
        return list(result.argv), {}
    chosen = look if look in LOOKS else (current_look(None if env is os.environ else env))
    if chosen not in LOOKS or not enabled(env):
        return plain_argv(cwd, terminal), {}
    ensure_files(chosen, env, families)
    return skinned_argv(chosen, cwd, env, terminal=terminal)


def launch(cwd: str | None = None, look: str | None = None) -> int:
    if cwd is not None and not (cwd.startswith("/") and os.path.isdir(cwd)):
        cwd = None
    argv, extra = plan(cwd, look)
    env = dict(os.environ)
    env.update(extra)
    os.execvpe(argv[0], argv, env)
    return 1  # pragma: no cover
