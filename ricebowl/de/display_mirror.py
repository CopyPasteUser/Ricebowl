"""Mirroring without a mirror program.

Two monitors that sit on the same place of the desktop show the same thing: the
compositor draws every window on both. That needs no capture, no copy and no
extra process. The repeating monitor keeps its own resolution; its scale is
chosen so that the whole original fits, with black bars where the shapes differ.

The compositor gives new and maximised windows to the monitor that was switched
on first. The repeating one is therefore always switched off and on again.
"""
from __future__ import annotations

from . import wayland_displays

_STEP = 256  # the compositor stores scales in 1/256


def _size(output: wayland_displays.Output) -> tuple[int, int]:
    size = wayland_displays.logical_size(output.current_mode, output.scale, output.transform)
    if size is None:
        raise ValueError("Unknown monitor size")
    return size


def place(source: wayland_displays.Output,
          target: wayland_displays.Output) -> tuple[str, float, tuple[int, int]]:
    """Mode, scale and position with which ``target`` repeats ``source``."""
    width, height = _size(source)

    def pixels(mode: str) -> tuple[int, int, float]:
        size, rate = mode.split("@", 1)
        wide, high = size.split("x", 1)
        return int(wide), int(high), float(rate.removesuffix("Hz"))

    def quality(mode: str) -> tuple[bool, int, bool, float]:
        wide, high, rate = pixels(mode)
        picture = min(wide / width, high / height)
        # Large enough first; then the mode the monitor already shows.
        return (picture >= 0.5, mode == target.current_mode, wide * high, rate)

    mode = max(target.modes, key=quality)
    wide, high, _rate = pixels(mode)
    # Rounded down, so nothing of the original is cut off.
    scale = int(min(wide / width, high / height) * _STEP) / _STEP
    if not 0.5 <= scale <= 4.0:
        raise ValueError("The monitors are too different to show the same picture")
    x, y = source.position
    return mode, scale, (x - round((wide / scale - width) / 2),
                         y - round((high / scale - height) / 2))


def _covers(one: wayland_displays.Output, other: wayland_displays.Output) -> bool:
    (x, y), (width, height) = one.position, _size(one)
    wide, high = _size(other)
    middle = other.position[0] + wide // 2, other.position[1] + high // 2
    return x <= middle[0] < x + width and y <= middle[1] < y + height


def find(outputs, preferred: str | None = None) -> tuple[str, tuple[str, ...]] | None:
    """The original and the monitors that repeat it, or None."""
    for source in sorted(outputs, key=lambda out: _rank(out, preferred)):
        copies = tuple(out.name for out in outputs
                       if out is not source and _covers(out, source) and _covers(source, out))
        if copies:
            return source.name, copies
    return None


def _rank(output: wayland_displays.Output, preferred: str | None):
    built_in = output.name.startswith(("eDP", "LVDS", "DSI"))
    return output.name != preferred, not built_in, output.position != (0, 0), output.name


def original(outputs, preferred: str | None = None) -> str:
    """Which monitor the others repeat: the main one, or the laptop's own."""
    return min(outputs, key=lambda out: _rank(out, preferred)).name
