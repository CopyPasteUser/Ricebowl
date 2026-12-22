"""The validated helper table: terminal, launcher and opener come from one mapping.

Covers the strict schema (malformed and hostile user files), the fallback
chain, honest unavailable states, the placeholders, the rice-suggestion rule
and every consumer that used to hard-wire foot / fuzzel / xdg-open.
"""
from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import pytest

from ricebowl.de import (daily_settings, diagnostics, helpers, luna_hotkeys, recipes,
                        session_text, udisks_watch)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "tests/fixtures/helpers-conformance.json").read_text())


def finder(*names: str):
    return lambda name: f"/usr/bin/{name}" if name in names else None


def write_config(tmp_path: Path, data, *, mode: int = 0o600) -> dict[str, str]:
    directory = tmp_path / "ricebowl"
    directory.mkdir(exist_ok=True)
    path = directory / "helpers.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    path.chmod(mode)
    return {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}


def config(**helpers_):
    return {"version": 1, "helpers": helpers_}


# --- the packaged table ---------------------------------------------------------

def test_packaged_table_is_valid_and_keeps_todays_defaults_first():
    table = helpers.table()
    assert table.helpers["terminal"].candidates[0].argv == ("foot",)
    assert table.helpers["launcher"].candidates[0].argv == ("fuzzel",)
    assert table.helpers["open"].candidates[0].argv == ("gio", "open", "{target}")
    ids = [c.id for c in table.helpers["terminal"].candidates]
    assert {"xdg-terminal-exec", "x-terminal-emulator"} <= set(ids)
    assert set(helpers.fixed_tools().values()) == {"swaylock", "grim", "slurp", "wl-copy"}


def test_table_rejects_a_shell_a_duplicate_and_unknown_keys():
    raw = json.loads(helpers.TABLE_PATH.read_text())
    broken = json.loads(json.dumps(raw))
    broken["helpers"]["terminal"]["candidates"][0]["argv"] = ["sh", "-c", "foot"]
    with pytest.raises(helpers.HelperError):
        helpers.parse_table(json.dumps(broken))
    broken = json.loads(json.dumps(raw))
    broken["helpers"]["launcher"]["candidates"].append({"id": "fuzzel", "argv": ["fuzzel"]})
    with pytest.raises(helpers.HelperError):
        helpers.parse_table(json.dumps(broken))
    broken = json.loads(json.dumps(raw))
    broken["shell"] = True
    with pytest.raises(helpers.HelperError):
        helpers.parse_table(json.dumps(broken))
    with pytest.raises(helpers.HelperError):
        helpers.parse_table("{")


# --- conformance with the Rust resolver -----------------------------------------

@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["name"])
def test_conformance_fixture(case):
    config_text = case["config"]
    overrides: dict = {}
    error = ""
    if config_text is not None:
        try:
            overrides = helpers.parse_config(config_text)
        except helpers.HelperError as exc:
            error = str(exc)
    assert bool(error) == case["config_error"], case["name"]
    which = finder(*case["path"])
    for helper, expect in case["expect"].items():
        found = helpers.resolve(helper, which=which, config=(overrides, error))
        assert found.state == expect["state"], (case["name"], helper, found)
        if expect["state"] == "ok":
            assert list(found.argv) == expect["argv"]
            assert list(found.exec_argv) == expect["exec"]
            assert found.source == expect["source"]
            assert found.candidate == expect["candidate"]
        else:
            assert found.reason and not found.argv
        if case["config_error"]:
            assert found.notes, "a rejected file must be reported"


# --- strict schema ---------------------------------------------------------------

@pytest.mark.parametrize("argv", [
    ["bash", "-c", "x"], ["/bin/sh", "-c", "x"], ["env", "foot"], ["sudo", "foot"],
    ["python3", "x.py"], ["foot; ls"], ["foo bar"], ["$(foot)"], ["`foot`"], ["foot|cat"],
    ["./foot"], ["../foot"], ["/usr//bin/foot"], ["/usr/./bin/foot"], ["/usr/bin/"], [""],
    [1], [None], "foot", [], ["foot"] * 25, ["foot", "x" * 257], ["foot", "a\nb"], ["foot", "a\x00b"],
    ["~/bin/foot"], ["foot", "${HOME}"], ["foot", "{unknown}"], ["{command}", "x"],
])
def test_argv_rules_reject_shell_like_and_malformed_values(argv):
    with pytest.raises(helpers.HelperError):
        helpers.validate_argv(argv)


def test_argv_rules_accept_plain_programs_options_and_absolute_paths():
    assert helpers.validate_argv(["foot", "--app-id=rice", "-o", "a b"]) == (
        "foot", "--app-id=rice", "-o", "a b")
    assert helpers.validate_argv(["/opt/term/bin/myterm", "--x"])[0] == "/opt/term/bin/myterm"
    assert helpers.validate_argv(["foot", "{command}"], allow=("command",),
                                 require=("command",)) == ("foot", "{command}")


def test_placeholder_rules():
    allow = ("command", "target")
    for bad in (["foot", "{command}", "-x"], ["foot", "{command}", "{command}"],
                ["foot", "pre{command}"], ["foot", "{command}x"], ["foot", "{target}{target}"]):
        with pytest.raises(helpers.HelperError):
            helpers.validate_argv(bad, allow=allow)
    with pytest.raises(helpers.HelperError):
        helpers.validate_argv(["foot", "-e"], allow=("command",), require=("command",))
    assert helpers.validate_argv(["nemo", "{target}", "--x"], allow=("target",))


def test_expand_fills_whole_elements_and_refuses_option_injection():
    assert helpers.expand(("foot", "{command}"), command=["passwd", "-S"]) == [
        "foot", "passwd", "-S"]
    assert helpers.expand(("gio", "open", "{target}"), target="file:///tmp/x y") == [
        "gio", "open", "file:///tmp/x y"]
    for target in ("-rf", "relative", "", "a\0b", "x:y", None, 5):
        with pytest.raises(helpers.HelperError):
            helpers.expand(("gio", "open", "{target}"), target=target)
    for command in ([], ["-e"], [""], ["a\0b"], "passwd", None):
        with pytest.raises(helpers.HelperError):
            helpers.expand(("foot", "{command}"), command=command)
    with pytest.raises(helpers.HelperError):
        helpers.expand(("foot", "{command}"))


@pytest.mark.parametrize("text", [
    "", "[]", "null", "{}", '{"version":1}', '{"version":"1","helpers":{}}',
    '{"version":1,"helpers":[]}', '{"version":1,"helpers":{},"x":1}',
    '{"version":1,"helpers":{"terminal":[]}}', '{"version":1,"helpers":{"terminal":{}}}',
    '{"version":1,"helpers":{"terminal":{"use":"foot","extra":1}}}',
    '{"version":1,"helpers":{"terminal":{"use":7}}}',
    '{"version":1,"helpers":{"terminal":{"argv":["foot"],"cmd":"x"}}}',
    '{"version":1,"helpers":{"lock":{"argv":["swaylock"]}}}',
    '{"version":1,"helpers":{"screenshot":{"use":"grim"}}}',
    '{"version":1,"helpers":{"terminal":{"use":"foot"},"terminal":{"use":"xterm"}}}',
    '{"version":1,"helpers":{"launcher":{"argv":["fuzzel"],"exec":["fuzzel"]}}}',
])
def test_user_file_malformed_input_is_rejected(text):
    with pytest.raises(helpers.HelperError):
        helpers.parse_config(text)


def test_user_file_size_limit():
    big = json.dumps(config(terminal={"argv": ["foot"] + ["x" * 200] * 10})) + " " * 17000
    with pytest.raises(helpers.HelperError):
        helpers.parse_config(big)


def test_a_bad_user_file_is_reported_and_defaults_stay(tmp_path):
    env = write_config(tmp_path, config(terminal={"argv": ["sh", "-c", "evil"]}))
    found = helpers.resolve("terminal", env=env, which=finder("foot"))
    assert found.ok and found.argv == ("foot",) and found.source == "default"
    assert any("ignored" in note for note in found.notes)
    snap = helpers.snapshot(env=env, which=finder("foot"))
    assert snap["config_error"]


def test_user_file_must_be_a_private_regular_file(tmp_path):
    env = write_config(tmp_path, config(terminal={"use": "kitty"}), mode=0o666)
    overrides, error = helpers.load_config(env)
    assert overrides == {} and "writable" in error
    env = write_config(tmp_path, config(terminal={"use": "kitty"}), mode=0o600)
    assert helpers.load_config(env)[0]["terminal"].use == "kitty"
    (tmp_path / "ricebowl" / "helpers.json").unlink()
    (tmp_path / "ricebowl" / "real.json").write_text("{}")
    os.symlink(tmp_path / "ricebowl" / "real.json", tmp_path / "ricebowl" / "helpers.json")
    assert "regular" in helpers.load_config(env)[1]


def test_missing_user_file_is_not_an_error(tmp_path):
    assert helpers.load_config({"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}) == ({}, "")


# --- resolution, fallbacks and honest unavailable state ------------------------

def test_default_chain_is_unchanged_when_foot_and_fuzzel_exist(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    which = finder("foot", "fuzzel", "kitty", "gio")
    assert helpers.helper_command("terminal", which=which, env=env) == "ricebowl de terminal"
    assert helpers.helper_command("launcher", which=which, env=env) == "fuzzel"


def test_falls_back_through_alternatives_and_x_terminal_emulator(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    assert helpers.resolve("terminal", env=env, which=finder("x-terminal-emulator")).argv == (
        "x-terminal-emulator",)
    assert helpers.resolve("launcher", env=env, which=finder("wofi")).argv == (
        "wofi", "--show", "drun")


def test_nothing_installed_is_unavailable_with_a_reason_and_a_visible_stub(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    found = helpers.resolve("terminal", env=env, which=finder())
    assert found.state == "unavailable" and "foot" in found.reason and not found.argv
    assert helpers.helper_command("terminal", which=finder(), env=env) == (
        "ricebowl de helper --helper-id terminal")


def test_override_wins_and_a_missing_override_is_reported(tmp_path):
    env = write_config(tmp_path, config(terminal={"use": "kitty"}))
    assert helpers.resolve("terminal", env=env, which=finder("foot", "kitty")).argv == ("kitty",)
    fallen = helpers.resolve("terminal", env=env, which=finder("foot"))
    assert fallen.argv == ("foot",) and any("not found" in note for note in fallen.notes)


def test_rice_suggestion_is_weaker_than_the_user_and_never_a_command(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    suggestions = helpers.validate_suggestions({"terminal": "alacritty", "launcher": "rofi"})
    which = finder("foot", "alacritty", "fuzzel")
    found = helpers.resolve("terminal", env=env, which=which, suggestions=suggestions)
    assert found.argv == ("alacritty",) and found.source == "suggestion"
    # A suggested program that is not installed is skipped with a note.
    other = helpers.resolve("launcher", env=env, which=which, suggestions=suggestions)
    assert other.argv == ("fuzzel",) and any("suggests" in note for note in other.notes)
    user = write_config(tmp_path, config(terminal={"use": "foot"}))
    assert helpers.resolve("terminal", env=user, which=which,
                           suggestions=suggestions).source == "override"


@pytest.mark.parametrize("bad", [
    {"terminal": ["alacritty"]}, {"terminal": "alacritty --hold"}, {"terminal": "sh"},
    {"terminal": "/usr/bin/alacritty"}, {"lock": "swaylock"}, {"shell": "bash"},
    {"terminal": {"argv": ["alacritty"]}}, [], "terminal=foot", None,
])
def test_rice_suggestions_accept_only_builtin_candidate_ids(bad):
    with pytest.raises(helpers.HelperError):
        helpers.validate_suggestions(bad)


def test_a_recipe_still_cannot_carry_a_helper_command():
    data = json.loads((ROOT / "ricebowl/de/resources/recipes/classic.json").read_text())
    for key in ("helpers", "terminal", "launcher", "exec"):
        mutated = dict(data, **{key: {"terminal": "foot"}})
        with pytest.raises(recipes.RecipeError):
            recipes.parse(json.dumps(mutated).encode())


# --- run / CLI -------------------------------------------------------------------

def test_run_starts_the_resolved_program_detached(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    popen = mock.Mock()
    assert helpers.run("terminal", env=env, which=finder("kitty"), popen=popen) == 0
    assert popen.call_args[0][0] == ["kitty"]
    assert popen.call_args[1]["start_new_session"] is True


def test_run_says_why_when_nothing_is_installed(tmp_path, capsys):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    popen, notify = mock.Mock(), mock.Mock()
    assert helpers.run("launcher", env=env, which=finder(), popen=popen, notify=notify) == 1
    popen.assert_not_called()
    title, body = notify.call_args[0]
    assert title == "Application launcher" and "fuzzel" in body
    assert "no supported program" in capsys.readouterr().err
    with mock.patch.dict(os.environ, {"LC_ALL": "de_DE.UTF-8"}):
        notify = mock.Mock()
        helpers.run("terminal", env=env, which=finder(), popen=popen, notify=notify)
        assert notify.call_args[0][1].startswith("Es ist kein unterstütztes Programm")


def test_run_reports_a_spawn_failure_and_refuses_helpers_needing_a_target(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    notify = mock.Mock()
    popen = mock.Mock(side_effect=PermissionError(13, "denied"))
    assert helpers.run("terminal", env=env, which=finder("foot"), popen=popen, notify=notify) == 1
    assert "foot" in notify.call_args[0][1]
    with pytest.raises(helpers.HelperError):
        helpers.run("open", env=env, which=finder("gio"))
    with pytest.raises(helpers.HelperError):
        helpers.run("nonsense", env=env)


def test_snapshot_lists_every_helper_and_the_fixed_tools(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    snap = helpers.snapshot(env=env, which=finder("foot", "grim"))
    assert set(snap["helpers"]) == {"terminal", "launcher", "open"}
    assert snap["helpers"]["terminal"]["state"] == "ok"
    assert snap["helpers"]["launcher"]["state"] == "unavailable"
    assert snap["fixed"]["screenshot"] == {"tool": "grim", "available": True}
    assert snap["fixed"]["lock"] == {"tool": "swaylock", "available": False}
    json.dumps(snap)


def test_the_helper_catalog_entries_exist_in_german():
    for helper in helpers.table().helpers.values():
        assert session_text.tr(helper.label, {"LC_ALL": "de_DE.UTF-8"}), helper.label
    assert session_text.tr("Application launcher", {"LC_ALL": "de_DE.UTF-8"}) == "Anwendungsstarter"
    assert "No supported program is installed (looked for: {tools})." in session_text.GERMAN


# --- consumers ----------------------------------------------------------------------

def test_hotkeys_use_the_table_and_the_stub_when_unavailable(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    with mock.patch.dict(os.environ, env):
        keys = {b.get("key"): b.find("action").get("command")
                for b in luna_hotkeys.bindings(finder("foot", "fuzzel"), overrides={})}
        assert keys["W-Return"] == "ricebowl de terminal" and keys["W-space"] == luna_hotkeys.SEARCH
        keys = {b.get("key"): b.find("action").get("command")
                for b in luna_hotkeys.bindings(finder("kitty", "wofi"), overrides={})}
        assert keys["W-Return"] == "kitty" and keys["W-space"] == luna_hotkeys.SEARCH
        keys = {b.get("key"): b.find("action").get("command")
                for b in luna_hotkeys.bindings(finder(), overrides={})}
        assert keys["W-Return"] == "ricebowl de helper --helper-id terminal"
        rows = {row["id"]: row for row in luna_hotkeys.snapshot(which=finder())}
        assert rows["terminal"]["available"] is False
        rows = {row["id"]: row for row in luna_hotkeys.snapshot(which=finder("foot"))}
        assert rows["terminal"]["available"] is True


BASE_RC = """<labwc_config><keyboard><default/>
<keybind key="W-Return"><action name="Execute" command="{term}"/></keybind>
<keybind key="W-space"><action name="Execute" command="{launch}"/></keybind>
<keybind key="W-l"><action name="Execute" command="ricebowl de lock"/></keybind>
</keyboard></labwc_config>"""


def test_luna_rekeys_whatever_program_the_base_rc_holds_and_restores_it(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    with mock.patch.dict(os.environ, env):
        which = finder("kitty", "wofi")
        base = BASE_RC.format(term="kitty", launch="wofi --show drun")
        luna = luna_hotkeys.render(base, True, which=which)
        commands = luna_hotkeys.commands(luna)
        assert commands["W-Return"] == "kitty" and commands["W-space"] == luna_hotkeys.SEARCH
        with mock.patch.object(helpers.shutil, "which", which):
            restored = luna_hotkeys.commands(luna_hotkeys.render(luna, False))
        assert restored["W-Return"] == "kitty" and restored["W-space"] == "wofi --show drun"


def test_packaged_labwc_files_take_the_resolved_program(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    rc = (ROOT / "ricebowl/de/resources/labwc/rc.xml").read_text()
    menu = (ROOT / "ricebowl/de/resources/labwc/menu.xml").read_text()
    same = helpers.labwc_xml_commands(rc, which=finder("foot", "fuzzel"), env=env)
    assert same == rc, "defaults must leave the packaged files byte-identical"
    swapped = helpers.labwc_xml_commands(menu, which=finder("alacritty", "rofi"), env=env)
    ET.fromstring(swapped)
    assert 'command="alacritty"' in swapped and 'command="rofi -show drun"' in swapped
    gone = helpers.labwc_xml_commands(menu, which=finder(), env=env)
    ET.fromstring(gone)
    assert "ricebowl de helper --helper-id terminal" in gone


def test_waybar_and_labwc_menu_say_when_a_helper_is_missing(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    recipe = recipes.parse((ROOT / "examples/wayland/heritage-workstation.json").read_bytes())
    with mock.patch.dict(os.environ, env), mock.patch.object(helpers.shutil, "which", finder()):
        waybar, _css = recipes.waybar_config(recipe, screen_width=1280)
        launcher = json.loads(waybar)["custom/rice-launcher"]
        assert launcher["on-click"] == "ricebowl de helper --helper-id launcher"
        assert "fuzzel" in launcher["tooltip-format"]
        menu = recipes.labwc_menu(recipe)
        assert "Applications (unavailable)" in menu and "Terminal (unavailable)" in menu
        assert "ricebowl de helper --helper-id terminal" in menu
    with mock.patch.dict(os.environ, env), \
            mock.patch.object(helpers.shutil, "which", finder("foot", "fuzzel")):
        menu = recipes.labwc_menu(recipe)
        assert 'command="ricebowl de terminal"' in menu and "(unavailable)" not in menu


def test_password_terminal_uses_the_table_and_the_override(tmp_path):
    env = write_config(tmp_path, config(terminal={"argv": ["kitty", "--hold"],
                                                  "exec": ["kitty", "--hold", "{command}"]}))
    with mock.patch.dict(os.environ, env):
        which = finder("passwd", "kitty", "foot")
        assert daily_settings.password_command(which) == ("kitty", "--hold", "passwd")
    with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(tmp_path / "none"),
                                      "HOME": str(tmp_path / "none")}):
        assert daily_settings.password_command(finder("passwd", "xterm")) == (
            "xterm", "-e", "passwd")
        assert daily_settings.password_command(finder("passwd")) is None


def test_diagnostics_report_the_helpers_without_blocking_the_login(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    names = ("labwc", "waybar", "swaylock", "swayidle", "dbus-run-session", "riceplate-native")
    report = diagnostics.inspect(environment=env, which=finder(*names),
                                 appearance=mock.MagicMock())
    by_name = {check.key: check for check in report.checks}
    assert by_name["terminal"].status == "optional" and "foot" in by_name["terminal"].detail
    assert report.login_prerequisites_ready, "a missing terminal must not block the login"
    report = diagnostics.inspect(environment=env, which=finder(*names, "kitty"),
                                 appearance=mock.MagicMock())
    assert {c.key: c for c in report.checks}["terminal"].status == "ok"


def test_removable_drive_opener_uses_the_table(tmp_path):
    env = write_config(tmp_path, config(open={"argv": ["nemo", "{target}"]}))
    with mock.patch.dict(os.environ, env):
        assert helpers.open_target("/media/usb", which=finder("nemo", "gio")) == [
            "nemo", "/media/usb"]
    with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(tmp_path / "none"),
                                      "HOME": str(tmp_path / "none")}):
        assert helpers.open_target("/media/usb", which=finder("xdg-open")) == [
            "xdg-open", "/media/usb"]
        with pytest.raises(helpers.HelperError):
            helpers.open_target("/media/usb", which=finder())
    assert udisks_watch.helpers is helpers


# --- no stray hard-wired helper bindings --------------------------------------------

HARD_WIRED = re.compile(r"""["'](foot|fuzzel)["']""")
ALLOWED = {
    # data and tests of the table itself, and the free-text catalogue
    "ricebowl/de/helpers.py", "ricebowl/de/session_text.py", "ricebowl/de/terminal_skins.py",
    # a process-name list used to recognise (not start) programs
    "ricebowl/de/app_close.py", "ricebowl/performance.py",
    # emoji picker search data: the word "foot" names the foot emoji, not the terminal
    "ricebowl/de/emoji_data.py",
    # package names RiceCooker must never uninstall (a removal guard, not a command binding)
    "ricebowl/de/package_backends.py",
}


def test_no_session_module_binds_foot_or_fuzzel_directly():
    offenders = []
    for path in sorted((ROOT / "ricebowl").rglob("*.py")):
        relative = str(path.relative_to(ROOT))
        if relative in ALLOWED:
            continue
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if HARD_WIRED.search(line):
                offenders.append(f"{relative}:{number}: {line.strip()}")
    assert not offenders, "foot/fuzzel must come from ricebowl/de/helpers.py:\n" + "\n".join(offenders)
