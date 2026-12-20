"""win10_prefs.json is shared by the Settings app and the Rust shell."""
import json
from pathlib import Path

from ricebowl.de import ten_settings


def _env(tmp_path):
    return {"XDG_CONFIG_HOME": str(tmp_path)}


def test_save_keeps_keys_owned_by_the_rust_shell(tmp_path):
    path = tmp_path / "ricebowl" / "win10_prefs.json"
    path.parent.mkdir()
    tiles = [{"app_id": "foot", "label": "Terminal", "wide": True, "accent_override": None}]
    path.write_text(json.dumps({"dark_mode": False, "pinned_apps": ["foot"], "tiles": tiles}))

    ten_settings.save_win10_prefs({"accent": "#e81123"}, _env(tmp_path))

    saved = json.loads(path.read_text())
    assert saved["accent"] == "#e81123"
    assert saved["dark_mode"] is False
    assert saved["pinned_apps"] == ["foot"]
    assert saved["tiles"] == tiles


def test_save_recovers_from_a_malformed_file(tmp_path):
    path = tmp_path / "ricebowl" / "win10_prefs.json"
    path.parent.mkdir()
    for broken in ("{not json", "[1, 2]"):
        path.write_text(broken)
        ten_settings.save_win10_prefs({"titlebar_accent": True}, _env(tmp_path))
        assert json.loads(path.read_text()) == {
            **ten_settings.DEFAULT_WIN10_PREFS, "titlebar_accent": True,
        }


def test_desktop_icons_switch_one_by_one_and_survive_a_reload(tmp_path):
    prefs = ten_settings.load_win10_prefs(_env(tmp_path))
    assert prefs["show_desktop_icons"] is True
    assert prefs["desktop_icons"] == ["trash", "computer", "files", "network"]

    without = ten_settings.with_desktop_icon(prefs, "network", False)
    assert without == ["trash", "computer", "files"]
    ten_settings.save_win10_prefs(
        {"desktop_icons": without, "show_desktop_icons": False}, _env(tmp_path))
    prefs = ten_settings.load_win10_prefs(_env(tmp_path))
    assert prefs["desktop_icons"] == without
    assert prefs["show_desktop_icons"] is False

    # Switching on twice adds the icon once; the other icons stay.
    prefs["desktop_icons"] = ten_settings.with_desktop_icon(prefs, "network", True)
    assert ten_settings.with_desktop_icon(prefs, "network", True) == [*without, "network"]


def test_a_malformed_icon_list_is_replaced_and_defaults_stay_untouched(tmp_path):
    assert ten_settings.with_desktop_icon({"desktop_icons": "trash"}, "files", True) == ["files"]
    ten_settings.load_win10_prefs(_env(tmp_path))["desktop_icons"].append("broken")
    assert "broken" not in ten_settings.load_win10_prefs(_env(tmp_path))["desktop_icons"]


def test_every_desktop_icon_of_the_settings_page_is_in_both_icon_sets():
    root = Path(__file__).resolve().parents[1] / "assets" / "icons"
    drawn = {"trash": "bin", "files": "home"}
    for name in ("RiceBowl-Ten-Desktop", "RiceBowl-Meridian-Desktop"):
        for action, _label in ten_settings.WIN10_DESKTOP_ICONS:
            assert (root / name / f"{drawn.get(action, action)}.png").is_file()
        assert (root / name / "PROVENANCE.md").is_file()
