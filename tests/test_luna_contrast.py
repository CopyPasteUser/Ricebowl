"""WCAG 2.x contrast of the XP Luna text/background pairs (roadmap item 20).

Every pair is computed from the SOURCE of truth, not copied: the shipped recipe
tokens (``examples/wayland/xp-luna-columns.json``), the private labwc window
chrome (``window_chrome.LUNA_THEMERC_VALUES``), the Mako balloon style
(``notification_prefs``) and the colour constants of the painted popups
(``luna_popups.rs`` / ``luna_chrome.rs``). A pair must meet WCAG AA (4.5:1 for
text, 3:1 for non-text indicators) unless it is in ``EXCEPTIONS``, where the
reason is stated. An exception also fails once it passes AA (so the list
cannot go stale) or drops below its recorded floor (so it cannot silently get
worse). This measures colour pairs only: it does not prove that a screen
reader announces anything (that is the AT-SPI smoke) and it does not cover text
over photographic wallpaper or application windows.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from ricebowl.de import notification_prefs, window_chrome

ROOT = Path(__file__).resolve().parents[1]
RECIPE = json.loads((ROOT / "examples/wayland/xp-luna-columns.json").read_text())
POPUPS = (ROOT / "components/riceplate-wayland/src/luna_popups.rs").read_text()
CHROME = (ROOT / "components/riceplate-wayland/src/luna_chrome.rs").read_text()
TEXT, UI = 4.5, 3.0


def _linear(channel: int) -> float:
    value = channel / 255
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    color = color.lstrip("#")
    red, green, blue = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _linear(red) + 0.7152 * _linear(green) + 0.0722 * _linear(blue)


def contrast(first: str, second: str) -> float:
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def rust_color(source: str, name: str) -> str:
    match = re.search(rf"const {name}: u32 = 0xff([0-9a-f]{{2}})_?([0-9a-f]{{4}});", source)
    assert match, f"{name} not found"
    return "#" + match.group(1) + match.group(2)


def mix(first: str, second: str, t: float) -> str:
    a, b = first.lstrip("#"), second.lstrip("#")
    return "#" + "".join(
        f"{round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02x}"
        for i in (0, 2, 4))


def themerc(key: str) -> str:
    return dict(window_chrome.LUNA_THEMERC_VALUES)[key]


def balloon(key: str) -> str:
    return dict(notification_prefs.LUNA_BALLOON)[key]


colors, menu, appearance = RECIPE["colors"], RECIPE["menu"]["colors"], RECIPE["appearance"]
launcher = RECIPE["panel"]["launcher"]
WHITE, INK, BEIGE = "#ffffff", "#000000", rust_color(POPUPS, "BEIGE")

# (name, foreground, background, required ratio)
PAIRS = [
    ("taskbar text on taskbar (recipe)", colors["foreground"], colors["background"], TEXT),
    ("taskbar text on active button (recipe)", colors["foreground"], colors["active"], TEXT),
    ("Start menu text (recipe)", menu["foreground"], menu["background"], TEXT),
    ("Start menu text on selection (recipe)", menu["foreground"], menu["selection"], TEXT),
    ("Start menu header (recipe)", menu["header_foreground"], menu["header"], TEXT),
    ("focus indicator on taskbar (recipe)", appearance["focus"], colors["background"], UI),
    ("window title, active (labwc theme)", themerc("window.active.label.text.color"),
     themerc("window.active.title.bg.color"), TEXT),
    ("window menu text (labwc theme)", themerc("menu.items.text.color"),
     themerc("menu.items.bg.color"), TEXT),
    ("window menu selection (labwc theme)", themerc("menu.items.active.text.color"),
     themerc("menu.items.active.bg.color"), TEXT),
    ("Alt+Tab list (labwc theme)", themerc("osd.label.text.color"),
     themerc("osd.bg.color"), TEXT),
    ("notification balloon", balloon("text-color"), balloon("background-color"), TEXT),
    ("popup ink on beige", INK, BEIGE, TEXT),
    ("popup ink on white", INK, WHITE, TEXT),
    ("popup link on white", rust_color(POPUPS, "LINK"), WHITE, TEXT),
    ("popup link on beige", rust_color(POPUPS, "LINK"), BEIGE, TEXT),
    ("popup informational grey on beige", rust_color(POPUPS, "MUTED"), BEIGE, TEXT),
    ("popup informational grey on white", rust_color(POPUPS, "MUTED"), WHITE, TEXT),
    ("popup error red on white", rust_color(POPUPS, "RED"), WHITE, TEXT),
    ("popup selected row text", WHITE, rust_color(POPUPS, "SELECT"), TEXT),
    ("popup title text at the gradient middle", WHITE,
     mix(rust_color(POPUPS, "TITLE_TOP"), rust_color(POPUPS, "TITLE_BOTTOM"), 0.5), TEXT),
    ("popup keyboard focus ring on white", rust_color(POPUPS, "SELECT"), WHITE, UI),
    ("taskbar painted body, white text", WHITE, rust_color(CHROME, "TASKBAR_BODY"), TEXT),
]

# name -> (foreground, background, why it is below AA and stays, floor ratio)
EXCEPTIONS = {
    "launcher label (recipe)": (
        launcher["foreground"], launcher["background"],
        "token only drives the Waybar/CSS fallback (bold label); the native shell paints "
        "the Start gradient itself (see 'Start label'). Changing the token breaks the "
        "frozen v12 parity contract for a colour nobody sees in the native session.", 4.2),
    "taskbar hover text (recipe)": (
        colors["foreground"], appearance["hover"],
        "hover token of generic RicePlate panels; the native Luna buttons paint their "
        "own bevel (luna_chrome).", 4.1),
    "disabled text on Start menu (recipe)": (
        appearance["disabled"], menu["background"],
        "disabled controls are exempt from WCAG 1.4.3 (inactive component)", 4.2),
    "disabled text on Start selection (recipe)": (
        appearance["disabled"], menu["selection"],
        "disabled controls are exempt from WCAG 1.4.3 (inactive component)", 3.2),
    "inactive window title (labwc theme)": (
        themerc("window.inactive.label.text.color"),
        themerc("window.inactive.title.bg.color"),
        "XP look: an inactive window title is deliberately washed out. labwc 0.7 draws one "
        "flat colour; the title text is also exposed to assistive technology by name.", 2.3),
    "Start label (painted gradient, text row)": (
        WHITE, "#3b9e30",
        "the XP 'start' word mark is white over the green capsule (mid gradient stop of "
        "luna_chrome::start_button); darkening it changes the Luna look.", 3.4),
    "clock text on the tray gradient": (
        WHITE, rust_color(CHROME, "TRAY_BODY"),
        "XP shows the clock in white on the bright tray blue (gradient middle, "
        "luna_chrome TRAY_BODY); about 2.8-5.1:1 across the gradient.", 3.5),
    "popup title text at the gradient top": (
        WHITE, rust_color(POPUPS, "TITLE_TOP"),
        "only the top rows of the XP title gradient; the text row sits near the middle "
        "(checked above).", 3.7),
    "popup disabled ink on beige": (
        rust_color(POPUPS, "GRAY"), BEIGE,
        "disabled controls are exempt from WCAG 1.4.3 (XP GrayText); informational text "
        "uses MUTED.", 3.2),
}


@pytest.mark.parametrize("name, foreground, background, required", PAIRS,
                         ids=[pair[0] for pair in PAIRS])
def test_luna_pair_meets_wcag_aa(name, foreground, background, required):
    ratio = contrast(foreground, background)
    assert ratio >= required, f"{name}: {foreground} on {background} is {ratio:.2f}:1"


@pytest.mark.parametrize("name", sorted(EXCEPTIONS))
def test_documented_exception_is_still_an_exception_and_does_not_get_worse(name):
    foreground, background, reason, floor = EXCEPTIONS[name]
    ratio = contrast(foreground, background)
    assert reason
    assert ratio < TEXT, (f"{name} now passes {TEXT}:1 ({ratio:.2f}); "
                          "remove it from EXCEPTIONS")
    assert ratio >= floor, f"{name} got worse: {ratio:.2f}:1 < recorded floor {floor}"


def test_the_start_label_gradient_stop_is_still_in_the_painter():
    # EXCEPTIONS above quote a stop of luna_chrome::start_button; fail if it moves.
    assert "0xff3b_9e30" in CHROME


def test_contrast_function_matches_the_wcag_reference_values():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)
    assert contrast("#ffffff", "#ffffff") == pytest.approx(1.0)
