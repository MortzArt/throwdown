#!/usr/bin/env python3
"""
Synthesizes the Throwdown sounds of DESIGN.md section 12. The noise is seeded, so two runs give identical files.

    src/sounds/<name>.snd   what the BUSY Bar plays: raw 16-bit little-endian mono PCM at 44.1 kHz, no header
    tools/sounds/<name>.wav the same sounds as WAV files, to listen to on a computer (not committed)

    python3 tools/make_sounds.py    (from the app folder; no packages needed)
"""

import math
import random
import struct
import wave
from pathlib import Path

RATE = 44100
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "sounds"
PREVIEW = ROOT / "tools" / "sounds"
rng = random.Random(7)


def silence(seconds):
    return [0.0] * int(seconds * RATE)


def note(freq, seconds, decay, level=0.5, square=0.0, attack=0.003):
    """A plucked note: a sine with some odd harmonics for an edge, decaying."""
    out = []
    for i in range(int(seconds * RATE)):
        t = i / RATE
        w = 2 * math.pi * freq * t
        v = math.sin(w) + square * (math.sin(3 * w) / 3 + math.sin(5 * w) / 5)
        env = min(1.0, t / attack) * math.exp(-t / decay) * min(1.0, (seconds - t) / 0.006)
        out.append(level * env * v / (1 + square * 0.53))
    return out


def knock(freq, seconds, level=0.6):
    """A wooden knock: a short pitched body that drops a little, with a click of noise on top."""
    out, phase = [], 0.0
    for i in range(int(seconds * RATE)):
        t = i / RATE
        phase += 2 * math.pi * freq * (1 + 0.25 * math.exp(-t / 0.006)) / RATE
        body = math.sin(phase) * math.exp(-t / 0.018)
        click = rng.uniform(-1, 1) * math.exp(-t / 0.0015)
        out.append(level * (0.85 * body + 0.4 * click) * min(1.0, (seconds - t) / 0.005))
    return out


def thud(freq, seconds, level=0.7, drop=0.5, decay=0.03):
    """A low thump whose pitch falls."""
    out, phase = [], 0.0
    for i in range(int(seconds * RATE)):
        t = i / RATE
        phase += 2 * math.pi * freq * (1 - drop * min(1.0, t / seconds)) / RATE
        out.append(level * math.sin(phase) * math.exp(-t / decay) * min(1.0, t / 0.001, (seconds - t) / 0.006))
    return out


def noise(seconds, level=0.4, decay=0.05, color=0.0, attack=0.002, fade_in=False):
    """Noise; color > 0 smooths it (darker), fade_in swells instead of hitting."""
    out, last = [], 0.0
    for i in range(int(seconds * RATE)):
        t = i / RATE
        last = color * last + (1 - color) * rng.uniform(-1, 1)
        env = math.sin(math.pi * t / seconds) if fade_in else min(1.0, t / attack) * math.exp(-t / decay)
        out.append(level * env * last * min(1.0, (seconds - t) / 0.005))
    return out


def metal(seconds, level=0.4, decay=0.02, base=3200):
    """A bright metallic ring: inharmonic partials, fast decay."""
    partials = [(1.0, 1.0), (1.47, 0.7), (2.09, 0.5), (2.76, 0.35)]
    out = []
    for i in range(int(seconds * RATE)):
        t = i / RATE
        v = sum(a * math.sin(2 * math.pi * base * r * t) for r, a in partials) / 2.55
        out.append(level * v * math.exp(-t / decay) * min(1.0, t / 0.0005, (seconds - t) / 0.004))
    return out


def glide(f0, f1, seconds, level=0.5, wobble=0.0):
    out, phase = [], 0.0
    for i in range(int(seconds * RATE)):
        t = i / RATE
        f = f0 + (f1 - f0) * t / seconds
        f *= 1 + wobble * math.sin(2 * math.pi * 7 * t)
        phase += 2 * math.pi * f / RATE
        env = min(1.0, t / 0.01) * min(1.0, (seconds - t) / 0.06)
        out.append(level * env * (math.sin(phase) + 0.2 * math.sin(2 * phase)) / 1.2)
    return out


def mix(parts, seconds):
    buf = silence(seconds)
    for at, part in parts:
        start = int(at * RATE)
        for i, v in enumerate(part[: len(buf) - start]):
            buf[start + i] += v
    return buf


def write(name, samples):
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    peak = max(abs(v) for v in samples)
    if peak > 0.95:  # layered sounds may add up past full scale: bring them under it instead of clipping
        samples = [v * 0.95 / peak for v in samples]
    pcm = b"".join(struct.pack("<h", max(-32767, min(32767, round(s * 32767)))) for s in samples)
    (OUT / f"{name}.snd").write_bytes(pcm)
    with wave.open(str(PREVIEW / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    print(f"src/sounds/{name}.snd: {len(samples) / RATE * 1000:.0f} ms")


C5, D5, E5, F5, G5, A5, C6, E6, G4, E4, C4 = 523.25, 587.33, 659.25, 698.46, 783.99, 880.0, 1046.5, 1318.5, 392.0, 329.63, 261.63


def main():
    # A latch closing: a dry click with a short metallic tail.
    write("seal", mix([(0, noise(0.02, 0.6, 0.003)), (0.004, metal(0.085, 0.3, 0.018, 2600))], 0.09))
    # The count: the same knock, rising a tone each beat.
    for k, f in enumerate((330, 370, 415), 1):
        write(f"beat{k}", knock(f, 0.07))
    # Your hands: a fist on the table, a sheet turned over, a snip.
    write("pick_r", mix([(0, thud(120, 0.06, 0.8, 0.4, 0.025)), (0, noise(0.01, 0.3, 0.002, 0.6))], 0.06))
    write("pick_p", noise(0.08, 0.45, 1, 0.55, fade_in=True))
    write("pick_s", mix([(0, noise(0.006, 0.5, 0.0015)), (0.002, metal(0.058, 0.45, 0.012, 4200))], 0.06))
    # The hands open: a slap with a bright accent, the loudest of the round.
    write("shoot", mix([(0, noise(0.05, 0.9, 0.012, 0.2)), (0, thud(180, 0.16, 0.75, 0.5, 0.05)), (0.002, note(1760, 0.1, 0.03, 0.35, 0.3))], 0.16))
    # The moves.
    write("smash", mix([(0, thud(90, 0.18, 0.85, 0.5, 0.06)), (0, noise(0.06, 0.6, 0.015, 0.3)),
                        (0.01, metal(0.1, 0.3, 0.02, 2900)), (0.035, metal(0.09, 0.25, 0.015, 3700)), (0.06, metal(0.08, 0.2, 0.012, 2300))], 0.18))
    write("wrap", mix([(0, noise(0.16, 0.4, 1, 0.5, fade_in=True)), (0.13, thud(110, 0.09, 0.6, 0.3, 0.03))], 0.22))
    snip = mix([(0, noise(0.005, 0.5, 0.0015)), (0.002, metal(0.07, 0.45, 0.014, 4200))], 0.08)
    write("snip", mix([(0, snip), (0.12, snip)], 0.22))
    write("bump", mix([(0, thud(160, 0.12, 0.7, 0.35, 0.04)), (0, thud(240, 0.08, 0.3, 0.6, 0.02))], 0.12))
    # Results.
    write("win", mix([(0, note(C5, 0.1, 0.07, 0.45, 0.3)), (0.09, note(E5, 0.1, 0.07, 0.45, 0.3)), (0.18, note(G5, 0.17, 0.1, 0.45, 0.3))], 0.35))
    write("lose", mix([(0, note(E4 * 1.5, 0.16, 0.12, 0.45)), (0.15, note(C5 * 0.75, 0.2, 0.14, 0.45))], 0.35))
    write("draw", mix([(0, note(A5 * 0.75, 0.09, 0.06, 0.4, 0.2)), (0.1, note(A5 * 0.75, 0.1, 0.06, 0.4, 0.2))], 0.2))
    write("slow", glide(900, 240, 0.3, 0.45, 0.02))
    fanfare = [(0, G4, 0.12), (0.12, C5, 0.12), (0.24, E5, 0.12), (0.36, G5, 0.54)]
    write("champ", mix([(at, note(f, d, 0.09 if d < 0.3 else 0.3, 0.42, 0.35)) for at, f, d in fanfare] + [(0.38, note(C6 * 1.5, 0.4, 0.1, 0.1))], 0.9))
    falling = [(0, E5, 0.15), (0.15, C5, 0.15)]
    write("beaten", mix([(at, note(f, d, 0.12, 0.42)) for at, f, d in falling] + [(0.3, glide(G4, G4 * 0.94, 0.4, 0.42, 0.025))], 0.7))


if __name__ == "__main__":
    main()
