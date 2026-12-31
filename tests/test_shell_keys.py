"""Function row, freed Alt+arrows, power button and own shortcuts in every rice."""
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from ricebowl.de import energy_policy, luna_hotkeys, recipes, shell_keys, window_chrome, window_tiles

ROOT = Path(__file__).resolve().parents[1]
BASE = (ROOT / "ricebowl/de/resources/labwc/rc.xml").read_text(encoding="utf-8")
RICES = {"phantom": "phantom", "meridian": "meridian", "win10": "win10", "luna": "xp-luna-columns"}


@pytest.fixture(autouse=True)
def private_config(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("RICEBOWL_DE_SESSION_CONFIG", raising=False)
    monkeypatch.setattr(window_chrome, "installed_labwc_version", lambda: (0, 7, 4))


def rc(rice: str) -> str:
    recipe = recipes.parse((ROOT / f"examples/wayland/{RICES[rice]}.json").read_bytes())
    power = energy_policy.load()[0]["power_button"]
    return luna_hotkeys.render(window_chrome.labwc_rc(BASE, recipe), rice == "luna",
                               power_button=power)


def last_command(text: str, key: str) -> str | None:
    found = ET.fromstring(text).findall(f"./keyboard/keybind[@key='{key}']")
    assert len(found) <= 1, key
    if not found:
        return None
    action = found[0].findall("action")[-1]
    return action.get("command") or action.findtext("command") or action.get("name")


@pytest.mark.parametrize("rice", RICES)
def test_function_row_works_in_every_rice(rice):
    text = rc(rice)
    for key, command in shell_keys.FN_ROW:
        assert last_command(text, key) == command
    assert "de settings" in last_command(text, "XF86Tools")
    assert "displays" in last_command(text, "XF86Display")


@pytest.mark.parametrize("rice", RICES)
def test_sideways_swipes_change_the_desktop(rice):
    text = rc(rice)
    # Luna has one desktop, as Windows XP had.
    expected = None if rice == "luna" else "GoToDesktop"
    assert [last_command(text, key) for key, _to in shell_keys.SWIPES] == [expected] * 2


@pytest.mark.parametrize("rice", RICES)
def test_super_arrows_reach_halves_and_corners(rice):
    text = rc(rice)
    for key, direction in window_tiles.ARROWS:
        assert last_command(text, key) == window_tiles.COMMAND + direction
    root = ET.fromstring(text)
    regions = {region.get("name"): region for region in root.findall("./regions/region")}
    assert len(root.findall("regions")) == 1 and len(regions) == 4
    for key, direction in window_tiles.HALVES:
        action = root.find(f"./keyboard/keybind[@key='{key}']/action")
        assert (action.get("name"), action.findtext("direction")) == ("SnapToEdge", direction)
    for key, name, x, y in window_tiles.CORNERS:
        action = root.find(f"./keyboard/keybind[@key='{key}']/action")
        assert (action.get("name"), action.findtext("region")) == ("SnapToRegion", name)
        place = regions[name]
        assert (place.get("x"), place.get("y")) == (x, y)
        assert place.get("width") == place.get("height") == "50%"


def test_tiles_leave_with_the_rice_and_keep_foreign_regions():
    root = ET.fromstring(BASE)
    ET.SubElement(ET.SubElement(root, "regions"), "region", name="mine", x="0%", y="0%",
                  width="10%", height="10%")
    before = ET.tostring(root)
    for _again in range(2):
        window_tiles.apply(root)
    assert len(root.findall("./regions/region")) == 5
    assert window_tiles.remove(root) and ET.tostring(root) == before
    assert not window_tiles.remove(root)


def test_the_panel_uses_the_same_hidden_keys():
    source = (ROOT / "components/riceplate-wayland/src/window_tiling.rs").read_text()
    assert "const FIRST_NAME: usize = 25;" in source
    keys = [row[0] for row in (*window_tiles.HALVES, *window_tiles.CORNERS)]
    assert keys == [f"F{number}" for number in range(25, 33)]


def test_a_meridian_shortcut_on_an_arrow_goes_first(tmp_path):
    from ricebowl.de import meridian_settings
    (tmp_path / "ricebowl").mkdir(mode=0o700)
    meridian_settings.save_shortcuts({**meridian_settings.load_shortcuts(),
                                      "mission_control": "W-Up"})
    text = rc("meridian")
    assert last_command(text, "W-Up").endswith("mission-control")
    assert last_command(text, "W-Down").endswith("tile-down")


@pytest.mark.parametrize("rice", RICES)
def test_alt_arrows_stay_with_the_program(rice):
    text = rc(rice)
    for key in shell_keys.MASKED:
        assert last_command(text, key) == "None"


@pytest.mark.parametrize("rice", RICES)
@pytest.mark.parametrize("choice,ending", [("ask", "turn-off"), ("suspend", "--action suspend"),
                                           ("nothing", None)])
def test_power_button_follows_the_saved_choice(rice, choice, ending):
    energy_policy.save({"power_button": choice})
    command = last_command(rc(rice), "XF86PowerOff")
    assert command is None if ending is None else command.endswith(ending)


def test_emoji_and_search_keys():
    assert last_command(rc("phantom"), "W-period").endswith("de emoji")
    assert last_command(rc("luna"), "W-period").endswith("de emoji")
    assert last_command(rc("luna"), "W-space").endswith("--desktop-command search")
    assert last_command(rc("win10"), "W-space").endswith("--desktop-command spotlight")


@pytest.mark.parametrize("rice", ["phantom", "win10"])
def test_own_shortcuts_are_saved_and_bound(rice):
    shell_keys.save_custom(rice, [{"key": "W-F9", "command": "foot"},
                                  {"key": "XF86Tools", "command": "xeyes"}])
    text = rc(rice)
    assert last_command(text, "W-F9") == shell_keys.MARKER + "foot"
    assert last_command(text, "XF86Tools") == shell_keys.MARKER + "xeyes"
    if rice == "phantom":  # without the cancel step the bare Super tap would open Start too
        first = ET.fromstring(text).find("./keyboard/keybind[@key='W-F9']/action")
        assert first.findtext("command") == window_chrome.SUPER_CANCEL_COMMAND
    with pytest.raises(ValueError, match="already used by"):
        shell_keys.save_custom(rice, [{"key": "W-e", "command": "foot"}])


def live(monkeypatch, tmp_path, rice: str) -> Path:
    folder = tmp_path / "ricebowl-labwc-test"
    folder.mkdir(mode=0o700)
    path = folder / "rc.xml"
    path.write_text(rc(rice), encoding="utf-8")
    path.chmod(0o600)
    monkeypatch.setenv("RICEBOWL_DE_SESSION_CONFIG", str(folder))
    monkeypatch.setattr(shell_keys.shutil, "which", lambda _name: None)
    return path


@pytest.mark.parametrize("rice", RICES)
def test_a_new_power_button_choice_reaches_the_running_session(monkeypatch, tmp_path, rice):
    path = live(monkeypatch, tmp_path, rice)
    before = path.read_text(encoding="utf-8")
    energy_policy.save({"power_button": "suspend"})
    assert shell_keys.refresh_live()
    after = path.read_text(encoding="utf-8")
    assert last_command(after, "XF86PowerOff").endswith("--action suspend")
    keys = [{kb.get("key") for kb in ET.fromstring(text).iter("keybind")} for text in (before, after)]
    assert keys[0] == keys[1]


def test_own_shortcuts_change_live_without_leftovers(monkeypatch, tmp_path):
    path = live(monkeypatch, tmp_path, "phantom")
    shell_keys.save_custom("phantom", [{"key": "C-A-t", "command": "foot"}])
    assert last_command(path.read_text(encoding="utf-8"), "C-A-t") == shell_keys.MARKER + "foot"
    shell_keys.save_custom("phantom", [])
    assert last_command(path.read_text(encoding="utf-8"), "C-A-t") is None


@pytest.mark.parametrize("rice", ["phantom", "win10", "meridian"])
def test_luna_keys_are_never_written_into_another_rice(monkeypatch, tmp_path, rice):
    path = live(monkeypatch, tmp_path, rice)
    before = path.read_bytes()
    assert luna_hotkeys.apply_live() is False
    assert path.read_bytes() == before


def test_an_own_meridian_key_replaces_the_shared_one(monkeypatch, tmp_path):
    from ricebowl.de import meridian_settings
    path = live(monkeypatch, tmp_path, "meridian")
    meridian_settings.save_custom_shortcuts([{"key": "A-Left", "command": "foot"}])
    assert last_command(path.read_text(encoding="utf-8"), "A-Left").endswith("foot")
