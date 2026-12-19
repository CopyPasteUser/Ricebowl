#!/usr/bin/env python3
"""Generate the original per-rice system sounds (OGG Vorbis).

Pure standard-library synthesis (numpy is not needed): decaying sine partials
and low-passed noise with a fixed seed, so the output is deterministic. Each
rice has its own timbre and its own short melodic figures; nothing is sampled,
recorded, or imitated note-for-note from any other sound set.

    python3 scripts/gen_rice_sounds.py [--wav-only] [--out DIR]

Sets: meridian (soft glassy bells), luna (warm bright major chimes),
cobalt (clean, dry marimba/pluck tones). Events: login, logout, error,
notification, empty-trash, device-in, device-out. WAV is rendered to a
temporary directory and encoded with ffmpeg (libvorbis) or oggenc; if neither
is installed the script stops with an error instead of faking an OGG.
"""
from __future__ import annotations

import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

RATE = 44_100
PEAK = 10 ** (-3 / 20)  # -3 dBFS
EVENTS = ("login", "logout", "error", "notification", "empty-trash", "device-in", "device-out",
          "screenshot", "volume", "alert")
ROOT = Path(__file__).resolve().parents[1] / "assets" / "sounds"

# note frequencies (equal temperament, A4 = 440)
def hz(name: str) -> float:
    names = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    semitone = names[name[0]]
    rest = name[1:]
    if rest[0] == "#":
        semitone += 1
        rest = rest[1:]
    elif rest[0] == "b":
        semitone -= 1
        rest = rest[1:]
    octave = int(rest)
    return 440.0 * 2 ** ((semitone + 12 * (octave - 4) - 9) / 12)


# --- instruments: (partial ratio, amplitude, decay multiplier) ---------------
GLASS = ((1.0, 1.0, 1.0), (2.76, 0.28, 1.8), (5.4, 0.1, 2.6), (3.0, 0.12, 1.4))
CHIME = ((1.0, 1.0, 1.0), (2.0, 0.45, 1.2), (3.0, 0.25, 1.5), (4.0, 0.12, 2.0), (5.0, 0.06, 2.5))
MARIMBA = ((1.0, 1.0, 1.0), (3.9, 0.35, 4.0), (9.2, 0.08, 8.0))


def note(buf: list[float], start: float, freq: float, length: float, decay: float,
         gain: float, parts, attack: float = 0.004, detune: float = 0.0) -> None:
    first = int(start * RATE)
    count = int(length * RATE)
    if first + count > len(buf):
        count = len(buf) - first
    a = max(1, int(attack * RATE))
    for i in range(max(0, count)):
        t = i / RATE
        env = min(1.0, i / a)
        value = 0.0
        for ratio, amp, mult in parts:
            f = freq * ratio
            if f > 18000:
                continue
            e = math.exp(-t * decay * mult)
            value += amp * e * math.sin(2 * math.pi * f * t)
            if detune:
                value += 0.5 * amp * e * math.sin(2 * math.pi * f * (1 + detune) * t)
        buf[first + i] += gain * env * value


def noise(buf: list[float], start: float, length: float, decay: float, gain: float,
          smooth: float, seed: int, sweep: float = 0.0) -> None:
    """Low-passed noise burst; ``sweep`` > 0 opens the filter over time (a soft whoosh)."""
    rng = random.Random(seed)
    first = int(start * RATE)
    count = min(int(length * RATE), len(buf) - first)
    state = 0.0
    for i in range(max(0, count)):
        t = i / RATE
        k = min(0.95, smooth + sweep * t)
        state = k * state + (1 - k) * rng.uniform(-1, 1)
        env = math.exp(-t * decay) * min(1.0, i / (0.01 * RATE))
        buf[first + i] += gain * env * state * 3.0


def echo(buf: list[float], taps) -> list[float]:
    out = list(buf)
    for delay, level in taps:
        d = int(delay * RATE)
        for i in range(d, len(buf)):
            out[i] += level * buf[i - d]
    return out


def finish(buf: list[float]) -> list[float]:
    peak = max(abs(v) for v in buf) or 1.0
    scale = PEAK / peak
    fade_in, fade_out = int(0.004 * RATE), int(0.04 * RATE)
    out = [v * scale for v in buf]
    for i in range(min(fade_in, len(out))):
        out[i] *= i / fade_in
    for i in range(min(fade_out, len(out))):
        out[-1 - i] *= i / fade_out
    return out


def blank(seconds: float) -> list[float]:
    return [0.0] * int(seconds * RATE)


# --- the three rices ---------------------------------------------------------
def meridian() -> dict[str, list[float]]:
    out = {}

    def seq(length, steps, decay=3.2, gain=0.5, reverb=((0.11, 0.22), (0.23, 0.12))):
        buf = blank(length)
        for at, name, g in steps:
            note(buf, at, hz(name), length - at, decay, gain * g, GLASS, 0.006)
        return echo(buf, reverb)

    out["login"] = seq(2.4, [(0, "D5", 0.8), (0.16, "A5", 0.8), (0.34, "F#5", 0.8), (0.56, "D6", 1.0),
                              (0.56, "A4", 0.5)], decay=2.0)
    out["logout"] = seq(1.9, [(0, "A5", 0.9), (0.18, "F#5", 0.8), (0.36, "D5", 0.8), (0.36, "A4", 0.6)],
                        decay=2.4)
    out["error"] = seq(1.1, [(0, "D4", 1.0), (0, "G#4", 0.7), (0.2, "D4", 0.9), (0.2, "G#4", 0.6)],
                       decay=5.5, reverb=((0.07, 0.15),))
    out["notification"] = seq(1.2, [(0, "A5", 0.9), (0.13, "E6", 0.8)], decay=4.5)
    buf = blank(1.1)
    noise(buf, 0.0, 0.5, 6.0, 0.35, 0.6, 11, sweep=0.5)
    note(buf, 0.05, hz("D3"), 0.9, 5.0, 0.6, GLASS, 0.01)
    out["empty-trash"] = echo(buf, ((0.08, 0.2),))
    out["device-in"] = seq(1.0, [(0, "E5", 0.8), (0.11, "B5", 0.9)], decay=5.0)
    out["device-out"] = seq(1.0, [(0, "B5", 0.8), (0.11, "E5", 0.9)], decay=5.0)
    buf = blank(0.45)
    noise(buf, 0.0, 0.05, 60.0, 0.5, 0.7, 5)
    noise(buf, 0.12, 0.06, 50.0, 0.45, 0.6, 6)
    out["screenshot"] = echo(buf, ((0.05, 0.15),))
    out["volume"] = seq(0.25, [(0, "E6", 0.6)], decay=18.0, reverb=((0.03, 0.08),))
    out["alert"] = seq(0.9, [(0, "B4", 0.9), (0.09, "E5", 0.7)], decay=6.0)
    return out


def luna() -> dict[str, list[float]]:
    out = {}

    def seq(length, steps, decay=2.6, gain=0.4):
        buf = blank(length)
        for at, name, g in steps:
            note(buf, at, hz(name), length - at, decay, gain * g, CHIME, 0.003, detune=0.003)
        return echo(buf, ((0.09, 0.16),))

    out["login"] = seq(2.5, [(0, "C5", 0.8), (0.12, "E5", 0.8), (0.24, "G5", 0.8), (0.36, "C6", 0.9),
                              (0.5, "E6", 0.7), (0.5, "G4", 0.5), (0.5, "C5", 0.5)], decay=1.8)
    out["logout"] = seq(2.0, [(0, "G5", 0.8), (0.14, "E5", 0.8), (0.28, "C5", 0.9), (0.28, "G4", 0.6)],
                        decay=2.2)
    out["error"] = seq(1.2, [(0, "F4", 1.0), (0, "B4", 0.8), (0.22, "F4", 1.0), (0.22, "B4", 0.7)],
                       decay=5.0)
    out["notification"] = seq(1.3, [(0, "G5", 0.8), (0.12, "C6", 0.9), (0.24, "E6", 0.8)], decay=4.0)
    buf = blank(1.3)
    noise(buf, 0.0, 0.7, 4.5, 0.4, 0.45, 23, sweep=0.35)
    note(buf, 0.1, hz("A5"), 1.0, 4.0, 0.4, CHIME, 0.004)
    note(buf, 0.22, hz("E6"), 1.0, 4.5, 0.3, CHIME, 0.004)
    out["empty-trash"] = echo(buf, ((0.09, 0.15),))
    out["device-in"] = seq(1.0, [(0, "C5", 0.8), (0.1, "G5", 0.9), (0.2, "C6", 0.8)], decay=5.0)
    out["device-out"] = seq(1.0, [(0, "C6", 0.8), (0.1, "G5", 0.9), (0.2, "C5", 0.8)], decay=5.0)
    buf = blank(0.5)
    noise(buf, 0.0, 0.08, 35.0, 0.45, 0.5, 31)
    note(buf, 0.06, hz("G6"), 0.4, 9.0, 0.25, CHIME, 0.002)
    out["screenshot"] = echo(buf, ((0.06, 0.12),))
    out["volume"] = seq(0.3, [(0, "C6", 0.6)], decay=14.0)
    out["alert"] = seq(1.0, [(0, "E5", 0.9), (0, "G#5", 0.6)], decay=5.5)
    return out


def cobalt() -> dict[str, list[float]]:
    out = {}

    def seq(length, steps, decay=6.0, gain=0.55):
        buf = blank(length)
        for at, name, g in steps:
            note(buf, at, hz(name), length - at, decay, gain * g, MARIMBA, 0.002)
        return buf

    out["login"] = seq(1.8, [(0, "A4", 0.8), (0.14, "C5", 0.8), (0.28, "E5", 0.8), (0.46, "A5", 1.0),
                              (0.46, "E4", 0.5)], decay=3.2)
    out["logout"] = seq(1.5, [(0, "E5", 0.9), (0.15, "C5", 0.8), (0.3, "A4", 1.0), (0.3, "A3", 0.6)],
                        decay=3.8)
    out["error"] = seq(0.8, [(0, "A3", 1.0), (0, "Eb4", 0.7), (0.17, "A3", 1.0), (0.17, "Eb4", 0.7)],
                       decay=8.0)
    out["notification"] = seq(0.9, [(0, "E6", 0.8), (0.1, "A5", 1.0)], decay=7.0)
    buf = blank(0.9)
    for n, at in enumerate((0.0, 0.07, 0.15, 0.26, 0.4)):
        noise(buf, at, 0.12, 40.0, 0.5 * (0.8 ** n), 0.55, 40 + n)
    note(buf, 0.36, hz("A3"), 0.5, 9.0, 0.4, MARIMBA, 0.003)
    out["empty-trash"] = buf
    out["device-in"] = seq(0.7, [(0, "A4", 0.8), (0.09, "E5", 1.0)], decay=8.0)
    out["device-out"] = seq(0.7, [(0, "E5", 0.8), (0.09, "A4", 1.0)], decay=8.0)
    buf = blank(0.35)
    noise(buf, 0.0, 0.04, 80.0, 0.55, 0.6, 51)
    note(buf, 0.02, hz("A5"), 0.3, 14.0, 0.25, MARIMBA, 0.002)
    out["screenshot"] = buf
    out["volume"] = seq(0.2, [(0, "A5", 0.6)], decay=22.0)
    out["alert"] = seq(0.6, [(0, "C5", 0.9), (0.08, "A4", 0.8)], decay=9.0)
    return out


SETS = {"meridian": meridian, "luna": luna, "cobalt": cobalt}


def write_wav(path: Path, samples: list[float]) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, round(v * 32767))))
                                 for v in samples))


def encode(wav: Path, ogg: Path) -> None:
    if shutil.which("ffmpeg"):
        argv = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(wav), "-map_metadata", "-1",
                "-fflags", "+bitexact", "-c:a", "libvorbis", "-q:a", "2", str(ogg)]
    elif shutil.which("oggenc"):
        argv = ["oggenc", "-q", "2", "-Q", "-o", str(ogg), str(wav)]
    else:
        raise SystemExit("gen_rice_sounds: neither ffmpeg nor oggenc is installed; cannot encode OGG Vorbis")
    subprocess.run(argv, check=True)


def main(argv: list[str]) -> int:
    out_dir = ROOT
    if "--out" in argv:
        out_dir = Path(argv[argv.index("--out") + 1])
    for name, build in SETS.items():
        rendered = build()
        target = out_dir / name
        target.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            for event in EVENTS:
                samples = finish(rendered[event])
                wav = Path(tmp) / f"{event}.wav"
                write_wav(wav, samples)
                if "--wav-only" in argv:
                    shutil.copy(wav, target / wav.name)
                else:
                    encode(wav, target / f"{event}.ogg")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
