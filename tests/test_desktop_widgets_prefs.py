import json
from unittest import mock

import pytest

from macrice.de import desktop_widgets_prefs as prefs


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
