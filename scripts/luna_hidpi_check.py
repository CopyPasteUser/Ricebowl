"""Pixel checks for scripts/smoke_luna_hidpi.sh (real labwc captures).

``sharp REF SHOT SCALE LW LH IX IY``
    Edge sharpness of the taskbar clock and the first desktop label in SHOT
    (2560x1440 at SCALE, logical LWxLH) against the same logical regions of
    REF (the same panel at scale 1). An upscaled 1x buffer spreads every
    glyph edge over SCALE pixels; a buffer painted at the output scale keeps
    one-pixel anti-aliased edges. SHOT fails when it is below the 1x
    reference (85% at an integer scale; 75% at a fractional one, where
    glyphs rasterized at e.g. 19.5 px have more partial-coverage edges than
    13 px ones) or not clearly (1.5x) above the 1x reference upscaled the way
    the compositor would upscale a 1x buffer. The clock string itself moves the
    ratio (72-88% over a day at 1.5x), so smoke_luna_hidpi.sh freezes the
    RicePlate wall clock; the thresholds are not relaxed.
``changed BEFORE AFTER SCALE X Y W H``
    The logical rectangle (in physical pixels at SCALE) changed.
"""
import sys

from PIL import Image, ImageChops

# Logical regions relative to the output: (x, y, w, h); negative x/y are
# measured from the right/bottom edge.
CLOCK = (-64, -24, 60, 18)
LABEL = (6, 64, 92, 18)  # inside a 104x88 desktop icon, below its art


def load(path):
    return Image.open(path).convert("L")


def physical(region, scale, size):
    x, y, w, h = region
    lw, lh = size
    x = lw + x if x < 0 else x
    y = lh + y if y < 0 else y
    return tuple(round(v * scale) for v in (x, y, x + w, y + h))


def edge_sharpness(image):
    """Mean of the strongest 3% neighbour luminance steps (0..255)."""
    width, height = image.size
    data = image.tobytes()
    steps = []
    for row in range(height):
        base = row * width
        for col in range(width):
            value = data[base + col]
            if col + 1 < width:
                steps.append(abs(value - data[base + col + 1]))
            if row + 1 < height:
                steps.append(abs(value - data[base + width + col]))
    steps.sort(reverse=True)
    top = steps[: max(1, len(steps) * 3 // 100)]
    return sum(top) / len(top)


def sharp(reference, shot, scale, lw, lh, ix, iy):
    ref = load(reference)
    img = load(shot)
    failures = []
    for name, region, ref_size in (
        ("clock", CLOCK, (ref.width, ref.height)),
        ("desktop label", (ix + LABEL[0], iy + LABEL[1], LABEL[2], LABEL[3]), (ref.width, ref.height)),
    ):
        crop = ref.crop(physical(region, 1, ref_size))
        base = edge_sharpness(crop)
        upscaled = crop.resize(
            (round(crop.width * scale), round(crop.height * scale)), Image.BILINEAR
        )
        soft = edge_sharpness(upscaled)
        got = edge_sharpness(img.crop(physical(region, scale, (lw, lh))))
        # P2-1: with Wine's Tahoma the 1x reference has hard one-pixel stems,
        # so 2x lands at ~87% of it (Liberation: ~95%); the upscale check
        # below still separates a real 2x paint from a stretched 1x buffer.
        floor = 0.85 if scale == int(scale) else 0.75
        print(
            f"P0-1 sharpness {name}: 1x {base:.1f}, 1x upscaled {soft:.1f}, "
            f"painted at {scale}x {got:.1f}"
        )
        if base < 20:
            failures.append(f"{name}: 1x reference has no text edges ({base:.1f})")
        elif got < base * floor:
            failures.append(f"{name}: {got:.1f} below {floor:.0%} of the 1x reference {base:.1f}")
        elif got < soft * 1.5:
            failures.append(f"{name}: {got:.1f} not above the upscaled 1x buffer {soft:.1f}")
    assert not failures, "; ".join(failures)


def changed(before, after, scale, x, y, w, h):
    box = physical((x, y, w, h), scale, (1, 1))
    diff = ImageChops.difference(load(before).crop(box), load(after).crop(box))
    moved = sum(1 for value in diff.tobytes() if value > 24)
    assert moved > 50, f"region {box} did not change ({moved} pixels)"


def main(argv):
    command, args = argv[0], argv[1:]
    if command == "sharp":
        sharp(args[0], args[1], float(args[2]), *map(int, args[3:7]))
    elif command == "changed":
        changed(args[0], args[1], float(args[2]), *map(int, args[3:7]))
    else:
        raise SystemExit(f"unknown check {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
