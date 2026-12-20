"""Every rice keeps its own desktop picture, also across a live switch."""
import json
from unittest import mock

import pytest

from ricebowl.de import notification_prefs, recipes, wallpaper_prefs


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setenv("RICEBOWL_DE_RECIPE", "win10")
    folder = tmp_path / "ricebowl"
    folder.mkdir(mode=0o700)
    return folder / "ricespice-wallpaper.json"


def _picture(stem):
    return next(path for name, _label, path in wallpaper_prefs.bundled_wallpapers() if name == stem)


def test_pictures_of_two_rices_do_not_touch_each_other(config):
    wallpaper_prefs.save(_picture("aurora-day"), "fit", rice="meridian")
    wallpaper_prefs.save(_picture("classic-teal"))  # the running rice: win10
    assert wallpaper_prefs.load("meridian")["path"] == str(_picture("aurora-day"))
    assert wallpaper_prefs.load()["path"] == str(_picture("classic-teal"))
    assert wallpaper_prefs.load("classic") is None
    wallpaper_prefs.save(None)
    assert wallpaper_prefs.load() is None
    assert wallpaper_prefs.for_recipe(recipes.load("meridian")) == (_picture("aurora-day"), "fit")


def test_the_shared_picture_of_an_old_version_goes_to_one_rice(config):
    old = {"version": 1, "path": str(_picture("ten-blue")), "mode": "fill", "dynamic": True}
    config.write_text(json.dumps(old))
    config.chmod(0o600)
    assert wallpaper_prefs.load("meridian")["dynamic"] is True
    wallpaper_prefs.adopt("win10")
    wallpaper_prefs.adopt("meridian")  # a second call changes nothing
    assert wallpaper_prefs.load("win10")["path"] == old["path"]
    assert wallpaper_prefs.load("meridian") is None


@pytest.mark.parametrize("text", ["{", "[]", '{"version": 3, "rices": {}}',
                                  '{"version": 2, "rices": {"win10": {"path": "x"}}}'])
def test_a_malformed_file_means_the_picture_of_the_rice(config, text):
    config.write_text(text)
    config.chmod(0o600)
    assert wallpaper_prefs.load("win10") is None
    wallpaper_prefs.save(_picture("ten-blue"), rice="win10")
    assert wallpaper_prefs.load("win10")["mode"] == "fill"


def test_automatic_light_dark_follows_the_mode_of_the_same_rice(config):
    wallpaper_prefs.save(_picture("ten-blue"), dynamic=True, rice="win10")
    prefs = config.with_name("win10_prefs.json")
    for dark, stem in ((True, "ten-midnight"), (False, "ten-blue")):
        prefs.write_text(json.dumps({"dark_mode": dark}))
        assert wallpaper_prefs.for_recipe(recipes.load("win10"))[0] == _picture(stem)


def test_notifications_have_the_look_of_each_rice(config):
    env = {"XDG_CONFIG_HOME": str(config.parents[1]), "RICEBOWL_DE_NESTED": "1"}
    styles = {name: notification_prefs.for_recipe(recipes.load(name), env, lambda _tool: None)
              for name in ("win10", "meridian", "xp-luna-columns", "classic")}
    assert "border-radius=0" in styles["win10"] and "anchor=bottom-right" in styles["win10"]
    assert "anchor=top-right" in styles["meridian"]
    assert "#ffffe1" in styles["xp-luna-columns"]
    assert len(set(styles.values())) == 4
    for text in styles.values():
        assert "[mode=ricebowl-do-not-disturb]\ninvisible=1" in text and len(text) <= 2048


def test_a_live_switch_restyles_the_private_notification_file_only(config, tmp_path):
    from ricebowl.de import rust_supervisor
    target = tmp_path / "mako.conf"
    target.write_text("old")
    env = {"XDG_CONFIG_HOME": str(tmp_path), "RICEBOWL_DE_MAKO_CONFIG": str(target)}
    with mock.patch.object(rust_supervisor.shutil, "which", return_value="/usr/bin/makoctl"), \
            mock.patch.object(rust_supervisor.subprocess, "run") as run:
        rust_supervisor._restyle_notifications(recipes.load("win10"), env)
        assert "Windows 10 toasts" in target.read_text()
        assert run.call_args.args[0] == ["/usr/bin/makoctl", "reload"]
        link = tmp_path / "link" / "mako.conf"
        link.parent.mkdir()
        link.symlink_to(target)
        rust_supervisor._restyle_notifications(
            recipes.load("meridian"), {**env, "RICEBOWL_DE_MAKO_CONFIG": str(link)})
        assert "Windows 10 toasts" in target.read_text()


def test_phantom_and_bundled_wallpapers_resolve_non_jpg_files(config):
    recipe = recipes.load("phantom")
    resolved = recipes.wallpaper_path(recipe)
    assert resolved.name == "phantom-crimson.png"
    assert resolved.is_file()
    wp, mode = wallpaper_prefs.for_recipe(recipe)
    assert wp == resolved
    assert wp.is_file()
    assert mode == "fill"

    for name in recipes.WALLPAPERS:
        wall_dir = wallpaper_prefs.BUNDLED_DIR
        if any((wall_dir / f"{name}{ext}").is_file()
               for ext in (".jpg", ".png", ".webp", ".jpeg")):
            candidate = recipes.wallpaper_path(
                recipes.load("classic").__class__(
                    **{**recipes.load("classic").__dict__, "wallpaper": name, "theme": None}
                )
            )
            assert candidate.is_file(), f"Bundled wallpaper {name} did not resolve to a file"
