"""Wallpaper tint for the Meridian menu bar and Dock (S10.1)."""
import json
import os
import stat
from pathlib import Path

import pytest

from ricebowl.de import wallpaper_tint as wt

ROOT = Path(__file__).resolve().parents[1]


def _solid(width, height, top_rgb, bottom_rgb):
    rows = []
    for y in range(height):
        colour = top_rgb if y < height // 2 else bottom_rgb
        rows.append(bytes(colour) * width)
    return b"".join(rows)


def test_zone_means_reads_top_and_bottom_strip_separately():
    pixels = _solid(8, 20, (200, 100, 50), (10, 20, 30))
    assert wt.zone_means(pixels, 8, 20) == {"top": "#c86432", "bottom": "#0a141e"}


def test_zone_means_respects_rowstride_and_alpha_channel():
    row = bytes((1, 2, 3, 255) * 4) + b"\x00" * 4  # 4 px RGBA plus 4 bytes of padding
    assert wt.zone_means(row * 3, 4, 3, channels=4, rowstride=20)["top"] == "#010203"


def test_zone_means_rejects_short_or_odd_buffers():
    with pytest.raises(ValueError):
        wt.zone_means(b"\x00" * 5, 4, 4)
    with pytest.raises(ValueError):
        wt.zone_means(b"", 0, 0)


def test_bundled_day_wallpaper_is_lighter_than_night_at_the_top():
    pytest.importorskip("PIL")
    day = wt.compute(ROOT / "assets/wallpapers/meridian-day.jpg")
    night = wt.compute(ROOT / "assets/wallpapers/meridian-night.jpg")
    assert day and night
    assert int(day["top"][1:3], 16) > int(night["top"][1:3], 16)


def test_unreadable_image_yields_no_tint(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    assert wt.compute(bad) is None
    assert wt.compute(tmp_path / "missing.png") is None


def test_publish_writes_into_the_session_dir_only_and_removes_a_stale_file(tmp_path):
    pytest.importorskip("PIL")
    session = tmp_path / "session"
    session.mkdir(mode=0o700)
    env = {"RICEBOWL_DE_SESSION_CONFIG": str(session), "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
           "HOME": str(tmp_path)}
    assert wt.publish(ROOT / "assets/wallpapers/meridian-day.jpg", env) is True
    target = session / "wallpaper-tint.json"
    data = json.loads(target.read_text())
    assert data["version"] == 1 and set(data) == {"version", "top", "bottom"}
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o600
    assert not (tmp_path / "cfg").exists(), "the owner's profile is never touched"
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"nope")
    assert wt.publish(bad, env) is False
    assert not target.exists()


def test_publish_without_a_session_dir_does_nothing(tmp_path):
    pytest.importorskip("PIL")
    env = {"XDG_CONFIG_HOME": str(tmp_path / "cfg"), "HOME": str(tmp_path)}
    assert wt.publish(ROOT / "assets/wallpapers/meridian-day.jpg", env) is False
    assert not (tmp_path / "cfg").exists()
    missing = {"RICEBOWL_DE_SESSION_CONFIG": str(tmp_path / "absent")}
    assert wt.publish(ROOT / "assets/wallpapers/meridian-day.jpg", missing) is False


def test_compute_decodes_in_a_child_and_loads_no_image_library_here():
    # The resident session supervisor calls compute(); GdkPixbuf, GObject, cairo
    # and PIL must not stay mapped in it after a wallpaper change.
    import subprocess
    import sys
    probe = ("import sys; from ricebowl.de import wallpaper_tint as wt; "
             "t = wt.compute(sys.argv[1]); assert t and set(t) == {'top', 'bottom'}, t; "
             "loaded = sorted(m for m in ('gi', 'PIL', 'cairo') if m in sys.modules); "
             "assert not loaded, loaded")
    subprocess.run([sys.executable, "-c", probe, str(ROOT / "assets/wallpapers/meridian-day.jpg")],
                   cwd=ROOT, check=True, timeout=60)


def test_compute_rejects_malformed_child_output(monkeypatch):
    class Done:
        returncode = 0
        stdout = b'{"top": "#zzzzzz", "bottom": "#000000"}\n'
    monkeypatch.setattr(wt.subprocess, "run", lambda *a, **k: Done())
    assert wt.compute(ROOT / "assets/wallpapers/meridian-day.jpg") is None
    Done.stdout = b'{"top": "#010203", "bottom": "#a0b0c0", "x": 1}'
    assert wt.compute(ROOT / "assets/wallpapers/meridian-day.jpg") is None
    Done.stdout = b'{"top": "#010203", "bottom": "#a0b0c0"}'
    assert wt.compute(ROOT / "assets/wallpapers/meridian-day.jpg") == {"top": "#010203",
                                                                         "bottom": "#a0b0c0"}
    Done.returncode = 1
    assert wt.compute(ROOT / "assets/wallpapers/meridian-day.jpg") is None


def test_compute_gives_up_on_a_hung_decoder(monkeypatch):
    def hang(*args, **kwargs):
        raise wt.subprocess.TimeoutExpired(args[0], kwargs.get("timeout"))
    monkeypatch.setattr(wt.subprocess, "run", hang)
    assert wt.compute(ROOT / "assets/wallpapers/meridian-day.jpg") is None
