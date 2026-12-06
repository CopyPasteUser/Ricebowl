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
``sharp-region NAME REF SHOT SCALE LW LH [IX IY]``
    The same measurement for one named region (see REGIONS): ``icon`` (the
    first desktop icon pictogram, from the idle captures), ``tray`` (text of
    the tray volume card) and ``dialog`` (the Turn Off dialog title), each
    against a 1x capture of the same surface and with the same floors as the
    clock and label (85% of 1x at an integer scale, 75% at a fractional one).
    Measured on labwc 0.7.1 and 0.7.2 (identical): painted/1x is 91-99% at 2,
    84-98% at 1.5 and 97-110% at 1.25, and 1.63-2.33x the upscaled 1x capture
    at 2 and 1.5, 1.36-1.75x at 1.25. The ``icon`` is the fixed My Computer
    pictogram, painted from rectangles. ``quick`` is the row of three 16 px
    Quick Launch glyphs (SDF art rasterized at the physical size):
    painted/1x is 99% at 2, 83% at 1.5 and 91% at 1.25 (1.58x and 1.39x the
    upscaled 1x capture at 1.5 and 1.25). Before the glyph rectangles were
    snapped to the physical pixel grid it was 98%, 70% and 80% (1.34x and
    1.20x upscaled), i.e. below the 75% floor at 1.5 and below the 1.3x
    factor at 1.25: this region fails on that old rendering, the floors are
    the same as for every other region. Icons that come from icon themes
    (task buttons, launcher icons) are not captured by any region here: they
    are covered by the Rust unit tests of the size selection.
``band SHOT SCALE X Y W H``
    A rubber band dragged over the logical rectangle X,Y,W,H lands on the
    scaled rectangle: across the middle of its top and left edge (+-3
    physical pixels) the pure border colour is present, floor(SCALE) to
    ceil(SCALE) pixels thick (one logical pixel), and at an integer scale
    only whole pixels of the three band colours appear. At a fractional scale
    (measured at 1.5 on labwc 0.7.1) the compositor still blends up to two
    extra rows at the horizontal edges (a sub-pixel vertical offset that is
    not understood yet), so there the check allows five colours: it proves
    placement and the border, NOT crispness; that the buffer is the scaled
    one is asserted from the RicePlate "desktop canvas" trace line.
``changed BEFORE AFTER SCALE X Y W H``
    The logical rectangle (in physical pixels at SCALE) changed.
"""
import sys

from PIL import Image, ImageChops

# Logical regions relative to the output: (x, y, w, h); negative x/y are
# measured from the right/bottom edge.
CLOCK = (-64, -24, 60, 18)
LABEL = (6, 64, 92, 18)  # inside a 104x88 desktop icon, below its art


# Named regions for ``sharp-region``: anchor plus (x, y, w, h) in logical
# pixels. Anchors: "icon" (relative to the first desktop icon), "br" (x, y
# from the right/bottom edge of the output), "bl" (x from the left edge, y
# from the bottom edge) and "dialog" (relative to the top-left of the centred
# Turn Off dialog).
REGIONS = {
    # First desktop icon pictogram (48 px art inside the 104x88 icon).
    "icon": dict(anchor="icon", box=(28, 6, 50, 50)),
    # "Output device" and the status line of the volume card (right/bottom
    # anchored, so the card lands on the same logical pixels at every scale).
    "tray": dict(anchor="br", box=(-232, -150, 220, 48)),
    # "Turn off computer" in the dialog title bar (dialog is centred in the
    # work area, i.e. above the 30 px taskbar).
    "dialog": dict(anchor="dialog", box=(14, 10, 100, 22)),
    # The three 16 px Quick Launch glyphs (folder, terminal, desktop) right of
    # the Start button, at the idle (pointer away) state.
    "quick": dict(anchor="bl", box=(104, -26, 96, 22)),
}
DIALOG = (448, 232)
TASKBAR = 30


def soft_required(scale):
    """How far above the compositor-upscaled 1x capture a painted region must be.

    A stretched 1x buffer scores 1.0 by construction. The achievable ratio
    shrinks with the scale factor (1x/upscaled edge metric: 2.5 at 2x, 2.0 at
    1.5x, 1.7 at 1.25x for the clock), so below 1.5x the factor is 1.3
    (measured at 1.25: clock 1.46x, desktop icon 1.36x, label 1.73x). The
    factor at 1.5 and 2 is unchanged.
    """
    return 1.5 if scale >= 1.5 else 1.3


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
        soft_factor = soft_required(scale)
        print(
            f"P0-1 sharpness {name}: 1x {base:.1f}, 1x upscaled {soft:.1f}, "
            f"painted at {scale}x {got:.1f}"
        )
        if base < 20:
            failures.append(f"{name}: 1x reference has no text edges ({base:.1f})")
        elif got < base * floor:
            failures.append(f"{name}: {got:.1f} below {floor:.0%} of the 1x reference {base:.1f}")
        elif got < soft * soft_factor:
            failures.append(
                f"{name}: {got:.1f} not {soft_factor}x above the upscaled 1x buffer {soft:.1f}"
            )
    assert not failures, "; ".join(failures)


def region_box(spec, size, ix, iy):
    """Logical (x, y, w, h) of a named region on an output of logical `size`."""
    x, y, w, h = spec["box"]
    lw, lh = size
    if spec["anchor"] == "icon":
        return (ix + x, iy + y, w, h)
    if spec["anchor"] == "dialog":
        return ((lw - DIALOG[0]) / 2 + x, (lh - TASKBAR - DIALOG[1]) / 2 + y, w, h)
    if spec["anchor"] == "bl":
        return (x, lh + y, w, h)
    return (lw + x, lh + y, w, h)


def sharp_region(name, reference, shot, scale, lw, lh, ix=0, iy=0):
    spec = REGIONS[name]
    ref = load(reference)
    img = load(shot)
    # The 1x reference is a 2560x1440 capture at scale 1: its logical size
    # is its pixel size.
    crop = ref.crop(physical(region_box(spec, (ref.width, ref.height), ix, iy), 1, (1, 1)))
    base = edge_sharpness(crop)
    soft = edge_sharpness(
        crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.BILINEAR)
    )
    got = edge_sharpness(img.crop(physical(region_box(spec, (lw, lh), ix, iy), scale, (1, 1))))
    floor = 0.85 if scale == int(scale) else 0.75
    print(
        f"P0-1 sharpness {name}: 1x {base:.1f}, 1x upscaled {soft:.1f}, "
        f"painted at {scale}x {got:.1f} ({got / base:.0%} of 1x, {got / soft:.2f}x upscaled)"
    )
    failures = []
    if base < 20:
        failures.append(f"{name}: 1x reference has no edges ({base:.1f})")
    elif got < base * floor:
        failures.append(f"{name}: {got:.1f} below {floor:.0%} of the 1x reference {base:.1f}")
    elif got < soft * soft_required(scale):
        failures.append(
            f"{name}: {got:.1f} not {soft_required(scale)}x above the upscaled 1x capture {soft:.1f}"
        )
    assert not failures, "; ".join(failures)


BAND_EDGE = (0x31, 0x6A, 0xC5)


def band(shot, scale, x, y, w, h):
    img = Image.open(shot).convert("RGB")
    s120 = round(scale * 120)

    def phys(v):  # ceil(logical * scale), the buffer rounding of the shell
        return -(-v * s120 // 120)

    top, left = phys(y), phys(x)
    mid_x, mid_y = phys(x + w // 2), phys(y + h // 2)
    probes = {
        "top": [img.getpixel((mid_x, top + d)) for d in range(-3, 4)],
        "left": [img.getpixel((left + d, mid_y)) for d in range(-3, 4)],
    }
    failures = []
    for name, pixels in probes.items():
        thick = sum(1 for pixel in pixels if pixel == BAND_EDGE)
        distinct = len(set(pixels))
        print(f"P0-1 rubber band {name} edge at {scale}x: {thick} border px, {distinct} colours {sorted(set(pixels))}")
        if not int(scale) <= thick <= -(-s120 // 120):
            failures.append(f"{name}: {thick} border pixels for scale {scale}")
        allowed = 3 if scale == int(scale) else 5
        if distinct > allowed:
            failures.append(f"{name}: {distinct} colours across the edge (more than {allowed})")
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
    elif command == "sharp-region":
        sharp_region(args[0], args[1], args[2], float(args[3]), *map(int, args[4:]))
    elif command == "band":
        band(args[0], float(args[1]), *map(int, args[2:6]))
    elif command == "changed":
        changed(args[0], args[1], float(args[2]), *map(int, args[3:7]))
    else:
        raise SystemExit(f"unknown check {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
