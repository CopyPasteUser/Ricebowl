"""Linked picture folders: remembered, scanned live, never copied or changed."""
import json

import pytest

from ricebowl.de import wallpaper_galleries


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / "config" / "ricebowl"
    folder.mkdir(parents=True, mode=0o700)
    return folder / "wallpaper-galleries.json"


@pytest.fixture
def pictures(tmp_path):
    folder = tmp_path / "Bilder"
    (folder / "Urlaub").mkdir(parents=True)
    (folder / ".hidden").mkdir()
    for name in ("b.JPG", "a.png", "notes.txt", ".secret.png", "Urlaub/c.webp", ".hidden/d.png"):
        (folder / name).write_bytes(b"x")
    return folder


def test_folders_are_remembered_once_and_in_order(config, pictures, tmp_path):
    other = tmp_path / "Other"
    other.mkdir()
    assert wallpaper_galleries.folders() == []
    wallpaper_galleries.add(pictures)
    wallpaper_galleries.add(other)
    wallpaper_galleries.add(pictures)
    assert wallpaper_galleries.folders() == [str(pictures), str(other)]
    assert config.stat().st_mode & 0o077 == 0
    wallpaper_galleries.remove(str(pictures))
    assert wallpaper_galleries.folders() == [str(other)]
    assert (pictures / "a.png").exists()


def test_new_pictures_appear_by_themselves(config, pictures):
    names = [path.rsplit("/", 1)[1] for path in wallpaper_galleries.scan(str(pictures)).pictures]
    assert names == ["a.png", "b.JPG", "c.webp"]
    (pictures / "new.jpeg").write_bytes(b"x")
    assert str(pictures / "new.jpeg") in wallpaper_galleries.scan(str(pictures)).pictures


def test_an_absent_folder_stays_listed_but_is_not_reachable(config, pictures):
    wallpaper_galleries.add(pictures)
    pictures.rename(pictures.with_name("moved"))
    gallery = wallpaper_galleries.scan(wallpaper_galleries.folders()[0])
    assert (gallery.reachable, gallery.pictures) == (False, [])
    with pytest.raises(ValueError):
        wallpaper_galleries.add(pictures)


def test_link_circles_and_huge_folders_end(config, pictures, monkeypatch):
    (pictures / "Urlaub" / "loop").symlink_to(pictures)
    assert len(wallpaper_galleries.scan(str(pictures)).pictures) == 3
    monkeypatch.setattr(wallpaper_galleries, "MAX_PICTURES", 2)
    gallery = wallpaper_galleries.scan(str(pictures))
    assert (len(gallery.pictures), gallery.more) == (2, True)


@pytest.mark.parametrize("data", ["{", "[]", {"version": 2, "folders": []},
                                  {"version": 1, "folders": "/x"}, {"version": 1, "folders": ["rel", 3]}])
def test_a_malformed_file_means_no_galleries(config, data):
    config.write_text(data if type(data) is str else json.dumps(data))
    config.chmod(0o600)
    assert wallpaper_galleries.folders() == []
