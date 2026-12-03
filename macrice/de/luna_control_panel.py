"""P2-6: XP-style Control Panel presentation for the Luna rice only.

Pure data and logic, no GTK import: the task-pane boxes, the property
sheets (tabs) of Display, Sounds, Mouse and Power Options, the Power Options
"plugged in / on batteries" grid and the Luna-only stylesheet. ``settings.py``
builds the widgets; every control on a tab is still the same real,
service-backed control of the page (tabs only regroup them).

English strings are msgids of ``ui_catalog`` (German under ``de``).
"""

from __future__ import annotations

from typing import Iterable, Sequence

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
        "tabs": (("volume", "Volume"), ("devices", "Audio"), ("media", "Media")),
        "sections": {
            "Master volume": "volume",
            "Volume and output per application": "volume",
            "Playback and recording devices": "devices",
            "Now playing": "media",
        },
    },
    "input": {
        "title": "Mouse Properties",
        "tabs": (("pointer", "Pointer Options"), ("devices", "Device Settings"),
                 ("keyboard", "Keyboard")),
        "sections": {
            "Mouse pointer speed": "pointer",
            "Touchpad pointer speed": "devices",
            "TrackPoint pointer speed": "devices",
            "Keyboard repeats per second": "keyboard",
            "Keyboard repeat delay (ms)": "keyboard",
        },
    },
    "power": {
        "title": "Power Options Properties",
        "tabs": (("schemes", "Power Schemes"), ("advanced", "Advanced")),
        "sections": {
            "Energy profile": "schemes",
            "Settings for this power scheme": "schemes",
            "When the computer is idle": "advanced",
            "When the lid or power button is used": "advanced",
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
        "tabs": (("theme", "Themes"), ("options", "Options")),
        "sections": {
            "Desktop theme": "theme",
            "Desktop background": "options",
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
}

# Power Options grid (Luna): one row per timeout, one column per power source.
# Keys are the real ``energy_policy`` fields; the battery column only takes
# effect when the session starts on battery (see ``energy_policy.idle_arguments``).
POWER_COLUMNS = ("Plugged in", "Running on batteries")
POWER_GRID = (
    ("Turn off the screen after", "screen_off_s", "battery_screen_off_s"),
    ("Stand by after", "suspend_idle_s", "battery_suspend_idle_s"),
)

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


def tab_index(page: str, key: str) -> int:
    return [tab for tab, _label in PROPERTY_SHEETS[page]["tabs"]].index(key)


def stylesheet(base: bytes, luna_css: bytes, luna: bool) -> bytes:
    """The app's own CSS provider data: Luna rules only for the Luna rice."""
    return base + (luna_css + LUNA_P26_CSS if luna else b"")


def msgids() -> Iterable[str]:
    """Every user-visible string of this module (for the catalog test)."""
    yield TASK_PANE_TITLE
    yield from POWER_COLUMNS
    for title, _ac, _battery in POWER_GRID:
        yield title
    for sheet in PROPERTY_SHEETS.values():
        yield sheet["title"]
        for _key, label in sheet["tabs"]:
            yield label
        yield from sheet["sections"]


# XP task pane: blue gradient column with white-headed collapsible boxes;
# property sheets: XP tab strip with the orange hot-track line on the
# selected tab. Selectors are all under .ricespice-luna (the Control Panel
# window), so nothing leaks to other rices or other applications.
LUNA_P26_CSS = b"""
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
  background: #ffffff; color: #0c3f9a; border-color: #8aa3dd; font-weight: bold;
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
.ricespice-luna .luna-sheet-footer { padding-top: 4px; }
.ricespice-luna .luna-power-grid { padding: 4px 0; }
.ricespice-luna .luna-power-column { color: #1d2835; font-weight: bold; }
"""
