"""kite-wayfire: a pen on what the compositor draws itself: title bars, Alt+Tab's
card, the taskbar's previews (2026-12-23). The rules are checked by compiling
compositor/kite-wayfire/tests/pen-rules.cpp when a compiler is there; the rest
reads the sources. No screen, no compositor."""
import os
import shutil
import subprocess
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "compositor", "kite-wayfire")


def read(*path):
    with open(os.path.join(SRC, *path), encoding="utf-8") as f:
        return f.read()


def test_the_rules():
    gxx = shutil.which("g++")
    if not gxx:
        pytest.skip("no compiler")
    with tempfile.TemporaryDirectory() as folder:
        out = os.path.join(folder, "pen-rules")
        subprocess.run([gxx, "-std=c++17", "-I", os.path.join(SRC, "src"), "-o", out,
                        os.path.join(SRC, "tests", "pen-rules.cpp")], check=True)
        assert subprocess.run([out]).returncode == 0


def test_all_three_take_the_pen():
    for name in ("kite-decor", "kite-switcher", "kite-peek"):
        source = read("src", name + ".cpp")
        assert '#include "kite-pen.hpp"' in source, name
        assert "pen.listen();" in source and "pen.stop();" in source, name


def test_apps_get_their_pen_events_unchanged():
    # Listened to only: nothing here may set an event's processing mode.
    assert "ev->mode" not in read("src", "kite-pen.hpp")
