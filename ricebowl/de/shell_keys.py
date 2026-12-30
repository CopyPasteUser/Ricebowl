"""Keys every native rice shares, and the user's own shortcuts of Phantom and Cobalt.

Function-row keys, the power button and the masks for labwc defaults that take keys away
from programs are the same in every rice; Luna carries its own copy in ``luna_hotkeys``
because its keys are configurable one by one. Everything here only ever touches the private
labwc configuration of the RiceBowl session.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path

from . import energy_policy, luna_hotkeys, meridian_settings

# Same keys and shell commands as Luna's function row: one source, one behaviour.
FN_ROW = tuple((key, "riceplate-native --desktop-command " + request)
               for key, request in luna_hotkeys._SHORTCUTS if key.startswith("XF86"))
# riceplate-native presses these for a swipe with three fingers; no keyboard has them.
SWIPES = (("XF86Launch8", "left"), ("XF86Launch9", "right"))
# Alt+arrows is Back/Forward in browsers and file managers; Alt+F3 starts a tool that
# RiceBowl does not ship.
MASKED = ("A-F3", "A-Left", "A-Right", "A-Up", "A-Down")
POWER_KEY = "XF86PowerOff"
MARKER = meridian_settings.CUSTOM_SHORTCUT_MARKER
# Rices whose own shortcuts are kept here, with their name in messages.
CUSTOM_RICES = {"phantom": "Phantom", "win10": "Cobalt"}


def _commands(binding: ET.Element) -> list[str]:
    return [(action.get("command") or action.findtext("command") or "").strip()
            for action in binding.findall("action")]


def _execute(key: str, command: str) -> ET.Element:
    binding = ET.Element("keybind", key=key)
    ET.SubElement(ET.SubElement(binding, "action", name="Execute"), "command").text = command
    return binding


def _mask(key: str) -> ET.Element:
    # The explicit default keeps it apart from Luna's masks, which Luna removes on a switch.
    binding = ET.Element("keybind", key=key, onRelease="no")
    ET.SubElement(binding, "action", name="None")
    return binding


def _shared(cli: str) -> list[ET.Element]:
    rows = [_execute(key, command) for key, command in FN_ROW]
    rows += [_execute("XF86Tools", f"{cli} de settings"),
             _execute("XF86Display", f"{cli} de settings --page displays"),
             _execute("W-v", f"{cli} de clip --clip-op gui")]
    power = energy_policy.power_key_command(energy_policy.load()[0])
    if power:
        rows.append(_execute(POWER_KEY, power.replace("ricebowl de", f"{cli} de", 1)))
    rows += [_swipe(key, to) for key, to in SWIPES]
    return rows + [_mask(key) for key in MASKED]


def _swipe(key: str, to: str) -> ET.Element:
    binding = ET.Element("keybind", key=key)
    ET.SubElement(binding, "action", name="GoToDesktop", to=to, wrap="no")
    return binding


_SHARED_KEYS = {key for key, _command in FN_ROW} | {"XF86Tools", "XF86Display", "W-v", POWER_KEY,
                *(key for key, _to in SWIPES), *MASKED}


def _is_ours(binding: ET.Element, rice: str) -> bool:
    if any(command.startswith(MARKER) for command in _commands(binding)):
        return rice in CUSTOM_RICES  # Meridian keeps its own list
    return binding.get("key") in _SHARED_KEYS


def apply(keyboard: ET.Element, rice: str, env: Mapping[str, str] | None = None) -> None:
    """Add the shared keys and the user's own shortcuts wherever the key is still free."""
    from . import window_chrome

    custom = load_custom(rice, env) if rice in CUSTOM_RICES else []
    for binding in list(keyboard.findall("keybind")):
        if _is_ours(binding, rice):
            keyboard.remove(binding)
    used = {binding.get("key") for binding in keyboard.findall("keybind")}
    rows = [_execute(item["key"], MARKER + item["command"]) for item in custom]
    for binding in rows + _shared(window_chrome._ricebowl_cli()):
        key = binding.get("key")
        if rice == "meridian" and key == "W-v":
            continue
        if key not in used:
            used.add(key)
            keyboard.append(binding)
    if rice == "phantom":
        window_chrome._add_super_cancel(keyboard)


def reserved(rice: str) -> set[str]:
    """Keys the rice itself uses; the function row and Alt+arrows may be replaced."""
    from . import window_chrome

    base = (Path(__file__).parent / "resources/labwc/rc.xml").read_text(encoding="utf-8")
    keyboard = ET.fromstring(base).find("keyboard")
    assert keyboard is not None
    window_chrome.apply_rice_keybinds(keyboard, rice)
    return {binding.get("key", "") for binding in keyboard.findall("keybind")}


def _file(rice: str, env: Mapping[str, str] | None, *, create: bool = False) -> Path:
    if rice not in CUSTOM_RICES:
        raise ValueError(f"No own shortcuts for {rice}")
    directory = meridian_settings._config_dir(env, create=create)
    if directory is None:
        raise RuntimeError("Owner-private RiceBowl config directory is unavailable")
    return directory / f"{rice}-custom-shortcuts.json"


def load_custom(rice: str, env: Mapping[str, str] | None = None) -> list[dict[str, str]]:
    """The saved shortcuts; a missing or invalid file gives none."""
    try:
        data = meridian_settings._read_private_json(_file(rice, env))
        if not data or data.get("version") != 1:
            return []
        return meridian_settings._clean_custom_shortcuts(
            data.get("shortcuts"), reserved(rice), CUSTOM_RICES[rice])
    except (RuntimeError, ValueError):
        return []


def save_custom(rice: str, items: object,
                env: Mapping[str, str] | None = None) -> list[dict[str, str]]:
    """Validate, save owner-private and apply to the running session."""
    path = _file(rice, env, create=True)
    cleaned = meridian_settings._clean_custom_shortcuts(items, reserved(rice), CUSTOM_RICES[rice])
    meridian_settings._write_private_json(path, {"version": 1, "shortcuts": cleaned})
    refresh_live(env)
    return cleaned


def live_rice(env: Mapping[str, str] | None = None) -> str | None:
    """The rice whose keys the running session uses now, from its private configuration."""
    from . import ten_chrome, window_chrome

    name = window_chrome._session_rc_theme_name(os.environ if env is None else env)
    return {window_chrome.PHANTOM_THEME_NAME: "phantom", ten_chrome.THEME_NAME: "win10",
            window_chrome.LUNA_THEME_NAME: "luna", window_chrome.MERIDIAN_THEME_NAME: "meridian",
            window_chrome.MERIDIAN_DARK_THEME_NAME: "meridian"}.get(name or "")


def refresh_live(env: Mapping[str, str] | None = None) -> bool:
    """Rebuild these keys in the running session, whichever rice it shows."""
    source = os.environ if env is None else env
    rice = live_rice(source)
    if rice == "luna":
        return luna_hotkeys.apply_live(source)
    if rice == "meridian":
        return meridian_settings.apply_shortcuts_live(source)
    if rice is None:
        return False
    path = Path(source["RICEBOWL_DE_SESSION_CONFIG"]) / "rc.xml"
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8"))
        keyboard = root.find("keyboard")
        if keyboard is None:
            return False
        apply(keyboard, rice, source)
        write_rc(path, ET.tostring(root, encoding="unicode"))
    except (OSError, ET.ParseError):
        return False
    return True


def write_rc(path: Path, text: str) -> None:
    """Replace the private rc.xml in one step and let the running labwc read it."""
    temporary = path.with_name(".rc.xml.tmp")
    temporary.unlink(missing_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(temporary, flags, 0o600), "w", encoding="utf-8") as stream:
        stream.write(text)
    os.replace(temporary, path)
    labwc = shutil.which("labwc")
    if labwc:
        try:
            subprocess.run([labwc, "--reconfigure"], check=False, timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.SubprocessError:
            pass  # the file is saved; the next login uses it
