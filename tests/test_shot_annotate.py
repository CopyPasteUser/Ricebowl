from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from ricebowl.de import shot_annotate as sa
from ricebowl.de import shot_preview


def _sample(size=(120, 90), color=(40, 80, 140, 255)) -> Image.Image:
    return Image.new("RGBA", size, color)


def test_apply_crop_clamps_and_rejects_tiny():
    img = _sample()
    cropped = sa.apply_crop(img, (10, 15, 70, 55))
    assert cropped.size == (60, 40)
    clamped = sa.apply_crop(img, (-5, -5, 200, 200))
    assert clamped.size == (120, 90)
    with pytest.raises(ValueError):
        sa.apply_crop(img, (10, 10, 12, 12))


def test_apply_arrow_modifies_pixels():
    img = _sample()
    out = sa.apply_arrow(img, (10, 10), (90, 70))
    assert out.size == img.size
    assert out.tobytes() != img.tobytes()
    with pytest.raises(ValueError):
        sa.apply_arrow(img, (10, 10), (10, 10))


def test_apply_text_modifies_pixels_and_rejects_empty():
    img = _sample()
    out = sa.apply_text(img, (20, 20), "Hello")
    assert out.size == img.size
    assert out.tobytes() != img.tobytes()
    with pytest.raises(ValueError):
        sa.apply_text(img, (20, 20), "   ")


def test_apply_blur_changes_region_only():
    img = _sample()
    for x in range(20, 60):
        for y in range(20, 60):
            img.putpixel((x, y), (255, 255, 255, 255) if (x + y) % 2 == 0 else (0, 0, 0, 255))
    out = sa.apply_blur(img, (20, 20, 60, 60), radius=8)
    assert out.getpixel((5, 5)) == img.getpixel((5, 5))
    assert out.getpixel((30, 30)) != img.getpixel((30, 30))


def test_apply_rect_and_highlight():
    img = _sample()
    rect = sa.apply_rect(img, (10, 10, 80, 60), color=(255, 212, 59, 255), width=4)
    assert rect.size == img.size
    assert rect.getpixel((5, 5)) == img.getpixel((5, 5))
    assert rect.getpixel((10, 10)) != img.getpixel((10, 10))
    with pytest.raises(ValueError):
        sa.apply_rect(img, (10, 10, 11, 11))

    hl = sa.apply_highlight(img, (20, 20, 70, 50), color=(255, 212, 59, 110))
    assert hl.size == img.size
    assert hl.getpixel((5, 5)) == img.getpixel((5, 5))
    assert hl.getpixel((40, 35)) != img.getpixel((40, 35))
    with pytest.raises(ValueError):
        sa.apply_highlight(img, (20, 20, 21, 21))


def test_shot_preview_uses_ricebowl_module():
    argv = shot_preview._preview_argv(Path("/tmp/test.png"))
    assert "macrice" not in argv
    assert "screenshot-preview" in argv
    ann = shot_preview._annotate_argv(Path("/tmp/test.png"))
    assert "screenshot-annotate" in ann
