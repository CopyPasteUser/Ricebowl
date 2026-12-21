from pathlib import Path
from ricebowl.de import plymouth_sync


def test_plymouth_theme_mapping():
    assert plymouth_sync.plymouth_theme_for_recipe("phantom") == "phantom"
    assert plymouth_sync.plymouth_theme_for_recipe("meridian") == "meridian"
    assert plymouth_sync.plymouth_theme_for_recipe("classic") == "meridian"
    assert plymouth_sync.plymouth_theme_for_recipe("xp-luna-columns") == "xp-luna"
    assert plymouth_sync.plymouth_theme_for_recipe("luna") == "xp-luna"
    assert plymouth_sync.plymouth_theme_for_recipe("win10") == "win10"
    assert plymouth_sync.plymouth_theme_for_recipe("cobalt") == "win10"
    assert plymouth_sync.plymouth_theme_for_recipe("unknown-rice") is None
    assert plymouth_sync.plymouth_theme_for_recipe(None) is None


def test_current_plymouth_theme_reads_symlink(tmp_path: Path):
    target = tmp_path / "ricebowl-phantom.plymouth"
    target.write_text("[Plymouth Theme]\n", encoding="utf-8")
    link = tmp_path / "default.plymouth"
    link.symlink_to(target)
    assert plymouth_sync.current_plymouth_theme(link) == "phantom"


def test_sync_returns_true_when_already_active(monkeypatch):
    monkeypatch.setattr(plymouth_sync, "current_plymouth_theme", lambda: "phantom")
    assert plymouth_sync.sync_plymouth_for_recipe("phantom") is True


def test_sync_returns_false_for_unknown_recipe():
    assert plymouth_sync.sync_plymouth_for_recipe("totally-unknown") is False
