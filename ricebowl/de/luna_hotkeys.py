"""Private labwc XP Luna shortcuts routed to real native RicePlate actions.

Never installs global shortcuts, mutates ~/.config/labwc, or shells out. Only the
opt-in full native XP Luna session enables these fixed bindings. A Waybar
fallback and every other rice retain labwc's standard bindings. labwc 0.7.x
has no show-desktop action of its own, so C-A-d is unbound there.

Owner decision A (XP behaviour): a bare Super tap opens Start (``Super_L``
with ``onRelease``: labwc 0.7.2 and newer wait for the release and drop it when
another bind used Super meanwhile; older ones fire on press). Because labwc >= 0.7.2
distinguishes bare Super from chords, the Windows/XP Super shortcuts live on Super:
W-e Explorer, W-r Run, W-l lock, W-f Find, W-d Show Desktop, W-m/W-S-m Minimize/Restore,
W-Pause Control Panel, W-Return terminal, W-period emoji and W-space Find (base rc's W-l/Return/space
are still restored on disable).

LX8 adds, with labwc 0.7.1/0.7.2 actions or the existing private RicePlate IPC:

* C-Escape (Start) and C-A-f (Start's Find view) via RicePlate IPC.
* C-A-m: labwc ``ForEach`` + ``Iconify`` minimizes every window. C-A-S-m:
  ``ForEach`` + ``Focus`` restores every minimized window (labwc keeps no
  "minimized by C-A-m" set, so windows minimized earlier come back too, and
  focus ends on the last window in labwc's order).
* C-A-Pause: the Luna Control Panel overview (RiceBowl has no System
  Properties page; XP opened System Properties).
* C-S-Escape: only when an installed task manager exists, else unbound.
* XF86PowerOff: the energy policy's power-button choice (default: the Turn Off
  dialog; never an immediate power off). logind's own handling is inhibited
  by the session, see ``energy_policy``.
* P1-7: Print / A-Print run ``ricebowl de screenshot`` (``--window``).
* P1-9 Fn row: XF86AudioMicMute, XF86AudioPlay/Pause/Next/Prev/Stop and
  XF86Bluetooth go to RicePlate (``--desktop-command``), which does the work
  (wpctl source mute, playerctl, BlueZ) and answers with an OSD built from the
  read-back state; a missing playerctl/microphone/adapter is shown as such.
  XF86Tools opens the Control Panel. Volume and brightness keys keep the base
  rc bindings (their OSD comes from the sink and backlight events).
* Keyboard window snapping: labwc ``SnapToEdge`` on Super+Left/Right/Up/Down
  (half the output, labwc 0.7.1 action ``direction`` left/right/up/down), like
  the other rices (owner decision, 2026-12-17: Ctrl+Alt+arrows are free). No
  ``<snapping>`` rc section is written: its options only tune drag-to-edge
  snapping, which stays at labwc's default (range 1 px, i.e. effectively only
  a drag to the very output edge).
* A-F3: labwc's default ``bemenu-run`` is masked with ``None`` (dead without
  bemenu; XP has no Alt+F3 binding).
* P0-3: labwc defaults that steal application keys (Alt+Arrows is browser
  Back/Forward and an editor/terminal word key) or have no XP meaning (W-a
  maximize toggle) are masked with ``None`` for Luna only; ``without_shortcuts`` removes the masks, restoring labwc's defaults.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import helpers

_COMMAND_PREFIX = "riceplate-native --desktop-command "
# labwc's documented keybind syntax: W = Super. Do not use recipe-provided
# executable strings or allow an arbitrary command to cross the IPC socket.
_SHORTCUTS = (
    ("W-d", "show-desktop"),
    ("W-e", "explorer"),
    ("W-r", "run"),
    ("C-Escape", "start-menu"),
    # Bare Super, on release: Super+arrows snap and Super chords work without opening Start.
    ("Super_L", "start-menu"),
    ("W-f", "search"),
    ("A-Tab", "app-switcher-alt"),
    ("A-S-Tab", "app-switcher-alt-back"),
    # P1-9 Fn row (feedback is drawn by RicePlate from the read-back state).
    ("XF86AudioMicMute", "mic-mute"),
    ("XF86AudioPlay", "media-play-pause"),
    ("XF86AudioPause", "media-play-pause"),
    ("XF86AudioNext", "media-next"),
    ("XF86AudioPrev", "media-previous"),
    ("XF86AudioStop", "media-stop"),
    ("XF86Bluetooth", "bluetooth-toggle"),
    ("XF86WLAN", "wifi-toggle"),
    ("XF86RFKill", "wifi-toggle"),
)
# labwc 0.7.1 built-in default binds masked (``None``) for Luna only.
MASKED_DEFAULTS = ("A-F3", "A-Left", "A-Right", "A-Up", "A-Down", "W-a")
LOCK_COMMAND = "ricebowl de lock"
# Base-rc Super binds owned by Luna and restored when Luna is disabled.
# The terminal and launcher commands come from ``helpers`` (data-first table):
# the entries below are keyed by helper id, see ``_moved``.
_MOVED_HELPER = {"W-Return": ("W-Return", "terminal"), "W-space": ("W-space", "launcher")}
# Super+Space is Start's own Find view, like Super+F, not a separate launcher program.
SEARCH = _COMMAND_PREFIX + "search"
EMOJI = "ricebowl de emoji"
_MOVED = {"W-l": ("W-l", LOCK_COMMAND)}
# Base-rc bind Luna replaces on the same key (restored on disable).
_REPLACED = {"Print": "ricebowl de shot --clipboard"}
CONTROL_PANEL = "ricebowl de settings --luna"
DISPLAY_SETTINGS = "ricebowl de settings --luna --page displays"
# P1-7: Print saves the screen to Bildschirmfotos and copies it; Alt+Print
# is the window shot (a slurp-picked rectangle on labwc 0.7, see capture.py).
SCREENSHOT = "ricebowl de screenshot"
SCREENSHOT_WINDOW = "ricebowl de screenshot --window"
# P1-5: the keyboard-layout switch key (next layout of this session only).
LAYOUT_KEY = "C-A-k"
LAYOUT_CYCLE = "ricebowl de keyboard --cycle"
# Installed task managers, in order of preference (fixed executable names).
# Taskotto first: it follows the active rice (Task Manager / Activity Monitor).
TASK_MANAGERS = ("taskotto", "gnome-system-monitor", "xfce4-taskmanager", "mate-system-monitor", "lxtask")

# User-configurable session hotkeys: (id, label, default_key, kind, target)
# kind is "ipc" (RicePlate --desktop-command), "exec" (command string),
# "helper" (a ``helpers`` id: the validated terminal/launcher mapping),
# "foreach" (labwc ForEach action), "snap" (labwc SnapToEdge direction) or
# "task-manager".
CONFIGURABLE_HOTKEYS: tuple[tuple[str, str, str, str, str], ...] = (
    ("start-menu", "Open Start Menu", "C-Escape", "ipc", "start-menu"),
    ("start-super", "Open Start Menu (Super)", "Super_L", "ipc", "start-menu"),
    ("show-desktop", "Show Desktop", "W-d", "ipc", "show-desktop"),
    ("explorer", "Open Explorer / Files", "W-e", "ipc", "explorer"),
    ("run", "Run Dialog", "W-r", "ipc", "run"),
    ("search", "Search", "W-f", "ipc", "search"),
    ("lock", "Lock Screen", "W-l", "exec", LOCK_COMMAND),
    ("terminal", "Open Terminal", "W-Return", "helper", "terminal"),
    ("launcher", "App Launcher", "W-space", "exec", SEARCH),
    ("emoji", "Emoji & Symbols", "W-period", "exec", EMOJI),
    ("minimize-all", "Minimize All Windows", "W-m", "foreach", "Iconify"),
    ("restore-all", "Restore Minimized Windows", "W-S-m", "foreach", "Focus"),
    ("control-panel", "Control Panel", "W-Pause", "exec", CONTROL_PANEL),
    ("screenshot", "Screenshot (Screen)", "Print", "exec", SCREENSHOT),
    ("screenshot-window", "Screenshot (Window)", "A-Print", "exec", SCREENSHOT_WINDOW),
    ("layout-cycle", "Switch Keyboard Layout", LAYOUT_KEY, "exec", LAYOUT_CYCLE),
    ("task-manager", "Task Manager", "C-S-Escape", "task-manager", ""),
    ("snap-left", "Snap Window to Left Half", "W-Left", "snap", "left"),
    ("snap-right", "Snap Window to Right Half", "W-Right", "snap", "right"),
    ("snap-up", "Snap Window to Top Half", "W-Up", "snap", "up"),
    ("snap-down", "Snap Window to Bottom Half", "W-Down", "snap", "down"),
)
# labwc 0.7.1 SnapToEdge directions we bind (never an arbitrary string).
SNAP_DIRECTIONS = ("left", "right", "up", "down")
_SNAP_KEYS = tuple(entry[2] for entry in CONFIGURABLE_HOTKEYS if entry[3] == "snap")
_HOTKEY_IDS = {entry[0] for entry in CONFIGURABLE_HOTKEYS}
_DEFAULT_BY_KEY = {
    ("ipc", req): hid for hid, _lbl, _def, kind, req in CONFIGURABLE_HOTKEYS if kind == "ipc"
}
_VALID_MODS = {"C", "A", "S", "W", "M"}
_KEYSYM_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def validate_labwc_key(key: str) -> str:
    """Validate and normalize a labwc keybind string (empty = disabled)."""
    cleaned = key.strip()
    if not cleaned:
        return ""
    parts = cleaned.split("-")
    mods, keysym = parts[:-1], parts[-1]
    if not _KEYSYM_RE.fullmatch(keysym):
        raise ValueError(f"Invalid key name: {cleaned!r}")
    seen: list[str] = []
    for mod in mods:
        up = mod.upper()
        if up not in _VALID_MODS:
            raise ValueError(f"Unsupported modifier {mod!r} in {cleaned!r} (use C, A, S, W, M)")
        if up in seen:
            raise ValueError(f"Duplicate modifier {up!r} in {cleaned!r}")
        seen.append(up)
    return "-".join([*seen, keysym])


def hotkeys_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    raw = env.get("XDG_CONFIG_HOME")
    base = Path(raw) if raw and os.path.isabs(raw) else Path.home() / ".config"
    return base / "ricebowl" / "hotkeys.json"


def load_overrides(env: Mapping[str, str] | None = None) -> dict[str, str]:
    path = hotkeys_path(env)
    try:
        if not path.is_file() or path.stat().st_size > 32_768:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    for hid, raw_key in data.items():
        if hid in _HOTKEY_IDS and isinstance(raw_key, str):
            try:
                out[hid] = validate_labwc_key(raw_key)
            except ValueError:
                continue
    return out


def save_overrides(overrides: Mapping[str, str],
                   env: Mapping[str, str] | None = None) -> Path:
    normalized: dict[str, str] = {}
    for hid, _label, default_key, _kind, _target in CONFIGURABLE_HOTKEYS:
        if hid in overrides:
            key = validate_labwc_key(overrides[hid])
            if key != default_key:
                normalized[hid] = key
    # Check for conflicts among all active bindings.
    used: dict[str, str] = {}
    for hid, label, default_key, _kind, _target in CONFIGURABLE_HOTKEYS:
        effective = normalized.get(hid, default_key)
        if not effective:
            continue
        if effective in used:
            raise ValueError(
                f"Keybind conflict: {effective} is assigned to both "
                f"{used[effective]} and {label}"
            )
        used[effective] = label
    path = hotkeys_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hotkeys-", suffix=".tmp", dir=str(path.parent))
    try:
        os.chmod(tmp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(normalized, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def snapshot(env: Mapping[str, str] | None = None,
             which: Callable[[str], str | None] = shutil.which) -> list[dict[str, Any]]:
    overrides = load_overrides(env)
    has_tm = task_manager(which) is not None
    rows: list[dict[str, Any]] = []
    for hid, label, default_key, kind, helper_id in CONFIGURABLE_HOTKEYS:
        rows.append({
            "id": hid,
            "label": label,
            "default": default_key,
            "key": overrides.get(hid, default_key),
            "available": (has_tm if kind == "task-manager" else
                          helpers.resolve(helper_id, env=env, which=which).ok
                          if kind == "helper" else True),
        })
    return rows


def apply_live(env: Mapping[str, str] | None = None,
               which: Callable[[str], str | None] = shutil.which) -> bool:
    """Re-render the disposable session rc.xml and ask running labwc to reload."""
    env = os.environ if env is None else env
    cfg_dir = env.get("RICEBOWL_DE_SESSION_CONFIG")
    if not cfg_dir:
        return False
    rc_path = Path(cfg_dir) / "rc.xml"
    if not rc_path.is_file():
        return False
    from . import energy_policy, shell_keys
    if shell_keys.live_rice(env) not in (None, "luna"):
        return False  # another rice is on screen; its keys stay its own
    power_button = "ask"
    try:
        power_button = energy_policy.load()[0]["power_button"]
    except Exception:
        pass
    overrides = load_overrides(env)
    updated = render(
        rc_path.read_text(encoding="utf-8"),
        enabled=True,
        which=which,
        power_button=power_button,
        overrides=overrides,
    )
    rc_path.write_text(updated, encoding="utf-8")
    labwc_bin = which("labwc")
    if labwc_bin:
        subprocess.run(
            [labwc_bin, "--reconfigure"],
            env=dict(env),
            check=False,
            timeout=4,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return True


def apply_overrides(overrides: Mapping[str, str],
                    env: Mapping[str, str] | None = None,
                    which: Callable[[str], str | None] = shutil.which) -> bool:
    """Validate, persist to ~/.config/ricebowl/hotkeys.json, and reconfigure live labwc."""
    save_overrides(overrides, env=env)
    return apply_live(env=env, which=which)


def _execute(key: str, command: str) -> ET.Element:
    binding = ET.Element("keybind", key=key)
    if key in ("Super_L", "Super_R"):
        binding.set("onRelease", "yes")
    ET.SubElement(binding, "action", name="Execute", command=command)
    return binding


def _for_each(key: str, action: str) -> ET.Element:
    binding = ET.Element("keybind", key=key)
    then = ET.SubElement(ET.SubElement(binding, "action", name="ForEach"), "then")
    ET.SubElement(then, "action", name=action)
    return binding


def _snap(key: str, direction: str) -> ET.Element:
    if direction not in SNAP_DIRECTIONS:
        raise ValueError(f"Unsupported SnapToEdge direction: {direction!r}")
    binding = ET.Element("keybind", key=key)
    ET.SubElement(binding, "action", name="SnapToEdge", direction=direction)
    return binding


def _none(key: str) -> ET.Element:
    binding = ET.Element("keybind", key=key)
    ET.SubElement(binding, "action", name="None")
    return binding


def task_manager(which: Callable[[str], str | None] = shutil.which) -> str | None:
    return next((name for name in TASK_MANAGERS if which(name)), None)


def power_key(power_button: str) -> list[ET.Element]:
    """XF86PowerOff per the owner's energy policy; never an immediate power off."""
    from .energy_policy import power_key_command
    command = power_key_command({"power_button": power_button})
    return [] if command is None else [_execute("XF86PowerOff", command)]


def bindings(which: Callable[[str], str | None] = shutil.which,
             power_button: str = "ask",
             overrides: Mapping[str, str] | None = None) -> list[ET.Element]:
    """Every binding the Luna session gets on this host, in a fixed order."""
    if overrides is None:
        overrides = load_overrides()
    result: list[ET.Element] = []
    for key, request in _SHORTCUTS:
        hid = "start-super" if key == "Super_L" else _DEFAULT_BY_KEY.get(("ipc", request))
        effective = overrides.get(hid, key) if hid else key
        if effective:
            result.append(_execute(effective, _COMMAND_PREFIX + request))
    for hid, _label, default_key, kind, target in CONFIGURABLE_HOTKEYS:
        if kind == "ipc":
            continue
        effective = overrides.get(hid, default_key)
        if not effective:
            continue
        if kind == "exec":
            result.append(_execute(effective, target))
        elif kind == "helper":
            result.append(_execute(effective, helpers.helper_command(target, which=which)))
        elif kind == "foreach":
            result.append(_for_each(effective, target))
        elif kind == "snap":
            result.append(_snap(effective, target))
        elif kind == "task-manager":
            manager = task_manager(which)
            if manager is not None:
                result.append(_execute(effective, manager))
    result += [_execute("XF86Tools", CONTROL_PANEL), _execute("XF86Display", DISPLAY_SETTINGS)]
    used = {element.get("key") for element in result}
    # A snap key the owner moved or switched off must not fall back to labwc's own.
    result += [_none(key) for key in (*MASKED_DEFAULTS, *_SNAP_KEYS) if key not in used]
    return result + power_key(power_button)


def _normal(element: ET.Element) -> bytes:
    """Serialization without whitespace text/tails (pretty-printing safe)."""
    copy = ET.fromstring(ET.tostring(element))
    for node in copy.iter():
        node.tail = None
        if node.text is not None and not node.text.strip():
            node.text = None
    return ET.tostring(copy)


_LUNA_COMMANDS = {
    CONTROL_PANEL,
    DISPLAY_SETTINGS,
    SCREENSHOT,
    SCREENSHOT_WINDOW,
    LAYOUT_CYCLE,
    EMOJI,
    *TASK_MANAGERS,
}


def _is_luna_override(binding: ET.Element) -> bool:
    for action in binding.findall("action"):
        if action.get("name") == "Execute":
            cmd = action.get("command", "")
            if cmd.startswith(_COMMAND_PREFIX) or cmd in _LUNA_COMMANDS:
                return True
    return False


def _owned() -> set[bytes]:
    """Every exact binding this module may have written, on any host."""
    owned = bindings(lambda _name: None, overrides={})
    owned += bindings(lambda _name: None)
    owned += [_execute("C-S-Escape", name) for name in TASK_MANAGERS]
    owned += [_none(key) for key in _SNAP_KEYS]
    overrides = load_overrides()
    for hid, _label, default_key, kind, target in CONFIGURABLE_HOTKEYS:
        if kind == "helper":  # whichever program the table chose on any past host
            for key in {default_key, overrides.get(hid, default_key)} - {""}:
                owned += [_execute(key, command) for command in helpers.known_commands(target)]
    for choice in ("ask", "suspend"):
        owned += power_key(choice)
    return {_normal(element) for element in owned}


def _root(source: str) -> ET.Element:
    if len(source) > 65_536:
        raise ValueError("Private labwc rc.xml exceeds maximum size")
    root = ET.fromstring(source)
    if root.tag != "labwc_config":
        raise ValueError("Unexpected labwc XML document")
    return root


def _keyboard(root: ET.Element) -> ET.Element | None:
    """The single ``<keyboard>`` section; stray extra ones are folded into it.

    labwc reads one keyboard section, so binds left in a second one (older
    generators appended a second block) would be dropped or shadowed.
    """
    sections = root.findall("keyboard")
    for extra in sections[1:]:
        sections[0].extend(list(extra))
        root.remove(extra)
    return sections[0] if sections else None


def _moved_commands(which: Callable[[str], str | None] | None = None) -> dict[str, str]:
    """Base-rc Super binds Luna re-keys, with their current command."""
    moved = {old: command for old, (_new, command) in _MOVED.items()}
    for old, (_new, hid) in _MOVED_HELPER.items():
        moved[old] = helpers.helper_command(hid, which=which)
    return moved


def _is_moved_base(binding: ET.Element) -> bool:
    """A base-rc Super+Return/space bind, whatever program the table put there."""
    for old, (_new, hid) in _MOVED_HELPER.items():
        if binding.get("key") == old and any(
                _normal(binding) == _normal(_execute(old, command))
                for command in helpers.known_commands(hid)):
            return True
    return False


def _base_exact() -> set[bytes]:
    """Exact bindings shared with the baseline rc.xml (not Luna-exclusive)."""
    shared = [_execute(old, command) for old, (_new, command) in _MOVED.items()]
    for old, (_new, hid) in _MOVED_HELPER.items():
        shared += [_execute(old, cmd) for cmd in helpers.known_commands(hid)]
    return {_normal(element) for element in shared}


def _remove_owned(root: ET.Element) -> bool:
    keyboard = _keyboard(root)
    if keyboard is None:
        return False
    owned = _owned()
    base = _base_exact()
    nodes = list(keyboard.findall("keybind"))
    exclusive = [
        binding for binding in nodes
        if (_normal(binding) in owned and _normal(binding) not in base)
        or _is_luna_override(binding)
    ]
    if not exclusive:
        return False
    for binding in nodes:
        if _normal(binding) in owned or _is_luna_override(binding):
            keyboard.remove(binding)
    # Restore base-rc bindings that Luna owned/replaced.
    for old, command in _moved_commands().items():
        if not any(b.get("key") == old for b in keyboard.findall("keybind")):
            keyboard.append(_execute(old, command))
    for key, command in _REPLACED.items():
        if not any(b.get("key") == key for b in keyboard.findall("keybind")):
            keyboard.append(_execute(key, command))
    return True


def without_shortcuts(source: str) -> str:
    """Remove only our exact bindings; preserve unrelated user/session settings."""
    root = _root(source)
    merged = len(root.findall("keyboard")) > 1
    if not _remove_owned(root) and not merged:
        return source
    return ET.tostring(root, encoding="unicode")


def render(source: str, enabled: bool,
           which: Callable[[str], str | None] = shutil.which,
           power_button: str = "ask",
           overrides: Mapping[str, str] | None = None) -> str:
    """Compile the Luna bindings into an already private, validated labwc rc.

    This is idempotent; any previous RicePlate hotkeys are removed first.
    Disabled profiles get the original labwc defaults, never dead IPC actions.
    """
    if not enabled:
        return without_shortcuts(source)
    root = _root(source)
    _remove_owned(root)
    keyboard = _keyboard(root)
    if keyboard is None:
        keyboard = ET.SubElement(root, "keyboard")
    for old, (_new, command) in _MOVED.items():
        for binding in list(keyboard.findall("keybind")):
            if _normal(binding) == _normal(_execute(old, command)):
                keyboard.remove(binding)  # re-keyed to Ctrl+Alt
    for binding in list(keyboard.findall("keybind")):
        if _is_moved_base(binding):
            keyboard.remove(binding)
    for element in bindings(which, power_button, overrides=overrides):
        key = element.get("key")
        for binding in list(keyboard.findall("keybind")):
            if binding.get("key") == key:
                # This is a disposable RiceBowl-owned config, not the user's
                # ~/.config/labwc. The live controller keeps the exact baseline
                # for rollback and for switching away from Luna.
                keyboard.remove(binding)
        keyboard.append(element)
    return ET.tostring(root, encoding="unicode")


def commands(source: str) -> dict[str, str]:
    """Inspect the effective explicit keybinds (useful for UI and CI QA)."""
    keyboard = _keyboard(_root(source))
    if keyboard is None:
        return {}
    return {
        node.get("key", ""): action.get("command", "")
        for node in keyboard.findall("keybind")
        for action in node.findall("action")
        if action.get("name") == "Execute"
    }


def actions(source: str) -> dict[str, list[str]]:
    """Every keybind's action names, nested ones flattened (for QA)."""
    keyboard = _keyboard(_root(source))
    if keyboard is None:
        return {}
    return {node.get("key", ""): [action.get("name", "") for action in node.iter("action")]
            for node in keyboard.findall("keybind")}
