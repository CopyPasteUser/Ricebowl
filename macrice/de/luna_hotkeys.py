"""Private labwc XP Luna shortcuts routed to real native RicePlate actions.

Never installs global shortcuts, mutates ~/.config/labwc, or shells out. Only the
opt-in full native XP Luna session enables these fixed bindings. A Waybar
fallback and every other rice retain labwc's standard bindings. labwc 0.7.x
has no show-desktop action of its own, so C-A-d is unbound there.

Owner decision A (XP behaviour): a bare Super tap opens Start (``Super_L``;
labwc 0.7.1 has no release-only binds, so it fires on press) and the former
Super+letter shortcuts moved to Ctrl+Alt so no Super+letter combo is bound
and the press bind swallows nothing: C-A-e Explorer, C-A-r Run, C-A-l lock,
C-A-f Find. Every other Super combo conflicts with the press-fired Start bind
for the same reason and moves too: Super+D/M/Shift+M/Pause become
C-A-d/m/S-m/Pause, and the base rc's Super+L/Return/Space (lock, foot, fuzzel)
are re-keyed to C-A-l/Return/space for Luna (restored on disable).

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
* A-F3: labwc's default ``bemenu-run`` is masked with ``None`` (dead without
  bemenu; XP has no Alt+F3 binding).
* P0-3: labwc defaults that steal application keys (Alt+Arrows is browser
  Back/Forward and an editor/terminal word key) or collide with the press-fired
  Super (W-a maximize toggle, W-Arrows snap) are masked with ``None`` for Luna
  only; ``without_shortcuts`` removes the masks, restoring labwc's defaults.
"""
from __future__ import annotations

import shutil
import xml.etree.ElementTree as ET
from collections.abc import Callable

_COMMAND_PREFIX = "riceplate-native --desktop-command "
# labwc's documented keybind syntax: W = Super. Do not use recipe-provided
# executable strings or allow an arbitrary command to cross the IPC socket.
_SHORTCUTS = (
    ("C-A-d", "show-desktop"),
    ("C-A-e", "explorer"),
    ("C-A-r", "run"),
    ("C-Escape", "start-menu"),
    # Bare Super fires on press (labwc 0.7.1); safe because no W-<letter> bind
    # remains in this session (a held Super + other key still reaches clients).
    ("Super_L", "start-menu"),
    ("C-A-f", "search"),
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
MASKED_DEFAULTS = ("A-F3", "A-Left", "A-Right", "A-Up", "A-Down", "W-a",
                   "W-Left", "W-Right", "W-Up", "W-Down")
LOCK_COMMAND = "ricebowl de lock"
# Base-rc Super binds re-keyed for Luna: {base key: (Luna key, command)}.
_MOVED = {"W-l": ("C-A-l", LOCK_COMMAND), "W-Return": ("C-A-Return", "foot"),
          "W-space": ("C-A-space", "fuzzel")}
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
TASK_MANAGERS = ("gnome-system-monitor", "xfce4-taskmanager", "mate-system-monitor", "lxtask")


def _execute(key: str, command: str) -> ET.Element:
    binding = ET.Element("keybind", key=key)
    ET.SubElement(binding, "action", name="Execute", command=command)
    return binding


def _for_each(key: str, action: str) -> ET.Element:
    binding = ET.Element("keybind", key=key)
    then = ET.SubElement(ET.SubElement(binding, "action", name="ForEach"), "then")
    ET.SubElement(then, "action", name=action)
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
             power_button: str = "ask") -> list[ET.Element]:
    """Every binding the Luna session gets on this host, in a fixed order."""
    result = [_execute(key, _COMMAND_PREFIX + request) for key, request in _SHORTCUTS]
    result += [_execute(new, command) for new, command in _MOVED.values()]
    result += [_for_each("C-A-m", "Iconify"), _for_each("C-A-S-m", "Focus"),
               _execute("C-A-Pause", CONTROL_PANEL), _execute("XF86Tools", CONTROL_PANEL),
               _execute("XF86Display", DISPLAY_SETTINGS),
               _execute("Print", SCREENSHOT), _execute("A-Print", SCREENSHOT_WINDOW),
               _execute(LAYOUT_KEY, LAYOUT_CYCLE)]
    result += [_none(key) for key in MASKED_DEFAULTS]
    manager = task_manager(which)
    if manager is not None:
        result.append(_execute("C-S-Escape", manager))
    return result + power_key(power_button)


def _normal(element: ET.Element) -> bytes:
    """Serialization without whitespace text/tails (pretty-printing safe)."""
    copy = ET.fromstring(ET.tostring(element))
    for node in copy.iter():
        node.tail = None
        if node.text is not None and not node.text.strip():
            node.text = None
    return ET.tostring(copy)


def _owned() -> set[bytes]:
    """Every exact binding this module may have written, on any host."""
    owned = bindings(lambda _name: None)
    owned += [_execute("C-S-Escape", name) for name in TASK_MANAGERS]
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


def _remove_owned(root: ET.Element) -> bool:
    keyboard = _keyboard(root)
    if keyboard is None:
        return False
    owned = _owned()
    removed = False
    for binding in list(keyboard.findall("keybind")):
        if _normal(binding) in owned:
            keyboard.remove(binding)
            removed = True
    if removed:  # re-key the moved base binds back to their Super keys
        for old, (new, command) in _MOVED.items():
            if not any(b.get("key") == old for b in keyboard.findall("keybind")):
                keyboard.append(_execute(old, command))
        for key, command in _REPLACED.items():
            if not any(b.get("key") == key for b in keyboard.findall("keybind")):
                keyboard.append(_execute(key, command))
    return removed


def without_shortcuts(source: str) -> str:
    """Remove only our exact bindings; preserve unrelated user/session settings."""
    root = _root(source)
    merged = len(root.findall("keyboard")) > 1
    if not _remove_owned(root) and not merged:
        return source
    return ET.tostring(root, encoding="unicode")


def render(source: str, enabled: bool,
           which: Callable[[str], str | None] = shutil.which,
           power_button: str = "ask") -> str:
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
                keyboard.remove(binding)  # would fire together with the Super press
    for element in bindings(which, power_button):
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
