import json
from unittest import mock

import pytest

from ricebowl.de import desktop_widgets_prefs as prefs


@pytest.fixture(autouse=True)
def no_notify():
    with mock.patch.object(prefs, "notify_shell") as m:
        yield m


def env(tmp_path):
    return {"XDG_CONFIG_HOME": str(tmp_path)}


def test_defaults_and_round_trip(tmp_path, no_notify):
    e = env(tmp_path)
    assert prefs.load(e, "luna") == {"hidden": False, "positions": {}}
    prefs.set_hidden(e, "luna", True)
    assert prefs.load(e, "luna")["hidden"] is True
    prefs.set_hidden(e, "luna", False)
    assert prefs.load(e, "luna")["hidden"] is False
    assert no_notify.call_count == 2


def test_other_looks_preserved(tmp_path):
    e = env(tmp_path)
    path = prefs.config_path(e)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"version": 1, "win10": {"hidden": True, "positions": {"clock": [1, 2]}}}))
    prefs.set_hidden(e, "luna", True)
    prefs.reset_positions(e, "meridian")
    assert prefs.load(e, "win10") == {"hidden": True, "positions": {"clock": [1, 2]}}


def test_malformed_ignored(tmp_path):
    e = env(tmp_path)
    path = prefs.config_path(e)
    path.parent.mkdir(parents=True)
    path.write_text("{nope")
    assert prefs.load(e, "luna") == {"hidden": False, "positions": {}}
    prefs.set_hidden(e, "luna", True)
    assert prefs.load(e, "luna")["hidden"] is True
    path.write_text(json.dumps({"version": 2, "luna": {"hidden": True}}))
    assert prefs.load(e, "luna")["hidden"] is False


def test_reset_keeps_hidden_and_validates_look(tmp_path):
    e = env(tmp_path)
    prefs.set_hidden(e, "luna", True)
    data = json.loads(prefs.config_path(e).read_text())
    data["luna"]["positions"] = {"clock": [3, 4]}
    prefs.config_path(e).write_text(json.dumps(data))
    prefs.reset_positions(e, "luna")
    assert prefs.load(e, "luna") == {"hidden": True, "positions": {}}
    with pytest.raises(ValueError):
        prefs.set_hidden(e, "bogus", True)


def test_disabled_widgets_round_trip_and_survive_other_edits(tmp_path, no_notify):
    e = env(tmp_path)
    assert prefs.load_disabled(e, "meridian") == []
    prefs.set_disabled(e, "meridian", ["vitals", "calendar", "vitals", 7, "x"])
    assert prefs.load_disabled(e, "meridian") == ["calendar", "vitals"]
    prefs.set_hidden(e, "meridian", True)
    prefs.reset_positions(e, "meridian")
    assert prefs.load_disabled(e, "meridian") == ["calendar", "vitals"]
    assert prefs.load_disabled(e, "win10") == []
    prefs.set_disabled(e, "meridian", [])
    assert "disabled" not in json.loads(prefs.config_path(e).read_text())["meridian"]
    with pytest.raises(ValueError):
        prefs.set_disabled(e, "bogus", ["clock"])


def test_disabled_junk_is_ignored(tmp_path):
    e = env(tmp_path)
    path = prefs.config_path(e)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"version": 1, "luna": {"disabled": "vitals"},
                                "win10": {"disabled": ["ok-id", 3, None]}}))
    assert prefs.load_disabled(e, "luna") == []
    assert prefs.load_disabled(e, "win10") == ["ok-id"]


def test_recipe_widgets_lists_meridian_media_widget():
    from ricebowl.de import recipes
    with mock.patch.object(recipes, "selected_recipe", return_value="meridian"):
        widgets = dict(prefs.recipe_widgets("meridian"))
    assert widgets.get("music") == "media"
    assert widgets.get("clock") == "analog-clock"


def test_every_shipped_rice_declares_weather_and_media_and_weather_starts_off():
    from ricebowl.de import recipes
    for look, token in (("meridian", "meridian"), ("win10", "win10"),
                        ("luna", "xp-luna-columns")):
        with mock.patch.object(recipes, "selected_recipe", return_value=token):
            kinds = [kind for _id, kind in prefs.recipe_widgets(look)]
            off = prefs.recipe_default_off(look)
        assert "weather" in kinds and "media" in kinds
        weather = {i for i, k in prefs.recipe_widgets_for(token) if k == "weather"}
        assert weather and weather <= off


def test_set_choices_stores_enabled_and_disabled_with_one_notify(tmp_path, no_notify):
    e = env(tmp_path)
    prefs.set_choices(e, "win10", ["vitals-tile"], ["weather-tile", 3])
    assert prefs.load_disabled(e, "win10") == ["vitals-tile"]
    assert prefs.load_enabled(e, "win10") == ["weather-tile"]
    assert no_notify.call_count == 1
    prefs.set_choices(e, "win10", [], [])
    assert prefs.load_enabled(e, "win10") == [] == prefs.load_disabled(e, "win10")
    with pytest.raises(ValueError):
        prefs.set_choices(e, "bogus", [], [])


def test_sticky_note_round_trip_sanitizes_and_rejects_symlink(tmp_path):
    from ricebowl.de import sticky_note
    e = env(tmp_path)
    assert sticky_note.load(e) == {"title": "", "body": ""}
    with mock.patch.object(sticky_note, "notify_shell") as mocked_notify:
        saved = sticky_note.save(e, "  Todo\nNow  ", "Buy milk\r\nPush code\x07")
        assert mocked_notify.call_count == 1
    assert saved == {"title": "Todo Now", "body": "Buy milk\nPush code"}
    assert sticky_note.load(e) == saved
    p = sticky_note.config_path(e)
    assert (p.stat().st_mode & 0o777) == 0o600
    target = tmp_path / "target.json"
    target.write_text("{}", encoding="utf-8")
    p.unlink()
    p.symlink_to(target)
    assert sticky_note.load(e) == {"title": "", "body": ""}
    with pytest.raises(ValueError):
        sticky_note.save(e, "x", "y")
