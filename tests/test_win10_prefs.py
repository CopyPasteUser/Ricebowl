"""win10_prefs.json is shared by the Settings app and the Rust shell."""
import json

from macrice.de import ten_settings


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
