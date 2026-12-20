"""Language coverage for the Python-owned Luna session balloons (roadmap item 23).

Two kinds of test:

* behaviour: each producer (setup notice, scale hint, low battery, removable
  drive, Print Screen) speaks German in a German session and English otherwise;
* a literal lint: every user-looking string literal in the session modules is
  either a ``session_text`` catalog entry, a reviewed non-UI string, or part
  of a log/exception call (technical text stays English by design). A new
  untranslated balloon text fails here.
"""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path
from unittest import mock

import pytest

from ricebowl.de import (battery_watch, energy_policy, first_run, session, session_services,
                        session_text)

ROOT = Path(__file__).resolve().parents[1]
DE = {"LC_ALL": "de_DE.UTF-8"}
EN = {"LC_ALL": "en_US.UTF-8"}
SESSION_SOURCES = (
    "ricebowl/de/session.py",
    "ricebowl/de/session_services.py",
    "ricebowl/de/battery_watch.py",
    "ricebowl/de/udisks_watch.py",
    "ricebowl/de/capture.py",
    "ricebowl/de/energy_policy.py",
    "ricebowl/de/helpers.py",
)
UI_LOOKING = re.compile(r"^[A-Z][A-Za-z'\-]*[a-z]")
HOLE = re.compile(r"\{[A-Za-z0-9_]*\}")
# Reviewed literals in the session modules that no person reads in a balloon:
# service identifiers used in stderr/journal lines and the D-Bus API of udisks
# and UPower, file names, and the CaptureError texts of the CLI (JSON/stderr;
# the Print Screen balloon uses its own catalogued table).
NOT_UI = {
    "RiceBowl:labwc:wlroots", "RicePop notifications", "Orca screen reader",
    "RiceBowl-portals.conf", "Pictures", "Battery", "Device",
    "GetAll", "GetAddress", "NameHasOwner", "Unmount", "Ejectable", "HintSystem", "HintIgnore", "Drive", "Eject",
    "CanPowerOff", "InterfacesAdded", "IdUsage", "Removable", "IdLabel", "Model", "Size",
    "Mount", "PowerOff", "ConnectionBus", "MountPoints", "Open",
    "Choose a new absolute .png output path", "Requires a running Wayland session and grim",
    "Wayland screenshot failed or was invalid", "Choose a valid screenshot mode and output",
    "Region selection requires slurp in a Wayland session",
    "Region selection was cancelled or failed", "Wayland clipboard copy requires wl-copy",
    "Could not copy the screenshot to the Wayland clipboard",
    # `ricebowl de drive-eject` stdout/stderr (the Meridian drive menu spawns it fire-and-forget and shows no text),
    # the udisks ObjectManager method name, and the English fallback folder names that are
    # only used as a path when XDG user-dirs does not name the folder.
    "Invalid udisks2 block device path", "Removable drive is no longer available",
    "GetManagedObjects", "Desktop", "Documents",
}


def _normal(text: str) -> str:
    return HOLE.sub("{}", text)


def _log_or_exception_nodes(tree: ast.AST) -> set[int]:
    """Nodes whose strings are logs or exception texts (technical, English)."""
    skipped: set[int] = set()

    def mark(node: ast.AST) -> None:
        skipped.update(id(child) for child in ast.walk(node))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                mark(body[0].value)
        elif isinstance(node, ast.Raise):
            mark(node)
        elif isinstance(node, ast.Call):
            func = node.func
            name = (func.id if isinstance(func, ast.Name)
                    else func.attr if isinstance(func, ast.Attribute) else "")
            if name == "print" or name.endswith(("Error", "Exception")):
                mark(node)
    return skipped


def _literals(path: Path):
    """(line, text, is_notice) for each candidate string literal in a module."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skipped = _log_or_exception_nodes(tree)
    notice_nodes: set[int] = set()
    for node in ast.walk(tree):
        # ``notices.append("...")`` is always a user-visible line, whatever its case.
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append" and isinstance(node.func.value, ast.Name)
                and "notice" in node.func.value.id):
            for argument in node.args:
                notice_nodes.update(id(child) for child in ast.walk(argument))
    for node in ast.walk(tree):
        if id(node) in skipped:
            continue
        text = None
        if isinstance(node, ast.JoinedStr):
            text = "".join(str(part.value) if isinstance(part, ast.Constant) else "{}"
                           for part in node.values)
            skipped.update(id(part) for part in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        if text:
            yield node.lineno, text, id(node) in notice_nodes


def test_every_user_visible_literal_in_the_session_modules_is_catalogued():
    catalogued = {_normal(key) for key in session_text.GERMAN}
    # first_run.py keeps its own per-language table; it is checked below.
    missing = []
    for relative in SESSION_SOURCES:
        for line, text, is_notice in _literals(ROOT / relative):
            ui = is_notice or (UI_LOOKING.match(text) and not text.isupper()
                               and not any(char in text for char in "/_=%#<>"))
            if (ui and text not in NOT_UI and _normal(text) not in catalogued
                    and not text.startswith("{")):
                missing.append(f"{relative}:{line}: {text!r}")
    assert not missing, ("user-visible session text without a German entry in "
                         "ricebowl/de/session_text.py (or add a reviewed NOT_UI entry):\n"
                         + "\n".join(missing))


def test_lint_catches_a_new_untranslated_literal(tmp_path):
    """The lint itself must fail on an untranslated balloon text, not pass vacuously."""
    sample = tmp_path / "sample.py"
    sample.write_text(
        "def f(notices):\n"
        "    notices.append('the widget is missing')\n"
        "    send(['notify-send', 'Disk almost full'])\n"
        "    print('RiceBowl: debug line that stays English')\n"
        "    raise RuntimeError('Internal failure text')\n")
    found = {text for _line, text, _notice in _literals(sample)}
    assert "the widget is missing" in found and "Disk almost full" in found
    assert not any("debug line" in text or "Internal failure" in text for text in found)


def test_first_run_hint_has_both_languages_and_they_differ():
    assert set(first_run.TEXT) == {"en", "de"}
    assert first_run.TEXT["en"] != first_run.TEXT["de"]


def test_catalog_entries_are_german_and_keep_their_holes():
    for english, german in session_text.GERMAN.items():
        assert german, english
        assert HOLE.findall(english) == HOLE.findall(german), english
        if english == german:
            pytest.fail(f"{english!r} is not translated")


@pytest.mark.parametrize("env, expected", [
    (EN, "Battery low"), (DE, "Akkustand niedrig"), ({}, "Battery low"),
])
def test_tr_follows_the_session_language(env, expected):
    assert session_text.tr("Battery low", env) == expected


def test_unknown_text_passes_through_unchanged():
    assert session_text.tr("Kingston DataTraveler", DE) == "Kingston DataTraveler"
    assert session_text.tr("energy policy ignored: boom", DE) == (
        "Energieeinstellungen wurden ignoriert: boom")


def test_setup_notice_translates_display_text_but_not_the_state_key():
    which = lambda name: None if name != "wlopm" else "/usr/bin/wlopm"  # noqa: E731
    _services, notices = session_services.plan(which, bluetooth=False,
                                                  is_exec=lambda _p: False)
    polkit = next(line for line in notices if line.startswith("No polkit"))
    # The English line is what unseen_notices() stores and stderr logs ...
    assert polkit.startswith("No polkit authentication agent is installed")
    # ... and only the balloon shows the session language.
    argv = session._setup_notice_argv("/usr/bin/notify-send", notices, DE)
    assert argv[:2] == ["/usr/bin/notify-send", "--app-name=RiceBowl"]
    assert argv[2] == "RiceBowl-Einrichtung"
    assert "Polkit-Authentifizierungsdienst" in argv[3]
    assert "No polkit" not in argv[3]
    english = session._setup_notice_argv("/usr/bin/notify-send", notices, EN)
    assert english[2] == "RiceBowl setup" and english[3].startswith("No polkit")


def test_every_notice_the_session_can_raise_has_german_text():
    nothing = lambda _name: None  # noqa: E731
    _services, applet_notices = session_services.plan(nothing, bluetooth=True,
                                                      is_exec=lambda _p: False)
    _start, drive_notice = session_services.drive_watch(nothing, is_exec=lambda _p: False)
    _args, energy = energy_policy.idle_arguments(
        dict(energy_policy.DEFAULTS, screen_off_s=60), wlopm=None, suspend_command="s")
    _argv, inhibit = energy_policy.inhibitor_argv(dict(energy_policy.DEFAULTS),
                                                  systemd_inhibit=None)
    notices = [*applet_notices, drive_notice, *energy, inhibit,
               "Low-battery warnings are unavailable: install libglib2.0-bin (gdbus) and "
               "libnotify-bin (notify-send).",
               "energy policy ignored: unreadable"]
    assert len(notices) >= 7
    for line in notices:
        german = session_text.tr(line, DE)
        assert german != line, f"no German text for the notice {line!r}"
        assert session_text.tr(line, EN) == line
    # A template notice keeps its dynamic part (the package list) and translates the rest.
    assert "libglib2.0-bin (gdbus)" in session_text.tr(drive_notice, DE)
    assert "blueman" in session_text.tr(
        "The Bluetooth applet is not installed: install blueman for Bluetooth pairing.", DE)


def test_applet_labels_and_hints_are_catalogued():
    for label, _names, _extra, hint, _notice in session_services.APPLETS:
        assert label in session_text.GERMAN, label
        if hint:
            assert hint in session_text.GERMAN, hint


def test_low_battery_balloons_follow_the_language():
    lines = ["{'WarningLevel': <uint32 3>}", "{'WarningLevel': <uint32 4>}",
             "{'WarningLevel': <uint32 5>}"]

    class Process:
        def __init__(self):
            self.stdout = iter(lines)

        def terminate(self):
            pass

    def run(env):
        sent: list[list[str]] = []
        with mock.patch.dict(os.environ, env):
            battery_watch.run(which=lambda name: "/usr/bin/" + name,
                              popen=lambda *a, **k: Process(), notify=sent.append)
        return [argv[-2:] for argv in sent]

    english, german = run(EN), run(DE)
    assert english[0] == ["Battery low", "Save your work and plug in the charger."]
    assert [pair[0] for pair in german] == ["Akkustand niedrig", "Akkustand kritisch",
                                            "Akku fast leer"]
    assert all(pair[1] and pair[1] not in {e[1] for e in english} for pair in german)


def test_scale_hint_balloon_follows_the_language():
    from ricebowl.de import display_presets, wayland_displays

    for env, title, fragment in ((DE, "Text auf diesem Bildschirm zu klein?", "Systemsteuerung"),
                                 (EN, "Small text on this screen?", "Control Panel")):
        spawned: list[list[str]] = []
        env = {"RICEBOWL_DE_NESTED": "0", "RICEBOWL_DE_SHELL_CHILD": "1", **env}
        with mock.patch.object(display_presets, "hint_state", return_value=None), \
                mock.patch.object(display_presets, "set_hint_state"), \
                mock.patch.object(display_presets, "scale_hint", return_value=("eDP-1", 1.5)), \
                mock.patch.object(wayland_displays, "inventory", return_value=()):
            session._login_scale_hint(env, lambda name: "/usr/bin/" + name,
                                      lambda cmd, **kwargs: spawned.append(cmd))
        assert spawned[0][2] == title
        assert fragment in spawned[0][3] and "eDP-1" in spawned[0][3]
        assert "1.5x" in spawned[0][3]
