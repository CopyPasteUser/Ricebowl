"""Pixel checks for scripts/smoke_luna_desktop_pointer.sh (real labwc captures)."""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

ROOT = Path(__file__).resolve().parents[1]
EDGE = (49, 106, 197)  # the rubber band border, 0x316ac5


def load(path):
    return Image.open(path).convert("RGB")


def region(image, x, y, w, h):
    return image.crop((x, y, x + w, y + h))


def differing(a, b):
    diff = ImageChops.difference(a, b).convert("L")
    return sum(1 for value in diff.tobytes() if value > 24)


def near(pixel, expected, tolerance=40):
    return all(abs(p - e) <= tolerance for p, e in zip(pixel, expected))


def main(argv):
    command = argv[0]
    if command == "wallpaper":
        shot = load(argv[1])
        area = region(shot, 640, 150, 300, 220)  # empty desktop, no icon or menu
        stat = ImageStat.Stat(area)
        assert max(stat.stddev) > 3, f"flat desktop, wallpaper is not visible: {stat.stddev}"
        reference = load(ROOT / "assets/wallpapers/luna-hills.jpg")
        scale = max(1024 / reference.width, 768 / reference.height)
        reference = reference.resize((round(reference.width * scale), round(reference.height * scale)))
        left, top = (reference.width - 1024) // 2, (reference.height - 768) // 2
        reference = reference.crop((left, top, left + 1024, top + 768))
        expected = ImageStat.Stat(region(reference, 640, 150, 300, 220)).mean
        for got, want in zip(stat.mean, expected):
            assert abs(got - want) < 30, f"wallpaper colour mismatch {stat.mean} vs {expected}"
    elif command in ("changed", "same"):
        before, after = load(argv[1]), load(argv[2])
        x, y, w, h = map(int, argv[3:7])
        count = differing(region(before, x, y, w, h), region(after, x, y, w, h))
        if command == "changed":
            assert count > 20, f"region {x},{y} {w}x{h} did not change ({count} px)"
        else:
            assert count < 8, f"region {x},{y} {w}x{h} changed unexpectedly ({count} px)"
    elif command == "band":
        # Compare each edge pixel with the wallpaper just outside the band (the
        # left sample sits in the gap between two grid cells, y=196).
        shot = load(argv[1])
        x0, y0, x1, y1 = map(int, argv[2:6])
        mid_x = (x0 + x1) // 2
        for inside, outside in (
            ((mid_x, y0), (mid_x, y0 - 4)),
            ((mid_x, y1 - 1), (mid_x, y1 + 3)),
            ((x0, 196), (x0 - 4, 196)),
            ((x1 - 1, 185), (x1 + 3, 185)),
        ):
            a, b = shot.getpixel(inside), shot.getpixel(outside)
            assert sum(abs(p - q) for p, q in zip(a, b)) > 30, f"no band edge at {inside}: {a} vs {b}"
            assert a[2] > a[0] + 40, f"band edge is not blue at {inside}: {a}"
    else:
        raise SystemExit(f"unknown check {command}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except AssertionError as error:
        print(f"FAIL: {error}", file=sys.stderr)
        sys.exit(1)
