#!/usr/bin/env python3
"""Make KiteOS's sounds (packages/kite-shell/usr/share/kite/sounds): short
soft ticks and Clock's alarm tones, made here from sine waves (nothing
copied from anywhere).

    sticky-latch.wav    a modifier latches: one high tick
    sticky-lock.wav     it locks (pressed twice): two rising ticks
    sticky-unlock.wav   it is let go (third press), or sticky keys go off: one low tick
    osk-key.wav         a key of the on-screen keyboard is pressed: a short soft tap
    alarm-chimes.wav    Clock's alarms and timers (played again and again until
    alarm-xylophone.wav they are answered): a phrase of about two seconds and
    alarm-ascending.wav a rest, as Windows' Clock has Chimes, Xylophone, Ascending

16-bit mono WAV at 22 050 Hz, a few KB each; PipeWire's pw-play (and paplay,
aplay) play them as they are. The output is the same every run.

    python3 artwork/render-sounds.py [OUT_DIR]
"""
import math
import os
import struct
import sys
import wave

RATE = 22050
LEVEL = 0.32           # well under full scale: a tick, not a beep


def tick(freq, ms=55):
    """A sine with a 3 ms rise and an exponential fall, plus a quiet octave
    for a little body."""
    n = int(RATE * ms / 1000)
    out = []
    for i in range(n):
        t = i / RATE
        rise = min(1.0, t / 0.003)
        fall = math.exp(-t / (ms / 1000 / 4.5))
        v = math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(4 * math.pi * freq * t)
        out.append(LEVEL * rise * fall * v / 1.25)
    return out


def tap(ms=30):
    """A key press: a quick high tick over a little low body, quieter than
    the sticky keys' ticks (it sounds at every key)."""
    n = int(RATE * ms / 1000)
    out = []
    for i in range(n):
        t = i / RATE
        rise = min(1.0, t / 0.001)
        high = math.sin(2 * math.pi * 2300 * t) * math.exp(-t / 0.004)
        low = math.sin(2 * math.pi * 190 * t) * math.exp(-t / 0.010)
        out.append(0.11 * rise * (0.6 * high + 0.8 * low))      # 0.22 until 2026-12-10: the owner asked for 50 %
    return out


def silence(ms):
    return [0.0] * int(RATE * ms / 1000)


def note(name):
    """A note's frequency: 'A4' is 440 Hz."""
    steps = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}[name[0]]
    sharp = 1 if "#" in name else 0
    octave = int(name[-1])
    return 440.0 * 2 ** ((steps + sharp + 12 * (octave - 4)) / 12)


def phrase(notes, length_ms, voice, peak=0.5):
    """NOTES [(start ms, note name, loudness)] played by VOICE(freq, t) over
    LENGTH_MS, mixed and brought to PEAK."""
    n = int(RATE * length_ms / 1000)
    out = [0.0] * n
    for start, name, loud in notes:
        freq = note(name)
        first = int(RATE * start / 1000)
        for i in range(first, n):
            t = (i - first) / RATE
            v = voice(freq, t)
            if v is None:
                break
            out[i] += loud * v
    top = max(abs(v) for v in out) or 1.0
    return [peak * v / top for v in out]


def bell(freq, t):
    """A small bell: a few partials, the higher ones dying sooner."""
    if t > 2.0:
        return None
    rise = min(1.0, t / 0.002)
    v = 0.0
    for ratio, amp, decay in ((1.0, 1.0, 0.55), (2.0, 0.45, 0.35), (2.76, 0.30, 0.22), (5.40, 0.12, 0.10)):
        v += amp * math.exp(-t / decay) * math.sin(2 * math.pi * freq * ratio * t)
    return rise * v


def mallet(freq, t):
    """A wooden bar: the note and its fourth partial, short."""
    if t > 0.6:
        return None
    rise = min(1.0, t / 0.0015)
    return rise * (math.exp(-t / 0.11) * math.sin(2 * math.pi * freq * t)
                   + 0.25 * math.exp(-t / 0.03) * math.sin(2 * math.pi * freq * 3.93 * t))


def soft(freq, t):
    """A soft round tone that swells in and fades."""
    if t > 0.9:
        return None
    swell = min(1.0, t / 0.04)
    return swell * math.exp(-t / 0.28) * (math.sin(2 * math.pi * freq * t)
                                          + 0.18 * math.sin(4 * math.pi * freq * t))


def chimes():
    return phrase([(0, "E5", 1.0), (180, "G#5", 0.9), (360, "B5", 0.85), (540, "E6", 0.8)], 2400, bell)


def xylophone():
    return phrase([(0, "C6", 1.0), (130, "E6", 0.9), (260, "G6", 0.9), (390, "E6", 0.8), (520, "C6", 0.8),
                   (780, "G6", 0.9), (910, "C7", 0.8)], 2200, mallet)


def ascending():
    return phrase([(0, "C5", 0.8), (200, "D5", 0.85), (400, "E5", 0.9), (600, "G5", 0.95), (800, "C6", 1.0)],
                  2300, soft)


SOUNDS = {
    "sticky-latch.wav": tick(1320),
    "sticky-lock.wav": tick(1175) + silence(30) + tick(1568),
    "sticky-unlock.wav": tick(660, 70),
    "osk-key.wav": tap(),
    "alarm-chimes.wav": chimes(),
    "alarm-xylophone.wav": xylophone(),
    "alarm-ascending.wav": ascending(),
}


def write(path, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples))


def main(argv):
    here = os.path.dirname(os.path.abspath(__file__))
    out = argv[1] if len(argv) > 1 else os.path.join(here, "..", "packages", "kite-shell", "usr", "share",
                                                     "kite", "sounds")
    os.makedirs(out, exist_ok=True)
    for name, samples in SOUNDS.items():
        write(os.path.join(out, name), samples)
        print(os.path.join(out, name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
