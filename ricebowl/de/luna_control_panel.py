"""P2-6: XP-style Control Panel presentation for the Luna rice only.

Pure data and logic, no GTK import: the task-pane boxes, the property
sheets (tabs, one per Control Panel page), the Alt+letter mnemonic planner,
the Power Options "plugged in / on batteries" grid and the Luna-only
stylesheet. The selected task-pane entry is not bold (it is wider, which
widened the pane on pages with a long German word). ``settings.py``
builds the widgets; every control on a tab is still the same real,
service-backed control of the page (tabs only regroup them).

English strings are msgids of ``ui_catalog`` (German under ``de``).
"""

from __future__ import annotations

from typing import Iterable, Sequence

from . import input_tabs, ricepop_i18n

# Property sheets: page -> (accessible sheet title, tabs, section -> tab).
# Sections are the msgids the page passes to ``_text(..., css="ricespice-section")``.
# A section that is not listed (e.g. a monitor or device name) stays on the
# tab of the last listed section before it, or on the first tab.
PROPERTY_SHEETS: dict[str, dict] = {
    "displays": {
        "title": "Display Properties",
        "tabs": (("settings", "Settings"), ("desktop", "Desktop"), ("layout", "Saved layout")),
        "sections": {
            "Desktop wallpaper": "desktop",
            "Saved monitor layout": "layout",
        },
    },
    "audio": {
        "title": "Sounds and Audio Devices Properties",
        "tabs": (("volume", "Volume"), ("devices", "Audio"), ("sounds", "Sounds"), ("media", "Media")),
        "sections": {
            "Master volume": "volume",
            "Volume and output per application": "volume",
            "Playback and recording devices": "devices",
            "Sound effects": "sounds",
            "Now playing": "media",
        },
    },
    "input": {
        "title": "Input Properties",
        # The shortcuts have a sheet of their own ("keybinds").
        "tabs": tuple(tab for tab in input_tabs.TABS if tab[0] != "shortcuts"),
        "sections": {
            "Game controller": "controller",
            "Touch and rotation": "touch",
            "Touchpad gestures": "touchpad",
            "Mouse pointer speed": "mouse",
            "Touchpad pointer speed": "touchpad",
            "TrackPoint pointer speed": "mouse",
            "Keyboard repeats per second": "keyboard",
            "Keyboard repeat delay (ms)": "keyboard",
        },
    },
    "power": {
        "title": "Power Options Properties",
        "tabs": (("schemes", "Power Schemes"), ("game", "Game mode"), ("advanced", "Advanced")),
        "sections": {
            "Energy profile": "schemes",
            "Game mode": "game",
            "Settings for this power scheme": "schemes",
            "When the computer is idle": "advanced",
            "When the lid or power button is used": "advanced",
            "Lock or stand by now": "advanced",
        },
    },
    "timezone": {
        "title": "Date and Time Properties",
        "tabs": (("datetime", "Date & Time"), ("zone", "Time Zone")),
        "sections": {
            "Date and time": "datetime",
            "Automatic clock synchronization": "datetime",
            "Set local system date and time": "datetime",
            "Search for a timezone": "zone",
        },
    },
    "appearance": {
        "title": "Themes and Appearance",
        "tabs": (("theme", "Themes"), ("desktop", "Desktop Icons"), ("options", "Options")),
        "sections": {
            "Desktop design": "theme",
            "Desktop theme": "theme",
            "Icon theme": "theme",
            "System desktop icons": "desktop",
            "App shortcuts on Desktop": "desktop",
            "Desktop background": "options",
            "Terminal": "options",
            "Browser": "options",
            "Graphics & Memory Mode": "options",
        },
    },
    "region": {
        "title": "Regional and Language Options",
        "tabs": (("regional", "Regional Options"), ("languages", "Languages")),
        "sections": {
            "Language and locale": "regional",
            "Keyboard layout for this session": "languages",
            "System-wide keyboard layout (all sessions)": "languages",
        },
    },
    # Second pass (6 December): the remaining pages. A page whose settings each
    # apply through their own button keeps those buttons in its group boxes and
    # shows a disabled "Apply" that says so; pages with one save (notifications
    # appearance, keyboard shortcuts, default printer, accessibility) use it as
    # their Apply, like the first seven.
    "network": {
        "title": "Network Connections",
        "tabs": (("wifi", "Wireless"), ("profiles", "Connections"), ("vpn", "VPN"),
                 ("firewall", "Firewall"), ("advanced", "Advanced")),
        "sections": {
            "Firewall": "firewall",
            "Wi-Fi radio": "wifi",
            "Visible networks": "wifi",
            "VPN": "vpn",
            "Saved Ethernet and Wi-Fi profiles": "profiles",
            "Enterprise Wi-Fi and VPN enrollment": "advanced",
            "Advanced network tools": "advanced",
        },
    },
    "bluetooth": {
        "title": "Bluetooth Devices Properties",
        "tabs": (("devices", "Devices"), ("adapter", "Options")),
        "sections": {
            "Known devices": "devices",
            "Bluetooth adapter": "adapter",
        },
    },
    "notifications": {
        "title": "Notification Properties",
        "tabs": (("general", "General"), ("appearance", "Appearance")),
        # The inbox and appearance headings come from ricepop_i18n in either
        # language; they are added below (``_ricepop_sections``).
        "sections": {"Notification service": "general"},
    },
    "users": {
        "title": "User Account Properties",
        # A fingerprint reader is optional hardware: its section sits under Password
        # instead of having a tab of its own (owner, 19.12.).
        "tabs": (("account", "Account"), ("picture", "Picture"), ("password", "Password")),
        "sections": {
            "Account picture": "picture",
            "Password": "password",
            "Fingerprint": "password",
        },
    },
    "updates": {
        "title": "Automatic Updates Properties",
        "tabs": (("pending", "Updates"), ("firmware", "Firmware"), ("install", "Automatic Updates"), ("software", "Software")),
        "sections": {
            "System updates": "pending",
            "Firmware": "firmware",
            "Automatic Updates": "install",
            "Install software": "software",
            "Update history": "software",
        },
    },
    "printers": {
        "title": "Printers and Faxes Properties",
        "tabs": (("printers", "Printers"), ("hardware", "Hardware")),
        "sections": {
            "Installed printers": "printers",
            "Safely Remove Hardware": "hardware",
        },
    },
    "defaults": {
        "title": "Default Programs Properties",
        "tabs": (("web", "Web and e-mail"), ("files", "Files and terminal"), ("media", "Documents and media"),
                 ("startup", "Startup")),
        "sections": {
            "Programs that start at login": "startup",
            "Web browser": "web",
            "E-mail": "web",
            "File manager": "files",
            "Terminal": "files",
            "Text editor": "media",
            "PDF reader": "media",
            "Image viewer": "media",
            "Music player": "media",
            "Video player": "media",
            "Archive manager": "media",
            "Calendar": "media",
        },
    },
    "keybinds": {
        "title": "Keyboard Shortcuts Properties",
        "tabs": (("shortcuts", "Shortcuts"),),
        "sections": {
            "About shortcut syntax": "shortcuts",
            "Session shortcuts": "shortcuts",
        },
    },
    "help": {
        "title": "Help and Support Center",
        "tabs": (("start", "Start menu"), ("tools", "Tools and settings")),
        "sections": {
            "Start menu": "start",
            "Screenshot tools": "tools",
            "Open a settings page": "tools",
        },
    },
    "taskbar": {
        "title": "Taskbar and Start Menu Properties",
        # Clock and behavior share the first tab (like XP's Taskbar tab): an
        # "unavailable" message of either must not sit on a tab nobody opened.
        "tabs": (("taskbar", "Taskbar"), ("quicklaunch", "Quick Launch"), ("related", "Related")),
        "sections": {
            "Taskbar behavior": "taskbar",
            "Clock": "taskbar",
            "Quick Launch programs": "quicklaunch",
            "Related controls": "related",
        },
    },
    "accessibility": {
        "title": "Accessibility Options",
        "tabs": (("display", "Display"), ("reader", "Screen reader")),
        "sections": {
            "Cursor size (theme dependent)": "display",
            "GTK text scale (GTK apps only)": "display",
            "Screen reader": "reader",
        },
    },
}

_RICEPOP_TEXTS: set[str] = set()


def _ricepop_sections() -> None:
    sections = PROPERTY_SHEETS["notifications"]["sections"]
    for catalog in (ricepop_i18n._EN, ricepop_i18n._DE):
        sections[catalog["inbox_title"]] = "general"
        sections[catalog["appearance_title"]] = "appearance"
        _RICEPOP_TEXTS.update((catalog["inbox_title"], catalog["appearance_title"]))


_ricepop_sections()

# Power Options grid (Luna): one row per timeout, one column per power source.
# Keys are the real ``energy_policy`` fields; the battery column only takes
# effect when the session starts on battery (see ``energy_policy.idle_arguments``).
POWER_COLUMNS = ("Plugged in", "Running on batteries")
POWER_GRID = (
    ("Turn off the screen after", "screen_off_s", "battery_screen_off_s"),
    ("Stand by after", "suspend_idle_s", "battery_suspend_idle_s"),
)

# Property-sheet button row (OK / Cancel / the page's Apply) and group boxes.
# Tooltips say what each button really does; nothing here fakes an apply.
OK_TIP = ("Close this page. Pending changes are applied first; settings that "
          "were applied earlier stay applied.")
CANCEL_TIP = ("Close this page without applying pending changes. Settings that "
              "were already applied stay applied.")
APPLY_NONE_TIP = ("Nothing to apply here: each setting on this page takes effect "
                  "when you change it or press its own button.")
APPLY_IDLE_TIP = "Nothing to apply yet: change a setting first."
# Drop-downs take their natural width (at least this many pixels), they are
# never stretched across the pane.
COMBO_MIN_WIDTH = 200
# Smallest height of a property-sheet tab before it scrolls inside the sheet.
SHEET_MIN_HEIGHT = 120
# The page's own commit label wraps at this many characters (long German labels).
COMMIT_WRAP_CHARS = 22

# The first task-pane box; the page groups (LUNA_GROUPS) follow as boxes.
TASK_PANE_TITLE = "Control Panel"


def sheet_for(page: str) -> dict | None:
    return PROPERTY_SHEETS.get(page)


def tab_labels(page: str) -> tuple[str, ...]:
    sheet = PROPERTY_SHEETS[page]
    return tuple(label for _key, label in sheet["tabs"])


def assign_sheet_tabs(page: str, items: Sequence[tuple[str, str | None]],
                      start: str | None = None) -> list[str]:
    """Destination of each newly packed widget of a property-sheet page.

    ``items`` are ``(kind, msgid)`` with kind ``section`` (msgid = its text),
    ``divider`` (belongs to the following section), ``above`` (stays above the
    tabs), ``footer`` (sheet-wide buttons below the tabs) or ``item``.
    Returns a tab key, ``"above"`` or ``"footer"`` per item. ``start`` is the
    tab a batch continues on (default: the first tab).
    """
    sheet = PROPERTY_SHEETS[page]
    first = sheet["tabs"][0][0]
    current = start or first
    result = []
    for index, (kind, msgid) in enumerate(items):
        if kind in ("above", "footer"):
            result.append(kind)
            continue
        if kind == "section" and msgid in sheet["sections"]:
            current = sheet["sections"][msgid]
        elif kind == "divider" and index + 1 < len(items):
            nxt_kind, nxt_msgid = items[index + 1]
            if nxt_kind == "section" and nxt_msgid in sheet["sections"]:
                current = sheet["sections"][nxt_msgid]
        result.append(current)
    return result


def mnemonic_marks(labels: Sequence[str]) -> list[int | None]:
    """Index of the letter to underline in each label, with no letter used twice.

    Alt+letter must reach exactly one control of the property sheet, so the
    labels of one sheet (button row first, then the tabs) are planned together.
    A label takes the first letter of its first word that is still free, then
    the first free letter of any word; only ASCII letters are used (they are
    typeable on every layout). ``None`` means no free letter was left. Pure
    and deterministic: the same labels give the same marks in any run.
    """
    used: set[str] = set()
    marks: list[int | None] = []
    for label in labels:
        choice = None
        if "_" not in label:
            starts = [i for i, ch in enumerate(label)
                      if ch.isascii() and ch.isalpha() and (i == 0 or not label[i - 1].isalnum())]
            others = [i for i, ch in enumerate(label) if ch.isascii() and ch.isalpha()]
            choice = next((i for i in starts + others if label[i].lower() not in used), None)
        if choice is not None:
            used.add(label[choice].lower())
        marks.append(choice)
    return marks


def with_mnemonics(labels: Sequence[str]) -> list[str]:
    """``labels`` with an underscore before each planned mnemonic letter (GTK syntax)."""
    return [label if mark is None else label[:mark] + "_" + label[mark:]
            for label, mark in zip(labels, mnemonic_marks(labels))]


def tab_index(page: str, key: str) -> int:
    return [tab for tab, _label in PROPERTY_SHEETS[page]["tabs"]].index(key)


def stylesheet(base: bytes, luna_css: bytes, luna: bool) -> bytes:
    """The app's own CSS provider data: Luna rules only for the Luna rice."""
    return base + (luna_css + LUNA_P26_CSS if luna else b"")


def msgids() -> Iterable[str]:
    """Every user-visible string of this module (for the catalog test)."""
    yield TASK_PANE_TITLE
    yield from ("OK", "Cancel", "Apply", OK_TIP, CANCEL_TIP, APPLY_NONE_TIP, APPLY_IDLE_TIP)
    yield from POWER_COLUMNS
    for title, _ac, _battery in POWER_GRID:
        yield title
    for sheet in PROPERTY_SHEETS.values():
        yield sheet["title"]
        for _key, label in sheet["tabs"]:
            yield label
        yield from (text for text in sheet["sections"] if text not in _RICEPOP_TEXTS)


# XP task pane: blue gradient column with white-headed collapsible boxes;
# property sheets: XP tab strip with the orange hot-track line on the
# selected tab. Selectors are all under .ricespice-luna (the Control Panel
# window), so nothing leaks to other rices or other applications.
LUNA_P26_CSS = b"""
.ricespice-luna .luna-update-banner {
  background: #ffffff; border: 1px solid #aca899; padding: 8px 12px; margin-bottom: 4px;
}
.ricespice-luna .luna-update-status-bold { font-weight: bold; color: #003399; font-size: 13px; }
.ricespice-luna .luna-update-listbox {
  background: #ffffff;
  border-top: 1px solid #7f9db9; border-left: 1px solid #7f9db9;
  border-right: 1px solid #d4d0c8; border-bottom: 1px solid #d4d0c8;
  margin-bottom: 6px;
}
.ricespice-luna .luna-update-row { padding: 4px 8px; background: #ffffff; color: #1b222c; }
.ricespice-luna .luna-update-row-alt { background: #f3f6fc; }
.ricespice-luna .luna-update-pkg-name { font-weight: bold; color: #1b222c; }
.ricespice-luna .luna-update-pkg-ver { color: #5c6675; font-size: 11px; }
.ricespice-luna .luna-update-source {
  background: #e9effa; border: 1px solid #8ea8d9; color: #1c3f87;
  font-size: 10px; font-weight: bold; padding: 1px 5px; border-radius: 2px;
}
.ricespice-luna .luna-update-sec {
  background: #c9241b; color: #ffffff; font-size: 10px; font-weight: bold;
  padding: 1px 5px; border-radius: 2px;
}
.ricespice-luna .luna-side-scroll {
  background-image: linear-gradient(to bottom, #7ba2e7, #6375d6);
  border-right: 1px solid #5a6fc4;
}
.ricespice-luna .ricespice-nav {
  background: transparent; padding: 12px 12px 18px;
}
.ricespice-luna .luna-taskbox {
  margin-bottom: 12px; border-radius: 3px 3px 0 0;
}
.ricespice-luna .ricespice-nav button.luna-taskbox-header,
.ricespice-luna .ricespice-nav button.luna-taskbox-header:checked {
  background-image: linear-gradient(to right, #ffffff, #c6d3f7);
  border: none; border-radius: 3px 3px 0 0; box-shadow: none;
  padding: 5px 6px 5px 10px; color: #215dc6;
}
.ricespice-luna .ricespice-nav button.luna-taskbox-header:hover .luna-taskbox-title { color: #428eff; }
.ricespice-luna .ricespice-nav button.luna-taskbox-header:focus { outline: 1px dotted #215dc6; }
.ricespice-luna .luna-taskbox-title { color: #215dc6; font-weight: bold; font-size: 12px; }
.ricespice-luna .luna-taskbox-chevron {
  color: #215dc6; background: #ffffff; border: 1px solid #b4c3e6;
  border-radius: 9px; min-width: 16px; min-height: 16px;
}
.ricespice-luna .luna-taskbox-body {
  background: #d6dff7; border: 1px solid #ffffff; border-top-width: 0;
  padding: 6px 6px 8px;
}
.ricespice-luna .luna-taskbox-body button {
  background: transparent; color: #215dc6; border-color: transparent;
  box-shadow: none; padding: 4px 4px; font-weight: normal;
}
.ricespice-luna .luna-taskbox-body button:hover {
  background: transparent; color: #428eff; border-color: transparent;
}
.ricespice-luna .luna-taskbox-body button:hover label { text-decoration: underline; }
.ricespice-luna .luna-taskbox-body button:checked {
  background: #ffffff; color: #0c3f9a; border-color: #8aa3dd;
}
.ricespice-luna .luna-taskbox-body button:focus { outline: 1px dotted #0c3f9a; }
.ricespice-luna .ricespice-brand { margin: 0; }
.ricespice-luna .luna-view-switch {
  background: transparent; color: #215dc6; border-color: transparent;
}
.ricespice-luna notebook.luna-property-sheet {
  background: #fcfcfe; border: 1px solid #919b9c;
}
.ricespice-luna notebook.luna-property-sheet > header {
  background: #f8f8f5; border-bottom: 1px solid #919b9c; padding: 3px 4px 0;
}
.ricespice-luna notebook.luna-property-sheet > header tab {
  background-image: linear-gradient(to bottom, #ffffff, #ecebe5);
  border: 1px solid #919b9c; border-bottom-width: 0;
  border-radius: 3px 3px 0 0; padding: 4px 11px; margin: 0 1px;
  color: #1d2835;
}
.ricespice-luna notebook.luna-property-sheet > header tab:hover {
  box-shadow: inset 0 2px #ffc83c;
}
.ricespice-luna notebook.luna-property-sheet > header tab:checked {
  background: #fcfcfe; box-shadow: inset 0 3px #e68b2c; color: #000000;
}
.ricespice-luna notebook.luna-property-sheet > stack { background: #fcfcfe; }
.ricespice-luna .luna-sheet-page { padding: 12px 14px; }
.ricespice-luna .luna-sheet-footer { padding: 10px 0 2px; }
.ricespice-luna .luna-sheet-button {
  min-width: 75px; padding: 3px 12px; border: 1px solid #003c74;
  border-radius: 3px; color: #000000; text-shadow: none;
  background-image: linear-gradient(to bottom, #ffffff, #ecebe5 85%, #d6d0c5);
  box-shadow: none;
}
.ricespice-luna .luna-sheet-button:hover {
  background-image: linear-gradient(to bottom, #fff0cf, #fdd889 50%, #f8b330);
}
.ricespice-luna .luna-sheet-button:disabled {
  color: #7a7669; border-color: #c9c7ba; text-shadow: 1px 1px 0 #ffffff;
  background-image: none; background-color: #f4f3ee;
}
.ricespice-luna frame.luna-groupbox { padding: 0; margin-top: 4px; }
.ricespice-luna frame.luna-groupbox > border { border: 1px solid #d0d0bf; border-radius: 4px; }
.ricespice-luna frame.luna-groupbox > label {
  color: #0046d5; font-weight: normal; margin: 0 8px; padding: 0 3px;
  background: #fcfcfe;
}
.ricespice-luna .luna-groupbox-body { padding: 8px 10px 10px; }
.ricespice-luna .luna-button-flow { background: transparent; }
.ricespice-luna .luna-power-grid { padding: 4px 0; }
.ricespice-luna .luna-power-column { color: #1d2835; font-weight: bold; }
"""
