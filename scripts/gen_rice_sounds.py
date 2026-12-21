#!/usr/bin/env python3
"""Generate the original per-rice system sounds (OGG Vorbis).

Pure standard-library synthesis (numpy is not needed): decaying sine partials
and low-passed noise with a fixed seed, so the output is deterministic. Each
rice has its own timbre and its own short melodic figures; nothing is sampled,
recorded, or imitated note-for-note from any other sound set.

    python3 scripts/gen_rice_sounds.py [--wav-only] [--out DIR]

Sets: meridian (organic wooden kalimba + soft airy glass harmonics, F major / D lydian),
luna (lush chorus-detuned celesta / e-piano + warm pad, Eb major bright chimes),
cobalt (dry percussive FM/pluck synth with snappy pitch-envelope attack, C minor / pentatonic).
Events: login, logout, error, notification, empty-trash, device-in, device-out,
screenshot, volume, alert. WAV is rendered to a temporary directory and encoded
with ffmpeg (libvorbis) or oggenc; if neither is installed the script stops with
an error instead of faking an OGG.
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
          "screenshot", "volume", "alert", "menu-open", "click", "focus")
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
KALIMBA = ((1.0, 1.0, 1.0), (2.0, 0.14, 2.2), (3.0, 0.08, 3.6), (5.8, 0.04, 6.0))
GLASS = ((1.0, 1.0, 1.0), (2.76, 0.28, 1.8), (5.4, 0.1, 2.6), (3.0, 0.12, 1.4))
CELESTA = ((1.0, 1.0, 1.0), (2.0, 0.42, 1.25), (3.0, 0.22, 1.6), (4.0, 0.11, 2.1), (5.0, 0.05, 2.6))
PAD = ((1.0, 0.85, 0.7), (2.0, 0.28, 0.9), (3.0, 0.10, 1.3))
PLUCK = ((1.0, 1.0, 1.0), (3.9, 0.28, 4.5), (9.2, 0.06, 9.0))


def note(buf: list[float], start: float, freq: float, length: float, decay: float,
         gain: float, parts, attack: float = 0.004, detune: float = 0.0,
         bend: float = 0.0, bend_rate: float = 28.0) -> None:
    first = int(start * RATE)
    count = int(length * RATE)
    if first + count > len(buf):
        count = len(buf) - first
    a = max(1, int(attack * RATE))
    phase = 0.0
    phase_d = 0.0
    dt = 1.0 / RATE
    for i in range(max(0, count)):
        t = i * dt
        env = min(1.0, i / a)
        inst_freq = freq * (1.0 + bend * math.exp(-t * bend_rate)) if bend else freq
        phase += 2.0 * math.pi * inst_freq * dt
        if detune:
            phase_d += 2.0 * math.pi * inst_freq * (1.0 + detune) * dt
        value = 0.0
        for ratio, amp, mult in parts:
            if inst_freq * ratio > 18000:
                continue
            e = math.exp(-t * decay * mult)
            value += amp * e * math.sin(phase * ratio)
            if detune:
                value += 0.55 * amp * e * math.sin(phase_d * ratio)
        buf[first + i] += gain * env * value


def fm_pluck(buf: list[float], start: float, freq: float, length: float, decay: float,
             gain: float, ratio: float = 2.0, index: float = 1.8, mod_decay: float = 18.0,
             bend: float = 0.04, bend_rate: float = 55.0) -> None:
    """Dry percussive FM pluck with snappy pitch-envelope attack (Cobalt voice)."""
    first = int(start * RATE)
    count = min(int(length * RATE), len(buf) - first)
    a = max(1, int(0.0015 * RATE))
    phase_c = 0.0
    phase_m = 0.0
    dt = 1.0 / RATE
    for i in range(max(0, count)):
        t = i * dt
        env = min(1.0, i / a) * math.exp(-t * decay)
        f = freq * (1.0 + bend * math.exp(-t * bend_rate))
        phase_m += 2.0 * math.pi * (f * ratio) * dt
        mod = index * math.exp(-t * mod_decay) * math.sin(phase_m)
        phase_c += 2.0 * math.pi * f * dt
        buf[first + i] += gain * env * math.sin(phase_c + mod)


def wave_tone(buf: list[float], start: float, freq: float, length: float, decay: float,
              gain: float, harmonics: int, odd_only: bool = False,
              rolloff: float = 1.15, attack: float = 0.003) -> None:
    """Band-limited saw/square synthesis for chunky brassy/digital error tones."""
    first = int(start * RATE)
    count = min(int(length * RATE), len(buf) - first)
    a = max(1, int(attack * RATE))
    for i in range(max(0, count)):
        t = i / RATE
        env = min(1.0, i / a) * math.exp(-t * decay)
        value = 0.0
        for h in range(1, harmonics + 1):
            if odd_only and h % 2 == 0:
                continue
            f = freq * h
            if f > 9000:
                break
            value += (1.0 / (h ** rolloff)) * math.sin(2.0 * math.pi * f * t)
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
    """Organic minimalist wooden kalimba + soft airy glass harmonics (F major / D lydian)."""
    out = {}

    def bloom(length, steps, decay=2.6, gain=0.45, air=0.18,
              reverb=((0.14, 0.24), (0.29, 0.14))):
        buf = blank(length)
        for at, name, g in steps:
            f = hz(name)
            note(buf, at, f, length - at, decay, gain * g, KALIMBA, attack=0.008)
            if air:
                note(buf, at, f * 2.0, length - at, decay * 1.4, gain * g * air, GLASS, attack=0.025)
        return echo(buf, reverb)

    # Warm Fmaj9 / D-lydian organic bloom
    out["login"] = bloom(2.6, [(0.0, "F4", 0.75), (0.18, "C5", 0.8), (0.36, "G5", 0.75),
                               (0.56, "A5", 0.9), (0.56, "E5", 0.55), (0.56, "D3", 0.45)],
                         decay=1.9, air=0.22)
    out["logout"] = bloom(2.1, [(0.0, "A5", 0.85), (0.18, "G5", 0.75), (0.38, "C5", 0.8),
                                (0.54, "F4", 0.95), (0.54, "C4", 0.5)], decay=2.2, air=0.16)
    # Soft muted wood thud for error (gentle, never harsh)
    buf = blank(0.85)
    note(buf, 0.0, hz("D3"), 0.5, 9.0, 0.8, KALIMBA, attack=0.004, bend=0.08, bend_rate=22.0)
    note(buf, 0.0, hz("A3"), 0.45, 10.0, 0.35, GLASS, attack=0.005)
    note(buf, 0.18, hz("C3"), 0.55, 8.0, 0.75, KALIMBA, attack=0.004, bend=-0.05, bend_rate=18.0)
    out["error"] = echo(buf, ((0.09, 0.12),))
    # Airy two-note kalimba + glass whisper
    out["notification"] = bloom(1.2, [(0.0, "F5", 0.9), (0.14, "C6", 0.75)], decay=4.2, air=0.26)
    # Soft dry brush rustle + hollow wood pop
    buf = blank(1.15)
    noise(buf, 0.0, 0.42, 7.0, 0.32, 0.72, 11, sweep=0.35)
    note(buf, 0.08, hz("F3"), 0.7, 7.5, 0.7, KALIMBA, attack=0.006, bend=0.22, bend_rate=30.0)
    note(buf, 0.24, hz("C4"), 0.65, 9.0, 0.45, KALIMBA, attack=0.006, bend=-0.12, bend_rate=24.0)
    out["empty-trash"] = echo(buf, ((0.1, 0.16),))
    out["device-in"] = bloom(0.95, [(0.0, "D5", 0.85), (0.11, "A5", 0.9)], decay=5.2, air=0.2)
    out["device-out"] = bloom(0.95, [(0.0, "A5", 0.85), (0.11, "D5", 0.9)], decay=5.2, air=0.2)
    # Crisp 2-stage mechanical shutter click
    buf = blank(0.42)
    noise(buf, 0.0, 0.032, 95.0, 0.65, 0.55, 5)
    note(buf, 0.0, hz("E5"), 0.04, 70.0, 0.22, KALIMBA, attack=0.001)
    noise(buf, 0.095, 0.045, 72.0, 0.52, 0.62, 6)
    note(buf, 0.095, hz("A4"), 0.05, 65.0, 0.20, KALIMBA, attack=0.001)
    out["screenshot"] = echo(buf, ((0.045, 0.12),))
    # Warm pitch-bent wooden bubble pop
    buf = blank(0.24)
    note(buf, 0.0, hz("C5"), 0.2, 22.0, 0.85, KALIMBA, attack=0.002, bend=-0.32, bend_rate=40.0)
    out["volume"] = echo(buf, ((0.035, 0.08),))
    # Gentle wooden knock-chime alert
    out["alert"] = bloom(0.9, [(0.0, "G4", 0.9), (0.1, "C5", 0.72)], decay=6.0, air=0.14)
    out["menu-open"] = bloom(0.22, [(0.0, "F4", 0.55), (0.045, "A4", 0.6)], decay=16.0, air=0.1)
    buf = blank(0.08)
    note(buf, 0.0, hz("A5"), 0.06, 55.0, 0.55, KALIMBA, attack=0.001)
    out["click"] = buf
    buf = blank(0.1)
    note(buf, 0.0, hz("D5"), 0.08, 42.0, 0.42, KALIMBA, attack=0.002)
    out["focus"] = buf
    return out


def luna() -> dict[str, list[float]]:
    """Nostalgic lush chorus-detuned celesta / e-piano + warm pad (Eb major bright chimes)."""
    out = {}

    def chime_seq(length, steps, decay=2.4, gain=0.42, pad_notes=()):
        buf = blank(length)
        for at, name, g in pad_notes:
            note(buf, at, hz(name), length - at, decay * 0.55, gain * g * 0.45,
                 PAD, attack=0.08, detune=0.004)
        for at, name, g in steps:
            note(buf, at, hz(name), length - at, decay, gain * g,
                 CELESTA, attack=0.003, detune=0.0055)
        return echo(buf, ((0.095, 0.2), (0.21, 0.11)))

    # Bright nostalgic Eb-major 5-note rising fanfare with warm pad bloom
    out["login"] = chime_seq(
        2.7,
        [(0.0, "Eb5", 0.8), (0.13, "G5", 0.8), (0.26, "Bb5", 0.85),
         (0.39, "D6", 0.85), (0.54, "Eb6", 1.0)],
        decay=1.9,
        pad_notes=[(0.0, "Eb3", 0.6), (0.24, "Bb3", 0.55), (0.48, "G4", 0.45)],
    )
    # Warm descending Eb-major cadence
    out["logout"] = chime_seq(
        2.2,
        [(0.0, "Eb6", 0.85), (0.16, "Bb5", 0.8), (0.34, "G5", 0.85), (0.52, "Eb5", 0.95)],
        decay=2.2,
        pad_notes=[(0.0, "Eb3", 0.55), (0.32, "Bb3", 0.45)],
    )
    # Chunky low brassy / filtered-saw double-bonk
    buf = blank(1.1)
    wave_tone(buf, 0.0, hz("Eb3"), 0.24, 9.0, 0.55, harmonics=7, rolloff=1.1, attack=0.004)
    wave_tone(buf, 0.0, hz("A3"), 0.24, 10.0, 0.35, harmonics=6, rolloff=1.25, attack=0.004)
    wave_tone(buf, 0.22, hz("D3"), 0.38, 6.5, 0.6, harmonics=7, rolloff=1.15, attack=0.004)
    wave_tone(buf, 0.22, hz("Ab3"), 0.38, 7.5, 0.35, harmonics=6, rolloff=1.3, attack=0.004)
    out["error"] = echo(buf, ((0.06, 0.14),))
    # Bubbly 2-tone xylophone chime (balloon pop feel)
    buf = blank(1.25)
    note(buf, 0.0, hz("Bb5"), 0.9, 5.2, 0.65, CELESTA, attack=0.002, detune=0.004,
         bend=0.05, bend_rate=40.0)
    note(buf, 0.11, hz("Eb6"), 1.0, 4.0, 0.72, CELESTA, attack=0.002, detune=0.005)
    out["notification"] = echo(buf, ((0.09, 0.18), (0.19, 0.09)))
    # Lively paper-crumple bursts + bright celesta sparkle
    buf = blank(1.35)
    for idx, (at, ln, amp) in enumerate(((0.0, 0.16, 0.42), (0.12, 0.22, 0.48),
                                         (0.28, 0.18, 0.36), (0.44, 0.26, 0.3))):
        noise(buf, at, ln, 11.0, amp, 0.36, 20 + idx, sweep=0.25)
    note(buf, 0.32, hz("Bb5"), 0.9, 4.5, 0.32, CELESTA, attack=0.003, detune=0.005)
    note(buf, 0.44, hz("Eb6"), 0.85, 4.2, 0.38, CELESTA, attack=0.003, detune=0.005)
    out["empty-trash"] = echo(buf, ((0.085, 0.16),))
    # Classic 3-note rising/falling bright USB chimes
    out["device-in"] = chime_seq(1.1, [(0.0, "Eb5", 0.8), (0.095, "Bb5", 0.85), (0.19, "Eb6", 0.95)],
                                 decay=4.6)
    out["device-out"] = chime_seq(1.1, [(0.0, "Eb6", 0.85), (0.095, "Bb5", 0.8), (0.19, "Eb5", 0.9)],
                                  decay=4.6)
    buf = blank(0.55)
    noise(buf, 0.0, 0.08, 36.0, 0.45, 0.5, 31)
    note(buf, 0.06, hz("G6"), 0.4, 8.5, 0.28, CELESTA, attack=0.002, detune=0.004)
    out["screenshot"] = echo(buf, ((0.06, 0.14),))
    out["volume"] = chime_seq(0.34, [(0.0, "Eb6", 0.7)], decay=12.0)
    out["alert"] = chime_seq(1.0, [(0.0, "G5", 0.85), (0.0, "Bb5", 0.65), (0.13, "Eb5", 0.75)],
                             decay=4.8)
    out["menu-open"] = chime_seq(0.24, [(0.0, "Eb5", 0.5), (0.055, "G5", 0.55)], decay=14.0)
    buf = blank(0.09)
    note(buf, 0.0, hz("Bb5"), 0.07, 50.0, 0.55, CELESTA, attack=0.001)
    out["click"] = buf
    buf = blank(0.11)
    note(buf, 0.0, hz("Eb5"), 0.09, 40.0, 0.42, CELESTA, attack=0.002)
    out["focus"] = buf
    return out


def cobalt() -> dict[str, list[float]]:
    """Modern sleek dry percussive FM/pluck synth, zero long reverb (C minor / pentatonic)."""
    out = {}

    def dry_fm(length, steps, decay=7.5, gain=0.65, index=2.0, ratio=2.0):
        buf = blank(length)
        for at, name, g in steps:
            fm_pluck(buf, at, hz(name), length - at, decay, gain * g,
                     ratio=ratio, index=index, mod_decay=20.0, bend=0.045, bend_rate=60.0)
        return buf

    # Crisp C-minor pentatonic modern pluck sequence (no reverb tail)
    out["login"] = dry_fm(1.45, [(0.0, "C4", 0.8), (0.095, "Eb4", 0.85), (0.19, "G4", 0.9),
                                 (0.31, "Bb4", 0.85), (0.43, "C5", 1.0)], decay=4.2, index=2.2)
    out["logout"] = dry_fm(1.2, [(0.0, "C5", 0.9), (0.1, "Bb4", 0.8), (0.2, "G4", 0.85),
                                 (0.32, "C4", 1.0)], decay=4.8, index=1.8)
    # Tight filtered square-wave digital double-buzz
    buf = blank(0.62)
    wave_tone(buf, 0.0, hz("C3"), 0.14, 15.0, 0.65, harmonics=9, odd_only=True,
              rolloff=1.25, attack=0.002)
    wave_tone(buf, 0.0, hz("F#3"), 0.14, 16.0, 0.35, harmonics=5, odd_only=True,
              rolloff=1.4, attack=0.002)
    wave_tone(buf, 0.16, hz("Bb2"), 0.22, 12.0, 0.65, harmonics=9, odd_only=True,
              rolloff=1.25, attack=0.002)
    out["error"] = buf
    # Crisp 3-note modern UI ping
    out["notification"] = dry_fm(0.65, [(0.0, "G5", 0.8), (0.075, "Bb5", 0.85), (0.15, "C6", 1.0)],
                                 decay=9.5, index=1.6, ratio=3.0)
    # Rapid rhythmic ticks + tight sub-thump
    buf = blank(0.72)
    for n, at in enumerate((0.0, 0.055, 0.115, 0.185, 0.265)):
        noise(buf, at, 0.06, 55.0, 0.48 * (0.85 ** n), 0.48, 40 + n)
        fm_pluck(buf, at, hz("G4") * (0.94 ** n), 0.08, 28.0, 0.22, ratio=3.0, index=1.2)
    note(buf, 0.26, hz("C3"), 0.34, 13.0, 0.72, PLUCK, attack=0.002, bend=0.35, bend_rate=42.0)
    out["empty-trash"] = buf
    # Snappy 2-note fifths
    out["device-in"] = dry_fm(0.55, [(0.0, "C5", 0.85), (0.075, "G5", 1.0)], decay=10.5, index=1.9)
    out["device-out"] = dry_fm(0.55, [(0.0, "G5", 0.85), (0.075, "C5", 1.0)], decay=10.5, index=1.9)
    buf = blank(0.28)
    noise(buf, 0.0, 0.025, 110.0, 0.6, 0.52, 51)
    fm_pluck(buf, 0.015, hz("C6"), 0.2, 22.0, 0.35, ratio=2.0, index=1.5)
    out["screenshot"] = buf
    # Ultra-crisp 15 ms UI tick
    buf = blank(0.12)
    fm_pluck(buf, 0.0, hz("C6"), 0.08, 65.0, 0.8, ratio=2.5, index=1.4, mod_decay=70.0, bend=0.08)
    noise(buf, 0.0, 0.015, 140.0, 0.32, 0.4, 57)
    out["volume"] = buf
    out["alert"] = dry_fm(0.48, [(0.0, "Eb5", 0.9), (0.075, "C5", 0.85)], decay=11.0, index=2.1)
    out["menu-open"] = dry_fm(0.18, [(0.0, "C5", 0.55), (0.04, "Eb5", 0.6)], decay=20.0, index=1.5)
    buf = blank(0.07)
    fm_pluck(buf, 0.0, hz("G5"), 0.05, 65.0, 0.58, ratio=2.5, index=1.2)
    out["click"] = buf
    buf = blank(0.09)
    fm_pluck(buf, 0.0, hz("C5"), 0.07, 48.0, 0.42, ratio=2.0, index=1.1)
    out["focus"] = buf
    return out


def phantom() -> dict[str, list[float]]:
    """Punchy acid-jazz brass/epiano stabs & crisp vinyl-snap ticks (F minor / Dorian)."""
    out = {}

    def stab(length, steps, decay=5.5, gain=0.72):
        buf = blank(length)
        for at, name, g in steps:
            wave_tone(buf, at, hz(name), length - at, decay, gain * g * 0.56,
                      harmonics=7, rolloff=1.18, attack=0.0015)
            note(buf, at, hz(name), length - at, decay * 0.82, gain * g * 0.62,
                 PLUCK, attack=0.0015, detune=0.0035)
        return echo(buf, ((0.06, 0.16),))

    # Crisp Fm9 ascending stab fanfare
    out["login"] = stab(1.6, [(0.0, "F4", 0.75), (0.11, "Ab4", 0.8), (0.22, "C5", 0.85),
                              (0.35, "Eb5", 0.9), (0.48, "G5", 1.0)], decay=3.6)
    out["logout"] = stab(1.3, [(0.0, "G5", 0.85), (0.12, "Eb5", 0.8), (0.24, "C5", 0.85),
                               (0.36, "F4", 1.0)], decay=4.2)
    # Sharp low brass dissonance
    buf = blank(0.7)
    wave_tone(buf, 0.0, hz("F2"), 0.18, 12.0, 0.65, harmonics=8, rolloff=1.1, attack=0.002)
    wave_tone(buf, 0.0, hz("B2"), 0.18, 13.0, 0.45, harmonics=6, rolloff=1.2, attack=0.002)
    wave_tone(buf, 0.18, hz("E2"), 0.28, 9.5, 0.65, harmonics=8, rolloff=1.1, attack=0.002)
    out["error"] = buf
    # Snappy comic chime
    out["notification"] = stab(0.72, [(0.0, "C5", 0.85), (0.08, "F5", 0.9), (0.16, "Ab5", 1.0)],
                               decay=7.5)
    # Crisp swoosh + snappy rimshot pop
    buf = blank(0.75)
    noise(buf, 0.0, 0.24, 9.5, 0.48, 0.42, 71, sweep=0.45)
    fm_pluck(buf, 0.16, hz("F3"), 0.4, 15.0, 0.72, ratio=3.0, index=2.4, bend=0.25)
    out["empty-trash"] = buf
    out["device-in"] = stab(0.6, [(0.0, "F4", 0.85), (0.08, "C5", 1.0)], decay=9.0)
    out["device-out"] = stab(0.6, [(0.0, "C5", 0.85), (0.08, "F4", 1.0)], decay=9.0)
    buf = blank(0.32)
    noise(buf, 0.0, 0.03, 95.0, 0.68, 0.45, 81)
    fm_pluck(buf, 0.015, hz("F5"), 0.22, 18.0, 0.4, ratio=2.0, index=2.0)
    out["screenshot"] = buf
    buf = blank(0.14)
    fm_pluck(buf, 0.0, hz("C6"), 0.09, 55.0, 0.85, ratio=3.0, index=2.0, bend=0.1)
    out["volume"] = buf
    out["alert"] = stab(0.55, [(0.0, "Ab4", 0.95), (0.08, "F4", 0.9)], decay=8.2)
    # Crisp Noir-Comic UI sounds (diagonal slash + acid-jazz chord + tactile card-flick hover)
    slash = blank(0.21)
    noise(slash, 0.0, 0.085, 22.0, 0.42, 0.52, 91, sweep=0.65)
    for at, name, g in [(0.015, "F4", 0.72), (0.045, "Ab4", 0.80), (0.075, "C5", 0.88), (0.105, "Eb5", 0.92)]:
        wave_tone(slash, at, hz(name), 0.21 - at, 14.5, 0.38 * g, harmonics=6, rolloff=1.18, attack=0.0012)
        note(slash, at, hz(name), 0.21 - at, 12.0, 0.42 * g, PLUCK, attack=0.0012, detune=0.003)
    out["menu-open"] = echo(slash, ((0.045, 0.14),))
    # Punchy comic-stamp click (tight sub-thump + crisp high rimshot snap + harmonic glint)
    clk = blank(0.078)
    noise(clk, 0.0, 0.012, 165.0, 0.72, 0.52, 88)
    fm_pluck(clk, 0.0, hz("F3"), 0.048, 72.0, 0.55, ratio=1.5, index=1.4, bend=0.35)
    fm_pluck(clk, 0.0, hz("C6"), 0.060, 62.0, 0.72, ratio=2.5, index=1.9, bend=0.10)
    out["click"] = clk
    # Crisp 52ms card-flick hover tick (airy transient + clean harmonic ping)
    hov = blank(0.056)
    noise(hov, 0.0, 0.011, 210.0, 0.44, 0.62, 94)
    fm_pluck(hov, 0.002, hz("Eb6"), 0.046, 78.0, 0.58, ratio=2.0, index=1.3, bend=0.06)
    out["focus"] = hov
    return out


SETS = {"meridian": meridian, "luna": luna, "cobalt": cobalt, "phantom": phantom}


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
