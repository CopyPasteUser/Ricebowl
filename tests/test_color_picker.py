from __future__ import annotations

from types import SimpleNamespace

import pytest

from ricebowl.de import color_picker


def test_color_conversions_and_format():
    assert color_picker.rgb_to_hex(217, 4, 22) == "#d90416"
    assert color_picker.hex_to_rgb("#d90416") == (217, 4, 22)
    assert color_picker.hex_to_rgb("0078D7") == (0, 120, 215)
    assert color_picker.rgb_to_hsl(255, 0, 0) == (0, 100, 50)
    fmt = color_picker.format_color(217, 4, 22)
    assert fmt["hex"] == "#d90416"
    assert fmt["rgb"] == "rgb(217, 4, 22)"
    assert fmt["hsl"].startswith("hsl(")
    with pytest.raises(ValueError):
        color_picker.hex_to_rgb("bad")


def test_parse_ppm_pixel_and_pick():
    ppm = b"P6\n# comment\n1 1\n255\n\xd9\x04\x16"
    assert color_picker.parse_ppm_pixel(ppm) == (217, 4, 22)
    with pytest.raises(ValueError):
        color_picker.parse_ppm_pixel(b"P3\n1 1\n255\n")

    def fake_run(cmd, **_kwargs):
        if cmd[0].endswith("slurp"):
            return SimpleNamespace(returncode=0, stdout="10,20 1x1\n", stderr="")
        return SimpleNamespace(returncode=0, stdout=ppm, stderr="")

    rgb = color_picker.pick_screen_pixel(which=lambda name: f"/usr/bin/{name}", run=fake_run)
    assert rgb == (217, 4, 22)


def test_color_history_roundtrip(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path)}
    assert color_picker.load_history(env) == []
    items = color_picker.record_color("#D90416", env=env)
    assert items == ["#d90416"]
    items = color_picker.record_color("#0078d7", env=env)
    assert items == ["#0078d7", "#d90416"]
    # Duplicate moves to front.
    items = color_picker.record_color("#d90416", env=env)
    assert items == ["#d90416", "#0078d7"]
    hist_file = tmp_path / "ricebowl" / "color-history.json"
    assert (hist_file.stat().st_mode & 0o777) == 0o600
