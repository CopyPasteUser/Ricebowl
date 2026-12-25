from __future__ import annotations

from pathlib import Path

from ricebowl.de import font_viewer, fonts


def test_group_and_filter_families():
    faces = [
        fonts.FontFace("Inter", "Bold", Path("/usr/share/fonts/Inter-Bold.ttf")),
        fonts.FontFace("Inter", "Regular", Path("/usr/share/fonts/Inter-Regular.ttf")),
        fonts.FontFace("Anton", "Regular", Path("/usr/share/fonts/Anton-Regular.ttf")),
    ]
    grouped = font_viewer.group_families(faces)
    assert [g["family"] for g in grouped] == ["Anton", "Inter"]
    assert [f.style for f in grouped[1]["faces"]] == ["Bold", "Regular"]

    filtered = font_viewer.filter_families(grouped, "int")
    assert [g["family"] for g in filtered] == ["Inter"]
    assert len(font_viewer.filter_families(grouped, "")) == 2
