#!/usr/bin/env python3
"""Generate RiceBowl's original XP-era-feel Luna chimes (LX9).

Deterministic, offline, Python standard library only (``math`` + ``wave``):
short sine/overtone chimes with exponential decay from fixed note tables.
No input audio, no sampled or copied Microsoft sounds, no AI inference.
Output: assets/sounds/ricebowl-luna/{startup,logoff,notify}.wav (22.05 kHz,
16-bit mono). ``--check`` exits 1 when the tracked files differ.
"""
from __future__ import annotations

import io
import math
import struct
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sounds" / "ricebowl-luna"
RATE = 22_050

# (frequency Hz, start s, length s, peak 0..1) per note: original melodies.
SOUNDS = {
    # Rising major arpeggio over a soft fifth pad: "welcome".
    "startup": ((392.00, 0.00, 1.60, 0.20), (587.33, 0.00, 1.60, 0.14),
                (523.25, 0.10, 1.30, 0.34), (659.25, 0.32, 1.10, 0.32),
                (783.99, 0.54, 0.95, 0.30), (1046.50, 0.78, 0.85, 0.26)),
    # Falling three-note phrase: "goodbye".
    "logoff": ((880.00, 0.00, 0.60, 0.30), (698.46, 0.22, 0.60, 0.30),
               (523.25, 0.44, 0.75, 0.32), (261.63, 0.44, 0.75, 0.12)),
    # Two-note balloon "ding".
    "notify": ((987.77, 0.00, 0.30, 0.34), (1318.51, 0.09, 0.30, 0.30)),
    # Short gentle two-tone alert chime: "error".
    "error": ((440.00, 0.00, 0.22, 0.30), (349.23, 0.12, 0.34, 0.32)),
    # Crisp paper-rustle / double-tap chime: "recycle".
    "recycle": ((659.25, 0.00, 0.12, 0.26), (523.25, 0.07, 0.18, 0.24)),
}


def render(notes: tuple[tuple[float, float, float, float], ...]) -> bytes:
    length = max(start + duration for _, start, duration, _ in notes)
    frames = int(length * RATE) + 1
    mix = [0.0] * frames
    for frequency, start, duration, peak in notes:
        first = int(start * RATE)
        count = int(duration * RATE)
        for index in range(count):
            t = index / RATE
            attack = min(1.0, t / 0.008)
            envelope = attack * math.exp(-4.2 * t / duration)
            phase = 2 * math.pi * frequency * t
            sample = math.sin(phase) + 0.28 * math.sin(2 * phase) + 0.08 * math.sin(3 * phase)
            mix[first + index] += peak * envelope * sample / 1.36
    # Short fade at the very end; hard clip guard.
    for index in range(min(220, frames)):
        mix[frames - 1 - index] *= index / 220
    data = b"".join(struct.pack("<h", max(-32767, min(32767, round(value * 32767))))
                    for value in mix)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes(data)
    return buffer.getvalue()


def main(argv: list[str]) -> int:
    check = argv == ["--check"]
    stale = []
    OUT.mkdir(parents=True, exist_ok=True)
    for name, notes in SOUNDS.items():
        path = OUT / f"{name}.wav"
        payload = render(notes)
        if check:
            if not path.is_file() or path.read_bytes() != payload:
                stale.append(path.name)
        else:
            path.write_bytes(payload)
    if stale:
        print("Stale Luna sounds: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
