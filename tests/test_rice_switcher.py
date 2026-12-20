"""Rice switcher of Settings: pictures and the two ways to apply a choice."""
import pytest

pytest.importorskip("cairo")
pytest.importorskip("gi")

from ricebowl.de import recipes, rice_switcher, settings  # noqa: E402


class View(rice_switcher.RiceSwitcherView):
    page = "appearance"

    def __init__(self):
        self.shown = []

    def _background(self, work, done):
        done(work())

    def _reopen_settings_for_live_rice(self, target):
        self.shown.append(("reopen", target))

    def show_page(self, page):
        self.shown.append(("page", page))


def test_every_rice_has_its_own_picture(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    pictures = set()
    tokens = ["classic", "chrome", "xp-luna-columns", "meridian", "win10"]
    for token in tokens:
        surface = rice_switcher.preview(recipes.load(token))
        assert (surface.get_width(), surface.get_height()) == (rice_switcher.WIDTH, rice_switcher.HEIGHT)
        pictures.add(bytes(surface.get_data()))
    assert len(pictures) == len(tokens)


def test_a_click_switches_live_or_saves_for_the_next_login(monkeypatch):
    calls = []
    monkeypatch.setattr(settings, "switch_rice_live",
                        lambda target, expected_active=None: calls.append(("live", target, expected_active)))
    monkeypatch.setattr(settings, "save_next_login",
                        lambda target, saved: calls.append(("save", target, saved)))
    view = View()
    view._choose_rice("win10", "win10", True, "win10")
    assert calls == [] and view.shown == []
    view._choose_rice("meridian", "win10", True, "win10")
    view._choose_rice("meridian", "win10", False, "win10")
    assert calls == [("live", "meridian", "win10"), ("save", "meridian", "win10")]
    assert view.shown == [("reopen", "meridian"), ("page", "appearance")]
