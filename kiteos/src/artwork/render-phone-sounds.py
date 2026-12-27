#!/usr/bin/env python3
"""The phone's own sounds (packages/kite-mobile/usr/share/kite/sounds/phone), made
from sine waves with the voices of render-sounds.py; nothing copied from anywhere.

    ring-breeze.wav, ring-marimba.wav, ring-classic.wav, ring-dawn.wav   ringtones, played over and over
    text.wav, text-drop.wav, text-wood.wav   a text came
    waiting.wav      somebody calls while a call goes on: a knock every four seconds

    python3 artwork/render-phone-sounds.py [OUT_DIR]"""
import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("sounds", os.path.join(HERE, "render-sounds.py"))
s = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s)


def bell_ring(freq, t):
    """An old telephone: two notes a hammer changes between, twenty times a second."""
    if t > 1.0:
        return None
    high = math.sin(2 * math.pi * t * 20) > 0
    f = freq * (1.0 if high else 1.26)
    return min(1.0, t / 0.01) * min(1.0, (1.0 - t) / 0.05) * (math.sin(2 * math.pi * f * t) + 0.3 * math.sin(4 * math.pi * f * t))


SOUNDS = {
    "ring-breeze.wav": s.phrase([(0, "E5", 1), (160, "B5", .9), (320, "G#5", .9), (640, "E6", .8), (1200, "C#6", .9), (1360, "G#5", .8),
                                 (1520, "B5", .9), (1840, "F#5", .7)], 3600, s.bell, 0.55),
    "ring-marimba.wav": s.phrase([(t * 150, n, 1 if t % 3 == 0 else .75) for t, n in enumerate(
        "G5 B5 D6 G6 D6 B5 G5 B5 E6 G6 E6 B5".split())], 3000, s.mallet, 0.6),
    "ring-classic.wav": s.phrase([(0, "A5", 1), (1300, "A5", 1)], 4300, bell_ring, 0.45),
    "ring-dawn.wav": s.phrase([(0, "C5", .7), (300, "G5", .8), (600, "C6", .9), (900, "E6", 1), (1500, "D6", .9), (1800, "G5", .8)],
                              3800, s.soft, 0.55),
    "text.wav": s.phrase([(0, "B5", .8), (110, "E6", 1)], 700, s.bell, 0.5),
    "text-drop.wav": s.phrase([(0, "G6", .8), (90, "D6", 1)], 600, s.soft, 0.5),
    "text-wood.wav": s.phrase([(0, "D5", 1), (120, "G5", .9), (240, "D5", .7)], 700, s.mallet, 0.55),
    "waiting.wav": s.phrase([(0, "A4", 1), (170, "A4", .9)], 4000, s.mallet, 0.5),
}


def main(argv):
    out = argv[1] if len(argv) > 1 else os.path.join(HERE, "..", "packages", "kite-mobile", "usr", "share", "kite", "sounds", "phone")
    os.makedirs(out, exist_ok=True)
    for name, samples in SOUNDS.items():
        s.write(os.path.join(out, name), samples)
        print(name)


if __name__ == "__main__":
    main(sys.argv)
