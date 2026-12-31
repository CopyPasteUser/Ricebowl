"""The "Input" page of the settings: one place for keyboard, mouse and the rest.

Every rice has the same parts and draws them its own way (``input_view``). The page ids
that used to be pages of their own (``keyboard``, ``trackpad``, ...) stay valid
as deep links and open the page on the right tab. Pure data, no GTK import.
"""
from __future__ import annotations

PAGE = "input"
TITLE = "Input"
DESCRIPTION = "Keyboard, mouse, touchpad, controller and shortcuts"

# key, title, words people search for (English and German)
_TABS = (
    ("keyboard", "Keyboard", "typing repeat layout modifier tastatur tippen wiederholung"),
    ("mouse", "Mouse", "pointer speed scroll trackpoint maus zeiger mauszeiger"),
    ("touchpad", "Touchpad", "trackpad tap scroll gestures swipe gesten wischen tippen"),
    ("controller", "Controller",
     "gamecontroller gamepad joystick xbox playstation dualshock dualsense nintendo switch"),
    ("touch", "Touchscreen", "tablet rotate rotation on-screen keyboard drehen bildschirmtastatur"),
    ("shortcuts", "Shortcuts",
     "keybinds hotkeys keyboard shortcuts tastenkombinationen tastenkürzel kürzel"),
)
TABS: tuple[tuple[str, str], ...] = tuple((key, title) for key, title, _words in _TABS)

KEYWORDS = "hardware devices eingabe eingabegeräte " + " ".join(
    f"{title.casefold()} {words}" for _key, title, words in _TABS)

# Values of ``preferences`` on each tab. Natural scrolling counts for both devices.
OPTIONS: dict[str, tuple[str, ...]] = {
    "keyboard": ("repeat_rate", "repeat_delay"),
    "mouse": ("pointer_speed", "trackpoint_speed", "natural_scroll"),
    "touchpad": ("touchpad_speed", "natural_scroll", "tap_to_click", "disable_while_typing"),
}

LINKS: dict[str, str] = {
    "keyboard": "keyboard", "mouse": "mouse", "touchpad": "touchpad", "trackpad": "touchpad",
    "controller": "controller", "touch": "touch", "keybinds": "shortcuts",
}

# Windows 10 has no tabs: its sidebar lists one page per device.
WIN10_SECTIONS = (
    ("keyboard", "Keyboard", "Key repeat and layout"),
    ("mouse", "Mouse", "Pointer speed and scrolling"),
    ("touchpad", "Touchpad", "Speed, tapping and gestures"),
    ("controller", "Controller", "Game controller as mouse and keyboard"),
    ("touch", "Touchscreen", "Screen rotation and on-screen keyboard"),
    ("keybinds", "Keyboard shortcuts", "Shortcuts of this rice and your own"),
)
WIN10_PAGES = tuple(key for key, _title, _description in WIN10_SECTIONS)
WIN10_KEYWORDS = {page: next(words for key, _title, words in _TABS if key == LINKS[page])
                  for page in WIN10_PAGES}



def resolve(page: str) -> str:
    """The page that shows ``page``: ``input`` for one of its tabs, else unchanged."""
    return PAGE if page in LINKS else page


def tab_for(query: str) -> str | None:
    """The tab a search is about; None when no single tab has every word."""
    words = query.casefold().split()
    if not words:
        return None
    return next((key for key, title, known in _TABS
                 if all(any(entry.startswith(word) for entry in
                            f"{title} {known}".casefold().split()) for word in words)), None)
